"""La agenda diaria y el backfill comparten la variante sticky de Liga F.

El fallback por nombre de Liga F de la agenda recorría las CUATRO variantes
en cada fetch: con el ID de temporada 2026/27 respondiendo vacio, cada
refresco de agenda (uno cada 15 minutos) quemaba hasta cuatro llamadas
(~380 al dia) solo para descubrir una y otra vez el mismo nombre. Ahora usa
la misma variante sticky que el refresco de la quiniela (una llamada por
fetch; la que funciona se fija en toda la app) y un error de red/cuota
(payload None) no suelta la variante que si funciona.
"""

import config
from liga_maestros.services import daily_matches, highlightly

TRABAJO = "Primera División Femenina"
FECHA = "2026-08-30"


def _patch_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(daily_matches, "today_madrid", lambda: FECHA)
    highlightly._reset_liga_f_variant_state()


def _fake_api(monkeypatch, calls, tilde_responde=True, error_tilde=False):
    """El ID de Liga F responde vacio; solo la variante con tilde trae datos."""

    def _acabado(mid, nombre):
        return {
            "id": mid,
            "league": {"name": nombre},
            "state": {"description": "Finished", "score": {"current": "2 - 1"}},
        }

    def fake_api_get(path, params):
        calls.append(dict(params))
        if params.get("leagueName"):
            if params["leagueName"] == TRABAJO:
                if error_tilde:
                    return None
                if tilde_responde:
                    return {"data": [_acabado(551, TRABAJO)]}
                return {"data": []}
            return {"data": []}
        # Consultas por leagueId: Liga F vacia, resto con un partido acabado.
        if params.get("leagueId") == config.HIGHLIGHTLY_LEAGUES.get("LIGA F"):
            return {"data": []}
        return {"data": [_acabado(550, "LA LIGA")]}

    monkeypatch.setattr(daily_matches, "_api_get", fake_api_get)


def test_una_sola_variante_por_fetch_y_luego_sticky(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch)
    calls = []
    _fake_api(monkeypatch, calls)

    # Cuatro fetches rotando una variante por fetch (antes: cuatro por fetch),
    # el cuarto acierta; el quinto ya va directo a la sticky.
    for _ in range(4):
        daily_matches.fetch_today_agenda(FECHA)
    nombres = [c["leagueName"] for c in calls if "leagueName" in c]
    assert nombres == ["Liga F", "Liga F Moeve", "Primera Division Femenina", TRABAJO], (
        "cada fetch debe gastar UNA variante, no las cuatro"
    )

    calls.clear()
    partidos = daily_matches.fetch_today_agenda(FECHA)
    nombres = [c["leagueName"] for c in calls if "leagueName" in c]
    assert nombres == [TRABAJO], "la variante que funciona se fija y va primero"
    assert any(m.get("_competition_name") == "LIGA F" for m in partidos), "la agenda trae la Liga F"
    highlightly._reset_liga_f_variant_state()


def test_error_transitorio_no_suelta_la_variante_fija(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch)
    calls = []
    _fake_api(monkeypatch, calls)
    for _ in range(4):
        daily_matches.fetch_today_agenda(FECHA)
    assert highlightly.next_liga_f_variant() == TRABAJO

    # La respuesta de la variante fija pasa a ser un ERROR de red (None):
    # no debe soltarse, porque no es un "no hay datos" limpio.
    _fake_api(monkeypatch, calls, error_tilde=True)
    daily_matches.fetch_today_agenda(FECHA)
    assert highlightly.next_liga_f_variant() == TRABAJO, "un fallo de red no suelta la sticky"
    highlightly._reset_liga_f_variant_state()


def test_backfill_usa_la_sticky_sin_bucle_de_variantes(tmp_path, monkeypatch):
    _patch_env(tmp_path, monkeypatch)
    calls = []
    _fake_api(monkeypatch, calls)

    # La fecha ya fue rellenada por el backfill con datos: se marca como hecha
    # en el estado y la siguiente pasada no repite llamadas.
    diario = daily_matches.backfill_recent_spanish_matches(days=1)
    assert diario >= 1
    nombres = [c["leagueName"] for c in calls if "leagueName" in c]
    assert len(nombres) <= 1, f"el backfill no debe rotar variantes: {nombres}"
    assert not nombres or nombres[0] == "Liga F"
    highlightly._reset_liga_f_variant_state()
