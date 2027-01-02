"""Resultados definitivos, directos y casillas sin pronóstico."""

from liga_maestros.services.payloads import simple_view


def test_directo_no_suma_hasta_el_resultado_final(monkeypatch):
    monkeypatch.setattr(
        simple_view,
        "_prediction_signs_by_column",
        lambda *_: {"programa": ["1"] * 14 + ["2-0"]},
    )
    monkeypatch.setattr(simple_view, "_column_ids", lambda *_: ["programa"])
    monkeypatch.setattr(simple_view, "load_ticket_metadata", lambda *_: {})
    matches = [
        {"id": 1, "status": "FT", "goles_local": 2, "goles_visitante": 0},
        {"id": 2, "status": "LIVE", "goles_local": 1, "goles_visitante": 0},
        {"id": 3, "status": "NS"},
        {"id": 15, "status": "LIVE", "goles_local": 2, "goles_visitante": 0},
    ]
    payload = simple_view.build_simple_view_payload(None, 20, matches, {})
    rows = {row["id"]: row for row in payload["rows"]}
    assert rows[1]["picks"]["programa"]["hit"] is True
    assert rows[2]["has_result"] and rows[2]["en_juego"]
    assert rows[2]["picks"]["programa"]["hit"] is None
    assert rows[3]["picks"]["programa"]["hit"] is None
    assert payload["totals"]["programa"] == {"aciertos": 1, "jugados": 1}
    assert payload["pleno"]["programa"]["acierto"] is None


def test_sin_linea_no_cuenta_como_fallo(monkeypatch):
    monkeypatch.setattr(simple_view, "_prediction_signs_by_column", lambda *_: {"programa": ["-"] * 15})
    monkeypatch.setattr(simple_view, "_column_ids", lambda *_: ["programa"])
    monkeypatch.setattr(simple_view, "load_ticket_metadata", lambda *_: {})
    matches = [{"id": 1, "status": "FT", "goles_local": 1, "goles_visitante": 0}]
    payload = simple_view.build_simple_view_payload(None, 20, matches, {})
    assert payload["rows"][0]["picks"]["programa"]["hit"] is None
    assert payload["totals"]["programa"] == {"aciertos": 0, "jugados": 0}


def test_estados_y_totales_de_la_matriz_en_el_navegador():
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("Node no disponible")
    source = Path(__file__).resolve().parents[1] / "static/js/pages/quiniela_matrix.js"
    harness = """
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const context = {document: {addEventListener() {}}, escapeHtml: s => String(s),
  simpleViewColumns: p => p.columns, simpleViewRows: p => p.rows,
  simpleViewWhenText: () => 'sábado', simpleViewResultText: r => r.resultado || '—',
  kawaiiPuedeEditarLinea: () => false};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const rows = [
  {id: 1, has_result: true, resultado: '2-0', picks: {a: {signo: '1', hit: true}}},
  {id: 2, has_result: true, en_juego: true, resultado: '0-0', picks: {a: {signo: 'X', hit: null}}},
  {id: 3, has_result: true, resultado: '1-0', picks: {a: {signo: '2', hit: false}}},
  {id: 4, has_result: false, picks: {a: {signo: '-'}}}
];
const t = context.matrixTotals(rows, 'a');
assert.equal(t.hit, 1); assert.equal(t.miss, 1); assert.equal(t.live, 1); assert.equal(t.missing, 1);
const html = context.matrixTableHtml({columns: [{id: 'a', name: 'A'}, {id: 'b', name: 'B'}], rows});
for (const state of ['qm-hit', 'qm-miss', 'qm-live', 'qm-missing']) assert(html.includes(state));
assert(html.includes('class="qm-when"'));
assert(html.includes('sábado'));
assert(html.includes('data-matrix-select="first"'));
"""
    subprocess.run([node, "-e", harness, str(source)], check=True, capture_output=True, text=True)
