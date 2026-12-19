"""Analyse des nombres et des dates au format français (« 7 995 », « -0,06 », « 18/12/2026 »)."""

from __future__ import annotations

import math
import re
from datetime import date, datetime

from acpo.core.errors import DataValidationError

_SPACES = re.compile(r"[\s\u00a0\u202f\u2009]")
_MONTHS_FR = {
    "janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "decembre": 12, "décembre": 12,
}


def parse_number(value: object, *, allow_empty: bool = True) -> float | None:
    """Convertit « 1 234,5 », « 1234.5 », 1234.5 ou « - » en float.

    Refuse les formats ambigus (ex. « 1.234,5 » est accepté, « 1,234,5 » non).
    """
    if value is None:
        if allow_empty:
            return None
        raise DataValidationError("Valeur numérique manquante.")
    if isinstance(value, bool):
        raise DataValidationError(f"Valeur numérique invalide : {value!r}.")
    if isinstance(value, int | float):
        f = float(value)
        if math.isnan(f):
            return None if allow_empty else _raise_missing()
        if not math.isfinite(f):
            raise DataValidationError(f"Valeur non finie : {value!r}.")
        return f
    s = _SPACES.sub("", str(value)).replace("FCFA", "").replace("%", "")
    if s in ("", "-", "—", "N/A", "n/a", "NA", "nan"):
        if allow_empty:
            return None
        raise DataValidationError("Valeur numérique manquante.")
    s = s.replace("−", "-")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):      # 1.234,5 (point = milliers)
            s = s.replace(".", "").replace(",", ".")
        else:                                 # 1,234.5 (virgule = milliers)
            s = s.replace(",", "")
    elif s.count(",") == 1:
        s = s.replace(",", ".")
    elif s.count(",") > 1:
        raise DataValidationError(f"Nombre ambigu : « {value} ».")
    try:
        f = float(s)
    except ValueError as exc:
        raise DataValidationError(f"Nombre invalide : « {value} ».") from exc
    if not math.isfinite(f):
        raise DataValidationError(f"Valeur non finie : « {value} ».")
    return f


def _raise_missing() -> float:
    raise DataValidationError("Valeur numérique manquante.")


def parse_date_value(value: object) -> date:
    """Date depuis une cellule Excel (datetime), ISO ou JJ/MM/AAAA."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip() if value is not None else ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise DataValidationError(f"Date invalide : « {value} ».")


def parse_french_long_date(text: str) -> date:
    """« Vendredi, 18 décembre, 2026 - 22:45 » → 2026-12-18."""
    m = re.search(r"(\d{1,2})\s+([a-zéû]+),?\s+(\d{4})", text.lower())
    if not m or m.group(2) not in _MONTHS_FR:
        raise DataValidationError(f"Date française non reconnue : « {text.strip()} ».")
    return date(int(m.group(3)), _MONTHS_FR[m.group(2)], int(m.group(1)))
