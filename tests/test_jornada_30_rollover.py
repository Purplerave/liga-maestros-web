import json
import sqlite3
from pathlib import Path

from liga_maestros.db import migrations
from liga_maestros.services.jornada import resolve_active_jornada
from liga_maestros.services.payloads.matches import build_jornada_matches
from liga_maestros.services.payloads.simple_view import (
    build_simple_view_payload,
    load_ticket_metadata,
)
from liga_maestros.services.teams import build_participant_contract

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["mrpurple", "sonia", "programa", "tecnotron", "grok", "gemini"]


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    migrations.ensure_core_tables(conn)
    migrations.ensure_predicciones_unique_index(conn)
    return conn


def test_jornada_30_importa_selae_31_y_promociona_la_activa():
    conn = _conn()
    migrations.ensure_jornada_29(conn)
    migrations.ensure_jornada_30(conn)

    assert conn.execute("SELECT COUNT(*) FROM resultados WHERE jornada = 30").fetchone()[0] == 15
    assert conn.execute("SELECT COUNT(*) FROM predicciones WHERE jornada = 30").fetchone()[0] == 90
    # J29 (12-13/12) ya no tiene NS abiertos (fechas pasadas); la J30 (19-21/12) toma el relevo.
    assert resolve_active_jornada(conn) == 30

    first = conn.execute(
        "SELECT local, visitante, fecha, hora FROM resultados WHERE jornada = 30 AND partido_id = 1"
    ).fetchone()
    assert tuple(first) == ("Sevilla", "Racing de Santander", "2026-12-19", "14:00")

    last = conn.execute("SELECT local, visitante FROM resultados WHERE jornada = 30 AND partido_id = 15").fetchone()
    assert tuple(last) == ("Athletic Club", "Betis")


def test_vista_j30_muestra_seis_lineas():
    conn = _conn()
    migrations.ensure_jornada_29(conn)
    migrations.ensure_jornada_30(conn)
    partidos = build_jornada_matches(conn, "30", {})
    payload = build_simple_view_payload(
        conn,
        30,
        partidos,
        build_participant_contract(),
        max_jornada=30,
    )

    assert load_ticket_metadata(30)["nombre"] == "SELAE 31"
    assert [column["id"] for column in payload["columns"]] == COLUMNS
    assert all(column["sin_linea"] is False for column in payload["columns"])
    assert len(payload["rows"]) == 15
    # Casilla 6: Gemini lleva la X del Celta-Atletico; el resto, el 2.
    assert payload["rows"][5]["picks"]["gemini"]["signo"] == "X"
    assert payload["rows"][5]["picks"]["tecnotron"]["signo"] == "2"
    # Casilla 8: Sonia lleva la X del Deportivo-Real Madrid; el resto, el 2.
    assert payload["rows"][7]["picks"]["sonia"]["signo"] == "X"
    assert payload["rows"][7]["picks"]["mrpurple"]["signo"] == "2"
    # Pleno al 15: Tecnotron y Gemini 2-1; Programa, Grok y Sonia 1-1; MrPurple 1-2.
    assert payload["rows"][14]["picks"]["mrpurple"]["signo"] == "1-2"
    assert payload["rows"][14]["picks"]["programa"]["signo"] == "1-1"
    assert payload["rows"][14]["picks"]["tecnotron"]["signo"] == "2-1"
    assert payload["rows"][14]["picks"]["grok"]["signo"] == "1-1"
    assert payload["rows"][14]["picks"]["gemini"]["signo"] == "2-1"
    assert payload["rows"][14]["picks"]["sonia"]["signo"] == "1-1"


def test_fixture_j30_esta_versionado_y_completo():
    horarios = json.loads((ROOT / "data" / "horarios_J30.json").read_text(encoding="utf-8"))
    scrape = json.loads((ROOT / "data" / "quiniela15_J30_scrape.json").read_text(encoding="utf-8"))
    predicciones = json.loads((ROOT / "data" / "predicciones_J30.json").read_text(encoding="utf-8"))

    assert set(horarios) == {str(i) for i in range(1, 16)}
    assert scrape["jornada"] == 30
    assert scrape["boleto"]["selae"] == 31
    assert scrape["temporada"] == "2026-2027"
    assert len(scrape["partidos"]) == 15
    assert [p["division"] for p in scrape["partidos"]][0] == "primera"
    assert [p["division"] for p in scrape["partidos"]][7] == "primera"
    assert [p["division"] for p in scrape["partidos"]][8] == "segunda"
    assert [p["division"] for p in scrape["partidos"]][13] == "segunda"
    assert [p["division"] for p in scrape["partidos"]][14] == "primera"
    assert scrape["partidos"][14].get("pleno_al_15") is True

    assert predicciones["jornada"] == 30
    lineas = [k for k, v in predicciones.items() if isinstance(v, dict) and "signos" in v]
    assert sorted(lineas) == sorted(["gemini", "grok", "mrpurple", "programa", "sonia", "tecnotron"])
    for linea in lineas:
        assert len(predicciones[linea]["signos"]) == 15
    assert predicciones["sonia"]["signos"][0] == "2"
    assert predicciones["mrpurple"]["signos"][14] == "1-2"
    assert predicciones["tecnotron"]["signos"][14] == "2-1"
    assert predicciones["gemini"]["signos"][14] == "2-1"

    source = (ROOT / "liga_maestros" / "db" / "migrations.py").read_text(encoding="utf-8")
    startup = source[source.index("def run_startup_migrations") :]
    assert "ensure_jornada_30(conn)" in startup
