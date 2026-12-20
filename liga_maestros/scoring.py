"""Liga de Maestros - scoring helpers.

This module owns the canonical implementations. The root ``scoring.py`` shim
re-exports these symbols so existing callers do not break during the cleanup
of the repository root.
"""

import re
from functools import lru_cache


@lru_cache(maxsize=16384)
def _pleno_score_key_cached(raw):
    """Clave de pleno de un marcador ya normalizado (upper, sin espacios)."""
    # Anclado al principio, igual que el `scoreOnly` de `static/js/utils.js`.
    # Sin anclar, un marcador con prefijo ("AET 2-1") lo aceptaba el backend y lo
    # rechazaba el front: el mismo partido contaba como acierto en el ranking y
    # como fallo en la pantalla, sin que hubiera forma de saber cual era el bueno.
    match = re.match(r"([0-9M]+)-([0-9M]+)", raw)
    if not match:
        return ""

    def bucket(part):
        if part == "M":
            return "M"
        try:
            goals = int(part)
        except Exception:
            return ""
        return "M" if goals >= 3 else str(goals)

    home = bucket(match.group(1))
    away = bucket(match.group(2))
    return f"{home}-{away}" if home and away else ""


def pleno_score_key(value):
    return _pleno_score_key_cached(str(value or "").strip().upper().replace(" ", ""))


def normalize_prediction_sign(partido_id, value):
    raw = str(value or "").strip().upper().replace(" ", "")
    if not raw or raw == "-":
        return "-"
    try:
        match_id = int(partido_id)
    except Exception:
        return ""
    if match_id == 15:
        return pleno_score_key(raw)
    if match_id < 1 or match_id > 14:
        return ""
    if any(ch not in "1X2" for ch in raw):
        return ""
    chars = "".join(ch for ch in "1X2" if ch in set(raw))
    return chars if chars else ""


@lru_cache(maxsize=16384)
def _score_prediction_cached(match_id, pred, real):
    """Puntua una prediccion ya normalizada (upper/strip) contra su signo real."""
    if match_id == 15:
        home = _pleno_score_key_cached(pred.replace(" ", ""))
        away = _pleno_score_key_cached(real.replace(" ", ""))
        return 1 if home == away else 0
    return 1 if real in pred else 0


def score_prediction(partido_id, prediction, real_sign):
    pred = str(prediction or "").strip().upper()
    real = str(real_sign or "").strip().upper()
    if not pred or pred == "-" or not real or real == "-":
        return 0
    try:
        match_id = int(partido_id or 0)
    except (TypeError, ValueError):
        return 0
    return _score_prediction_cached(match_id, pred, real)
