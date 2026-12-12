import json
import sqlite3
from pathlib import Path

from liga_maestros.db import migrations
from liga_maestros.services.jornada import resolve_active_jornada
from liga_maestros.services.payloads.matches import build_jornada_matches
from liga_maestros.services.payloads.simple_view import (
    add_competition_roster_columns,
    build_competition_ranking,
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


def test_jornada_26_importa_selae_27_y_promociona_la_activa():
    conn = _conn()
    migrations.ensure_jornada_24(conn)
    migrations.ensure_jornada_26(conn)

    assert conn.execute("SELECT COUNT(*) FROM resultados WHERE jornada = 26").fetchone()[0] == 15
    assert conn.execute("SELECT COUNT(*) FROM predicciones WHERE jornada = 26").fetchone()[0] == 90
    # J24 (28-30/11) ya no tiene NS abiertos (fechas pasadas); la J26 (5-7/12) toma el relevo.
    assert resolve_active_jornada(conn) == 26

    first = conn.execute(
        "SELECT local, visitante, fecha, hora FROM resultados WHERE jornada = 26 AND partido_id = 1"
    ).fetchone()
    assert tuple(first) == ("Racing Santander", "Deportivo", "2026-12-05", "14:00")

    last = conn.execute("SELECT local, visitante FROM resultados WHERE jornada = 26 AND partido_id = 15").fetchone()
    assert tuple(last) == ("Sevilla", "Málaga")


def test_vista_j26_muestra_seis_lineas():
    conn = _conn()
    migrations.ensure_jornada_24(conn)
    migrations.ensure_jornada_26(conn)
    partidos = build_jornada_matches(conn, "26", {})
    payload = build_simple_view_payload(
        conn,
        26,
        partidos,
        build_participant_contract(),
        max_jornada=26,
    )

    assert load_ticket_metadata(26)["nombre"] == "SELAE 27"
    # Las seis columnas aparecen en la jornada, en el orden del contrato.
    assert [column["id"] for column in payload["columns"]] == COLUMNS
    assert all(column["sin_linea"] is False for column in payload["columns"])
    ranking = build_competition_ranking(conn, 26, partidos, payload, build_participant_contract(), 26, [26, 24])
    payload = add_competition_roster_columns(payload, ranking)
    assert [column["id"] for column in payload["columns"]] == COLUMNS
    assert [column for column in payload["columns"] if column["id"] == "sonia"][0]["sin_linea"] is False
    assert len(payload["rows"]) == 15
    assert payload["rows"][0]["local"] == "Racing Santander"
    # Casilla 1: MrPurple y Sonia van al 2 (el Dépor fuera); el resto, 1.
    assert payload["rows"][0]["picks"]["mrpurple"]["signo"] == "2"
    assert payload["rows"][0]["picks"]["programa"]["signo"] == "1"
    assert payload["rows"][0]["picks"]["tecnotron"]["signo"] == "1"
    assert payload["rows"][0]["picks"]["grok"]["signo"] == "1"
    assert payload["rows"][0]["picks"]["gemini"]["signo"] == "1"
    assert payload["rows"][0]["picks"]["sonia"]["signo"] == "2"
    # Casilla 6: MrPurple y Sonia van al 1 (Athletic en casa); el resto, 2.
    assert payload["rows"][5]["picks"]["mrpurple"]["signo"] == "1"
    assert payload["rows"][5]["picks"]["programa"]["signo"] == "2"
    assert payload["rows"][5]["picks"]["tecnotron"]["signo"] == "2"
    assert payload["rows"][5]["picks"]["grok"]["signo"] == "2"
    assert payload["rows"][5]["picks"]["gemini"]["signo"] == "2"
    assert payload["rows"][5]["picks"]["sonia"]["signo"] == "1"
    # Casilla 11: MrPurple y Programa van al 2; las IA, al 1; Sonia, a la X.
    assert payload["rows"][10]["picks"]["mrpurple"]["signo"] == "2"
    assert payload["rows"][10]["picks"]["programa"]["signo"] == "2"
    assert payload["rows"][10]["picks"]["tecnotron"]["signo"] == "1"
    assert payload["rows"][10]["picks"]["grok"]["signo"] == "1"
    assert payload["rows"][10]["picks"]["gemini"]["signo"] == "1"
    assert payload["rows"][10]["picks"]["sonia"]["signo"] == "X"
    # Pleno al 15: cuatro líneas llevan M-0; Programa, 1-1; Sonia, 2-1.
    assert payload["rows"][14]["picks"]["mrpurple"]["signo"] == "M-0"
    assert payload["rows"][14]["picks"]["programa"]["signo"] == "1-1"
    assert payload["rows"][14]["picks"]["tecnotron"]["signo"] == "M-0"
    assert payload["rows"][14]["picks"]["grok"]["signo"] == "M-0"
    assert payload["rows"][14]["picks"]["gemini"]["signo"] == "M-0"
    assert payload["rows"][14]["picks"]["sonia"]["signo"] == "2-1"


def test_fixture_j26_esta_versionado_y_completo():
    horarios = json.loads((ROOT / "data" / "horarios_J26.json").read_text(encoding="utf-8"))
    scrape = json.loads((ROOT / "data" / "quiniela15_J26_scrape.json").read_text(encoding="utf-8"))
    predicciones = json.loads((ROOT / "data" / "predicciones_J26.json").read_text(encoding="utf-8"))

    assert set(horarios) == {str(i) for i in range(1, 16)}
    assert scrape["jornada"] == 26
    assert scrape["boleto"]["selae"] == 27
    assert scrape["temporada"] == "2026-2027"
    assert len(scrape["partidos"]) == 15
    assert [p["division"] for p in scrape["partidos"]][0] == "primera"
    assert [p["division"] for p in scrape["partidos"]][7] == "primera"
    assert [p["division"] for p in scrape["partidos"]][8] == "segunda"
    assert [p["division"] for p in scrape["partidos"]][13] == "segunda"
    assert [p["division"] for p in scrape["partidos"]][14] == "primera"
    assert scrape["partidos"][14].get("pleno_al_15") is True

    assert predicciones["jornada"] == 26
    lineas = [k for k, v in predicciones.items() if isinstance(v, dict) and "signos" in v]
    assert sorted(lineas) == sorted(["gemini", "grok", "mrpurple", "programa", "sonia", "tecnotron"])
    for linea in lineas:
        assert len(predicciones[linea]["signos"]) == 15
    assert predicciones["mrpurple"]["signos"][0] == "2"
    assert predicciones["mrpurple"]["signos"][14] == "M-0"
    assert predicciones["tecnotron"]["signos"][14] == "M-0"
    assert predicciones["grok"]["signos"][14] == "M-0"
    assert predicciones["gemini"]["signos"][14] == "M-0"
    assert predicciones["programa"]["signos"][14] == "1-1"
    assert predicciones["sonia"]["signos"][14] == "2-1"

    source = (ROOT / "liga_maestros" / "db" / "migrations.py").read_text(encoding="utf-8")
    startup = source[source.index("def run_startup_migrations") :]
    assert "ensure_jornada_26(conn)" in startup
