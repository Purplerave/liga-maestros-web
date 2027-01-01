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
# Seis columnas con linea; el orden de la vista es CURRENT_MASTER_COLUMNS
# (Sonia segunda, tras Pablo).
COLUMNS = ["mrpurple", "sonia", "programa", "tecnotron", "grok", "gemini"]


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    migrations.ensure_core_tables(conn)
    migrations.ensure_predicciones_unique_index(conn)
    return conn


def test_jornada_32_importa_selae_33_y_promociona_la_activa():
    conn = _conn()
    migrations.ensure_jornada_30(conn)
    migrations.ensure_jornada_32(conn)

    assert conn.execute("SELECT COUNT(*) FROM resultados WHERE jornada = 32").fetchone()[0] == 15
    # Seis columnas: 6 x 15 signos.
    assert conn.execute("SELECT COUNT(*) FROM predicciones WHERE jornada = 32").fetchone()[0] == 90
    # La J30 (19-21/12) ya cerro; la J32 (2-4/01) toma el relevo. La J31
    # interna (SELAE 32, boleto ingles) no se publica: queda el hueco.
    assert resolve_active_jornada(conn) == 32

    first = conn.execute(
        "SELECT local, visitante, fecha, hora FROM resultados WHERE jornada = 32 AND partido_id = 1"
    ).fetchone()
    assert tuple(first) == ("Rayo Vallecano", "Atlético de Madrid", "2027-01-02", "14:00")

    last = conn.execute("SELECT local, visitante FROM resultados WHERE jornada = 32 AND partido_id = 15").fetchone()
    assert tuple(last) == ("Espanyol", "Barcelona")


def test_vista_j32_muestra_seis_lineas_con_sonia():
    conn = _conn()
    migrations.ensure_jornada_30(conn)
    migrations.ensure_jornada_32(conn)
    partidos = build_jornada_matches(conn, "32", {})
    payload = build_simple_view_payload(
        conn,
        32,
        partidos,
        build_participant_contract(),
        max_jornada=32,
    )

    assert load_ticket_metadata(32)["nombre"] == "SELAE 33"
    assert [column["id"] for column in payload["columns"]] == COLUMNS
    assert all(column["sin_linea"] is False for column in payload["columns"])
    assert len(payload["rows"]) == 15
    # Casilla 8, derbi Celta-Deportivo: Pablo y Sonia llevan el 2,
    # Tecnotron la X y Programa, Grok y Gemini el 1.
    assert payload["rows"][7]["picks"]["mrpurple"]["signo"] == "2"
    assert payload["rows"][7]["picks"]["sonia"]["signo"] == "2"
    assert payload["rows"][7]["picks"]["tecnotron"]["signo"] == "X"
    assert payload["rows"][7]["picks"]["programa"]["signo"] == "1"
    assert payload["rows"][7]["picks"]["grok"]["signo"] == "1"
    assert payload["rows"][7]["picks"]["gemini"]["signo"] == "1"
    # Pleno al 15: Pablo, Sonia, Programa, Grok y Gemini (Helium) 0-M;
    # Tecnotron 0-2.
    assert payload["rows"][14]["picks"]["mrpurple"]["signo"] == "0-M"
    assert payload["rows"][14]["picks"]["sonia"]["signo"] == "0-M"
    assert payload["rows"][14]["picks"]["programa"]["signo"] == "0-M"
    assert payload["rows"][14]["picks"]["tecnotron"]["signo"] == "0-2"
    assert payload["rows"][14]["picks"]["grok"]["signo"] == "0-M"
    assert payload["rows"][14]["picks"]["gemini"]["signo"] == "0-M"


def test_fixture_j32_esta_versionado_y_completo():
    horarios = json.loads((ROOT / "data" / "horarios_J32.json").read_text(encoding="utf-8"))
    scrape = json.loads((ROOT / "data" / "quiniela15_J32_scrape.json").read_text(encoding="utf-8"))
    predicciones = json.loads((ROOT / "data" / "predicciones_J32.json").read_text(encoding="utf-8"))

    assert set(horarios) == {str(i) for i in range(1, 16)}
    assert scrape["jornada"] == 32
    assert scrape["boleto"]["selae"] == 33
    assert scrape["temporada"] == "2026-2027"
    assert len(scrape["partidos"]) == 15
    # Nueve de Primera (1-9), cinco de Segunda (10-14) y pleno de Primera.
    assert [p["division"] for p in scrape["partidos"][:9]] == ["primera"] * 9
    assert [p["division"] for p in scrape["partidos"][9:14]] == ["segunda"] * 5
    assert scrape["partidos"][14]["division"] == "primera"
    assert scrape["partidos"][14].get("pleno_al_15") is True

    assert predicciones["jornada"] == 32
    lineas = [k for k, v in predicciones.items() if isinstance(v, dict) and "signos" in v]
    assert sorted(lineas) == sorted(["gemini", "grok", "mrpurple", "programa", "sonia", "tecnotron"])
    for linea in lineas:
        assert len(predicciones[linea]["signos"]) == 15
    assert predicciones["mrpurple"]["signos"][7] == "2"
    assert predicciones["mrpurple"]["signos"][14] == "0-M"
    assert predicciones["tecnotron"]["signos"][14] == "0-2"
    # Linea de Sonia literal de la captura que paso Pablo la noche del
    # 1/01/2027: 2-1-1-1-2-2-2-2-1-1-X-X-1-2, pleno 0-M.
    assert predicciones["sonia"]["signos"] == [
        "2",
        "1",
        "1",
        "1",
        "2",
        "2",
        "2",
        "2",
        "1",
        "1",
        "X",
        "X",
        "1",
        "2",
        "0-M",
    ]
    assert predicciones["gemini"]["signos"] == [
        "2",
        "2",
        "1",
        "1",
        "1",
        "2",
        "2",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "2",
        "0-M",
    ]

    source = (ROOT / "liga_maestros" / "db" / "migrations.py").read_text(encoding="utf-8")
    startup = source[source.index("def run_startup_migrations") :]
    assert "ensure_jornada_32(conn)" in startup
