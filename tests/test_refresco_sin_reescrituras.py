"""El refresco de la quiniela deja de reescribir filas sin cambios.

`refresh_current_matches_from_highlightly` escribia TODAS las filas de la
jornada en cada pasada aunque nada variara: churn de SQLite cada 60 s,
contador `updates` siempre inflado (con el consiguiente chequeo de porra en
cada pasada) y riesgo de que un snapshot sin marcador borrara un resultado
ya escrito. Ahora: filas identicas no se reescriben (solo se refresca la
marca de frescura de las que estan en juego), el chequeo de porra solo
corre con cambios reales y un snapshot sin marcador no borra un 1-0.
"""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import config
from liga_maestros.db import migrations
from liga_maestros.services import highlightly

MADRID = ZoneInfo("Europe/Madrid")
FECHA = "2026-08-30"


def _patch_env(tmp_path, monkeypatch, horas_reloj):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "pro.db"))
    monkeypatch.setenv("HIGHLIGHTLY_API_KEY", "test-key")
    monkeypatch.setattr(highlightly, "HIGHLIGHTLY_REFRESH_ENABLED", True)
    monkeypatch.setattr(highlightly, "today_madrid", lambda: FECHA)
    restantes = list(horas_reloj)

    def _ahora():
        # Devuelve cada hora en orden y repite la ultima si se agota
        # (madrid_now se consulta mas veces de las que marcan los cambios).
        if len(restantes) > 1:
            return datetime(*restantes.pop(0), tzinfo=MADRID)
        return datetime(*restantes[0], tzinfo=MADRID)

    monkeypatch.setattr(highlightly, "madrid_now", _ahora)


def _seed_partido(conn):
    migrations.ensure_core_tables(conn)
    conn.execute(
        """
        INSERT INTO resultados (jornada, partido_id, local, visitante, goles_local, goles_visitante,
                                status, fecha, hora, minuto, signo_actual, updated_at)
        VALUES (29, 1, 'Real Madrid', 'Barcelona', NULL, NULL, 'NS', ?, '21:00', '', '-', NULL)
        """,
        (FECHA,),
    )
    conn.commit()


def _feed(desc="First half", clock="23", score="0 - 0"):
    return {
        "id": 7001,
        "date": "2026-08-30T19:00:00.000Z",  # 21:00 Madrid
        "league": {"name": "La Liga"},
        "homeTeam": {"name": "Real Madrid", "logo": None},
        "awayTeam": {"name": "Barcelona", "logo": None},
        "state": {"description": desc, "clock": clock, "score": {"current": score}},
    }


def _instalar_feed(monkeypatch, snapshot):
    monkeypatch.setattr(highlightly, "_highlightly_get_matches", lambda params, headers: [dict(snapshot)])


def _instalar_porra(monkeypatch, contador):
    def fake_porra(conn, jornada):
        contador.append(jornada)
        return 0

    monkeypatch.setattr("liga_maestros.routes.porra.check_and_award_porra_points", fake_porra)


def _fila(conn):
    return conn.execute(
        "SELECT goles_local, goles_visitante, status, minuto, updated_at FROM resultados WHERE jornada = 29 AND partido_id = 1"
    ).fetchone()


def test_snapshot_identico_no_reescribe_ni_llama_a_porra(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch, [(2026, 8, 30, 21, 30), (2026, 8, 30, 21, 32)])
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    _seed_partido(conn)
    _instalar_feed(monkeypatch, _feed())
    porra = []
    _instalar_porra(monkeypatch, porra)

    primera = highlightly.refresh_current_matches_from_highlightly(force=True, jornada=29)
    assert primera == 1, "el primer snapshot arranca el partido y cuenta como cambio"
    assert porra == [29], "con cambio real se verifica la porra"

    segunda = highlightly.refresh_current_matches_from_highlightly(force=True, jornada=29)
    fila = _fila(conn)
    assert segunda == 0, "el mismo snapshot no es un cambio"
    assert not porra[1:], "sin cambios reales no debe correr el chequeo de porra"
    assert fila["status"] == "LIVE" and fila["minuto"] == "23'"
    assert (fila["updated_at"] or "").endswith("T21:32:00+02:00"), (
        "la fila en juego refresca su marca de frescura aunque no cambie"
    )
    conn.close()


def test_snapshot_sin_marcador_no_borra_el_resultado(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch, [(2026, 8, 30, 21, 30), (2026, 8, 30, 21, 31)])
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    _seed_partido(conn)
    porra = []
    _instalar_porra(monkeypatch, porra)

    _instalar_feed(monkeypatch, _feed(desc="First half", clock="45", score="1 - 0"))
    assert highlightly.refresh_current_matches_from_highlightly(force=True, jornada=29) == 1

    # Parpadeo del proveedor: el partido sigue en juego pero llega sin marcador.
    _instalar_feed(monkeypatch, _feed(desc="Second half", clock="60", score=""))
    cambios = highlightly.refresh_current_matches_from_highlightly(force=True, jornada=29)
    fila = _fila(conn)
    assert cambios == 0, "un snapshot sin marcador no cuenta como cambio"
    assert (fila["goles_local"], fila["goles_visitante"]) == (1, 0), "el 1-0 escrito se conserva"
    assert not porra[1:]
    conn.close()


def test_cambio_real_de_marcador_si_cuenta_y_va_a_porra(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch, [(2026, 8, 30, 21, 30), (2026, 8, 30, 21, 40)])
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    _seed_partido(conn)
    porra = []
    _instalar_porra(monkeypatch, porra)

    _instalar_feed(monkeypatch, _feed(desc="First half", clock="30", score="0 - 0"))
    assert highlightly.refresh_current_matches_from_highlightly(force=True, jornada=29) == 1

    _instalar_feed(monkeypatch, _feed(desc="First half", clock="38", score="1 - 0"))
    cambios = highlightly.refresh_current_matches_from_highlightly(force=True, jornada=29)
    fila = _fila(conn)
    assert cambios == 1, "un gol nuevo es un cambio real"
    assert (fila["goles_local"], fila["goles_visitante"], fila["minuto"]) == (1, 0, "38'")
    assert porra == [29, 29], "con resultado nuevo se verifica la porra"
    conn.close()
