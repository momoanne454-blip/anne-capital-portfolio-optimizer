"""Indicateurs de liquidité par titre lus dans la base (valeur échangée, taux d'échange)."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from acpo.data.calendar import market_calendar
from acpo.data.liquidity import liquidity_metrics
from acpo.persistence.db import Database
from acpo.persistence.repositories import PriceRepository


def liquidity_table(db: Database, symbols: Sequence[str],
                    start: pd.Timestamp | None = None) -> pd.DataFrame:
    """Valeur moyenne échangée par séance (FCFA) et taux de séances avec échanges.

    La valeur échangée publiée est utilisée quand elle existe, sinon cours × volume.
    """
    repo = PriceRepository(db)
    close = repo.frame(list(symbols))
    if close.empty:
        return pd.DataFrame()
    vol = repo.frame(list(symbols), "volume")
    val = repo.frame(list(symbols), "value_traded")
    val = val.where(val.notna(), close * vol)
    if start is not None:
        close, vol, val = close.loc[start:], vol.loc[start:], val.loc[start:]
    return liquidity_metrics(close, vol, val, market_calendar(close))


def lookup(df: pd.DataFrame, row: str, col: str) -> float | None:
    if df.empty or row not in df.index or col not in df.columns:
        return None
    v = pd.to_numeric(df[col], errors="coerce").loc[row]
    return None if pd.isna(v) else float(v)
