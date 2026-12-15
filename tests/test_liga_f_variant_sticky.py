"""La variante de Liga F que funciona se fija para todas las fechas.

En la J29 (2026/27) la consulta explicita de Liga F rotaba un indice GLOBAL
compartido por todas las fechas de la pasada. Con dos fechas necesitando Liga
F por pasada, cada fecha solo probaba variantes de una paridad fija (la
primera fecha, indices pares; la segunda, impares), y como el proveedor
responde a "Primera División Femenina" (indice 3, impar), la primera fecha de
cada pasada (12/12) nunca lo consultaba: "Valencia (F) - Barcelona (F)"
quedo en NS para siempre mientras la segunda fecha si se rellenaba.

El sticky elimina la loteria: la primera variante que devuelva datos se
reutiliza primero en TODAS las llamadas, y si deja de responder se suelta y
la rotacion se reanuda.
"""

import sqlite3

import config
from liga_maestros.db import migrations
from liga_maestros.services import highlightly

TRABAJO = "Primera División Femenina"


def _seed_j29(conn):
    migrations.ensure_core_tables(conn)
    migrations.ensure_jornada_completa(conn, 29)
    conn.commit()


def _patch_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "pro.db"))
    monkeypatch.setenv("HIGHLIGHTLY_API_KEY", "test-key")
    monkeypatch.setattr(highlightly, "HIGHLIGHTLY_REFRESH_ENABLED", True)


def _sample_liga_f(match_id, desc="Finished", score="1 - 2"):
    return {
        "id": match_id,
        "date": "2026-12-12T15:30:00.000Z",
        "league": {"name": TRABAJO},
        "homeTeam": {"name": "Valencia Femenino", "logo": None},
        "awayTeam": {"name": "Barcelona Femenino", "logo": None},
        "state": {"description": desc, "clock": "", "score": {"current": score}},
    }


def _fake_provider(monkeypatch, calls):
    """El proveedor solo responde a la variante con tilde (como 2026/27)."""

    def fake_get_matches(params, headers):
        calls.append(dict(params))
        if params.get("leagueName") == TRABAJO:
            return [_sample_liga_f(8801)]
        return []

    monkeypatch.setattr(highlightly, "_highlightly_get_matches", fake_get_matches)


def test_varianta_que_funciona_se_fija_para_las_siguientes_llamadas(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    _seed_j29(conn)
    highlightly._reset_liga_f_variant_state()
    calls = []
    _fake_provider(monkeypatch, calls)

    # Cuatro llamadas explicitas (una por pasada): las tres primeras variantes
    # devuelven vacio, la cuarta acierta y desde entonces se fija.
    resultados = [
        highlightly.fetch_highlightly_matches("2026-12-12", conn=conn, jornada=29, max_calls=2) for _ in range(4)
    ]
    assert all(not matches for matches in resultados[:3]), "las variantes fallidas no aportan partidos"
    assert resultados[3], "la variante con tilde debe devolver el partido"
    llamadas_liga = [call for call in calls if "leagueName" in call]
    nombres = [call["leagueName"] for call in llamadas_liga]
    assert nombres[:4] == ["Liga F", "Liga F Moeve", "Primera Division Femenina", TRABAJO]

    # La quinta llamada usa la variante fija primero, sin volver a rotar.
    quinto = highlightly.fetch_highlightly_matches("2026-12-12", conn=conn, jornada=29, max_calls=2)
    assert quinto, "la variante fija sigue devolviendo datos"
    llamadas_liga = [call for call in calls if "leagueName" in call]
    assert llamadas_liga[-1]["leagueName"] == TRABAJO
    conn.close()
    highlightly._reset_liga_f_variant_state()


def test_dos_fechas_por_pasada_convergen_ambas(tmp_path, monkeypatch):
    """Con dos fechas por pasada, ambas deben recibir Liga F (regresion J29)."""
    _patch_env(tmp_path, monkeypatch)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    _seed_j29(conn)
    highlightly._reset_liga_f_variant_state()

    def fake_get_matches(params, headers):
        if params.get("leagueName") == TRABAJO:
            return [_sample_liga_f(8802)]
        return []

    monkeypatch.setattr(highlightly, "_highlightly_get_matches", fake_get_matches)

    # Cuatro pasadas completas: en cada una se procesan las dos fechas
    # pendientes (12/12 y 13/12) con presupuesto para la llamada explicita.
    historial = []
    for _ in range(4):
        por_pasada = {}
        for fecha in ("2026-12-12", "2026-12-13"):
            por_pasada[fecha] = highlightly.fetch_highlightly_matches(fecha, conn=conn, jornada=29, max_calls=2)
        historial.append(por_pasada)

    # Tras descubrir la variante, TODAS las llamadas explicitas de las dos
    # fechas la usan: en la ultima pasada ambas fechas reciben datos. Con el
    # indice global, 12/12 quedaba fija en variantes pares y nunca convergia.
    assert historial[-1]["2026-12-12"], "12/12 debe recibir Liga F"
    assert historial[-1]["2026-12-13"], "13/12 debe recibir Liga F"
    conn.close()
    highlightly._reset_liga_f_variant_state()


def test_variante_fija_que_deja_de_responder_se_suelta(tmp_path, monkeypatch):
    """Si el proveedor renombra la liga, la rotacion se reanuda."""
    _patch_env(tmp_path, monkeypatch)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    _seed_j29(conn)
    highlightly._reset_liga_f_variant_state()
    estados = {"fase": 0}

    def fake_get_matches(params, headers):
        if estados["fase"] == 0 and params.get("leagueName") == TRABAJO:
            return [_sample_liga_f(8803)]
        return []

    monkeypatch.setattr(highlightly, "_highlightly_get_matches", fake_get_matches)

    # Fase 0: la variante con tilde responde y se fija (puede tardar una
    # rotacion en descubrirse).
    descubierto = any(
        highlightly.fetch_highlightly_matches("2026-12-12", conn=conn, jornada=29, max_calls=2) for _ in range(4)
    )
    assert descubierto
    estados["fase"] = 1

    # Fase 1: la fija ya no responde; la llamada vuelve a rotar (sin datos).
    assert not highlightly.fetch_highlightly_matches("2026-12-12", conn=conn, jornada=29, max_calls=2)
    siguiente = highlightly._next_liga_f_variant()
    assert siguiente != TRABAJO, "la variante fallida debe soltarse y rotar"
    conn.close()
    highlightly._reset_liga_f_variant_state()
