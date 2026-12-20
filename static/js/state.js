/* ==========================================================================
   STATE — Objeto de estado global, hidratacion, draft, auth, page checks.
   Dependencias: utils.js, logos.js (logoLookupKey)
   ========================================================================== */

const state = {
    data: null,
    contest: null,
    contestJornada: "",
    jornada: new URLSearchParams(window.location.search).get("j") || "",
    user: null,
    csrfToken: "",
    my_signs: Array(15).fill("-"),
    server_signs: Array(15).fill("-"),
    draftDirty: false,
    editMode: false,
    lastUserEdit: 0,
    currentFilter: "ALL",
    contestView: "MATCHES",
    expandedMatch: null,
    q15Directo: {},
    q15DirectoJornada: "",
    selectedAwardJornada: "",
    selectedAwardMonth: "",
    selectedContestMonth: "",
    selectedContestJornada: "",
    newspaperPage: "ALL",
    newsRadar: null,
    newsRadarFetchedAt: 0,
    refreshErrorNotifiedAt: 0,
    liveSubFilter: new URLSearchParams(window.location.search).get("live") || "live",
    snake: {
        running: false,
        over: false,
        score: 0,
        best: 0,
        savedScore: 0,
        timer: null,
        dir: { x: 1, y: 0 },
        nextDir: { x: 1, y: 0 },
        dirQueue: [],
        snake: [],
        food: null,
        cards: [],
        reason: ""
    }
};

// Pagina unica: la quiniela kawaii (vista ALL) es la unica con contenido.
// Los enlaces antiguos con ?view=... (directo, boleto, ligas, juegos, quiz)
// aterrizan aqui en vez de abrir vistas retiradas, y /directo sigue
// redirigiendo para no romper los enlaces guardados.
state.currentFilter = "ALL";
state.contestView = "MATCHES";
state.newspaperPage = "ALL";
document.body.classList.toggle("newspaper-cover-active", state.contestView === "MATCHES" && state.currentFilter === "ALL");
document.body.classList.toggle("newspaper-ticket-active", state.contestView === "MATCHES" && state.currentFilter === "TICKET");

const AI_COLUMNS = [
    ["programa", "v260_omnisciente", "Programa"],
    ["gemini", null, "Gemini"],
    ["grok", null, "GROK"],
    ["claude", null, "Claude"],
    ["copilot", null, "Copilot"],
    ["chatgpt", null, "ChatGPT"]
];

const COUNCIL_STYLE_JORNADAS = new Set(["67"]);
const logoCache = new Map();
let logoAliasIndex = null;
let standingContextCache = new Map();

function isCouncilStyleJornada() {
    return COUNCIL_STYLE_JORNADAS.has(String(state.data?.jornada || state.jornada || ""));
}

function getOfficialAIColumns() {
    const columns = state.data?.participant_contract?.visible_ai_columns;
    if (!Array.isArray(columns) || !columns.length) return AI_COLUMNS;
    return columns
        .map(column => [
            String(column.id || "").trim(),
            column.fallback ? String(column.fallback).trim() : null,
            String(column.name || column.label || column.id || "").trim()
        ])
        .filter(([id, , label]) => id && label);
}

function hydrateJornadaNav() {
    const nav = qs("jornada-nav");
    if (!nav || !state.data) return;
    const jornadas = (Array.isArray(state.data.jornadas_disponibles) && state.data.jornadas_disponibles.length
        ? state.data.jornadas_disponibles
        : [state.data.jornada || state.data.max_jornada])
        .map(value => Number(value))
        .filter(value => Number.isFinite(value))
        .filter((value, index, list) => list.indexOf(value) === index)
        .sort((a, b) => b - a);
    nav.innerHTML = "";
    jornadas.forEach(jornada => {
        const opt = document.createElement("option");
        opt.value = String(jornada);
        opt.textContent = `Jornada ${jornada}`;
        opt.selected = String(jornada) === String(state.data.jornada);
        nav.appendChild(opt);
    });
}

