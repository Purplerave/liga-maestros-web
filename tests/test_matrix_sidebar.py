from bs4 import BeautifulSoup

from test_control_room_cover import competition_payload, cover_render


def test_directo_y_clasificacion_comparten_pagina():
    html = cover_render(competition_payload())["html"]
    page = BeautifulSoup(html, "html.parser")
    layout = page.select_one(".qm-layout")
    assert layout.select_one(".qm-matrix-main table")
    assert layout.select_one(".qm-sidebar #qm-live")
    assert not layout.select_one("#qm-live").has_attr("open")
    assert "Sin partidos en juego" in layout.select_one("#qm-live").get_text(" ")
    assert layout.select_one(".qm-rank-panel li").get_text(" ", strip=True) == "1 Beta 7"


def test_directo_muestra_marcador_y_minuto_en_la_portada():
    payload = competition_payload()
    match = {
        "id": 2,
        "local": "Osasuna",
        "visitante": "Athletic Club",
        "status": "HT",
        "minuto_live": "45",
        "goles_local": 1,
        "goles_visitante": 0,
    }
    payload["partidos"] = [match]
    payload["live_matches"] = [match]
    page = BeautifulSoup(cover_render(payload)["html"], "html.parser")
    live = page.select_one("#qm-live")
    assert live.has_attr("open")
    assert "Osasuna" in live.get_text(" ")
    assert "Athletic Club" in live.get_text(" ")
    assert "1-0" in live.get_text(" ")
    assert "45" in live.get_text(" ")
