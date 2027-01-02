/* Vista de comparación del boleto. Los aciertos proceden del servidor. */
const quinielaMatrixView = { first: "", second: "", mode: "pair" };

function matrixColumns(payload) {
    return simpleViewColumns(payload);
}

function matrixSelection(columns) {
    const ids = columns.map(col => col.id);
    const mine = columns.find(col => col.es_mia);
    if (!ids.includes(quinielaMatrixView.first)) quinielaMatrixView.first = mine?.id || ids[0] || "";
    if (!ids.includes(quinielaMatrixView.second) || quinielaMatrixView.second === quinielaMatrixView.first) {
        quinielaMatrixView.second = ids.find(id => id !== quinielaMatrixView.first) || "";
    }
    return [quinielaMatrixView.first, quinielaMatrixView.second];
}

function matrixColumnName(col) {
    return col.es_mia ? (col.name || "Tú") + " · Tú" : (col.name || col.id);
}

function matrixTotals(rows, id) {
    const totals = { hit: 0, miss: 0, live: 0, pending: 0, missing: 0 };
    rows.filter(row => !row.is_pleno).forEach(row => {
        const pick = row.picks?.[id];
        if (!pick?.signo || pick.signo === "-") totals.missing++;
        else if (row.en_juego) totals.live++;
        else if (!row.has_result || pick.hit == null) totals.pending++;
        else if (pick.hit === true) totals.hit++;
        else if (pick.hit === false) totals.miss++;
    });
    return totals;
}

function matrixStatus(row, pick) {
    if (!pick?.signo || pick.signo === "-") return "missing";
    if (row.en_juego) return "live";
    if (!row.has_result || pick.hit == null) return "pending";
    return pick.hit === true ? "hit" : "miss";
}

function matrixLabel(status, pick, row) {
    const labels = { hit: "Acierto", miss: "Fallo", live: "En juego", pending: "Pendiente", missing: "Sin pronóstico" };
    return labels[status] + (status === "missing" ? "" : ": " + pick.signo) +
        (row.has_result ? ", resultado " + simpleViewResultText(row) : "");
}

function matrixCellHtml(col, row, selected) {
    const id = escapeHtml(col.id);
    const attrs = ' data-matrix-column="' + id + '" data-matrix-pair="' + (selected.includes(col.id) ? "yes" : "no") + '"';
    if (col.es_mia && kawaiiPuedeEditarLinea()) {
        return kawaiiCeldaEditable(col, row).replace("<td ", "<td" + attrs + " ");
    }
    const pick = row.picks?.[col.id];
    const status = matrixStatus(row, pick);
    const marks = { hit: "✓", miss: "×", live: "●", pending: "·", missing: "—" };
    const label = matrixLabel(status, pick || {}, row);
    const sign = status === "missing" ? "—" : pick.signo;
    return '<td class="qm-cell"' + attrs + '><span class="qm-pick qm-' + status +
        '" aria-label="' + escapeHtml(label) + '"><i aria-hidden="true">' + marks[status] +
        '</i><b>' + escapeHtml(sign) + '</b></span></td>';
}

function matrixControlsHtml(columns, selected) {
    const options = value => columns.map(col => '<option value="' + escapeHtml(col.id) + '"' +
        (col.id === value ? " selected" : "") + '>' + escapeHtml(matrixColumnName(col)) + '</option>').join("");
    return '<div class="qm-controls">' +
        '<label>Comparar <select data-matrix-select="first" aria-label="Primer participante">' + options(selected[0]) + '</select></label>' +
        '<label>con <select data-matrix-select="second" aria-label="Segundo participante">' + options(selected[1]) + '</select></label>' +
        '<button type="button" data-matrix-mode aria-pressed="' + (quinielaMatrixView.mode === "all") + '">' +
        (quinielaMatrixView.mode === "all" ? "Ver dos" : "Ver todos") + '</button></div>';
}

/* Fecha y hora junto a cada partido, en corto («sáb 02/01 14:00») para que
   quepa en la fila compacta de pantallas anchas; el texto entero va en el
   title y en el detalle del partido. Sin horario verificado, raya. */