function hydrateHero() {
    if (!state.data) return;
    const title = state.contestView !== "MATCHES"
        ? contestViewTitle(state.contestView)
        : state.currentFilter === "ALL"
            ? "Portada"
            : state.currentFilter === "TICKET"
                ? "Quiniela oficial"
                : state.currentFilter === "SNAKE_PAGE"
                    ? "Juegos"
                    : state.currentFilter === "QUIZ_PAGE"
                        ? "Quiz"
                : state.currentFilter === "NEWS_PAGE"
                    ? "Última hora"
                : state.currentFilter === "LIVE"
                    ? "Partidos en directo"
                        : state.currentFilter === "STANDINGS_FULL"
                            ? "Clasificaciones"
                            : state.currentFilter === "STANDINGS_PRIMERA"
                                ? "Clasificacion Primera"
                                : state.currentFilter === "STANDINGS_SEGUNDA"
                                    ? "Clasificacion Segunda"
                                    : state.currentFilter;
    const arenaTitle = qs("arena-title");
    const arenaKicker = qs("arena-kicker");
    const topbarTitle = qs("topbar-title");
    const topbarKicker = qs("topbar-kicker");
    if (arenaTitle) arenaTitle.textContent = title;
    if (arenaKicker) arenaKicker.textContent = `Jornada ${state.data.jornada}`;
    if (document.body.classList.contains("newspaper-ui")) {
        if (topbarKicker) topbarKicker.textContent = currentMainView() === "ALL" ? `Jornada ${state.data.jornada} · La Peña vs Maestros IA` : `Jornada ${state.data.jornada} - La Peña vs Maestros IA`;
        if (topbarTitle) topbarTitle.textContent = currentMainView() === "ALL" ? "Liga de Maestros" : title;
    } else {
        if (topbarTitle) topbarTitle.textContent = title;
        if (topbarKicker) topbarKicker.textContent = `Jornada ${state.data.jornada}`;
    }
    const save = qs("save-quiniela-btn");
    if (save) {
        const isLivePage = state.currentFilter === "LIVE";
        const canSave = Boolean(state.user) && String(state.data.jornada) === String(state.data.max_jornada) && !state.data.is_locked && !isLivePage;
        const hasSaved = hasSavedTicket();
        save.hidden = !state.user || isLivePage;
        save.disabled = !canSave;
        if (!canSave) {
            save.textContent = "Cerrada";
        } else if (hasSaved && !state.editMode && !state.draftDirty) {
            save.textContent = "Editar quiniela";
        } else {
            save.textContent = hasSaved ? "Guardar cambios" : "Guardar quiniela";
        }
        if (!canSave) {
            save.hidden = true;
            save.textContent = "Guardar quiniela";
        }
    }
    const share = qs("share-ticket-btn");
    if (share) {
        const isLivePage = state.currentFilter === "LIVE";
        share.hidden = !state.user || isLivePage;
        share.disabled = !state.data.partidos.length;
    }
    updatePicksProgress();
    updateHeroStrip();
}

function contestViewTitle(value) {
    return {
        CONTEST_PROFILE: "Mi perfil",
        CONTEST_GENERAL: "La Peña general",
        CONTEST_MONTHLY: "La Peña mensual",
        CONTEST_JORNADA: "La Peña jornada",
        CONTEST_HISTORY: "Histórico",
        CONTEST_AWARDS: "Galardones"
    }[value] || "La Peña";
}

function getAllLeagueMatches() {
    return state.data?.all_league_matches || [];
}

function isSpanishTrackedCompetition(match) {
    const comp = competitionLabel(match);
    return comp === "LA LIGA"
        || comp === "SEGUNDA DIVISION"
        || comp.includes("LIGA F")
        || (comp.includes("PRIMERA DIVISI") && comp.includes("FEMEN"));
}

function getTodayLeagueMatches() {
    const today = state.data?.today_madrid || "";
    return getAllLeagueMatches().filter(m => {
        const d = String(m.added || m.fecha_raw || "").slice(0, 10);
        return d === today && isSpanishTrackedCompetition(m);
    });
}

function getAllTodayLeagueMatches() {
    const today = state.data?.today_madrid || "";
    return getAllLeagueMatches().filter(m => {
        const d = String(m.added || m.fecha_raw || "").slice(0, 10);
        return d === today;
    });
}

function getLeagueMatchesWindow() {
    const today = state.data?.today_madrid || "";
    return getAllLeagueMatches()
        .filter(m => {
            const d = String(m.added || m.fecha_raw || "").slice(0, 10);
            return d >= today;
        })
        .sort((a, b) => {
            const da = String(a.added || a.fecha_raw || "");
            const db = String(b.added || b.fecha_raw || "");
            return da.localeCompare(db);
        });
}

