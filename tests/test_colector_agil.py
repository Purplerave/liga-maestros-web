"""El colector deja de gastar trabajo superfluo y llega antes a la jornada activa.

Tres gastos que no aportaban informacion nueva:

1. Con una jornada AUN sin sembrar (sin filas en la BD y sin scrape
   versionado, justo el caso de las primeras jornadas de temporada) no hay
   cruce de equipos posible: todas las paginas de quiniela15.com puntuan 0 y
   el barrido seguia hasta el ultimo candidato (hasta 4 descargas x 3
   intentos x 25 s de timeout) en cada pasada. Ahora para en la primera
   pagina completa y cada candidato usa 2 intentos.
2. El repaso multi-jornada (catch-up) corria ANTES del fetch de la jornada
   activa: los resultados que la gente esta mirando esperaban detras de
   descargas de jornadas ya historicas. Ahora la jornada activa va primero.
3. ``probability_tables`` se parseaba y se almacenaba en el cache de directo
   pero ni el frontend ni la BD lo consumen: dato muerto en cada escritura.
4. El contador de cuota de Highlightly reescribia su espejo JSON en cada
   lectura (~10 escrituras identicas por pasada entre health, log y control
   de presupuesto); ahora solo escribe cuando el dato cambia (alta del dia y
   cada reserva real).
"""

import importlib
import sqlite3
import sys
from pathlib import Path

import config
from liga_maestros.services import highlightly_limits
from tools.ops import LIVE_COLLECTOR as collector

# El colector importa el scraper como modulo top-level (sys.path de
# tools/scrapers). Hay que parchear ESA instancia, no tools.scrapers.X.
_SCRAPERS_DIR = str(Path(__file__).resolve().parent.parent / "tools" / "scrapers")
if _SCRAPERS_DIR not in sys.path:
    sys.path.insert(0, _SCRAPERS_DIR)
scraper = importlib.import_module("SCRAPE_QUINIELA15_DIRECTO")


def _payload_15(jornada, boleto):
    return {
        "jornada": jornada,
        "boleto": boleto,
        "source": f"https://www.quiniela15.com/resultados-quiniela/{boleto}",
        "fetched_at": "2026-12-16T12:00:00",
        "matches": [
            {
                "id": num,
                "local": f"Local {num}",
                "visitante": f"Visitante {num}",
                "score_home": None,
                "score_away": None,
                "status": "NS",
                "minute": "",
                "events": [],
            }
            for num in range(1, 16)
        ],
    }


