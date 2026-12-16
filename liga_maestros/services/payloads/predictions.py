"""Build predictions, La Pena consensus and ranking payloads."""

import copy
import json
import os
import sqlite3

from ... import config
from ...scoring import pleno_score_key, score_prediction
from ...services.jornada import current_season_sql
from ...services.privacy import public_participant_id, publicize_mapping_keys
from ...services.teams import (
    build_participant_contract,
    canonical_contest_id,
    is_live_scored_status,
    is_scored_status,
    prediction_source_priority,
    signo_desde_goles,
)

# Memo del ranking por la huella de sus fuentes (ver _build_ranking). Una sola
# entrada: la peticion siempre pregunta por la jornada activa y, cuando cambia,
# las filas cambian con ella.
_RANKING_CACHE = {"key": None, "data": None}


def build_predictions_payload(conn, jornada, current_user_id=None, reveal_all=False):
    preds = _load_predictions(conn, jornada)
    participant_contract = build_participant_contract()
    votos_pena = load_pena_votes(conn, jornada)
    # Doble fuente: los votos de `votos_pena` y los boletos oficiales del seed.
    # Con solo la tabla, la J1 pasaba de 13 votos a 0 en cuanto alguien votaba.
    consenso = _build_pena_consensus_from_preds(preds, participant_contract, votos_pena)
    ranking = publicize_mapping_keys(_build_ranking(conn, jornada), current_user_id)
    return {
        "predicciones_actuales": _filter_public_predictions(preds, participant_contract, current_user_id, reveal_all),
        "participant_contract": participant_contract,
        "consenso_pena": consenso,
        "consenso_pleno_pena": _build_pena_pleno_consensus_from_preds(preds, participant_contract, votos_pena),
        "ranking_maestros": ranking,
    }


def _load_predictions(conn, jornada):
    preds = {}
    rows = conn.execute(
        "SELECT user_id, partido_id, signo FROM predicciones WHERE jornada = ?",
        (jornada,),
    ).fetchall()
    for row in rows:
        uid = row["user_id"]
        preds.setdefault(uid, {"signos": ["-"] * 15})
        p_idx = row["partido_id"] - 1
        if 0 <= p_idx < 15:
            preds[uid]["signos"][p_idx] = row["signo"]
    reasons = _load_prediction_reasons(jornada)
    for uid, items in reasons.items():
        if uid in preds:
            preds[uid]["motivos"] = items
    return preds


def _normalize_prediction_reasons(raw_reasons):
    normalized = {}
    for raw_uid, raw_items in raw_reasons.items():
        if not isinstance(raw_items, list):
            continue
        items = [str(item or "").strip() for item in raw_items[:15]]
        normalized[str(raw_uid).strip().lower()] = (items + [""] * 15)[:15]
    return normalized


def _load_prediction_reasons(jornada):
    candidates = [
        os.path.join(config.SEED_DATA_DIR, "PREDICTION_REASONS.json"),
        os.path.join(config.DATA_DIR, "PREDICTION_REASONS.json"),
    ]
    for path in dict.fromkeys(candidates):
        try:
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, ValueError, TypeError):
            continue
        jornada_reasons = payload.get(str(jornada), {}) if isinstance(payload, dict) else {}
        if not isinstance(jornada_reasons, dict):
            continue
        normalized = _normalize_prediction_reasons(jornada_reasons)
        if normalized:
            return normalized

    # Las jornadas nuevas se guardan en un único fichero compacto junto a sus
    # signos. Así no hay que duplicar las explicaciones en PREDICTION_REASONS.
    compact_candidates = [
        os.path.join(config.SEED_DATA_DIR, f"predicciones_J{jornada}.json"),
        os.path.join(config.DATA_DIR, f"predicciones_J{jornada}.json"),
    ]
    for path in dict.fromkeys(compact_candidates):
        try:
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        raw_reasons = {
            uid: entry.get("razones")
            for uid, entry in payload.items()
            if isinstance(entry, dict) and isinstance(entry.get("razones"), list)
        }
        normalized = _normalize_prediction_reasons(raw_reasons)
        if normalized:
            return normalized
    return {}