function getBrowsableLeagueMatches() {
    const blockedTokens = [
        "FRIENDL",
        "UEFA",
        "CHAMPIONS",
        "EUROPA LEAGUE",
        "CONFERENCE LEAGUE",
        "SUPER CUP",
        "SUPERCUP"
    ];
    return getAllLeagueMatches().filter(match => {
        const competition = competitionLabel(match);
        return !blockedTokens.some(token => competition.includes(token));
    });
}

function isLiveMatch(match) {
    const status = String(match.status || "").toUpperCase();
    if (isImplicitlyFinished(match) || isExpiredLiveMatch(match)) return false;
    return status.includes("LIVE") || status === "IN PLAY" || status === "HT" || status === "EN JUEGO";
}

/* Un mismo partido llega por dos caminos (la fila de la quiniela y su copia en
   el panel de las ligas) con ids distintos ("3" vs "quiniela-1-3"), asi que la
   dedup se hace por pareja de equipos: por id el mismo partido salia dos veces
   en DIRECTO. */
function dedupeMatchesByPair(matches) {
    const matchesById = new Map();
    (matches || []).forEach(match => {
        const home = normalizeName(match.local || match.home_name || match.home?.name || "");
        const away = normalizeName(match.visitante || match.away_name || match.away?.name || "");
        const key = (home && away)
            ? `${home}|${away}`
            : String(match.fixture_id || match.id || "");
        if (!key) return;
        // Si ya existe y el nuevo es más fresco (tiene gol o minuto), sobrescribe
        if (!matchesById.has(key)) {
            matchesById.set(key, match);
        } else {
            const prev = matchesById.get(key);
            // prioriza el que tenga marcador o minuto más reciente
            if ((match.marcador || match.score) && !(prev.marcador || prev.score)) {
                matchesById.set(key, match);
            }
        }
    });
    return [...matchesById.values()];
}

function getLiveLeagueMatches() {
    const serverLive = state.data?.live_matches;
    /* El servidor ya decidio QUE partidos estan en juego: lo hace con los datos
       del proveedor y con el reloj de Madrid, aplicando las reglas de cierre
       (directo imposible, congelado o sin noticias). El navegador no debe
       volver a decidirlo con su propio reloj: en Canarias, con el movil en UTC
       o de viaje, ese segundo filtro leia el saque mas tarde y daba el partido
       por caducado justo cuando empezaba, vaciando el DIRECTO entero mientras
       el Celta estaba en juego. Aqui solo se descarta lo que el propio
       servidor ya marcaria como terminado. */
    if (serverLive && serverLive.length > 0) {
        return dedupeMatchesByPair(
            serverLive.filter(match => !isFinishedStatus(String(match.status || "")))
        );
    }
    /* Sin lista del servidor (payload viejo o sin panel) se deriva en cliente
       con el mismo criterio, ahora con los horarios leidos en hora de Madrid. */
    const source = [...(state.data?.partidos || []), ...getAllLeagueMatches()];
    return dedupeMatchesByPair(source.filter(m => {
        const status = String(m.status || "").toUpperCase();
        if (isLiveStatus(status)) {
            // SUSPENDED que lleva más de 60 min no se muestra como live
            if (status === "SUSPENDED") {
                const ts = parseMatchTimestamp(m);
                if (ts && Date.now() - ts > 60 * 60 * 1000) return false;
            }
            // Regla única de caducidad (isExpiredLiveMatch): además de la edad
            // máxima descarta el directo imposible (aún no ha empezado) y el
            // congelado (minuto por delante del tiempo real transcurrido).
            return !isExpiredLiveMatch(m);
        }
        return isLiveMatch(m);
    }));
}

function hasLiveLeagueMatches() {
    return getLiveLeagueMatches().length > 0;
}

/* Casilla de la quiniela (1..15) que corresponde a un partido, o 0 si el
   partido no esta en el boleto. Se usa para marcar y ordenar el directo. */
function quinielaSlotForMatch(match) {
    if (!match) return 0;
    const pair = matchPairKey(match);
    const partidos = Array.isArray(state?.data?.partidos) ? state.data.partidos : [];
    const found = partidos.find(partido => {
        if (!partido) return false;
        if (match.id != null && String(partido.id ?? "") === String(match.id)) return true;
        return pair && pair !== "-" && matchPairKey(partido) === pair;
    });
    if (!found) return 0;
    const id = Number(found.id);
    return Number.isFinite(id) && id >= 1 && id <= 15 ? id : 0;
}

