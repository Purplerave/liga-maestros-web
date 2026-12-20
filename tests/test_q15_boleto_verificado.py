"""El barrido de paginas de quiniela15.com encuentra el boleto de la jornada.

La numeracion de ``/resultados-quiniela/N`` no coincide siempre con
``boleto.selae``: en la J29 (2026/27) los metadatos apuntaban a la pagina 30
pero la tabla de resultados vivia en la 29. Con la pagina equivocada el cruce
de equipos descartaba las quince filas (``q15_team_mismatch_skipped``) y la
jornada se quedaba sin resultados aunque quiniela15.com los publicara (asi
quedaron Valencia (F) - Barcelona (F), R. Sociedad (F) - At. Madrid (F) y
Espanyol (F) - Sevilla (F) en la J29 real). El barrido debe elegir la pagina
cuyo contenido cruza con la jornada y recordarla.
"""

import importlib
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import config
from liga_maestros.db import migrations
from liga_maestros.services import boleto_numero
from tools.ops import LIVE_COLLECTOR as collector

# El colector importa el scraper como modulo top-level (sys.path de
# tools/scrapers). Hay que parchear ESA instancia, no tools.scrapers.X.
_SCRAPERS_DIR = str(Path(__file__).resolve().parent.parent / "tools" / "scrapers")
if _SCRAPERS_DIR not in sys.path:
    sys.path.insert(0, _SCRAPERS_DIR)
scraper = importlib.import_module("SCRAPE_QUINIELA15_DIRECTO")

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=MADRID)

# Fila 11/13/14 de la J29: las tres que se quedaron NS en produccion.
J29_FILAS = {
    1: ("Levante", "Alavés"),
    2: ("Villarreal", "Rayo Vallecano"),
    3: ("Málaga", "Barcelona"),
    4: ("Betis", "Racing de Santander"),
    5: ("Atlético de Madrid", "Valencia"),
    6: ("Deportivo de La Coruña", "Athletic Club"),
    7: ("Real Sociedad", "Getafe"),
    8: ("Granada", "Girona"),
    9: ("Córdoba", "Castellón"),
    10: ("Mallorca", "Burgos"),
    11: ("Valencia (F)", "Barcelona (F)"),
    12: ("Alavés (F)", "Real Madrid (F)"),
    13: ("Real Sociedad (F)", "Atlético de Madrid (F)"),
    14: ("Espanyol (F)", "Sevilla (F)"),
    15: ("Real Madrid", "Osasuna"),
}

# Los resultados finales reales de quiniela15.com (pagina 29).
RESULTADOS_REALES = {11: (1, 2), 12: (2, 3), 13: (0, 0), 14: (2, 0), 15: (5, 0)}

PAGINA_EQUIVOCADA = {
    1: ("Antequera", "Villarreal"),
    2: ("R. Zaragoza", "Barcelona"),
    3: ("Cartagena", "Sevilla"),
    4: ("Castellón", "Albacete"),
    5: ("Arosa", "At. Madrid"),
    6: ("Rayo Maj.", "Osasuna"),
    7: ("Sant Andreu", "Valencia"),
    8: ("Mirandés", "Deportivo"),
    9: ("Cádiz", "Sporting Gijón"),
    10: ("Granada", "Athletic"),
    11: ("Real Ávila", "Real Madrid"),
    12: ("Panathinaikos FC", "Brighton"),
    13: ("Atalanta", "Mjällby"),
    14: ("Gent", "Brann"),
    15: ("Ajax", "Getafe"),
}


