"""La portada no debe cargar el PNG pesado del logo oculto.

`header-brand-panel` estaba oculto en <=899px (`mobile_v2.css`, sin condiciones),
pero un `<img>` a pelo se descarga igual. La portada pastel elimina el panel
oculto y pinta el escudo SVG (1,5KB, ya en cache porque lo usa el crest) en la
topbar. Estos tests fijan esas garantias:

- El PNG pesado ya no aparece en el HTML de la portada.
- El logo de la topbar es el escudo SVG con width/height explicitos.
- El panel de marca sigue oculto en movil si alguna vista lo reintroduce.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates" / "liga_index.html"
MASTHEAD = ROOT / "static" / "css" / "layout" / "stable_masthead.css"
MOBILE_V2 = ROOT / "static" / "css" / "mobile_v2.css"

PNG_PESADO = "img/ligademaestroslogo_trans.png"
SVG_LIGERO = "img/liga_maestros_mark.svg"

# El corte tiene que ser el mismo que usa mobile_v2.css para ocultar el panel.
CORTE_MOVIL = re.search(r"@media \(max-width: (\d+)px\)", MOBILE_V2.read_text(encoding="utf-8"))


def _bloque_movil(fuente: str) -> str:
    """Porcion de la hoja dentro del primer `@media (max-width: Npx)`."""
    corte = re.search(r"@media \(max-width: \d+px\)", fuente)
    assert corte, "la hoja debe declarar su bloque movil"
    siguiente = re.search(r"@media ", fuente[corte.end() :])
    fin = corte.end() + siguiente.start() if siguiente else len(fuente)
    return fuente[corte.start() : fin]


def test_el_panel_de_marca_esta_oculto_en_movil():
    """Premisa del ahorro: si el panel se ve, el SVG dejaria de ser correcto."""
    bloque = _bloque_movil(MOBILE_V2.read_text(encoding="utf-8"))
    panel = re.search(r"\.header-brand-panel\s*\{[^}]*display:\s*none", bloque)
    assert panel, "en <=899px el panel de marca tiene que estar oculto"


def test_en_movil_se_sirve_el_escudo_svg():
    plantilla = TEMPLATE.read_text(encoding="utf-8")
    assert PNG_PESADO not in plantilla, "la portada ya no debe pedir el PNG pesado del logo"
    assert SVG_LIGERO in plantilla, "el escudo SVG debe ser el logo de la portada"


def test_el_logo_de_la_topbar_declara_sus_dimensiones():
    plantilla = TEMPLATE.read_text(encoding="utf-8")
    logo = re.search(r'<span class="topbar-logo-badge">\s*<img[^>]*>', plantilla)
    assert logo, "la topbar debe tener el escudo como <img>"
    etiqueta = logo.group(0)
    assert SVG_LIGERO in etiqueta
    assert re.search(r'width="\d+"', etiqueta) and re.search(r'height="\d+"', etiqueta), (
        "width/height explicitos reservan el hueco y evitan CLS"
    )
    assert 'loading="lazy"' not in etiqueta, "el logo visible no puede ir diferido"


def test_el_picture_no_rompe_el_layout_del_panel():
    """Sin `display: contents` el <picture> absorbe el alto del panel."""
    masthead = MASTHEAD.read_text(encoding="utf-8")
    regla = re.search(r"\.header-brand-panel picture\s*\{[^}]*display:\s*contents", masthead)
    assert regla, "el <picture> debe ser transparente al layout del panel"
