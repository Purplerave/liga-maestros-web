"""Build the 15-match jornada payload."""

import hashlib
import json
import logging
from datetime import datetime

from ...services.live_state import REOPEN_SECOND_HALF, RESET_TO_SCHEDULED, closes_live, evaluate_match_state
from ...services.ticket import madrid_now, today_madrid
from ...utils import normalize_team_key, parse_db_match_datetime

logger = logging.getLogger(__name__)


def _scrape_backfill_rows(jornada, present_ids):
    """Fill missing jornada matches from the public quiniela15 scrape.

    A partial jornada in `resultados` used to render as '-'/'Pendiente'
    placeholders on the ticket. When the scrape file for the jornada ships in
    data/, we synthesize NS rows for the missing match ids so the ticket always
    shows the complete 15-match fixture. Returns a list of row dicts.
    """
    try:
        from ...db.migrations import load_scrape_matches
    except Exception:  # pragma: no cover - defensive import guard
        return []
    try:
        matches = load_scrape_matches(jornada)
    except Exception:  # pragma: no cover
        logger.exception("No se pudo leer el scrape de la jornada %s", jornada)
        return []
    rows = []
    for num, local, visitante, fecha, hora in matches or []:
        if num in present_ids:
            continue
        rows.append(
            {
                "id": num,
                "local": local,
                "visitante": visitante,
                "goles_local": None,
                "goles_visitante": None,
                "status": "NS",
                "fecha": fecha,
                "hora": hora,
                "minuto": "",
            }
        )
    return rows


def _display_safe_row(row, now=None):
    """Neutralise an impossible or frozen LIVE row before it reaches the page.

    The collector closes these rows persistently, but the web must not depend
    on the collector having run: if it is down, throttled or its last pass
    failed, a stuck LIVE row would still be served. Applying the same rules on
    read means the page is self-healing and never shows, for example, a match
    LIVE at minute 90 whose kickoff is still hours away.
    """
    now = now or madrid_now()
    kickoff = parse_db_match_datetime(row.get("fecha"), row.get("hora"))
    decision = evaluate_match_state(
        row.get("status"),
        kickoff,
        now.replace(tzinfo=None),
        last_update_at=_parse_updated_at(row.get("updated_at")),
        minute=row.get("minuto"),
    )
    if decision["action"] == REOPEN_SECOND_HALF:
        # El feed dice "Descanso" pero el reloj prueba que ya hay segunda
        # parte: se muestra en juego sin minuto inventado, no en descanso.
        safe = dict(row)
        safe.update({"status": decision["status"], "minuto": decision["minute"]})
        return safe
    if not closes_live(decision["action"]):
        return row
    safe = dict(row)
    if decision["action"] == RESET_TO_SCHEDULED:
        # Never kicked off: show the fixture with its schedule, no phantom score.
        safe.update({"status": "NS", "minuto": "", "goles_local": None, "goles_visitante": None})
        return safe
    safe["status"] = decision["status"]
    safe["minuto"] = decision["minute"]
    return safe


def _parse_updated_at(raw):
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed


def _fixture_schedule_label(row, fecha_limpia):
    """Human-friendly fixture time, even when a provider score is unavailable."""
    hora_label = str(row.get("hora") or "").strip()
    if str(row.get("fecha") or "")[:10] == today_madrid():
        return f"{hora_label}h" if hora_label else "Horario por confirmar"
    if fecha_limpia and hora_label:
        return f"{fecha_limpia} {hora_label}h"
    return fecha_limpia or (f"{hora_label}h" if hora_label else "Horario por confirmar")