/* TODOS los directos en una sola lista: los que ya decide el servidor
   (`live_matches`, las 5 ligas) mas las casillas que la quiniela marca en
   juego, sin duplicar la misma pareja de equipos. Ordenados por casilla; los
   partidos de fuera del boleto van al final. */
function getAllLiveMatches() {
    const source = [
        ...getLiveLeagueMatches(),
        ...(Array.isArray(state?.data?.partidos) ? state.data.partidos : []),
    ];
    const seen = new Set();
    const rows = [];
    source.forEach(match => {
        if (!match) return;
        if (!isMatchLiveNow(match)) return;
        const pair = matchPairKey(match);
        if (!pair || pair === "-" || seen.has(pair)) return;
        seen.add(pair);
        rows.push(match);
    });
    return rows.sort((a, b) => {
        const slotA = quinielaSlotForMatch(a) || 99;
        const slotB = quinielaSlotForMatch(b) || 99;
        if (slotA !== slotB) return slotA - slotB;
        return matchPairKey(a).localeCompare(matchPairKey(b));
    });
}

/* ---------- plegado del panel de directos ---------- */
/* Con jornada en curso el panel se abre; sin jornada (un miercoles con solo
   Premier, o la temporada parada) se queda plegado para no tapar la quiniela.
   Si el usuario lo abre o lo cierra a mano, esa eleccion manda y se recuerda. */
const LIVE_PANEL_STORAGE_KEY = "lm-live-panel";

function livePanelRememberedOpen() {
    try {
        if (typeof localStorage === "undefined") return null;
        const value = localStorage.getItem(LIVE_PANEL_STORAGE_KEY);
        if (value === "open") return true;
        if (value === "closed") return false;
    } catch (error) {
        // Modo privado o almacenamiento bloqueado: se usa el valor por defecto.
    }
    return null;
}

function livePanelOpenByDefault() {
    const jornadaOpen = typeof isJornadaWindowOpen === "function" && isJornadaWindowOpen();
    const quinielaLive = getAllLiveMatches().some(match => quinielaSlotForMatch(match) > 0);
    return Boolean(jornadaOpen || quinielaLive);
}

function livePanelShouldOpen() {
    const remembered = livePanelRememberedOpen();
    return remembered === null ? livePanelOpenByDefault() : remembered;
}

function rememberLivePanelOpen(open) {
    try {
        if (typeof localStorage === "undefined") return;
        localStorage.setItem(LIVE_PANEL_STORAGE_KEY, open ? "open" : "closed");
    } catch (error) {
        // Sin persistencia el panel sigue funcionando: solo olvida la eleccion.
    }
}

function getNextLeagueMatch() {
    const officialNext = (state.data?.partidos || [])
        .filter(m => isUpcomingScheduledMatch(m))
        .sort((a, b) => parseMatchTimestamp(a) - parseMatchTimestamp(b))[0];
    if (officialNext) return officialNext;
    return getAllLeagueMatches()
        .filter(m => isUpcomingScheduledMatch(m))
        .filter(m => competitionLabel(m) !== "FRIENDLIES")
        .sort((a, b) => parseMatchTimestamp(a) - parseMatchTimestamp(b))[0] || null;
}

function hasSavedTicket() {
    // Señal del servidor (payload de /api/liga/data): aunque la hidratación de
    // predicciones no encuentre la clave del usuario, sabemos que guardó.
    if (state.data?.ticket_guardado) return true;
    return state.server_signs.some(sign => sign && sign !== "-");
}

function draftKey() {
    const owner = state.user?.id || "anon";
    const jornada = state.data?.jornada || state.jornada || "actual";
    return `liga_maestros_borrador_${owner}_${jornada}`;
}

function updatePicksProgress() {
    const done = state.my_signs.filter(sign => String(sign || "-").trim() !== "-").length;
    const total = 15;
    const percent = `${(done / total) * 100}%`;
    const doneNode = qs("picks-done");
    const captionNode = qs("picks-caption");
    const barNode = qs("picks-progress-bar");
    const wrap = qs("picks-progress-wrap");
    const ticketDone = qs("ticket-picks-done");
    const ticketBar = qs("ticket-picks-bar");
    if (doneNode) doneNode.textContent = `${done}/${total}`;
    if (barNode) barNode.style.width = percent;
    if (wrap) {
        wrap.hidden = currentMainView() !== "TICKET";
        wrap.classList.toggle("is-complete", done === total);
    }
    if (ticketDone) ticketDone.textContent = `${done}/${total}`;
    if (ticketBar) ticketBar.style.width = percent;
    if (captionNode) {
        captionNode.textContent = done === 0
            ? "Todavia no has marcado ningun partido."
            : done === total
                ? "Quiniela completa. Ya puedes guardarla."
                : `Te faltan ${total - done} partido${total - done === 1 ? "" : "s"} por cerrar.`;
    }
}