def _build_pena_consensus_from_preds(preds, participant_contract, votes_by_uid=None):
    """Consenso de La Peña para los 14 primeros partidos.

    Se suman dos fuentes, sin contar dos veces a nadie:

    * ``votes_by_uid``: los votos reales que la Peña guarda en ``votos_pena``
      (un voto por cuenta y jornada, se puede cambiar hasta el cierre).
    * ``preds``: los boletos oficiales de la peña que vienen en el seed. Los
      peñistas historicos (chipi, geli, pepe...) no tienen cuenta con la que
      entrar a votar, asi que su boleto del seed es su voto.

    Si una misma persona tiene boleto en el seed y voto en la BD, manda el
    voto de la BD (es el mas reciente). Los dobles valen medio voto para cada
    signo, como siempre.

    Ojo con quien cuenta en cada fuente: del seed solo cuentan las columnas
    oficiales de la peña (``pena_ids``) — el boleto de un usuario anonimo no es
    un voto de La Peña—, pero un voto explicito en ``votos_pena`` si: quien
    entra con su cuenta y vota es La Peña, aunque su id no este en la lista de
    alias historicos.
    """
    visible_master_ids = _official_prediction_ids(participant_contract)
    pena_ids = {
        canonical_contest_id(uid) for uid in participant_contract.get("pena_ids", []) if canonical_contest_id(uid)
    }

    def _vota_como_pena(uid):
        """Un voto explicito cuenta salvo que sea de un maestro o columna oculta."""
        return str(uid).lower() not in visible_master_ids

    def _es_penista(uid):
        """Solo las columnas oficiales de la peña cuentan por su boleto del seed."""
        if not _vota_como_pena(uid):
            return False
        return not (pena_ids and uid not in pena_ids)

    # uid -> {partido_id: signo}. Primero el seed; el voto de la BD lo pisa.
    votos = {}
    for raw_uid, data in (preds or {}).items():
        uid = canonical_contest_id(raw_uid)
        if not _es_penista(uid):
            continue
        signos = data.get("signos") if isinstance(data, dict) else None
        if not isinstance(signos, list):
            continue
        votos.setdefault(uid, {})
        for partido_id, raw_sign in enumerate(signos, start=1):
            if partido_id >= 15:
                continue
            votos[uid][partido_id] = raw_sign
    for raw_uid, signos in (votes_by_uid or {}).items():
        uid = canonical_contest_id(raw_uid)
        if not _vota_como_pena(uid):
            continue
        votos.setdefault(uid, {})
        for partido_id, raw_sign in signos.items():
            if partido_id >= 15:
                continue
            votos[uid][partido_id] = raw_sign

    pena_votes = {pid: {"1": 0, "X": 0, "2": 0} for pid in range(1, 16)}
    for uid, por_partido in votos.items():
        for partido_id, raw_sign in por_partido.items():
            sign = str(raw_sign or "").strip().upper()
            supported = [candidate for candidate in ("1", "X", "2") if candidate in sign]
            if sign not in ("1", "X", "2", "1X", "12", "X2") or not supported:
                continue
            weight = 1 / len(supported)
            for candidate in supported:
                pena_votes[partido_id][candidate] += weight

    consenso = []
    for partido_id in range(1, 15):
        votes = pena_votes[partido_id]
        total = sum(votes.values())
        if not total:
            consenso.append(
                {
                    "id": partido_id,
                    "ganador": "-",
                    "p1": 0,
                    "px": 0,
                    "p2": 0,
                    "total": 0,
                    "votes": votes,
                    "fuente": "pena",
                }
            )
            continue

        p1 = round(votes["1"] * 100 / total)
        px = round(votes["X"] * 100 / total)
        # El residual se lo queda el 2: los tres porcentajes suman 100 y nunca
        # se pinta un -1 % por el redondeo.
        p2 = max(0, 100 - p1 - px)
        max_votes = max(votes.values())
        tied = [sign for sign in ("1", "X", "2") if votes[sign] == max_votes]
        consenso.append(
            {
                "id": partido_id,
                "ganador": tied[0] if len(tied) == 1 else "-",
                "p1": p1,
                "px": px,
                "p2": p2,
                "total": total,
                "votes": votes,
                "fuente": "pena",
            }
        )
    return consenso


