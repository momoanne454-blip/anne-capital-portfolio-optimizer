from __future__ import annotations

from datetime import date


def d2s(d: date | None) -> str | None:
    return None if d is None else d.isoformat()


def s2d(s: str | None) -> date | None:
    return None if s is None else date.fromisoformat(s)