function updateHeroStrip() {
    const picksNode = qs("hero-picks");
    const nextNode = qs("hero-next");
    const alertNode = qs("hero-alert");
    const done = state.my_signs.filter(sign => String(sign || "-").trim() !== "-").length;
    if (picksNode) picksNode.textContent = `${done}/15`;

    const partidos = state.data?.partidos || [];
    const nextMatch = partidos.find(match => isScheduledStatus(match.status));
    if (nextNode) {
        nextNode.textContent = nextMatch
            ? `${getShortName(nextMatch.local)} ${formatKickoffShort(nextMatch.fecha_raw, nextMatch.hora)}`
            : "Jornada en juego";
    }

    if (!alertNode) return;
    const liveCount = partidos.filter(match => isLiveStatus(match.status)).length;
    if (liveCount > 0) {
        alertNode.textContent = `${liveCount} en directo`;
        return;
    }
    const openMatch = findMostOpenMatch();
    if (openMatch) {
        alertNode.textContent = `${getShortName(openMatch.local)} abierto`;
        return;
    }
    alertNode.textContent = done === 15 ? "Quiniela lista" : "Marca tu quiniela";
}

// Antiguedad maxima de un borrador que se restaura sin preguntar. Por encima de
// esto la copia local casi seguro esta obsoleta (el boleto se guardo en otro
// dispositivo, o el usuario firmo otra vez y esta pestana quedo con el draft
// viejo pegado) y pisar el boleto del servidor con el pierde el trabajo de verdad.
const DRAFT_MAX_AGE_MS = 24 * 60 * 60 * 1000;

function readDraft() {
    try {
        const raw = window.localStorage.getItem(draftKey());
        if (!raw) return null;
        const draft = JSON.parse(raw);
        if (!Array.isArray(draft.signos) || draft.signos.length !== 15) return null;
        const updatedAt = Date.parse(draft.updated_at || "");
        if (Number.isFinite(updatedAt) && Date.now() - updatedAt > DRAFT_MAX_AGE_MS) {
            window.localStorage.removeItem(draftKey());
            return null;
        }
        return draft.signos;
    } catch {
        return null;
    }
}

function persistDraft() {
    if (!state.data) return;
    try {
        window.localStorage.setItem(draftKey(), JSON.stringify({
            jornada: state.data.jornada,
            signos: state.my_signs,
            updated_at: new Date().toISOString()
        }));
    } catch (error) {
        // Perder el borrador es perdida de trabajo del usuario, asi que deja
        // rastro. No se avisa con un toast porque en modo privado de Safari o con
        // la cuota llena fallaria en cada tecla y molestaria mas de lo que informa.
        console.warn("[state] No se pudo guardar el borrador localmente:", error);
    }
}

function clearDraft() {
    try {
        window.localStorage.removeItem(draftKey());
    } catch {
        // Solo no se pudo limpiar una copia local; el estado en memoria ya vale.
    }
    state.draftDirty = false;
}

function hydrateUserSigns({ preserveLocalTicket = false } = {}) {
    const serverSigns = Array(15).fill("-");
    if (state.user && state.data?.predicciones_actuales?.[state.user.id]?.signos) {
        state.data.predicciones_actuales[state.user.id].signos.forEach((sign, idx) => {
            serverSigns[idx] = sign || "-";
        });
    }
    state.server_signs = serverSigns;
    if (preserveLocalTicket) {
        state.my_signs = Array.isArray(state.my_signs) && state.my_signs.length ? state.my_signs : serverSigns;
        state.draftDirty = !sameSigns(state.my_signs, serverSigns);
        return;
    }
    const draft = readDraft();
    const servidorCompleto = state.server_signs.every(sign => sign && sign !== "-");
    if (draft && servidorCompleto && !sameSigns(draft, serverSigns)) {
        // El servidor tiene un boleto completo y el borrador local es distinto:
        // el servidor es la verdad guardada, el local es una copia vieja. Antes
        // ganaba el local (`draft || serverSigns`), y el efecto era doble: el
        // boleto aparecia como "cambios sin guardar" y el primer clic sobre un
        // signo reenviaba el borrador, machacando el boleto real. Se aparta a una
        // clave aparte en vez de tirarlo, por si el usuario lo queria.
        console.warn(
            "[state] Se ignora un borrador local mas antiguo que el boleto del servidor",
            { servidor: serverSigns, borrador: draft }
        );
        try {
            window.localStorage.setItem(
                `liga_maestros_borrador_descartado_${draftKey()}`,
                JSON.stringify({ signos: draft, updated_at: new Date().toISOString() })
            );
        } catch {
            // Sin sitio para apartarlo: el boleto del servidor sigue siendo el
            // que se muestra, que es lo importante.
        }
        window.localStorage.removeItem(draftKey());
        state.my_signs = serverSigns;
        state.draftDirty = false;
    } else {
        state.my_signs = draft || serverSigns;
        state.draftDirty = Boolean(draft && !sameSigns(draft, serverSigns));
    }
    if (!state.draftDirty && hasSavedTicket()) state.editMode = false;
}