def _build_pena_pleno_consensus_from_preds(preds, participant_contract, votes_by_uid=None):
    """Resumen anonimo del pleno al 15 de La Peña (misma doble fuente)."""
    visible_master_ids = _official_prediction_ids(participant_contract)
    pena_ids = {
        canonical_contest_id(uid) for uid in participant_contract.get("pena_ids", []) if canonical_contest_id(uid)
    }
    exact_counts = {}
    home_buckets = {"0": 0, "1": 0, "2": 0, "M": 0}
    away_buckets = {"0": 0, "1": 0, "2": 0, "M": 0}
    seen = set()
    invalid = 0

    plenos = {}
    for raw_uid, data in (preds or {}).items():
        signos = data.get("signos") if isinstance(data, dict) else None
        if isinstance(signos, list) and len(signos) > 14:
            plenos[canonical_contest_id(raw_uid)] = signos[14]
    votantes_bd = set()
    for raw_uid, signos in (votes_by_uid or {}).items():
        uid = canonical_contest_id(raw_uid)
        votantes_bd.add(uid)
        if 15 in signos:
            plenos[uid] = signos[15]

    for uid, raw_pleno in plenos.items():
        if str(uid).lower() in visible_master_ids or uid in seen:
            continue
        # Del seed solo las columnas oficiales; de la BD, cualquier cuenta.
        if uid not in votantes_bd and pena_ids and uid not in pena_ids:
            continue
        seen.add(uid)
        score = pleno_score_key(raw_pleno)
        parts = score.split("-") if score else []
        if len(parts) != 2 or any(part not in home_buckets for part in parts):
            invalid += 1
            continue
        exact_counts[score] = exact_counts.get(score, 0) + 1
        home_buckets[parts[0]] += 1
        away_buckets[parts[1]] += 1

    top_score = None
    if exact_counts:
        top_score = sorted(exact_counts.items(), key=lambda item: (-item[1], item[0]))[0]
    return {
        "valid": sum(exact_counts.values()),
        "invalid": invalid,
        "exactCounts": exact_counts,
        "homeBuckets": home_buckets,
        "awayBuckets": away_buckets,
        "topScore": top_score,
    }


