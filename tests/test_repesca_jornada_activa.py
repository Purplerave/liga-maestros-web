"""La jornada activa no se congela 24h despues del saque.

``compute_refresh_window`` cerraba la repesca 24h tras el kickoff: una fecha a
la que el proveedor no le hubiera dado datos durante el fin de semana (Liga F
fuera del feed generico truncado, pagina de quiniela15.com equivocada) quedaba
NS para siempre, porque la jornada activa —al ser la "excluded"— tampoco
entraba en el catch-up multi-jornada del colector. En la J29 2026/27 las tres
filas de Liga F seguian en NS el martes siguiente. Con el horizonte de
HIGHLIGHTLY_PENDING_WINDOW_HOURS (168h por defecto), la repesca sigue abierta
a cadencia lenta (900s) hasta que el resultado entra o expira la semana.
"""

import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from liga_maestros.services import highlightly

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=MADRID)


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


@pytest.fixture
def reloj(monkeypatch):
    monkeypatch.setattr(highlightly, "madrid_now", lambda: NOW.replace(tzinfo=None))
    monkeypatch.setattr(highlightly, "today_madrid", lambda: "2026-12-16")
    return NOW


def _insert(conn, partido_id, kickoff, status="NS", gl=None, gv=None):
    conn.execute(
        """
        INSERT INTO resultados (jornada, partido_id, local, visitante, status, goles_local,
            goles_visitante, fecha, hora, minuto, signo_actual)
        VALUES (29, ?, 'A', 'B', ?, ?, ?, ?, ?, '', '-')
        """,
        (partido_id, status, gl, gv, kickoff.strftime("%Y-%m-%d"), kickoff.strftime("%H:%M")),
    )


def test_repesca_sigue_abierta_30_horas_despues_del_saque(reloj):
    conn = _conn()
    _insert(conn, 11, NOW.replace(tzinfo=None) - timedelta(hours=30))
    _insert(conn, 1, NOW.replace(tzinfo=None) - timedelta(hours=30), status="FT", gl=1, gv=1)
    conn.commit()

    ventana = highlightly.compute_refresh_window(conn, 29)

    assert ventana["enabled"] is True
    assert ventana["needs_result_catchup"] is True
    conn.close()


def test_repesca_abierta_hasta_el_horizonte_pendiente(reloj):
    conn = _conn()
    horizonte = int(highlightly.HIGHLIGHTLY_PENDING_WINDOW_HOURS)
    _insert(conn, 13, NOW.replace(tzinfo=None) - timedelta(hours=horizonte - 2))
    conn.commit()

    ventana = highlightly.compute_refresh_window(conn, 29)

    assert ventana["enabled"] is True
    conn.close()


def test_pasado_el_horizonte_la_ventana_se_cierra(reloj):
    conn = _conn()
    horizonte = int(highlightly.HIGHLIGHTLY_PENDING_WINDOW_HOURS)
    _insert(conn, 14, NOW.replace(tzinfo=None) - timedelta(hours=horizonte + 6))
    conn.commit()

    ventana = highlightly.compute_refresh_window(conn, 29)

    assert ventana["enabled"] is False
    conn.close()


def test_jornada_completa_sigue_cerrada_aun_dentro_del_horizonte(reloj):
    conn = _conn()
    kickoff = NOW.replace(tzinfo=None) - timedelta(hours=48)
    _insert(conn, 1, kickoff, status="FT", gl=2, gv=0)
    _insert(conn, 11, kickoff, status="FT", gl=1, gv=2)
    conn.commit()

    ventana = highlightly.compute_refresh_window(conn, 29)

    assert ventana["enabled"] is False, "todo confirmado: sin repesca ni cuota gastada"
    conn.close()