def _payload_pagina(jornada, boleto, filas, marcadores=None):
    matches = []
    for num, (local, visitante) in filas.items():
        goles = (marcadores or {}).get(num, (None, None))
        status = "FT" if goles != (None, None) else "NS"
        matches.append(
            {
                "id": num,
                "local": local,
                "visitante": visitante,
                "score_home": goles[0],
                "score_away": goles[1],
                "status": status,
                "minute": "Finalizado" if status == "FT" else "",
                "events": [],
                "source": f"https://www.quiniela15.com/resultados-quiniela/{boleto}",
            }
        )
    return {
        "jornada": jornada,
        "boleto": boleto,
        "source": f"https://www.quiniela15.com/resultados-quiniela/{boleto}",
        "fetched_at": NOW.isoformat(timespec="seconds"),
        "matches": matches,
    }


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "pro.db"))
    monkeypatch.setattr(collector, "DATA_DIR", Path(str(tmp_path)))
    monkeypatch.setattr(collector, "log_line", lambda message: None)
    monkeypatch.setattr(collector, "madrid_now", lambda: NOW)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    migrations.ensure_core_tables(conn)
    migrations.ensure_jornada_completa(conn, 29)
    conn.commit()

    boleto_numero.clear_cache()
    descargas = []

    def fake_scrape(jornada, boleto=None, attempts=3):
        try:
            boleto = int(boleto)
        except (TypeError, ValueError):
            boleto = boleto_numero.resolve_boleto_number(jornada) or int(jornada)
        descargas.append(boleto)
        if boleto == 30:
            # La pagina que los metadatos apuntaban: el boleto SIGUIENTE.
            return _payload_pagina(jornada, boleto, PAGINA_EQUIVOCADA)
        if boleto == 29:
            return _payload_pagina(jornada, boleto, J29_FILAS, RESULTADOS_REALES)
        return _payload_pagina(jornada, boleto, PAGINA_EQUIVOCADA)

    monkeypatch.setattr(scraper, "scrape", fake_scrape)
    yield {"conn": conn, "descargas": descargas, "tmp": tmp_path}
    conn.close()
    boleto_numero.clear_cache()


def test_el_barrido_encuentra_la_pagina_correcta_y_rellena_los_resultados(entorno):
    conn = entorno["conn"]

    resumen = collector.write_q15_directo_cache(29)

    # La pagina de los metadatos (30) es el boleto siguiente: el barrido la
    # descarta y pide la 29, que cruza 15/15 filas.
    assert entorno["descargas"] == [30, 29], "debe barrer hasta encontrar la pagina con contenido"
    assert resumen["matches"] == 15
    filas = {
        row["partido_id"]: (row["goles_local"], row["goles_visitante"], row["status"])
        for row in conn.execute(
            "SELECT partido_id, goles_local, goles_visitante, status FROM resultados WHERE jornada = 29"
        ).fetchall()
    }
    for num, (gl, gv) in RESULTADOS_REALES.items():
        assert filas[num] == (gl, gv, "FT"), f"fila {num} debe quedar {gl}-{gv} FT"
    # La pagina verificada queda recordada.
    assert boleto_numero.load_verified_boleto_page(29) == 29


def test_pasadas_siguientes_descargan_solo_la_pagina_verificada(entorno):
    collector.write_q15_directo_cache(29)
    entorno["descargas"].clear()

    collector.write_q15_directo_cache(29)

    assert entorno["descargas"] == [29], "con la pagina ya verificada no se barre"


def test_sin_pagina_que_cruce_se_devuelve_la_mejor_y_no_se_recordar(entorno, monkeypatch):
    # Si quiniela15.com cambiara TODOS los nombres, ninguna pagina alcanza el
    # umbral: se devuelve la de mayor puntuacion y no se fija ningun numero.
    filas_raras = {num: (f"Equipo X{num}", f"Equipo Y{num}") for num in range(1, 16)}

    def fake_scrape(jornada, boleto=None, attempts=3):
        boleto = int(boleto or boleto_numero.resolve_boleto_number(jornada) or jornada)
        return _payload_pagina(jornada, boleto, filas_raras)

    monkeypatch.setattr(scraper, "scrape", fake_scrape)
    payload = scraper.scrape_verified(29, expected_pairs=J29_FILAS)
    assert len(payload["matches"]) == 15
    assert boleto_numero.load_verified_boleto_page(29) is None, "una pagina sin cruce no se recuerda"

    # Y la escritura por fila descarta todas (proteccion intacta).
    updates = collector.apply_q15_results_to_db(29, payload)
    assert updates == 0


def test_pares_esperados_desde_el_scrape_versionado(entorno):
    # Con la jornada aun sin sembrar (sin filas en la BD), el respaldo es el
    # scrape versionado de la jornada.
    conn = entorno["conn"]
    conn.execute("DELETE FROM resultados WHERE jornada = 29")
    conn.commit()
    pares = collector.expected_pairs_for_jornada(conn, 29)
    assert len(pares) == 15
    assert pares[11] == ("Valencia (F)", "Barcelona (F)")
    assert pares[13] == ("Real Sociedad (F)", "Atlético de Madrid (F)")