def load_pena_votes(conn, jornada):
    """Votos de La Peña guardados en la BD: ``{uid: {partido_id: signo}}``.

    La tabla la crea la migracion v6, pero una BD restaurada de un backup
    antiguo puede no tenerla todavia: en ese caso el consenso se construye
    solo con los boletos del seed en vez de romper la portada entera.
    """
    try:
        rows = conn.execute(
            "SELECT user_id, partido_id, signo FROM votos_pena WHERE jornada = ?",
            (jornada,),
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    votos = {}
    for row in rows:
        try:
            partido_id = int(row["partido_id"])
        except (TypeError, ValueError):
            continue
        votos.setdefault(row["user_id"], {})[partido_id] = row["signo"]
    return votos


def _official_prediction_ids(participant_contract):
    official = {canonical_contest_id(column.get("id")) for column in participant_contract.get("visible_ai_columns", [])}
    official.update({canonical_contest_id(uid) for uid in participant_contract.get("hidden_ids", [])})
    official.update({"programa", "v260_omnisciente", "consejo_ias", "consenso"})
    return {str(uid).lower() for uid in official if uid}


def _filter_public_predictions(preds, participant_contract, current_user_id=None, reveal_all=False):
    if reveal_all:
        return publicize_mapping_keys(preds, current_user_id)
    official_ids = _official_prediction_ids(participant_contract)
    current_user_text = str(current_user_id or "").strip()
    current_user_canonical = canonical_contest_id(current_user_text)
    public_preds = {}
    for raw_uid, data in preds.items():
        canonical = canonical_contest_id(raw_uid)
        is_current_user = str(raw_uid) == current_user_text or canonical == current_user_canonical
        if str(canonical).lower() in official_ids or is_current_user:
            public_preds[public_participant_id(raw_uid, current_user_id)] = data
    return public_preds


def _build_ranking(conn, jornada):
    """Ranking historico de la temporada por participante canonico.

    Es el calculo mas caro de /api/liga/data: recorre TODA la tabla de
    predicciones de la temporada (varias decenas de miles de filas) en cada
    peticion. Como solo depende de esas filas, de los resultados y del bonus de
    porra, se memoiza por la huella de sus fuentes: mientras nadie firme ni
    cambie un resultado, los polls repiten el ranking sin recalcularlo. La
    huella se toma sobre las MISMAS filas leidas, asi que cualquier alta,
    borrado o edicion (el guardado hace DELETE+INSERT, con rowids nuevos)
    invalida la cache de forma automatica.
    """
    final_res_map, current_res_map = _build_result_maps(conn, jornada)
    all_preds = conn.execute(
        f"""
        SELECT rowid AS pred_rowid, user_id, jornada, partido_id, signo
        FROM predicciones
        WHERE {current_season_sql("jornada")}
    """
    ).fetchall()
    bonus_rows = _fetch_bonus_rows(conn)

    cache_key = (
        str(jornada),
        hash(tuple(tuple(row) for row in all_preds)),
        hash(tuple(sorted(final_res_map.items()))),
        hash(tuple(sorted(current_res_map.items()))),
        hash(tuple(tuple(row) for row in bonus_rows)),
    )
    if _RANKING_CACHE["key"] == cache_key and _RANKING_CACHE["data"] is not None:
        return copy.deepcopy(_RANKING_CACHE["data"])

    ranking = {}
    jornada_text = str(jornada)
    # Copia plana en tuplas: orden barato y sin volver a mirar las Row de
    # sqlite por clave dentro del bucle.
    flat_preds = [
        (
            int(pred["pred_rowid"] or 0),
            str(pred["user_id"] or ""),
            int(pred["jornada"]),
            int(pred["partido_id"]),
            pred["signo"],
        )
        for pred in all_preds
    ]
    flat_preds.sort(key=lambda row: (row[2], row[3], prediction_source_priority(row[1]), -row[0]))

    seen_ranking_predictions = set()
    for _rowid, raw_uid, row_jornada, partido_num, signo in flat_preds:
        uid = canonical_contest_id(raw_uid)
        pred_key = (uid, row_jornada, partido_num)
        if pred_key in seen_ranking_predictions:
            continue
        seen_ranking_predictions.add(pred_key)
        ranking.setdefault(uid, {"total": 0, "jornada": 0, "jornada_final": 0, "jornada_live": 0})

        key = (row_jornada, partido_num)
        final_real = final_res_map.get(key)
        current_real = current_res_map.get(key)
        if score_prediction(partido_num, signo, final_real):
            ranking[uid]["total"] += 1
            if str(row_jornada) == jornada_text:
                ranking[uid]["jornada_final"] += 1
        if str(row_jornada) == jornada_text and score_prediction(partido_num, signo, current_real):
            ranking[uid]["jornada_live"] += 1

    for stats in ranking.values():
        stats["jornada"] = stats.get("jornada_live", 0)

    _apply_user_bonus_rows(ranking, bonus_rows)
    _RANKING_CACHE["key"] = cache_key
    _RANKING_CACHE["data"] = copy.deepcopy(ranking)
    return ranking


def _build_result_maps(conn, jornada):
    final_res_map = {}
    current_res_map = {}
    rows = conn.execute("""
        SELECT jornada, partido_id, signo_actual, goles_local, goles_visitante, status
        FROM resultados
        WHERE signo_actual IS NOT NULL OR (goles_local IS NOT NULL AND goles_visitante IS NOT NULL)
    """).fetchall()
    for row in rows:
        status = row["status"]
        is_final = is_scored_status(status)
        is_live = is_live_scored_status(status)
        if not is_final and not is_live:
            continue
        real = row["signo_actual"]
        if int(row["partido_id"] or 0) == 15 and row["goles_local"] is not None and row["goles_visitante"] is not None:
            real = f"{int(row['goles_local'])}-{int(row['goles_visitante'])}"
        else:
            # Si la columna cruda no trae signo, se deriva del marcador antes de
            # descartar el partido: es lo que hace el front y lo que evita que un
            # collector que dejo '-' con goles puesta haga puntuar 0 al usuario.
            real = (
                real if real not in (None, "", "-") else signo_desde_goles(row["goles_local"], row["goles_visitante"])
            )
        if real in (None, "", "-"):
            continue
        key = (int(row["jornada"]), int(row["partido_id"]))
        if is_final:
            final_res_map[key] = real
        if str(row["jornada"]) == str(jornada):
            current_res_map[key] = real
    return final_res_map, current_res_map


def _fetch_bonus_rows(conn):
    """Filas de bonus de la porra, acotadas a la temporada actual."""
    try:
        return conn.execute(
            f"""
            SELECT user_id, SUM(puntos) AS pts
            FROM porra_puntos
            WHERE {current_season_sql("jornada")}
            GROUP BY user_id
            """
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def _apply_user_bonus_rows(ranking, rows):
    extra_points = {}
    for row in rows:
        uid = canonical_contest_id(row["user_id"])
        extra_points[uid] = max(int(extra_points.get(uid, 0) or 0), int(row["pts"] or 0))

    for uid, points in extra_points.items():
        if uid not in ranking:
            ranking[uid] = {"total": points, "bonus": points, "jornada": 0, "jornada_final": 0, "jornada_live": 0}
        else:
            ranking[uid]["bonus"] = points
            ranking[uid]["total"] += points


def _apply_user_bonus_points(conn, ranking):
    # Bonus de la porra acotado a la temporada actual: los puntos del periodo
    # de pruebas no cuentan en el ranking publicado.
    _apply_user_bonus_rows(ranking, _fetch_bonus_rows(conn))
