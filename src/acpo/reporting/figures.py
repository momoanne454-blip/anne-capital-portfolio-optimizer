"""Graphiques des rapports (Matplotlib hors écran, charte claire pour l'impression)."""

from __future__ import annotations

import io
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

NAVY = "#0B1F3A"
BLUE = "#1F6FEB"
GREEN = "#16A34A"
RED = "#DC2626"
GREY = "#6B7280"
LIGHT = "#E5E7EB"
PALETTE = ["#1F6FEB", "#16A34A", "#F59E0B", "#7C3AED", "#0EA5E9", "#EF4444", "#14B8A6",
           "#A855F7", "#64748B", "#EAB308"]


F = TypeVar("F", bound=Callable[..., bytes])

# Charte claire imposée à chaque figure : l'interface applique un thème sombre global
# (rcParams) qui ne doit pas déteindre sur les rapports imprimés.
PRINT_RC: dict[Any, Any] = {
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
    "text.color": NAVY, "axes.labelcolor": NAVY, "axes.edgecolor": GREY,
    "xtick.color": NAVY, "ytick.color": NAVY, "legend.labelcolor": NAVY,
    "legend.facecolor": "white", "legend.edgecolor": LIGHT, "grid.color": LIGHT,
    "axes.titlecolor": NAVY, "font.family": "DejaVu Sans",
}


def printable(fn: F) -> F:
    @wraps(fn)
    def inner(*args: Any, **kw: Any) -> bytes:
        with mpl.rc_context(PRINT_RC):
            return fn(*args, **kw)
    return inner  # type: ignore[return-value]


def _fr(v: float, d: int = 1) -> str:
    return f"{v:.{d}f}".replace(".", ",").replace("-", "\u2212")


def _subplots(w: float, h: float, *args: Any, **kw: Any) -> tuple[Figure, Any]:
    """Figure autonome (pas de pyplot : aucun état global partagé avec l'interface Qt)."""
    fig = Figure(figsize=(w, h), dpi=150)
    FigureCanvasAgg(fig)
    return fig, fig.subplots(*args, **kw)


def _fig(w: float = 7.0, h: float = 3.4) -> tuple[Figure, Axes]:
    fig, ax = _subplots(w, h)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GREY)
    ax.tick_params(colors=NAVY, labelsize=8)
    ax.grid(color=LIGHT, linewidth=0.6)
    ax.set_axisbelow(True)
    return fig, ax


def _png(fig: Figure) -> bytes:
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", facecolor="white")
    return buf.getvalue()


@printable
def allocation(weights: pd.Series) -> bytes:
    s = weights.sort_values()
    fig, ax = _fig(7.0, max(2.2, 0.32 * len(s) + 0.8))
    bars = ax.barh(s.index.astype(str), s.to_numpy() * 100, color=BLUE, height=0.6)
    for b, v in zip(bars, s.to_numpy(), strict=True):
        ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f" {_fr(v * 100)} %",
                va="center", fontsize=7.5, color=NAVY)
    ax.set_xlabel("Poids (%)", fontsize=8, color=NAVY)
    ax.set_xlim(0, float(s.max()) * 100 * 1.18)
    ax.grid(axis="y", visible=False)
    return _png(fig)


@printable
def sectors(shares: pd.Series) -> bytes:
    s = shares[shares > 1e-9].sort_values(ascending=False)
    fig, ax = _subplots(7.0, 3.2)
    wedges, _ = ax.pie(s.to_numpy(), colors=PALETTE[: len(s)], startangle=90,
                       counterclock=False, wedgeprops={"width": 0.38, "edgecolor": "white"})
    ax.legend(wedges, [f"{k} ({_fr(v * 100)} %)" for k, v in s.items()], loc="center left",
              bbox_to_anchor=(1.0, 0.5), frameon=False, fontsize=8)
    ax.set_aspect("equal")
    return _png(fig)


