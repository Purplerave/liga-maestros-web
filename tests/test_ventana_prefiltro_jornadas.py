"""El colector solo calcula la ventana de las jornadas con pendientes.

`choose_refresh_window` calculaba `compute_refresh_window` de TODAS las
jornadas de la BD (mas de cien entre la temporada en curso y el historico de
pruebas) en cada pasada: >100 SELECT por minuto sin informacion nueva. Con
el prefiltro por contenido solo se calcula la de jornadas con alguna fila
sin confirmar; el resto del historico queda cubierto por el catch-up
multi-jornada (max 2 por pasada).
"""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tools.ops import LIVE_COLLECTOR as collector

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 8, 16, 15, 30, tzinfo=MADRID)


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE resultados (
            jornada INTEGER, partido_id INTEGER, local TEXT, visitante TEXT,
            goles_local INTEGER, goles_visitante INTEGER, status TEXT,
            fecha TEXT, hora TEXT, minuto TEXT, signo_actual TEXT, updated_at TEXT
        )
        """
    )
    return conn


def _insert(conn, jornada, partido_id, local, visitante, status, gl, gv, fecha, hora):
    conn.execute(
        "INSERT INTO resultados VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '-', NULL, NULL)",
        (jornada, partido_id, local, visitante, gl, gv, status, fecha, hora),
    )
    conn.commit()


@pytest.fixture
def ventana_db(monkeypatch):
    conn = _conn()
    monkeypatch.setattr(collector, "madrid_now", lambda: NOW)
    return conn


def _contar_ventanas(monkeypatch, conn):
    llamadas = []
    original = collector.compute_refresh_window

    def envolvente(c, jornada=None):
        llamadas.append(jornada)
        return original(c, jornada)

    monkeypatch.setattr(collector, "compute_refresh_window", envolvente)
    return llamadas


def test_jornadas_cerradas_no_se_calculan(ventana_db, monkeypatch):
    conn = ventana_db
    # J10 y J12 totalmente confirmadas; J11 con una fila en juego.
    _insert(conn, 10, 1, "A", "B", "FT", 2, 1, "2026-08-01", "17:00")
    _insert(conn, 10, 2, "C", "D", "FT", 0, 0, "2026-08-01", "19:00")
    _insert(conn, 11, 1, "E", "F", "LIVE", 1, 0, "2026-08-16", "15:00")
    _insert(conn, 12, 1, "G", "H", "FT", 3, 0, "2026-08-02", "17:00")

    llamadas = _contar_ventanas(monkeypatch, conn)
    ventana = collector.choose_refresh_window(conn)

    assert llamadas == [11], f"solo la jornada con pendientes se calcula: {llamadas}"
    assert ventana["jornada"] == 11 and ventana["live_now"]


def test_sin_pendientes_se_usa_la_jornada_activa(ventana_db, monkeypatch):
    conn = ventana_db
    _insert(conn, 10, 1, "A", "B", "FT", 2, 1, "2026-08-01", "17:00")
    _insert(conn, 10, 2, "C", "D", "FT", 0, 0, "2026-08-01", "19:00")

    llamadas = _contar_ventanas(monkeypatch, conn)
    ventana = collector.choose_refresh_window(conn)

    assert llamadas == [10], "sin candidatos se calcula la ventana de la jornada activa"
    assert ventana["jornada"] == 10


def test_ft_sin_goles_sigue_siendo_candidato(ventana_db, monkeypatch):
    """Un FT sin marcador es un resultado perdido, no un partido confirmado."""
    conn = ventana_db
    _insert(conn, 10, 1, "A", "B", "FT", 2, 1, "2026-08-01", "17:00")
    _insert(conn, 13, 1, "I", "J", "FT", 1, 0, "2026-08-15", "17:00")
    _insert(conn, 13, 2, "K", "L", "FT", None, None, "2026-08-15", "19:00")

    llamadas = _contar_ventanas(monkeypatch, conn)
    collector.choose_refresh_window(conn)

    assert llamadas == [13], "FT sin goles debe seguir en la lista de candidatos"
