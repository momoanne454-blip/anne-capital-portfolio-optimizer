"""Nettoyage : détection des valeurs aberrantes et traitement explicite des valeurs manquantes.

Aucune correction n'est appliquée silencieusement : les fonctions signalent,
et le comblement des trous (optionnel) renvoie un masque des valeurs estimées.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MAD_TO_SIGMA = 1.4826   # facteur de cohérence MAD → écart-type sous normalité


@dataclass(frozen=True, slots=True)
class Outlier:
    symbol: str
    date: pd.Timestamp
    log_return: float
    robust_z: float
    reason: str


def robust_zscores(log_returns: pd.Series) -> pd.Series:
    """Z-score robuste : (r − médiane) / (1,4826 × MAD).

    Les rendements nuls (séances sans échange, fréquentes à la BRVM) sont exclus
    de l'estimation de l'échelle, faute de quoi la MAD serait nulle.
    """
    r = log_returns.dropna()
    nz = r[r != 0.0]
    if len(nz) < 10:
        return pd.Series(np.nan, index=log_returns.index)
    med = float(nz.median())
    scale = MAD_TO_SIGMA * float((nz - med).abs().median())
    if scale <= 0:
        scale = float(nz.std(ddof=1))
    if not np.isfinite(scale) or scale <= 0:
        return pd.Series(np.nan, index=log_returns.index)
    return (log_returns - med) / scale


def detect_outliers(prices: pd.DataFrame, threshold: float = 8.0,
                    reversal_ratio: float = 0.8) -> list[Outlier]:
    """Signale les rendements extrêmes et les « allers-retours ».

    Un aller-retour (saut suivi d'un saut inverse de même ampleur) est la
    signature typique d'une erreur de saisie ponctuelle.
    """
    out: list[Outlier] = []
    for sym in prices.columns:
        p = prices[sym].dropna()
        if len(p) < 12:
            continue
        r = np.log(p).diff().dropna()
        z = robust_zscores(r)
        flagged = z[z.abs() > threshold]
        for d, zv in flagged.items():
            i = r.index.get_loc(d)
            reason = "rendement extrême"
            if isinstance(i, int) and i + 1 < len(r):
                nxt = float(r.iloc[i + 1])
                cur = float(r.iloc[i])
                if cur * nxt < 0 and abs(nxt) >= reversal_ratio * abs(cur):
                    reason = "aller-retour (erreur de saisie probable)"
            out.append(Outlier(str(sym), pd.Timestamp(str(d)), float(r.loc[d]), float(zv), reason))
    return out


def missing_report(prices: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """Par titre :
    séances attendues (depuis la 1re cotation), présentes, manquantes, plus long trou."""
    rows = []
    for sym in prices.columns:
        s = prices[sym].dropna()
        if s.empty:
            rows.append((sym, 0, 0, 0, 0, np.nan))
            continue
        cal = calendar[(calendar >= s.index[0]) & (calendar <= s.index[-1])]
        present = s.index.intersection(cal)
        missing_mask = ~cal.isin(present)
        longest = run = 0
        for m in missing_mask:
            run = run + 1 if m else 0
            longest = max(longest, run)
        n = len(cal)
        rows.append((sym, n, len(present), int(missing_mask.sum()), longest,
                     float(missing_mask.mean()) if n else np.nan))
    return pd.DataFrame(rows, columns=["symbole", "seances_attendues", "presentes",
                                       "manquantes", "plus_long_trou", "ratio_manquant"]
                        ).set_index("symbole")


def fill_missing(prices: pd.DataFrame, calendar: pd.DatetimeIndex, *,
                 method: str = "none", limit: int | None = None
                 ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Aligne les cours sur le calendrier de marché, avec comblement optionnel.

    ``method`` : « none » (trous conservés) ou « ffill » (report du dernier cours,
    au plus ``limit`` séances, jamais avant la première cotation).
    Renvoie (cours alignés, masque booléen des valeurs estimées).
    """
    aligned = prices.reindex(calendar)
    if method == "none":
        return aligned, pd.DataFrame(False, index=aligned.index, columns=aligned.columns)
    if method != "ffill":
        raise ValueError(f"Méthode de comblement inconnue : {method}")
    filled = aligned.ffill(limit=limit)
    mask = aligned.isna() & filled.notna()
    return filled, mask