@printable
def correlation(corr: pd.DataFrame) -> bytes:
    n = len(corr)
    size = min(7.0, 1.2 + 0.55 * n)
    fig, ax = _subplots(size + 1.0, size)
    im = ax.imshow(corr.to_numpy(dtype=float), cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(n), corr.columns.astype(str), rotation=90, fontsize=7.5, color=NAVY)
    ax.set_yticks(range(n), corr.index.astype(str), fontsize=7.5, color=NAVY)
    m = corr.to_numpy(dtype=float)
    if n <= 15:
        for i in range(n):
            for j in range(n):
                v = float(m[i, j])
                if not np.isnan(v):
                    ax.text(j, i, _fr(v, 2), ha="center", va="center", fontsize=6.5,
                            color="white" if abs(v) > 0.6 else NAVY)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04).ax.tick_params(labelsize=7)
    return _png(fig)


@printable
def frontier(table: pd.DataFrame, points: pd.DataFrame | None, user_label: str = "") -> bytes:
    fig, ax = _fig(7.0, 3.8)
    ax.plot(table["volatilite"] * 100, table["rendement"] * 100, color=BLUE, linewidth=2,
            marker="o", markersize=3, label="Frontière efficiente (points vérifiés)")
    marks = {"Variance minimale": (GREEN, "D"), "Sharpe maximal": ("#F59E0B", "*")}
    if points is not None:
        for _i, r in points.iterrows():
            lab = str(r["Portefeuille"])
            color, m = marks.get(lab, (RED if lab == user_label else GREY, "o"))
            ax.scatter(r["Volatilité"] * 100, r["Rendement espéré"] * 100, color=color,
                       marker=m, s=70 if m == "*" else 40, zorder=5, label=r["Portefeuille"])
    ax.set_xlabel("Volatilité annualisée (%)", fontsize=8, color=NAVY)
    ax.set_ylabel("Rendement espéré annualisé (%)", fontsize=8, color=NAVY)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    return _png(fig)


@printable
def wealth(returns: pd.Series) -> bytes:
    w = (1 + returns.fillna(0)).cumprod()
    dd = w / w.cummax() - 1
    fig, (a1, a2) = _subplots(7.0, 3.8, 2, 1, sharex=True,
                              gridspec_kw={"height_ratios": [2, 1]})
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
        a.tick_params(colors=NAVY, labelsize=7.5)
        a.grid(color=LIGHT, linewidth=0.6)
    a1.plot(w.index, w.to_numpy() * 100, color=BLUE, linewidth=1.6)
    a1.set_ylabel("Base 100", fontsize=8, color=NAVY)
    a2.fill_between(dd.index, dd.to_numpy() * 100, 0, color=RED, alpha=0.35)
    a2.set_ylabel("Repli (%)", fontsize=8, color=NAVY)
    return _png(fig)


@printable
def risk_contributions(alloc: pd.DataFrame) -> bytes:
    s = alloc.sort_values("Part du risque")
    y = np.arange(len(s))
    fig, ax = _fig(7.0, max(2.2, 0.36 * len(s) + 0.8))
    ax.barh(y - 0.18, s["Poids"] * 100, height=0.36, color=LIGHT, edgecolor=GREY,
            label="Poids dans le capital")
    ax.barh(y + 0.18, s["Part du risque"] * 100, height=0.36, color=NAVY,
            label="Part du risque total")
    ax.set_yticks(y, s.index.astype(str))
    ax.set_xlabel("%", fontsize=8, color=NAVY)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    ax.grid(axis="y", visible=False)
    return _png(fig)


@printable
def stresses(table: pd.DataFrame) -> bytes:
    s = table.sort_values("Rendement du portefeuille")
    fig, ax = _fig(7.0, max(2.2, 0.34 * len(s) + 0.8))
    v = s["Rendement du portefeuille"].to_numpy() * 100
    ax.barh(s["Scénario"].astype(str), v, color=[RED if x < 0 else GREEN for x in v],
            height=0.6)
    for i, x in enumerate(v):
        ax.text(x, i, f" {_fr(x)} % ", va="center", ha="right" if x < 0 else "left",
                fontsize=7.5, color=NAVY)
    lo = min(0.0, float(v.min()))
    ax.set_xlim(lo * 1.3 if lo < 0 else -1, max(1.0, float(v.max()) * 1.3))
    ax.axvline(0, color=GREY, linewidth=0.8)
    ax.tick_params(axis="y", labelsize=7.5)
    ax.grid(axis="y", visible=False)
    return _png(fig)