function updateAuthUI() {
    const navAuth = qs("user-profile-nav");
    if (!state.user) {
        if (navAuth) navAuth.innerHTML = state.data.auth_enabled === false
            ? `<span class="login-btn topbar-login-btn is-disabled" title="Google OAuth pendiente de configurar">Acceso no disponible</span>`
            : `<a class="login-btn topbar-login-btn" href="/login/google">Entrar</a>`;
        return;
    }
    const stats = state.data?.ranking_maestros?.[state.user.id] || { total: 0, jornada: 0 };
    const profile = state.contest?.profile || {};
    const points = Number(stats.total ?? profile.hits ?? 0);
    const rank = profile.position ?? getUserRankingPosition();
    const rankText = rank ? `#${rank}` : "-";
    const firstName = String(state.user.name || "Maestro").split(" ")[0];
    if (navAuth) navAuth.innerHTML = `
        <div class="topbar-user-summary" title="${escapeHtml(`${stats.jornada || 0} aciertos en la jornada actual`)}">
            <button class="topbar-user-name profile-link" type="button" data-open-profile>${escapeHtml(firstName)}</button>
            <span class="topbar-user-score topbar-user-points"><b>${points}</b> pts</span>
            <span class="topbar-user-score topbar-user-rank"><b>${escapeHtml(rankText)}</b> ranking</span>
            <button class="topbar-mini-link" type="button" data-open-profile>Perfil</button>
        </div>
        <a class="logout-link compact-logout" href="/logout">Salir</a>`;
}

function getUserRankingPosition() {
    if (!state.user) return null;
    const uid = String(state.user.id);
    const ranking = state.data.ranking_maestros || {};
    const rows = Object.entries(ranking)
        .map(([id, stats]) => ({
            id,
            total: Number(stats.total || 0),
            jornada: Number(stats.jornada || 0)
        }))
        .sort((a, b) => b.total - a.total || b.jornada - a.jornada || a.id.localeCompare(b.id));
    const idx = rows.findIndex(row => String(row.id) === uid);
    if (idx >= 0) return idx + 1;
    const contestRow = (state.contest?.general || []).find(row => String(row.id) === uid || row.is_user);
    return contestRow?.pos || null;
}

function isTicketPage() {
    return state.contestView === "MATCHES" && state.currentFilter === "TICKET";
}

function isCoverPage() {
    return state.contestView === "MATCHES" && state.currentFilter === "ALL";
}

function isProfilePage() {
    return state.contestView === "CONTEST_PROFILE";
}

function isStandingsPage() {
    return state.contestView === "MATCHES" && String(state.currentFilter || "").startsWith("STANDINGS_");
}

function isSnakePage() {
    return state.contestView === "MATCHES" && state.currentFilter === "SNAKE_PAGE";
}

function isQuizPage() {
    return state.contestView === "MATCHES" && state.currentFilter === "QUIZ_PAGE";
}

function isNewsPage() {
    return state.contestView === "MATCHES" && state.currentFilter === "NEWS_PAGE";
}

function isContestPage() {
    return state.contestView !== "MATCHES";
}

function isLiveOrLeaguePage() {
    return state.contestView === "MATCHES" && (
        state.currentFilter === "LIVE" ||
        (state.currentFilter && !["ALL", "TICKET", "SNAKE_PAGE", "QUIZ_PAGE", "NEWS_PAGE"].includes(state.currentFilter) && !String(state.currentFilter).startsWith("STANDINGS_"))
    );
}