function matrixWhenText(row) {
    const dias = {
        lunes: "lun", martes: "mar", miércoles: "mié", miercoles: "mié",
        jueves: "jue", viernes: "vie", sábado: "sáb", sabado: "sáb", domingo: "dom",
    };
    return String(simpleViewWhenText(row) || "").replace(
        /^(lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo)\b/,
        dia => dias[dia] || dia,
    );
}

function matrixTableHtml(payload) {
    const columns = matrixColumns(payload);
    const rows = simpleViewRows(payload);
    const selected = matrixSelection(columns);
    const head = columns.map(col => {
        const t = matrixTotals(rows, col.id);
        const attrs = ' data-matrix-column="' + escapeHtml(col.id) + '" data-matrix-pair="' +
            (selected.includes(col.id) ? "yes" : "no") + '"';
        const title = t.hit + " aciertos, " + t.miss + " fallos, " + t.live + " en juego, " + t.pending + " pendientes, " + t.missing + " sin pronóstico";
        return '<th scope="col" class="qm-column' + (col.es_mia ? " qm-mine" : "") + '"' + attrs + '>' +
            '<span>' + escapeHtml(matrixColumnName(col)) + '</span><small title="' + escapeHtml(title) + '">' +
            '<b class="qm-hit-text">✓ ' + t.hit + '</b> <b class="qm-miss-text">× ' + t.miss + '</b></small></th>';
    }).join("");
    const rowHtml = row => {
        const live = row.en_juego && row.has_result;
        return '<tr class="qm-row' + (row.is_pleno ? " qm-pleno" : "") + '" data-id="' + escapeHtml(row.id) + '">' +
            '<th scope="row" class="qm-match"><button type="button" data-matrix-detail="' + escapeHtml(row.id) + '">' +
            '<span class="qm-index">' + (row.is_pleno ? "P15" : escapeHtml(row.id)) + '</span><span class="qm-teams"><b>' +
            escapeHtml(row.local) + ' – ' + escapeHtml(row.visitante) + '</b>' +
            '<small class="qm-when" title="' + escapeHtml(simpleViewWhenText(row)) + '">' +
            escapeHtml(matrixWhenText(row)) + '</small></span></button></th>' +
            '<td class="qm-result' + (live ? " qm-result-live" : "") + '"><b>' +
            escapeHtml(row.has_result ? row.resultado || "—" : "—") + '</b><small>' +
            (live ? escapeHtml(row.minuto ? row.minuto + " · En juego" : "En juego") : row.has_result ? "Final" : "Pendiente") +
            '</small></td>' + columns.map(col => matrixCellHtml(col, row, selected)).join("") + '</tr>';
    };
    const normal = rows.filter(row => !row.is_pleno).slice(0, 14);
    const pleno = rows.find(row => row.is_pleno);
    return '<div class="qm-container" data-matrix-view="' + quinielaMatrixView.mode + '">' +
        matrixControlsHtml(columns, selected) +
        '<div class="qm-scroll" role="region" aria-label="Matriz de pronósticos" tabindex="0">' +
        '<table class="qm-table"><thead><tr><th scope="col" class="qm-match">Partido</th>' +
        '<th scope="col" class="qm-result">Real</th>' + head + '</tr></thead><tbody>' +
        normal.map(rowHtml).join("") + '</tbody>' +
        (pleno ? '<tbody><tr class="qm-pleno-label"><th colspan="' + (columns.length + 2) +
        '">Pleno al 15 · goles exactos</th></tr>' + rowHtml(pleno) + '</tbody>' : "") +
        '</table></div></div>';
}

