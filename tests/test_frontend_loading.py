import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates" / "liga_index.html"
NAVIGATION = ROOT / "static" / "js" / "navigation.js"
APP_SHELL = ROOT / "static" / "css" / "layout" / "app_shell.css"
MASTHEAD = ROOT / "static" / "css" / "layout" / "stable_masthead.css"
TYPEWRITER = ROOT / "static" / "css" / "typewriter_system.css"

LAZY_VIEW_SCRIPTS = {
    "static/js/pages/cover_page.js",
    "static/js/pages/ticket_page.js",
    "static/js/standings.js",
    "static/js/contest.js",
    "static/js/components/pleno_modal.js",
}


def test_page_scripts_are_loaded_only_for_the_active_view():
    template = TEMPLATE.read_text(encoding="utf-8")
    navigation = NAVIGATION.read_text(encoding="utf-8")

    for asset in LAZY_VIEW_SCRIPTS:
        assert f"filename='{asset}'" not in template
        assert f'"/{asset}"' in navigation


def test_lazy_view_script_files_exist():
    for asset in LAZY_VIEW_SCRIPTS:
        assert (ROOT / asset).is_file()


def test_shared_stylesheets_follow_the_design_system():
    template = TEMPLATE.read_text(encoding="utf-8")
    styles = ("tokens.css", "base.css", "layout.css", "components.css")
    linked = re.findall(r"rel=\"stylesheet\" href=\"[^\n]*?filename='css/([^']+)'", template)
    assert linked == list(styles)
    paths = [ROOT / "static" / "css" / name for name in styles]
    assert all(path.is_file() for path in paths)
    assert sum(path.stat().st_size for path in paths) <= 45 * 1024


def test_masthead_uses_the_shared_layout():
    layout = (ROOT / "static" / "css" / "layout.css").read_text(encoding="utf-8")
    components = (ROOT / "static" / "css" / "components.css").read_text(encoding="utf-8")
    for selector in (".app-shell", ".topbar-shell", ".kk-layout", ".kk-header"):
        assert selector in layout
    for selector in (".cx-sv-scroll", ".kk-sign", ".share-sheet"):
        assert selector in components


def test_topbar_does_not_duplicate_the_live_page():
    template = TEMPLATE.read_text(encoding="utf-8")
    arena = (ROOT / "static" / "js" / "arena.js").read_text(encoding="utf-8")
    live = (ROOT / "static" / "js" / "live.js").read_text(encoding="utf-8")

    assert "topbar-live-slot" not in template
    assert "updateTopbarLiveTicker" not in arena
    assert "renderLiveTicker" not in live


def test_page_styles_do_not_contain_removed_cross_page_components():
    standings = (ROOT / "static" / "css" / "pages" / "standings.css").read_text(encoding="utf-8")
    match_cards = (ROOT / "static" / "css" / "components" / "match_cards.css").read_text(encoding="utf-8")

    assert ".profile-grid" not in standings
    assert ".user-side-panel" not in standings
    assert ".rank-line" not in standings
    assert ".arena-table" not in match_cards
    assert ".ia-signo" not in match_cards
    assert ".match-detail-row" not in match_cards

    app_shell = APP_SHELL.read_text(encoding="utf-8")
    assert ".side-user-stats" not in app_shell
    assert ".status-tile" not in app_shell
    assert ".secondary-btn" not in app_shell

    assert not (ROOT / "static" / "css" / "pages" / "porra.css").exists()


def test_awards_page_accepts_empty_jornada_and_month_lists():
    contest = (ROOT / "static" / "js" / "contest.js").read_text(encoding="utf-8")
    assert "jornadaItems[0]?.jornada" in contest
    assert "monthItems[0]?.month" in contest


def test_ticket_mobile_layout_does_not_keep_desktop_min_width():
    compact = (ROOT / "static" / "css" / "themes" / "newspaper" / "ticket_compact.css").read_text(encoding="utf-8")
    mobile = compact.split("@media (max-width: 700px)", 1)[1]
    assert ".arena-table.is-tension-table" in mobile
    assert "min-width: 0" in mobile
    assert "grid-template-columns: repeat(8, minmax(0, 1fr))" in mobile