def _match_cache_key(jornada, rows, team_logos, now):
    """Key cached payloads by their source rows and all time-sensitive inputs."""
    cache_input = {
        "jornada": str(jornada),
        "rows": rows,
        "team_logos": team_logos or {},
        "today": today_madrid(),
        "clock_minute": now.isoformat(timespec="minutes"),
    }
    encoded = json.dumps(cache_input, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    return f"jornada_matches:v1:{digest}"


def build_jornada_matches(conn, jornada, team_logos):
    from ...services.cache import cache

    now = madrid_now()

    def logo_for(team_name):
        if not team_name:
            return ""
        key = normalize_team_key(team_name)
        logo = team_logos.get(key, "")
        if logo:
            return logo
        # Fallback for feminine teams: try base name
        base = key
        for suffix in (" FEMENINO", " F"):
            if base.endswith(suffix):
                base = base[: -len(suffix)].strip()
                break
        if base and base in team_logos:
            return team_logos[base]
        # Also try stripping FEMENINO via clean
        return team_logos.get(base, "")

    columns = {row[1] for row in conn.execute("PRAGMA table_info(resultados)").fetchall()}
    updated_at_select = "updated_at" if "updated_at" in columns else "NULL AS updated_at"
    rows = [
        dict(row)
        for row in conn.execute(
            f"""
            SELECT partido_id as id, local, visitante, goles_local, goles_visitante,
                   status, fecha, hora, minuto, {updated_at_select}
            FROM resultados
            WHERE jornada = ?
            ORDER BY partido_id ASC
            """,  # noqa: S608 - column name comes from a local allowlist, never user input
            (jornada,),
        ).fetchall()
    ]

    # Repair fixture metadata from the versioned quiniela scrape even when a
    # database row exists. The old fallback only filled absent IDs: a stale or
    # mis-keyed NS row for slots 13/14 therefore masked the correct Liga F
    # fixtures forever. Keep scores/status from the DB, but trust the published
    # fixture for the teams and its schedule.
    try:
        from ...db.migrations import load_scrape_matches

        official_fixtures = {
            int(num): (local, visitante, fecha, hora)
            for num, local, visitante, fecha, hora in (load_scrape_matches(jornada) or [])
        }
    except Exception:
        logger.exception("No se pudieron reconciliar los fixtures publicados de la jornada %s", jornada)
        official_fixtures = {}
    for row in rows:
        try:
            fixture = official_fixtures.get(int(row.get("id")))
        except (TypeError, ValueError):
            fixture = None
        if not fixture:
            continue
        local, visitante, fecha, hora = fixture
        current_names = (str(row.get("local") or "").upper(), str(row.get("visitante") or "").upper())
        # Reconcile known Liga F slots only when the stored row is itself
        # feminine or an empty placeholder. This avoids replacing unrelated
        # historical/test fixtures that happen to share a slot number.
        is_feminine_row = any("(F)" in name or " FEMENIN" in name for name in current_names)
        is_placeholder = any(not name or name == "-" for name in current_names)
        if not (is_feminine_row or is_placeholder):
            continue
        row["local"], row["visitante"] = local, visitante
        if fecha:
            row["fecha"] = fecha
        if hora:
            row["hora"] = hora

    present_ids = set()
    for row in rows:
        try:
            present_ids.add(int(row.get("id")))
        except (TypeError, ValueError):
            continue
    if any(partido_id not in present_ids for partido_id in range(1, 16)):
        rows.extend(_scrape_backfill_rows(jornada, present_ids))
        rows.sort(key=lambda row: int(row.get("id") or 99))

    cache_key = _match_cache_key(jornada, rows, team_logos, now)
    cached_data = cache.get(cache_key)
    if cached_data is not None:
        return cached_data

    rows = [_display_safe_row(row, now) for row in rows]
    partidos = []
    for row in rows:
        r = dict(row)
        p_id = r["id"]
        gh, ga = r.get("goles_local"), r.get("goles_visitante")
        status = r.get("status") or "NS"
        minuto = (r.get("minuto") or "").replace("min. ", "").replace("min.", "").strip()

        signo = "-"
        # CEO fix: si hay goles, siempre calcular signo, incluso si status es NS
        # (evita que Liga F con resultado pero status desactualizado quede en "-")
        if gh is not None and ga is not None:
            if gh > ga:
                signo = "1"
            elif gh < ga:
                signo = "2"
            else:
                signo = "X"
            # Para pleno (id 15) el signo es el marcador exacto, pero mantenemos 1X2 para ranking
            # El pleno real se calcula en scoring.py
        # Si no hay goles, mantener "-"

        fecha_limpia = ""
        if r.get("fecha"):
            try:
                fecha_dt = datetime.strptime(str(r["fecha"])[:10], "%Y-%m-%d")
                dias = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
                fecha_limpia = f"{dias[fecha_dt.weekday()]} {fecha_dt.strftime('%d/%m')}"
            except Exception:
                current_year = datetime.now().strftime("%Y")
                fecha_limpia = str(r["fecha"]).replace(f"{current_year}-", "").replace(f"/{current_year}", "")

        # CEO fix Liga F: si hay goles, mostrar marcador siempre, incluso si status es NS
        # (evita que resultados femeninos con status desactualizado sigan mostrando horario)
        has_score = gh is not None and ga is not None

        if status in ("LIVE", "IN PLAY", "HT", "HALF TIME BREAK", "EN JUEGO"):
            minuto_num = "".join(ch for ch in minuto if ch.isdigit())
            marcador_base = f"{gh}-{ga}" if has_score else "-:-"
            if minuto_num:
                marcador = f"{marcador_base}\u00a0({minuto_num}')"
            elif minuto.upper() in ("HT", "DESCANSO"):
                marcador = f"{marcador_base}\u00a0(Desc.)"
            else:
                marcador = marcador_base
        elif status in ("NS", "SCHEDULED"):
            if has_score:
                # Resultado disponible aunque el status siga en NS (caso Liga F con collector desfasado)
                minuto_num = ""
                marcador_base = f"{gh}-{ga}"
                marcador = f"{gh}-{ga}"
                # Promover status a FT visualmente si hay goles
                status = "FT"
            else:
                minuto_num = ""
                marcador_base = ""
                marcador = _fixture_schedule_label(r, fecha_limpia)
        else:
            minuto_num = ""
            marcador_base = f"{gh}-{ga}" if has_score else ""
            if has_score:
                marcador = f"{gh}-{ga}"
            else:
                marcador = _fixture_schedule_label(r, fecha_limpia)

        partidos.append(
            {
                "id": p_id,
                "local": r["local"],
                "visitante": r["visitante"],
                "logo_local": logo_for(r["local"]),
                "logo_visitante": logo_for(r["visitante"]),
                "marcador": marcador,
                "status": status,
                "marcador_base": marcador_base,
                "minuto": minuto,
                "minuto_live": minuto_num,
                # El esquema de la API (MatchPayload) declara "fecha" y
                # "fecha_limpia": si el builder no las emite, se quedan en ""
                # y el frontend pierde el dia del partido. "fecha_raw" se
                # mantiene por compatibilidad con los lectores que ya lo usan.
                "fecha": r.get("fecha", ""),
                "fecha_limpia": fecha_limpia,
                "fecha_raw": r.get("fecha", ""),
                "hora": r.get("hora", "-"),
                "signo_actual": signo,
                "goles_local": gh,
                "goles_visitante": ga,
                # Compatibility field for older clients. A fixture never gets a
                # vague pending-result label: it shows its schedule or a score.
                "resultado_pendiente": False,
            }
        )

    partidos_by_id = {}
    for partido in partidos:
        try:
            partidos_by_id[int(partido.get("id"))] = partido
        except (TypeError, ValueError):
            continue

    res = [
        partidos_by_id.get(
            i,
            {
                "id": i,
                "local": "-",
                "visitante": "-",
                "logo_local": "",
                "logo_visitante": "",
                "marcador": "Horario por confirmar",
                "status": "NS",
                "marcador_base": "",
                "minuto": "",
                "minuto_live": "",
                "fecha": "",
                "fecha_limpia": "",
                "fecha_raw": "",
                "hora": "-",
                "signo_actual": "-",
                "goles_local": None,
                "goles_visitante": None,
            },
        )
        for i in range(1, 16)
    ]
    cache.set(cache_key, res)
    return res
