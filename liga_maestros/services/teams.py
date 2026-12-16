"""Teams: logos, contracts, name normalization, participant ecosystem."""

import os
import re
from functools import lru_cache

import config

from ..utils import safe_read_json


def short_ai_label(name, uid):
    labels = {
        "programa": "PROG",
        "gemini": "GEM",
        "grok": "GROK",
        "claude": "CLAU",
        "copilot": "COP",
        "chatgpt": "GPT",
    }
    canonical = canonical_contest_id(uid)
    if canonical in labels:
        return labels[canonical]
    text = re.sub(r"[^A-Z0-9]+", "", str(name or uid or "").upper())
    return text[:4] or str(uid or "")[:4].upper()


def public_contest_name(uid, users):
    names = {
        "v260_omnisciente": "PROGRAMA",
        "programa": "PROGRAMA",
        "gemini": "GEMINI",
        "grok": "GROK",
        "claude": "CLAUDE",
        "copilot": "COPILOT",
        "chatgpt": "CHATGPT",
        "chipi": "CHIPI",
        "geli": "GELI",
        "pepe": "PEPE",
        "profe": "PROFE",
        "fortu": "FORTU",
        "oraculo": "ORACULO",
        "fistro": "FISTRO",
        "manus": "Manus",
        "sesudo": "SESUDO",
        "jimmy": "JIMMY",
        "luzia": "LUZIA",
        "luna": "LUNA",
        "erniebot": "ERNIEBOT",
        "sonia": "SONIA",
        "sonia2": "SONIA2",
    }
    if uid in names:
        return names[uid]
    user_name = (users.get(uid) or "").strip()
    if user_name:
        return user_name.split()[0][:16]
    return str(uid or "").split("@")[0][:16].upper()


# Tablas de identidad de participantes. Son inmutables y se consultan miles de
# veces por peticion (el ranking de la temporada entera pasa por aqui), asi que
# viven a nivel de modulo: antes se reconstruian como literales en cada llamada
# y eso era la mayor parte del CPU de /api/liga/data.
_PROGRAMA_ALIASES = frozenset({"v260_omnisciente", "programa"})
_PENA_ALIASES = {
    "manus_j9": "manus",
    "deepseek": "chipi",
    "chipi": "chipi",
    "glm5": "geli",
    "geli_glm5": "geli",
    "geli": "geli",
    "perplexity": "pepe",
    "pepe": "pepe",
    "meta": "profe",
    "profe_llama": "profe",
    "profe": "profe",
    "mistral": "fortu",
    "fortu": "fortu",
    "qwen": "oraculo",
    "gwen": "oraculo",
    "oraculo": "oraculo",
    "ernie": "fistro",
    "ernie_ai": "fistro",
    "manus_ai": "fistro",
    "manusai": "fistro",
    "fistro": "fistro",
    "kimi": "sesudo",
    "sesudo": "sesudo",
    "luzia": "luzia",
    "jimmy": "jimmy",
}
_KNOWN_CONTEST_IDS = frozenset(
    {
        "gemini",
        "grok",
        "claude",
        "copilot",
        "chatgpt",
        "mrpurple",
        "consenso",
        "hermes",
        "jenova",
        "momo",
        "manu",
        "qwen",
        "gwen",
        "meta",
        "chema_cohere",
        "momo_molbot",
        "tecnotron",
        "consejo_ias",
        "fistro",
        "manus",
        "sesudo",
        "jimmy",
        "luzia",
        "luna",
        "erniebot",
        "falcon",
    }
)


@lru_cache(maxsize=8192)
def _canonical_contest_id_cached(value):
    """Canonico de un id ya normalizado (strip). Funcion pura; memoizada."""
    low = value.lower()
    if low in _PROGRAMA_ALIASES:
        return "programa"
    mapped = _PENA_ALIASES.get(low)
    if mapped is not None:
        return mapped
    if low in _KNOWN_CONTEST_IDS:
        return low
    # Sin alias se conserva la forma original (strip): es la clave con la que
    # se publica al usuario en ranking y predicciones.
    return value


def canonical_contest_id(uid):
    return _canonical_contest_id_cached(str(uid or "").strip())


def contest_aliases_for_uid(uid):
    canonical = canonical_contest_id(uid)
    aliases = {str(uid or "").strip(), canonical}
    if canonical == "programa":
        aliases.update({"programa", "v260_omnisciente"})
    pena_sources = {
        "chipi": {"chipi", "deepseek"},
        "geli": {"geli", "glm5", "geli_glm5"},
        "pepe": {"pepe", "perplexity"},
        "profe": {"profe", "meta", "profe_llama"},
        "fortu": {"fortu", "mistral"},
        "oraculo": {"oraculo", "qwen", "gwen"},
        "fistro": {"fistro", "ernie", "ernie_ai", "manus_ai", "manusai"},
        "manus": {"manus", "manus_j9"},
        "sesudo": {"sesudo", "kimi"},
        "jimmy": {"jimmy"},
        "luzia": {"luzia"},
    }
    aliases.update(pena_sources.get(canonical, set()))
    return sorted(alias for alias in aliases if alias)