function matrixUpdateControls(container) {
    const view = container?.matches(".qm-container") ? container : container?.querySelector(".qm-container");
    if (!view) return;
    view.dataset.matrixView = quinielaMatrixView.mode;
    view.querySelectorAll("[data-matrix-column]").forEach(cell => {
        cell.dataset.matrixPair = [quinielaMatrixView.first, quinielaMatrixView.second].includes(cell.dataset.matrixColumn) ? "yes" : "no";
    });
    view.querySelectorAll("[data-matrix-select]").forEach(select => {
        select.value = quinielaMatrixView[select.dataset.matrixSelect];
    });
    const toggle = view.querySelector("[data-matrix-mode]");
    if (toggle) {
        toggle.textContent = quinielaMatrixView.mode === "all" ? "Ver dos" : "Ver todos";
        toggle.setAttribute("aria-pressed", String(quinielaMatrixView.mode === "all"));
    }
}

function matrixTicketDate(value) {
    const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
    return match ? match[3] + "/" + match[2] + "/" + match[1] + " " + match[4] + ":" + match[5] : String(value || "");
}

function matrixOpenDetail(id, trigger) {
    const payload = simpleViewPayload();
    const row = simpleViewRows(payload).find(item => String(item.id) === String(id));
    if (!row) return;
    const dialog = document.createElement("dialog");
    dialog.className = "qm-dialog";
    dialog.setAttribute("aria-label", "Detalle del partido");
    const items = matrixColumns(payload).map(col => {
        const pick = row.picks?.[col.id];
        const status = matrixStatus(row, pick);
        return '<li><span>' + escapeHtml(matrixColumnName(col)) + '</span><span class="qm-pick qm-' + status +
            '">' + escapeHtml(status === "missing" ? "—" : pick.signo) + ' · ' +
            escapeHtml({ hit: "Acierto", miss: "Fallo", live: "En juego", pending: "Pendiente", missing: "Sin pronóstico" }[status]) + '</span></li>';
    }).join("");
    dialog.innerHTML = '<button type="button" class="qm-close" aria-label="Cerrar">×</button><h2>' +
        escapeHtml(row.local + " – " + row.visitante) + '</h2><p>' +
        escapeHtml(simpleViewWhenText(row)) + ' · ' + escapeHtml(simpleViewResultText(row)) +
        (row.en_juego ? " · En juego" : "") + '</p><ul>' + items + '</ul>';
    document.body.appendChild(dialog);
    dialog.querySelector(".qm-close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => { dialog.remove(); if (trigger.isConnected) trigger.focus({ preventScroll: true }); }, { once: true });
    dialog.showModal();
}

document.addEventListener?.("change", event => {
    const select = event.target.closest?.("[data-matrix-select]");
    if (!select) return;
    const key = select.dataset.matrixSelect;
    const other = key === "first" ? "second" : "first";
    if (select.value === quinielaMatrixView[other]) quinielaMatrixView[other] = quinielaMatrixView[key];
    quinielaMatrixView[key] = select.value;
    matrixUpdateControls(select.closest(".qm-container"));
});
document.addEventListener?.("click", event => {
    const panel = event.target.closest?.("[data-matrix-panel]");
    if (panel) {
        if (panel.dataset.matrixPanel === "live") matrixFocusLive();
        else matrixOpenPanel(panel.dataset.matrixPanel, panel);
        return;
    }
    const detail = event.target.closest?.("[data-matrix-detail]");
    if (detail) { matrixOpenDetail(detail.dataset.matrixDetail, detail); return; }
    const toggle = event.target.closest?.("[data-matrix-mode]");
    if (!toggle) return;
    quinielaMatrixView.mode = quinielaMatrixView.mode === "all" ? "pair" : "all";
    matrixUpdateControls(toggle.closest(".qm-container"));
});

function matrixStatusHtml(jornada, payload) {
    const rows = simpleViewRows(payload);
    const final = rows.filter(row => row.has_result && !row.en_juego).length;
    const live = rows.filter(row => row.has_result && row.en_juego).length;
    const pending = rows.filter(row => !row.has_result).length;
    const ticket = payload?.boleto || {};
    const close = ticket.cierre;
    const ticketLabel = [ticket.nombre, ticket.concurso].filter(Boolean).map(escapeHtml).join(" · ");
    const ticketInfo = [ticketLabel, close ? 'Cierre SELAE: ' + escapeHtml(matrixTicketDate(close)) +
        (ticket.cierre_estimado ? ' (estimado)' : '') : ''].filter(Boolean).join(' · ');
    return '<div class="qm-status"><div class="qm-heading"><h1>Resultados · Jornada ' + escapeHtml(jornada) +
        '</h1><p>' + final + ' definitivos · ' + live + ' en juego · ' + pending + ' pendientes' +
        (ticketInfo ? ' <span class="qm-ticket-meta"> · ' + ticketInfo + '</span>' : '') +
        '</p></div><div class="qm-tools"><button type="button" data-matrix-panel="rank">Clasificación</button>' +
        '<button type="button" data-matrix-panel="live">Directo</button></div>' +
        '<div class="qm-legend"><span><b class="qm-hit-text">✓</b>Acierto</span>' +
        '<span><b class="qm-miss-text">×</b>Fallo</span><span><b class="qm-live-text">●</b>En juego</span>' +
        '<span>· Pendiente</span><span>— Sin pronóstico</span></div></div>';
}

function matrixOpenPanel(kind, trigger) {
    const dialog = document.createElement("dialog");
    dialog.className = "qm-dialog";
    dialog.setAttribute("aria-label", kind === "rank" ? "Clasificación" : "Directo");
    const content = kind === "rank"
        ? '<h2>Clasificación</h2>' + kawaiiRankingListHtml() + kawaiiStatsHtml()
        : '<h2>Partidos en directo</h2>' + kawaiiLiveAsideHtml();
    dialog.innerHTML = '<button type="button" class="qm-close" aria-label="Cerrar">×</button>' + content;
    document.body.appendChild(dialog);
    dialog.querySelector(".qm-close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => { dialog.remove(); if (trigger.isConnected) trigger.focus({ preventScroll: true }); }, { once: true });
    dialog.showModal();
}

function matrixLivePanelHtml() {
    const matches = kawaiiLiveMatches();
    const items = matches.map(match => {
        const home = _matchSideName(match, "home") || "—";
        const away = _matchSideName(match, "away") || "—";
        const score = _liveScoreText(match) || "—";
        const minute = _liveMinuteLabel(match) || "En juego";
        const slot = kawaiiQuinielaSlot(match);
        const competition = _liveCompLabel(match);
        return '<li><div class="qm-live-teams"><b>' + escapeHtml(home) + '</b><b>' + escapeHtml(away) +
            '</b></div><strong class="qm-live-score">' + escapeHtml(String(score)) +
            '</strong><small class="qm-live-meta">' + escapeHtml(String(minute)) +
            (slot ? ' · Casilla ' + slot : '') + (competition ? ' · ' + escapeHtml(competition) : '') + '</small></li>';
    }).join("");
    return '<details id="qm-live" class="qm-side-card qm-live-panel" open>' +
        '<summary><span><i class="qm-live-dot' + (matches.length ? ' is-active' : '') + '" aria-hidden="true"></i>Directo</span>' +
        '<b>' + matches.length + ' en juego</b></summary>' +
        (matches.length ? '<ul class="qm-live-list">' + items + '</ul>' : '<p class="qm-side-empty">Sin partidos en juego.</p>') +
        '</details>';
}

function matrixRankingPanelHtml() {
    const rows = coverRankingRows();
    const items = rows.slice(0, 6).map((row, index) => '<li><span class="qm-rank-position">' + (index + 1) +
        '</span><b>' + escapeHtml(row.name) + '</b><strong>' + row.total + '</strong></li>').join("");
    return '<section class="qm-side-card qm-rank-panel" aria-label="Clasificación">' +
        '<h2>Clasificación <small>Pts.</small></h2>' +
        (items ? '<ol>' + items + '</ol>' : '<p class="qm-side-empty">Aún no hay boletos enviados.</p>') +
        '<button type="button" data-matrix-panel="rank">Ver clasificación completa</button></section>';
}

function matrixFocusLive() {
    const panel = document.getElementById("qm-live");
    if (!panel) return;
    panel.open = true;
    panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
    panel.querySelector("summary")?.focus({ preventScroll: true });
}




