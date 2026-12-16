"""El refresco en directo deja de preguntar por ligas ya terminadas.

`refresh_live_scores` gastaba una llamada por liga en CADA tick (5-6 llamadas
cada 120 s) aunque solo quedara una liga jugando: con una tarde tipica de
fin de semana, unas 1.300 llamadas al dia en re-preguntas por partidos cuyo
estado ya no puede cambiar. Ahora el panel decide: una liga con TODOS sus
partidos de hoy en FINISHED se salta, y si todo el dia esta confirmado el
tick no gasta ninguna llamada.
"""

import json

import config
from liga_maestros.services import daily_matches

FECHA = "2026-08-30"


def _patch_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(daily_matches, "today_madrid", lambda: FECHA)


def _escribir_agenda(tmp_path, partidos):
    ruta = daily_matches._agenda_path(FECHA)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump({"date": FECHA, "fetched_at": f"{FECHA}T12:00:00", "matches": partidos}, fh, ensure_ascii=False)


def _escribir_panel(tmp_path, estados):
    ruta = config.DATA_DIR + "/LIVE_ALL_MATCHES_V3.json"
    panel = [{"id": pid, "status": estado, "competition": {"name": liga}} for pid, estado, liga in estados]
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(panel, fh, ensure_ascii=False)


def test_solo_las_ligas_con_partidos_vivos_se_consultan(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch)
    _escribir_agenda(
        tmp_path,
        [
            {"id": 1, "league": "LA LIGA", "kickoff": f"{FECHA}T18:00:00"},
            {"id": 2, "league": "LA LIGA", "kickoff": f"{FECHA}T20:00:00"},
            {"id": 3, "league": "SEGUNDA DIVISION", "kickoff": f"{FECHA}T20:00:00"},
            {"id": 4, "league": "LIGA F", "kickoff": f"{FECHA}T20:00:00"},
        ],
    )
    # La Liga 1 acaba (ambas FINISHED), Segunda sigue en juego y el partido
    # de Liga F aun no esta en el panel (id desconocido -> se consulta).
    _escribir_panel(
        tmp_path,
        [(1, "FINISHED", "LA LIGA"), (2, "FINISHED", "LA LIGA"), (3, "IN PLAY", "SEGUNDA DIVISION")],
    )
    pedidos = []

    def fake_fetch(date_text=None, only_leagues=None):
        pedidos.append(only_leagues)
        return []

    monkeypatch.setattr(daily_matches, "fetch_today_agenda", fake_fetch)
    daily_matches.refresh_live_scores()
    assert pedidos == [{"SEGUNDA DIVISION", "LIGA F"}], "La Liga terminada no debe consultarse"


def test_dia_completo_confirmado_cero_llamadas(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch)
    _escribir_agenda(
        tmp_path,
        [
            {"id": 1, "league": "LA LIGA", "kickoff": f"{FECHA}T18:00:00"},
            {"id": 3, "league": "SEGUNDA DIVISION", "kickoff": f"{FECHA}T20:00:00"},
        ],
    )
    _escribir_panel(tmp_path, [(1, "FINISHED", "LA LIGA"), (3, "FINISHED", "SEGUNDA DIVISION")])
    pedidos = []

    def fake_fetch(date_text=None, only_leagues=None):
        pedidos.append(only_leagues)
        return []

    monkeypatch.setattr(daily_matches, "fetch_today_agenda", fake_fetch)
    assert daily_matches.refresh_live_scores() == 0
    assert pedidos == [], "con el dia confirmado no se debe gastar ninguna llamada"


def test_panel_ilegible_consulta_todas(tmp_path, monkeypatch):
    """Sin panel legible el filtro se rinde y se consulta todo (caso seguro)."""
    _patch_env(tmp_path, monkeypatch)
    _escribir_agenda(
        tmp_path,
        [{"id": 1, "league": "LA LIGA", "kickoff": f"{FECHA}T18:00:00"}],
    )
    pedidos = []

    def fake_fetch(date_text=None, only_leagues=None):
        pedidos.append(only_leagues)
        return []

    monkeypatch.setattr(daily_matches, "fetch_today_agenda", fake_fetch)
    daily_matches.refresh_live_scores()
    assert pedidos == [None], "sin panel debe consultarse sin filtro (None)"