def test_barrido_sin_pares_para_en_la_primera_pagina_completa(tmp_path, monkeypatch):
    """Jornada sin sembrar: una descarga, no una tormenta de candidatos."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    descargas = []

    def fake_scrape(jornada, boleto=None, attempts=3):
        descargas.append((boleto, attempts))
        return _payload_15(jornada, boleto)

    monkeypatch.setattr(scraper, "scrape", fake_scrape)

    payload = scraper.scrape_verified(42)

    assert len(payload["matches"]) == 15
    assert len(descargas) == 1, f"sin pares de referencia no hay que barrer: {descargas}"
    assert descargas[0] == (42, 2), "cada candidato del barrido usa 2 intentos, no 3"


def test_barrido_con_pares_no_cambia_su_comportamiento(tmp_path, monkeypatch):
    """Con pares de referencia el barrido sigue buscando la pagina que cruza."""
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    descargas = []

    def fake_scrape(jornada, boleto=None, attempts=3):
        descargas.append(boleto)
        # Ninguna pagina cruza (equipos inventados): comportamiento historico.
        return _payload_15(jornada, boleto)

    monkeypatch.setattr(scraper, "scrape", fake_scrape)

    pares = {num: (f"Esperado L{num}", f"Esperado V{num}") for num in range(1, 16)}
    payload = scraper.scrape_verified(42, expected_pairs=pares)

    assert payload["boleto"] == 42
    assert len(descargas) > 1, "con pares y sin cruce el barrido sigue probando candidatos"


def test_payload_del_scraper_sin_tablas_de_probabilidad(monkeypatch):
    """probability_tables era dato muerto: parseado, guardado y sin lector."""

    class _FakeResponse:
        text = (
            "<table>"
            "<tr><td class='tnum'>1</td><td>Athletic (1666.4) - At. Madrid (1811.1)</td>"
            "<td>3 - 0</td><td>Finalizado</td></tr>"
            "<tr class='matchinfo'><td>Eventos Athletic "
            "Árbitro: Gil Manzano Entrenadores: Valverde</td></tr>"
            "</table>"
        )

    monkeypatch.setattr(scraper, "fetch_page", lambda url, attempts=3: _FakeResponse())

    payload = scraper.scrape(42, boleto=42)

    assert len(payload["matches"]) == 1
    match = payload["matches"][0]
    assert (match["local"], match["visitante"]) == ("Athletic", "At. Madrid")
    assert match["status"] == "FT"
    assert "probability_tables" not in match, "dato muerto fuera del payload"
    # Lo que SI se usa sigue en el payload (el frontend lee events/referee).
    assert "events" in match and "referee" in match and "coaches" in match
    assert not hasattr(scraper, "parse_probs"), "el parser muerto se elimina"


def _ventana(jornada, enabled, live_now=False):
    return {
        "enabled": enabled,
        "reason": "ventana_jornada",
        "jornada": jornada,
        "live_now": live_now,
    }


def _parchear_pasada(monkeypatch, ventana, orden, health):
    def _fake_cache(jornada, expected_pairs=None):
        orden.append(int(jornada))
        return {"matches": 15, "duration_ms": 1, "parse_errors": 0, "last_success_per_match": {}}

    def _fake_get_db():
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        return conn

    monkeypatch.setattr(collector, "should_refresh", lambda jornada=None: (ventana["enabled"], ventana))
    monkeypatch.setattr(collector, "get_db", _fake_get_db)
    monkeypatch.setattr(collector, "backup_runtime_state", lambda **kwargs: False)
    monkeypatch.setattr(collector, "overdue_catchup_jornadas", lambda conn, exclude=None, limit=2: [5])
    monkeypatch.setattr(collector, "write_q15_directo_cache", _fake_cache)
    monkeypatch.setattr(collector, "close_stuck_live_matches", lambda jornada, grace_minutes=None: [])
    monkeypatch.setattr(collector, "detect_stuck_live_matches", lambda jornada, grace_minutes=None: [])
    monkeypatch.setattr(
        collector,
        "write_health",
        lambda status, window=None, error=None, metrics=None: health.append(status),
    )
    monkeypatch.setattr(
        collector, "get_highlightly_usage", lambda: {"calls": 0, "limit": 7500, "usable_remaining": 7500}
    )
    monkeypatch.setattr(collector, "log_line", lambda message: None)
    monkeypatch.setattr(collector, "HIGHLIGHTLY_REFRESH_ENABLED", False)


def test_la_jornada_activa_va_antes_del_repaso(monkeypatch):
    """El fetch de la jornada en juego no espera detras del catch-up viejo."""
    orden, health = [], []
    _parchear_pasada(monkeypatch, _ventana(6, True), orden, health)

    updates, window = collector.run_once(q15=True, highlightly_interval=60)

    assert updates == 0
    assert orden == [6, 5], "primero la jornada activa (6), despues el repaso (5)"
    assert health == ["ok"]


def test_en_ventana_cerrada_el_repaso_sigue_corriendo(monkeypatch):
    """La red de seguridad multi-jornada se conserva en las pasadas idle."""
    orden, health = [], []
    _parchear_pasada(monkeypatch, _ventana(6, False), orden, health)

    updates, window = collector.run_once(q15=True, highlightly_interval=60)

    assert updates == 0
    assert orden == [5], "sin fetch de la jornada activa, el repaso cubre las viejas"
    assert health == ["idle"]


def test_el_espejo_de_cuota_solo_se_escribe_cuando_el_dato_cambia(tmp_path, monkeypatch):
    db_path = tmp_path / "quota.db"
    conn0 = sqlite3.connect(db_path)
    conn0.row_factory = sqlite3.Row
    highlightly_limits.ensure_api_usage_table(conn0)
    conn0.commit()
    conn0.close()

    def _fake_get_db():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    monkeypatch.setattr(highlightly_limits.config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(highlightly_limits, "get_db", _fake_get_db)
    espejos = []
    monkeypatch.setattr(highlightly_limits, "mirror_highlightly_usage_json", lambda data: espejos.append(data))

    # Alta del dia: SI se espeja (el dato acaba de nacer).
    primera = highlightly_limits.get_highlightly_usage()
    assert primera["calls"] == 0
    assert len(espejos) == 1

    # Lectura repetida (health, log, presupuesto bajo): sin escritura.
    espejos.clear()
    assert highlightly_limits.get_highlightly_usage()["calls"] == 0
    assert not espejos, "una lectura no debe reescribir el espejo JSON"

    # Reserva real (llamada API consumida): SI actualiza el espejo.
    reservado = highlightly_limits.reserve_highlightly_calls(1)
    assert reservado["calls"] == 1
    assert espejos and espejos[-1]["calls"] == 1