@lru_cache(maxsize=8192)
def _prediction_source_priority_cached(low):
    """Prioridad de desempate de un id ya normalizado (strip + lower)."""
    if low == "programa":
        return 0
    if low == "v260_omnisciente":
        return 1
    return 0 if low == _canonical_contest_id_cached(low) else 1


def prediction_source_priority(uid):
    return _prediction_source_priority_cached(str(uid or "").strip().lower())


def is_scored_status(status):
    return str(status or "").strip().upper() in ("FT", "FINISHED", "TERMINADO", "AET", "PEN", "AWARDED")


def is_live_scored_status(status):
    return str(status or "").strip().upper() in (
        "LIVE",
        "IN PLAY",
        "IN_PLAY",
        "HT",
        "HALF TIME",
        "HALF TIME BREAK",
        "EN JUEGO",
        "1H",
        "2H",
        "ET",
        "P",
        "PEN LIVE",
    )


def is_ticket_closed_status(status):
    """Treat every non-scheduled state as closed, consistently across UI and saves.

    Unknown provider states fail closed: the ticket UI must not offer edits that
    the save endpoint would reject (or accept while the UI says it is locked).
    """
    normalized = str(status or "").strip().upper()
    return normalized not in {"", "NS", "SCHEDULED", "NOT STARTED"}


def signo_desde_goles(goles_local, goles_visitante):
    """1, X o 2 a partir del marcador, o None si aun no hay goles.

    Vive aqui, y no duplicado en cada consumidor, porque el signo se deriva de
    tres sitios que tienen que contar lo mismo: el payload que pinta los
    partidos, el mapa que puntua el ranking y el que puntua La Peña. Cuando cada
    uno aplica su propia regla, un collector que deja `signo_actual` en '-' con el
    marcador ya puesto hace que el front marque acierto y el ranking sume 0.
    """
    if goles_local is None or goles_visitante is None:
        return None
    local = int(goles_local)
    visitante = int(goles_visitante)
    if local > visitante:
        return "1"
    if local < visitante:
        return "2"
    return "X"


def build_participant_contract():
    seed_path = os.path.join(config.SEED_DATA_DIR, "ECOSISTEMA_PARTICIPANTES.json")
    runtime_path = os.path.join(config.DATA_DIR, "ECOSISTEMA_PARTICIPANTES.json")
    raw = safe_read_json(seed_path, {}) or safe_read_json(runtime_path, {})
    names_raw = raw.get("nombres_publicos", {}) if isinstance(raw, dict) else {}
    names = {canonical_contest_id(uid): name for uid, name in names_raw.items() if canonical_contest_id(uid)}
    hidden_ids = sorted(
        {
            canonical_contest_id(uid)
            for uid in (raw.get("ids_obsoletos", []) if isinstance(raw, dict) else [])
            if canonical_contest_id(uid)
        }
        | {"consenso", "v260_omnisciente", "consejo_ias"}
    )
    fallback_aliases = {
        "programa": "v260_omnisciente",
    }
    pena_ids = []
    for uid in raw.get("pena_aliases", []) if isinstance(raw, dict) else []:
        canonical = canonical_contest_id(uid)
        if canonical and canonical not in pena_ids:
            pena_ids.append(canonical)
    visible_ai_columns = []
    for uid in raw.get("maestros_oficiales", []) if isinstance(raw, dict) else []:
        canonical = canonical_contest_id(uid)
        if not canonical:
            continue
        if canonical in hidden_ids:
            continue
        name = names.get(canonical) or public_contest_name(canonical, {})
        visible_ai_columns.append(
            {
                "id": canonical,
                "fallback": fallback_aliases.get(canonical),
                "label": short_ai_label(name, canonical),
                "name": name,
            }
        )
    if not visible_ai_columns:
        visible_ai_columns = [
            {"id": "programa", "fallback": "v260_omnisciente", "label": "PROG", "name": "Programa"},
            {"id": "gemini", "fallback": None, "label": "GEM", "name": "Gemini"},
            {"id": "grok", "fallback": None, "label": "GROK", "name": "Grok"},
            {"id": "claude", "fallback": None, "label": "CLAU", "name": "Claude"},
            {"id": "copilot", "fallback": None, "label": "COP", "name": "Copilot"},
            {"id": "chatgpt", "fallback": None, "label": "GPT", "name": "ChatGPT"},
        ]
    return {
        "version": raw.get("version", 1) if isinstance(raw, dict) else 1,
        "names": names,
        "hidden_ids": hidden_ids,
        "pena_ids": pena_ids,
        "visible_ai_columns": visible_ai_columns,
        "roles": raw.get("roles", {}) if isinstance(raw, dict) else {},
    }
