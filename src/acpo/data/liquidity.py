"""Indicateurs de liquidité adaptés à la BRVM.

* taux de cotation : séances avec cours / séances du calendrier ;
* taux d'échange : séances avec volume > 0 / séances du calendrier ;
* ratio de rendements nuls (cours inchangé) — Lesmond, Ogden & Trzcinka (1999) ;
* volume et valeur moyens quotidiens (ADV), séances sans échange comptées à 0 ;
* ratio d'illiquidité d'Amihud (2002) : moyenne de |r| / valeur échangée,
  exprimé pour 1 milliard de FCFA échangé.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

AMIHUD_SCALE = 1e9


def liquidity_metrics(close: pd.DataFrame, volume: pd.DataFrame | None,
                      value: pd.DataFrame | None, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    rows = []
    for sym in close.columns:
        p = close[sym].reindex(calendar)
        first = p.first_valid_index()
        if first is None:
            rows.append({"symbole": sym, "seances": 0})
            continue
        p = p.loc[first:]
        n = len(p)
        quoted = p.notna()
        v = volume[sym].reindex(p.index) if volume is not None and sym in volume else None
        val = value[sym].reindex(p.index) if value is not None and sym in value else None
        traded = (v.fillna(0) > 0) if v is not None else None
        r = np.log(p.dropna()).diff().dropna()
        rec: dict[str, object] = {
            "symbole": sym, "seances": n, "taux_cotation": float(quoted.mean()),
            "ratio_rendements_nuls": float((r == 0).mean()) if len(r) else np.nan,
            "taux_echange": float(traded.mean()) if traded is not None else np.nan,
            "volume_moyen": float(v.fillna(0).mean()) if v is not None else np.nan,
            "valeur_moyenne": float(val.fillna(0).mean()) if val is not None else np.nan,
            "valeur_mediane": float(val.fillna(0).median()) if val is not None else np.nan,
            "derniere_seance_echange": (traded[traded].index.max()
                                        if traded is not None and traded.any() else pd.NaT),
        }
        if val is not None:
            vv = val.reindex(r.index)
            ok = vv > 0
            rec["amihud"] = (float((r[ok].abs() / vv[ok]).mean() * AMIHUD_SCALE)
                             if ok.any() else np.nan)
        else:
            rec["amihud"] = np.nan
        rows.append(rec)
    return pd.DataFrame(rows).set_index("symbole")


def illiquid_symbols(metrics: pd.DataFrame, min_trading_ratio: float) -> list[str]:
    """Titres dont le taux d'échange est inférieur au seuil choisi par l'utilisateur."""
    col = metrics.get("taux_echange")
    if col is None:
        return []
    return [str(s) for s, x in col.items() if pd.notna(x) and x < min_trading_ratio]
