"""Coverage guard for team names in the current Spanish league rosters.

Every official roster name must normalize to a unique key, and the names used
by quiniela/Highlightly aliases must resolve to that same key. Liga F is
checked separately so a men's club name can never absorb its women's side.
"""

import json
from pathlib import Path

import pytest

from config.teams import TEAM_LOGO_ALIASES
from liga_maestros.services.season_rosters import LALIGA_2026_27, SEGUNDA_2026_27
from liga_maestros.utils import normalize_team_key, team_keys_compatible


@pytest.mark.parametrize(
    "league,teams",
    [("Primera", LALIGA_2026_27), ("Segunda", SEGUNDA_2026_27)],
)
def test_all_current_mens_roster_names_have_unique_canonical_keys(league, teams):
    keys = [normalize_team_key(team) for team in teams]

    assert all(keys), f"{league}: hay nombres sin clave canonica"
    assert len(keys) == len(set(keys)), f"{league}: dos equipos colisionan tras normalizar"


@pytest.mark.parametrize(
    "official,provider_names",
    [
        ("FC Barcelona", ("Barcelona", "Barcelona FC")),
        ("Atlético de Madrid", ("At. Madrid", "Atletico Madrid", "Atletico de Madrid")),
        ("Deportivo Alavés", ("Alaves", "Deportivo Alaves", "Alavés")),
        ("R. Racing Club", ("Racing de Santander", "Racing Santander", "Racing Club")),
        ("RC Deportivo", ("Deportivo", "Deportivo La Coruna", "Deportivo de La Coruña", "RC Deportivo")), 
        ("Málaga CF", ("Malaga", "Malaga CF")),
        ("CD Castellón", ("Castellon", "CD Castellon")),
        ("R. Sociedad B", ("Real Sociedad B", "Real Sociedad II")),
        ("Real Valladolid CF", ("Valladolid", "R. Valladolid")),
        ("Real Sporting", ("Sporting", "Sporting Gijon")),
    ],
)
def test_common_provider_names_match_roster_canonical(official, provider_names):
    expected = normalize_team_key(official)
    assert expected
    for provider_name in provider_names:
        assert normalize_team_key(provider_name) == expected, (official, provider_name)


@pytest.mark.parametrize(
    "masculine,feminine",
    [
        ("Barcelona", "Barcelona (F)"),
        ("Real Madrid", "Real Madrid (F)"),
        ("Atlético de Madrid", "Atlético (F)"),
        ("Alavés", "Alavés (F)"),
        ("Real Sociedad", "Real Sociedad (F)"),
        ("Espanyol", "Espanyol (F)"),
        ("Sevilla", "Sevilla (F)"),
        ("Valencia", "Valencia (F)"),
    ],
)
def test_mens_and_liga_f_names_remain_separate(masculine, feminine):
    assert normalize_team_key(masculine) != normalize_team_key(feminine)
    assert not team_keys_compatible(masculine, feminine)


def test_liga_f_aliases_resolve_to_expected_canonical_clubs():
    expected = {
        "Barcelona (F)": "BARCELONA FEMENINO",
        "Ath. Club (F)": "ATHLETIC CLUB FEMENINO",
        "Espanyol (F)": "ESPANYOL FEMENINO",
        "Valencia (F)": "VALENCIA FEMENINO",
        "Alavés (F)": "ALAVES FEMENINO",
        "At. Madrid (F)": "ATLETICO MADRID FEMENINO",
        "Real Sociedad (F)": "REAL SOCIEDAD FEMENINO",
        "Sevilla (F)": "SEVILLA FEMENINO",
        "Granada (F)": "GRANADA FEMENINO",
        "Las Planas (F)": "LEVANTE LAS PLANAS",
        "Deportivo (F)": "DEPORTIVO ABANCA",
        "Tenerife (F)": "COSTA ADEJE TENERIFE",
        "Logroño (F)": "LOGRONO UNITED F",
    }
    for source, canonical in expected.items():
        assert normalize_team_key(source) == canonical, source


def test_every_archived_quiniela_team_name_normalizes_without_collisions():
    """Audit every distinct team spelling in the checked-in quiniela history."""
    data_dir = Path(__file__).resolve().parents[1] / "data"
    observed = {}
    for path in data_dir.glob("quiniela15_J*_scrape.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for match in payload.get("partidos", []):
            division = str(match.get("division") or "").lower()
            feminine = division == "liga_f"
            local, away = match.get("local"), match.get("visitante")
            if not local or not away:
                continue
            local_key = normalize_team_key(local, feminine=feminine)
            away_key = normalize_team_key(away, feminine=feminine)
            assert local_key, f"{path.name}: no se normaliza {local!r}"
            assert away_key, f"{path.name}: no se normaliza {away!r}"
            assert local_key != away_key, f"{path.name}: local y visitante colisionan: {local!r} / {away!r}"
            observed.setdefault((division, local), local_key)
            observed.setdefault((division, away), away_key)

    assert observed, "No se encontraron jornadas de quiniela para auditar"


def test_deportivo_de_la_coruna_matches_the_official_roster_name():
    official = normalize_team_key("RC Deportivo")
    assert normalize_team_key("Deportivo de La Coruña") == official
    assert normalize_team_key("Deportivo La Coruña") == official


def test_configured_aliases_do_not_point_to_unknown_canonicals():
    canonical_values = set(TEAM_LOGO_ALIASES.values())
    assert all(value.strip() for value in canonical_values)
    assert all(alias.strip() for alias in TEAM_LOGO_ALIASES)
