"""Graphiques financiers (Matplotlib intégré à Qt, rendu fiable sur tout poste)."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("QtAgg")

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.dates import AutoDateFormatter, ConciseDateFormatter, DateFormatter, num2date
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import ScalarFormatter
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QSizePolicy

from acpo.ui import theme

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

matplotlib.rcParams.update({
    "font.family": ["sans-serif"],
    "font.sans-serif": ["Segoe UI", "Inter", "DejaVu Sans", "Arial"],
    "font.size": 9,
    "text.color": theme.TEXT,
    "axes.labelcolor": theme.MUTED,
    "xtick.color": theme.MUTED,
    "ytick.color": theme.MUTED,
    "axes.edgecolor": theme.LINE,
})

DIVERGING = LinearSegmentedColormap.from_list(
    "acpo_div", ["#B91C1C", "#7F1D1D", "#334155", "#14532D", "#15803D"])


def fr(v: float, decimals: int = 2, sign: bool = False) -> str:
    s = f"{v:+,.{decimals}f}" if sign else f"{v:,.{decimals}f}"
    return s.replace(",", "\u202f").replace(".", ",")


class FrenchScalarFormatter(ScalarFormatter):
    """Graduations numériques à la française : « 2,5 » et non « 2.5 »."""

    def __call__(self, x: float, pos: int | None = None) -> str:
        return super().__call__(x, pos).replace(".", ",")


def _french_axes(figure: Figure) -> None:
    """Remplace les formats par défaut de Matplotlib (point décimal, dates « 2024-01 »)
    sur les axes qu'un graphique n'a pas formatés lui-même."""
    for ax in figure.axes:
        for axis in (ax.xaxis, ax.yaxis):
            fmt = axis.get_major_formatter()
            if type(fmt) is ScalarFormatter:
                axis.set_major_formatter(FrenchScalarFormatter())
            elif isinstance(fmt, AutoDateFormatter | ConciseDateFormatter):
                lo, hi = axis.get_view_interval()
                span = (num2date(hi) - num2date(lo)).days if hi > lo else 0
                axis.set_major_formatter(DateFormatter("%m/%Y" if span > 90 else "%d/%m"))


class ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, height_px: int = 300) -> None:
        # Résolution fixe : sans elle, Matplotlib peut doubler la taille des textes.
        self.figure = Figure(facecolor=theme.SURFACE, layout="constrained", dpi=100)
        super().__init__(self.figure)
        self._height = height_px
        self.setFixedHeight(height_px)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(f"background: {theme.SURFACE};")

    def draw(self) -> None:
        # Widget Qt détruit avant un rafraîchissement différé : rien à dessiner.
        with contextlib.suppress(RuntimeError):
            _french_axes(self.figure)
            super().draw()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, self._height)

    def new_axes(self, **kw: object):  # type: ignore[no-untyped-def]
        self.figure.clear()
        ax = self.figure.add_subplot(111, **kw)
        ax.set_facecolor(theme.SURFACE)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color(theme.LINE)
        ax.spines["bottom"].set_color(theme.LINE)
        return ax

    def empty(self, message: str) -> None:
        ax = self.new_axes()
        ax.axis("off")
        ax.text(0.5, 0.5, message, ha="center", va="center", color=theme.MUTED,
                fontsize=9.5, wrap=True, transform=ax.transAxes)
        self.draw_idle()


# --------------------------------------------------------------------------- carte du marché

@dataclass(frozen=True, slots=True)
class Tile:
    symbol: str
    group: str
    change_pct: float | None


def _squarify(values: Sequence[float], x: float, y: float, w: float, h: float
              ) -> list[tuple[float, float, float, float]]:
    """Algorithme « squarified treemap » (Bruls, Huizing & van Wijk, 2000)."""
    total = sum(values)
    if total <= 0 or not values:
        return []
    scaled = [v * w * h / total for v in values]
    rects: list[tuple[float, float, float, float]] = []

    def worst(row: list[float], side: float) -> float:
        s = sum(row)
        return max(max(side * side * r / (s * s), (s * s) / (side * side * r)) for r in row)

    def layout(row: list[float], x: float, y: float, w: float, h: float
               ) -> tuple[float, float, float, float]:
        s = sum(row)
        if w >= h:
            col_w = s / h
            yy = y
            for r in row:
                rects.append((x, yy, col_w, r / col_w))
                yy += r / col_w
            return x + col_w, y, w - col_w, h
        row_h = s / w
        xx = x
        for r in row:
            rects.append((xx, y, r / row_h, row_h))
            xx += r / row_h
        return x, y + row_h, w, h - row_h

    row: list[float] = []
    items = list(scaled)
    while items:
        side = min(w, h)
        candidate = items[0]
        if not row or worst([*row, candidate], side) <= worst(row, side):
            row.append(candidate)
            items.pop(0)
        else:
            x, y, w, h = layout(row, x, y, w, h)
            row = []
    if row:
        layout(row, x, y, w, h)
    return rects


def draw_market_map(canvas: ChartCanvas, tiles: Sequence[Tile]) -> None:
    """Carte du marché par secteur : une tuile par titre, couleur = variation du jour."""
    known = [t for t in tiles if t.change_pct is not None]
    if not known:
        canvas.empty("Aucune variation de séance disponible.\nSynchronisez avec brvm.org.")
        return
    ax = canvas.new_axes()
    ax.axis("off")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 60)
    ax.invert_yaxis()
    vmax = max(1.0, max(abs(t.change_pct or 0.0) for t in tiles))
    ux = max(canvas.width(), 200) / 100.0          # pixels par unité horizontale
    uy = max(canvas.height(), 120) / 60.0          # pixels par unité verticale
    norm = TwoSlopeNorm(vmin=-vmax, vcenter=0.0, vmax=vmax)
    groups: dict[str, list[Tile]] = {}
    for t in tiles:
        groups.setdefault(t.group, []).append(t)
    order = sorted(groups, key=lambda g: -len(groups[g]))
    blocks = _squarify([len(groups[g]) for g in order], 0, 0, 100, 60)
    for g, (bx, by, bw, bh) in zip(order, blocks, strict=True):
        members = sorted(groups[g], key=lambda t: -(t.change_pct or 0.0))
        header = 16 / uy if bh * uy > 60 else 0.0
        cells = _squarify([1.0] * len(members), bx + 0.3, by + header, bw - 0.6,
                          bh - header - 0.3)
        if header:
            clip = Rectangle((bx, by), bw - 0.4, header, transform=ax.transData)
            txt = ax.text(bx + 0.6, by + header * 0.5, g.upper(), fontsize=7,
                          color=theme.MUTED, fontweight="bold", va="center")
            txt.set_clip_path(clip)
        for t, (cx, cy, cw, ch) in zip(members, cells, strict=True):
            color = (DIVERGING(norm(t.change_pct)) if t.change_pct is not None
                     else theme.SURFACE_2)
            ax.add_patch(Rectangle((cx, cy), cw, ch, facecolor=color, edgecolor=theme.SURFACE,
                                   linewidth=1.6))
            wpx, hpx = cw * ux, ch * uy
            if wpx >= 26 and hpx >= 18:
                fs = 8.0 if wpx >= 60 else 7.0 if wpx >= 40 else 6.0
                two_lines = hpx >= 34
                dy = 7 / uy if two_lines else 0.0
                ax.text(cx + cw / 2, cy + ch / 2 - dy, t.symbol, ha="center", va="center",
                        fontsize=fs, fontweight="bold", color="white")
                if two_lines:
                    pct = "n.d." if t.change_pct is None else f"{fr(t.change_pct, 2, True)} %"
                    ax.text(cx + cw / 2, cy + ch / 2 + dy, pct, ha="center", va="center",
                            fontsize=fs - 1, color="#E2E8F0")
    canvas.draw_idle()


# --------------------------------------------------------------------------- autres graphiques

def draw_movers(canvas: ChartCanvas, items: Sequence[tuple[str, float]], *, up: bool) -> None:
    if not items:
        canvas.empty("Aucune donnée de séance.")
        return
    ax = canvas.new_axes()
    labels = [s for s, _ in items][::-1]
    values = [v for _, v in items][::-1]
    color = theme.GREEN if up else theme.RED
    bars = ax.barh(labels, values, color=color, height=0.6)
    ax.axvline(0, color=theme.LINE, linewidth=1)
    ax.tick_params(axis="y", labelsize=8.5, colors=theme.TEXT, length=0)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0, True)} %")
    lim = max(abs(v) for v in values) * 1.35 or 1.0
    ax.set_xlim((0, lim) if up else (-lim, 0))
    for b, v in zip(bars, values, strict=True):
        ax.text(b.get_width() + (lim * 0.02 if up else -lim * 0.02),
                b.get_y() + b.get_height() / 2, f"{fr(v, 2, True)} %", va="center",
                ha="left" if up else "right", fontsize=8, color=theme.TEXT, fontweight="bold")
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_breadth(canvas: ChartCanvas, up: int, down: int, flat: int) -> None:
    total = up + down + flat
    if total == 0:
        canvas.empty("Aucune donnée de séance.")
        return
    ax = canvas.new_axes()
    ax.set_aspect("equal", adjustable="datalim")
    data = [(up, theme.GREEN, "Hausses"), (down, theme.RED, "Baisses"),
            (flat, theme.GREY, "Inchangés")]
    data = [d for d in data if d[0] > 0]
    ax.pie([d[0] for d in data], colors=[d[1] for d in data], startangle=90,
           counterclock=False, wedgeprops={"width": 0.32, "edgecolor": theme.SURFACE,
                                           "linewidth": 2})
    ax.text(0, 0.12, f"{up}/{down}", ha="center", va="center", fontsize=20,
            fontweight="bold", color=theme.TEXT)
    ax.text(0, -0.2, "hausses / baisses", ha="center", va="center", fontsize=7.5,
            color=theme.MUTED)
    ax.legend([f"{d[2]} ({d[0]})" for d in data], loc="lower center", ncols=3,
              bbox_to_anchor=(0.5, -0.12), frameon=False, fontsize=8, labelcolor=theme.TEXT,
              handlelength=1, columnspacing=1)
    canvas.draw_idle()


def draw_sector_bars(canvas: ChartCanvas, rows: Sequence[tuple[str, int, float | None]]) -> None:
    """Nombre de titres par secteur, barre colorée par la variation moyenne du secteur."""
    if not rows:
        canvas.empty("Référentiel vide.")
        return
    ax = canvas.new_axes()
    rows = sorted(rows, key=lambda r: r[1])
    labels = [r[0] for r in rows]
    counts = [r[1] for r in rows]
    colors = [theme.change_color(r[2]) if r[2] is not None else theme.BLUE for r in rows]
    bars = ax.barh(labels, counts, color=colors, height=0.62)
    ax.tick_params(axis="y", labelsize=8.5, colors=theme.TEXT, length=0)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.set_xlim(0, max(counts) * 2.6)
    for b, r in zip(bars, rows, strict=True):
        txt = f"{r[1]} titre(s)"
        if r[2] is not None:
            txt += f"  ·  {fr(r[2], 2, True)} %"
        ax.text(b.get_width() + max(counts) * 0.03, b.get_y() + b.get_height() / 2, txt,
                va="center", fontsize=8, color=theme.TEXT)
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


# --------------------------------------------------------------------------- analyse quantitative

def draw_wealth_drawdown(canvas: ChartCanvas, returns: pd.Series, label: str,
                         bench: pd.Series | None = None, bench_label: str = "") -> None:
    """Performance cumulée (base 100) et drawdown, sur deux panneaux partagés."""
    r = returns.dropna()
    if r.empty:
        canvas.empty("Aucun rendement.")
        return
    canvas.figure.clear()
    gs = canvas.figure.add_gridspec(2, 1, height_ratios=(3, 1.3), hspace=0.05)
    ax = canvas.figure.add_subplot(gs[0])
    ax2 = canvas.figure.add_subplot(gs[1], sharex=ax)
    for a in (ax, ax2):
        a.set_facecolor(theme.SURFACE)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            a.spines[side].set_color(theme.LINE)
        a.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
        a.tick_params(labelsize=7.5)
    w = 100 * (1 + r).cumprod()
    ax.plot(w.index, w.to_numpy(), color=theme.BLUE, linewidth=1.6, label=label)
    if bench is not None:
        b = bench.reindex(r.index).dropna()
        if len(b) > 1:
            bw = 100 * (1 + b).cumprod()
            ax.plot(bw.index, bw.to_numpy(), color=theme.AMBER, linewidth=1.2,
                    linestyle="--", label=bench_label)
    ax.axhline(100, color=theme.GREY, linewidth=0.8)
    ax.legend(loc="upper left", fontsize=8, frameon=False, labelcolor=theme.TEXT)
    ax.set_ylabel("Base 100", fontsize=8)
    ax.tick_params(labelbottom=False)
    v = np.concatenate([[1.0], (1 + r).cumprod().to_numpy()])
    dd = (v / np.maximum.accumulate(v) - 1)[1:] * 100
    ax2.fill_between(r.index, dd, 0, color=theme.RED, alpha=0.35, linewidth=0)
    ax2.plot(r.index, dd, color=theme.RED, linewidth=0.9)
    ax2.set_ylabel("Drawdown %", fontsize=8)
    canvas.draw_idle()


def draw_return_distribution(canvas: ChartCanvas, returns: pd.Series, var95: float,
                             cvar95: float, period_label: str) -> None:
    r = returns.dropna().to_numpy(dtype=float) * 100
    if r.size == 0:
        canvas.empty("Aucun rendement.")
        return
    ax = canvas.new_axes()
    bins = int(min(60, max(10, np.sqrt(r.size) * 2)))
    _n, edges, patches = ax.hist(r, bins=bins, color=theme.BLUE, alpha=0.85,
                                 edgecolor=theme.SURFACE)
    for p, left in zip(patches, edges[:-1], strict=True):
        if left < -var95 * 100:
            p.set_facecolor(theme.RED)
    ax.axvline(-var95 * 100, color=theme.AMBER, linewidth=1.4,
               label=f"VaR 95 % : {fr(var95 * 100, 2)} %")
    ax.axvline(-cvar95 * 100, color=theme.RED, linewidth=1.4, linestyle="--",
               label=f"CVaR 95 % : {fr(cvar95 * 100, 2)} %")
    ax.legend(fontsize=8, frameon=False, labelcolor=theme.TEXT)
    ax.set_xlabel(f"Rendement par {period_label} (%)", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.grid(axis="y", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_risk_return(canvas: ChartCanvas, points: Sequence[tuple[str, float, float]],
                     highlight: str | None = None) -> None:
    """Nuage volatilité annualisée (x) / rendement annualisé (y), en %."""
    if not points:
        canvas.empty("Aucun titre analysable.")
        return
    ax = canvas.new_axes()
    xs = [p[1] * 100 for p in points]
    ys = [p[2] * 100 for p in points]
    colors = [theme.AMBER if p[0] == highlight else (theme.GREEN if p[2] >= 0 else theme.RED)
              for p in points]
    ax.scatter(xs, ys, c=colors, s=46, edgecolors=theme.SURFACE, linewidths=0.8, zorder=3)
    for (sym, _x, _y), x, y in zip(points, xs, ys, strict=True):
        ax.annotate(sym, (x, y), xytext=(4, 3), textcoords="offset points", fontsize=7,
                    color=theme.TEXT if sym == highlight else theme.MUTED)
    ax.axhline(0, color=theme.GREY, linewidth=0.8)
    ax.set_xlabel("Volatilité annualisée (%)", fontsize=8)
    ax.set_ylabel("Rendement annualisé (%)", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_heatmap(canvas: ChartCanvas, corr: pd.DataFrame) -> None:
    """Matrice de corrélation (−1 rouge, 0 neutre, +1 bleu) ; cases vides en gris."""
    if corr.empty:
        canvas.empty("Matrice indisponible.")
        return
    ax = canvas.new_axes()
    cmap = LinearSegmentedColormap.from_list(
        "acpo_corr", [theme.RED, theme.SURFACE_2, theme.BLUE]).with_extremes(bad=theme.LINE)
    m = np.ma.masked_invalid(corr.to_numpy(dtype=float))
    im = ax.imshow(m, cmap=cmap, vmin=-1, vmax=1, aspect="auto")
    k = len(corr)
    ax.set_xticks(range(k), list(corr.columns), rotation=90, fontsize=7 if k > 15 else 8)
    ax.set_yticks(range(k), list(corr.index), fontsize=7 if k > 15 else 8)
    ax.tick_params(length=0, colors=theme.TEXT)
    if k <= 15:
        arr = corr.to_numpy(dtype=float)
        for i in range(k):
            for j in range(k):
                v = float(arr[i, j])
                if np.isfinite(v):
                    ax.text(j, i, fr(v, 2), ha="center", va="center", fontsize=7,
                            color=theme.TEXT)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = canvas.figure.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.ax.tick_params(labelsize=7, colors=theme.MUTED)
    cb.outline.set_visible(False)
    canvas.draw_idle()


# --------------------------------------------------------------------------- optimisation

PALETTE = ["#3B82F6", "#22C55E", "#F5B700", "#A855F7", "#06B6D4", "#F97316", "#EC4899",
           "#84CC16", "#64748B", "#14B8A6"]


def draw_allocation(canvas: ChartCanvas, weights: pd.Series) -> None:
    """Pondérations (%) en barres horizontales, de la plus forte à la plus faible."""
    if weights.empty:
        canvas.empty("Aucune allocation.")
        return
    ax = canvas.new_axes()
    w = weights.sort_values() * 100
    colors = [theme.BLUE if v >= 0 else theme.RED for v in w.to_numpy()]
    bars = ax.barh([str(i) for i in w.index], w.to_numpy(), color=colors, height=0.62)
    lim = float(w.abs().max()) * 1.25 or 1.0
    ax.set_xlim(min(0.0, float(w.min()) * 1.25), lim)
    for b, v in zip(bars, w.to_numpy(), strict=True):
        ax.text(b.get_width() + lim * 0.01, b.get_y() + b.get_height() / 2,
                f"{fr(float(v), 1)} %", va="center", fontsize=8, color=theme.TEXT,
                fontweight="bold")
    ax.tick_params(axis="y", labelsize=8.5, colors=theme.TEXT, length=0)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_donut(canvas: ChartCanvas, shares: pd.Series, center: str, sub: str) -> None:
    s = shares[shares > 1e-9].sort_values(ascending=False)
    if s.empty:
        canvas.empty("Aucune répartition.")
        return
    ax = canvas.new_axes()
    ax.set_aspect("equal", adjustable="datalim")
    colors = [PALETTE[i % len(PALETTE)] for i in range(len(s))]
    ax.pie(s.to_numpy(), colors=colors, startangle=90, counterclock=False,
           wedgeprops={"width": 0.32, "edgecolor": theme.SURFACE, "linewidth": 2})
    ax.text(0, 0.1, center, ha="center", va="center", fontsize=17, fontweight="bold",
            color=theme.TEXT)
    ax.text(0, -0.2, sub, ha="center", va="center", fontsize=7.5, color=theme.MUTED)
    ax.legend([f"{k} ({fr(float(v) * 100, 1)} %)" for k, v in s.items()], loc="upper center",
              bbox_to_anchor=(0.5, -0.02), ncols=2, frameon=False, fontsize=7.5,
              labelcolor=theme.TEXT, handlelength=1, columnspacing=1.2)
    canvas.draw_idle()


def draw_comparison(canvas: ChartCanvas, table: pd.DataFrame) -> None:
    """Pondérations par titre (lignes) et par méthode (colonnes), barres groupées."""
    if table.empty:
        canvas.empty("Aucune allocation à comparer.")
        return
    ax = canvas.new_axes()
    n_s, n_m = table.shape
    width = 0.8 / n_m
    x = np.arange(n_s)
    for j, col in enumerate(table.columns):
        ax.bar(x + (j - (n_m - 1) / 2) * width, table[col].to_numpy() * 100, width,
               color=PALETTE[j % len(PALETTE)], label=str(col))
    ax.set_xticks(x, [str(i) for i in table.index], fontsize=8, color=theme.TEXT)
    ax.tick_params(axis="y", labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, ncols=min(n_m, 5),
              loc="lower center", bbox_to_anchor=(0.5, 1.0))
    ax.grid(axis="y", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


# --------------------------------------------------------------------------- risques

def draw_risk_contrib(canvas: ChartCanvas, table: pd.DataFrame) -> None:
    """Poids (%) et part du risque total (%) par titre, barres horizontales appariées."""
    if table.empty:
        canvas.empty("Aucun portefeuille.")
        return
    ax = canvas.new_axes()
    t = table.sort_values("part_risque")
    y = np.arange(len(t))
    h = 0.38
    ax.barh(y + h / 2, t["poids"].to_numpy() * 100, h, color=theme.BLUE, label="Poids")
    ax.barh(y - h / 2, t["part_risque"].to_numpy() * 100, h, color="#F97316",
            label="Part du risque (volatilité)")
    ax.set_yticks(y, [str(i) for i in t.index], fontsize=8.5, color=theme.TEXT)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.axvline(0, color=theme.LINE, linewidth=0.8)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, ncols=2, loc="lower center",
              bbox_to_anchor=(0.5, 1.0))
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_stress(canvas: ChartCanvas, items: Sequence[tuple[str, float]]) -> None:
    """Rendement du portefeuille par scénario (barres horizontales)."""
    if not items:
        canvas.empty("Aucun scénario.")
        return
    ax = canvas.new_axes()
    labels = [n if len(n) <= 46 else n[:44] + "…" for n, _ in items][::-1]
    vals = np.array([v for _, v in items][::-1]) * 100
    colors = [theme.RED if v < 0 else theme.GREEN for v in vals]
    bars = ax.barh(labels, vals, color=colors, height=0.6)
    span = float(np.abs(vals).max()) or 1.0
    ax.set_xlim(min(0.0, float(vals.min())) * 1.3 - span * 0.05,
                max(0.0, float(vals.max())) * 1.3 + span * 0.05)
    for b, v in zip(bars, vals, strict=True):
        x = b.get_width()
        ax.text(x + (span * 0.02 if v >= 0 else -span * 0.02), b.get_y() + b.get_height() / 2,
                f"{fr(float(v), 1, sign=True)} %", va="center",
                ha="left" if v >= 0 else "right", fontsize=8, color=theme.TEXT,
                fontweight="bold")
    ax.axvline(0, color=theme.MUTED, linewidth=0.8)
    ax.tick_params(axis="y", labelsize=8, colors=theme.TEXT, length=0)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_corr_sensitivity(canvas: ChartCanvas, table: pd.DataFrame) -> None:
    """Volatilité et VaR 95 % du portefeuille selon la corrélation moyenne simulée."""
    if table.empty:
        canvas.empty("Analyse indisponible.")
        return
    ax = canvas.new_axes()
    x = table["correlation_moyenne"].to_numpy()
    ax.plot(x, table["volatilite"].to_numpy() * 100, color=theme.BLUE, linewidth=2,
            marker="o", markersize=4, label="Volatilité annuelle")
    ax.plot(x, table["var95"].to_numpy() * 100, color="#F97316", linewidth=2, marker="s",
            markersize=4, label="VaR 95 % (paramétrique, une période)")
    ax.scatter([x[0]], [table["volatilite"].to_numpy()[0] * 100], s=70, color=theme.GREEN,
               zorder=5, label="Corrélations historiques")
    ax.set_xlabel("Corrélation moyenne entre titres", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.xaxis.set_major_formatter(lambda v, _p: fr(v, 2))
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="upper left")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_fan(canvas: ChartCanvas, fan: pd.DataFrame, capital: float, unit: str) -> None:
    """Éventail des valeurs simulées (quantiles 5-95 % et 25-75 %, médiane)."""
    ax = canvas.new_axes()
    x = fan.index.to_numpy()
    v = fan * capital / 1e6
    ax.fill_between(x, v["p5"], v["p95"], color=theme.BLUE, alpha=0.18,
                    label="90 % des trajectoires (5 %–95 %)")
    ax.fill_between(x, v["p25"], v["p75"], color=theme.BLUE, alpha=0.38,
                    label="50 % des trajectoires (25 %–75 %)")
    ax.plot(x, v["p50"], color=theme.GREEN, linewidth=2, label="Médiane")
    ax.axhline(capital / 1e6, color=theme.MUTED, linewidth=0.9, linestyle="--",
               label="Capital initial")
    ax.set_xlabel(f"Périodes ({unit})", fontsize=8)
    ax.set_ylabel("Valeur (millions FCFA)", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda y, _p: fr(y, 1))
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="upper left")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_terminal_hist(canvas: ChartCanvas, terminal: np.ndarray, var95: float,
                       cvar95: float) -> None:
    """Distribution du rendement cumulé à l'horizon, avec VaR et CVaR 95 %."""
    ax = canvas.new_axes()
    t = terminal * 100
    lo, hi = np.percentile(t, [0.5, 99.5])
    bins = np.linspace(lo, hi, 60)
    n, edges, patches = ax.hist(t[(t >= lo) & (t <= hi)], bins=bins, color=theme.BLUE,
                                alpha=0.85)
    for p, left in zip(patches, edges[:-1], strict=True):
        if left < -var95 * 100:
            p.set_facecolor(theme.RED)
    ax.axvline(-var95 * 100, color="#F97316", linewidth=1.6,
               label=f"Seuil des 5 % pires (VaR 95 %) : {fr(-var95 * 100, 1, sign=True)} %")
    ax.axvline(-cvar95 * 100, color=theme.RED, linewidth=1.6, linestyle="--",
               label=f"Moyenne des 5 % pires (CVaR 95 %) : {fr(-cvar95 * 100, 1, sign=True)} %")
    ax.axvline(0, color=theme.MUTED, linewidth=0.8)
    ax.set_xlabel("Rendement cumulé à l'horizon", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.set_yticks([])
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="upper right")
    _ = n
    canvas.draw_idle()


# --------------------------------------------------------------------------- frontière

def draw_frontier(canvas: ChartCanvas, fr: object, user: object, comps: Sequence[object],
                  selected: int | None = None) -> None:
    """Frontière efficiente (points vérifiés cliquables), titres, portefeuilles remarquables."""
    from acpo.optim.frontier import Frontier, PortfolioPoint
    assert isinstance(fr, Frontier)
    ax = canvas.new_axes()
    a = fr.assets
    ax.scatter(a["volatilite"] * 100, a["rendement"] * 100, s=28, color=theme.GREY,
               zorder=2, label="Titres individuels")
    for s, r in a.iterrows():
        ax.annotate(str(s), (r["volatilite"] * 100, r["rendement"] * 100), fontsize=7,
                    color=theme.MUTED, xytext=(4, 3), textcoords="offset points")
    eff = fr.efficient
    if eff:
        x = [p.volatility * 100 for p in eff]  # type: ignore[operator]
        y = [p.expected_return * 100 for p in eff]  # type: ignore[operator]
        ax.plot(x, y, color=theme.BLUE, linewidth=2.2, zorder=3)
        ax.scatter(x, y, s=22, color=theme.BLUE, zorder=4, picker=6,
                   label="Portefeuilles efficients (cliquables)", gid="frontier")
        if selected is not None and 0 <= selected < len(eff):
            ax.scatter([x[selected]], [y[selected]], s=170, facecolors="none",
                       edgecolors=theme.TEXT, linewidths=1.8, zorder=6)
    rej = [p for _t, p in fr.rejected if p.volatility is not None]
    if rej:
        ax.scatter([p.volatility * 100 for p in rej],  # type: ignore[operator]
                   [p.expected_return * 100 for p in rej],  # type: ignore[operator]
                   s=30, facecolors="none", edgecolors=theme.AMBER, zorder=4,
                   label="Points non vérifiés (exclus)")
    mv = fr.min_variance
    if mv.is_optimal:
        ax.scatter([mv.volatility * 100], [mv.expected_return * 100],  # type: ignore[operator]
                   marker="D", s=80, color=theme.GREEN, zorder=7, label="Variance minimale")
    ms = fr.max_sharpe
    if ms is not None and ms.weights is not None and ms.volatility:
        ax.scatter([ms.volatility * 100], [ms.expected_return * 100],  # type: ignore[operator]
                   marker="*", s=230, color=theme.AMBER, zorder=7,
                   label="Sharpe maximal" + ("" if ms.is_optimal else " (non garanti)"))
        if ms.is_optimal and fr.rf is not None and eff:
            xm = max(p.volatility or 0.0 for p in eff) * 100 * 1.05
            slope = (ms.expected_return - fr.rf) / ms.volatility  # type: ignore[operator]
            ax.plot([0, xm], [fr.rf * 100, fr.rf * 100 + slope * xm], color=theme.AMBER,
                    linewidth=1, linestyle="--", zorder=2, label="Droite de marché des capitaux")
    marks = {"comparaison": ("s", "#A855F7"), "utilisateur": ("P", "#EC4899")}
    for p in [*comps, *([user] if user is not None else [])]:
        assert isinstance(p, PortfolioPoint)
        m, c = marks.get(p.kind, ("s", "#A855F7"))
        if p.kind == "comparaison" and p.label != "Équipondéré":
            c = "#06B6D4"
        ax.scatter([p.volatility * 100], [p.expected_return * 100], marker=m, s=110, color=c,
                   zorder=8, edgecolors=theme.SURFACE, label=p.label)
    ax.set_xlabel("Risque : volatilité annuelle", fontsize=8)
    ax.set_ylabel("Rendement espéré annuel", fontsize=8)
    ax.set_xlim(left=0)
    ax.tick_params(labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr_(v)} %")
    ax.yaxis.set_major_formatter(lambda v, _p: f"{fr_(v)} %")
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="lower right")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def fr_(v: float) -> str:
    return fr(v, 0)


def draw_transition(canvas: ChartCanvas, weights: pd.DataFrame, vols: Sequence[float]) -> None:
    """Carte de transition : composition des portefeuilles efficients selon le risque."""
    if weights.empty:
        canvas.empty("Aucun portefeuille efficient.")
        return
    ax = canvas.new_axes()
    w = weights.clip(lower=0)
    w = w.loc[:, w.max() > 1e-4]
    x = np.array(vols) * 100
    ax.stackplot(x, (w.T * 100).to_numpy(), labels=[str(c) for c in w.columns],
                 colors=[PALETTE[i % len(PALETTE)] for i in range(w.shape[1])], alpha=0.9)
    ax.set_xlim(float(x.min()), float(x.max()))
    ax.set_ylim(0, 100)
    ax.set_xlabel("Volatilité annuelle du portefeuille efficient", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 1)} %")
    ax.yaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0)} %")
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, ncols=min(w.shape[1], 8),
              loc="lower center", bbox_to_anchor=(0.5, 1.0))
    canvas.draw_idle()


# --------------------------------------------------------------------------- backtesting

def draw_equity(canvas: ChartCanvas, curves: dict[str, pd.Series],
                benchmark: tuple[str, pd.Series] | None, test_start: pd.Timestamp) -> None:
    """Valeur des stratégies (millions FCFA) sur la période de test, indice en pointillés."""
    ax = canvas.new_axes()
    for i, (name, v) in enumerate(curves.items()):
        ax.plot(v.index, v.to_numpy() / 1e6, color=PALETTE[i % len(PALETTE)], linewidth=1.8,
                label=name)
    if benchmark is not None:
        ax.plot(benchmark[1].index, benchmark[1].to_numpy() / 1e6, color=theme.TEXT,
                linewidth=1.3, linestyle="--", label=benchmark[0])
    ax.axvline(test_start, color=theme.MUTED, linewidth=0.8, linestyle=":")
    ax.set_ylabel("Valeur (millions FCFA)", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda y, _p: fr(y, 1))
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="upper left")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_drawdowns(canvas: ChartCanvas, curves: dict[str, pd.Series],
                   benchmark: tuple[str, pd.Series] | None = None) -> None:
    """Baisse depuis le plus haut ; l'indice en pointillés clairs, comme dans draw_equity."""
    ax = canvas.new_axes()
    for i, (name, v) in enumerate(curves.items()):
        dd = (v / v.cummax() - 1) * 100
        ax.plot(dd.index, dd.to_numpy(), color=PALETTE[i % len(PALETTE)], linewidth=1.4,
                label=name)
    if benchmark is not None:
        b = benchmark[1]
        dd = (b / b.cummax() - 1) * 100
        ax.plot(dd.index, dd.to_numpy(), color=theme.TEXT, linewidth=1.2, linestyle="--",
                label=benchmark[0])
    ax.axhline(0, color=theme.MUTED, linewidth=0.8)
    ax.set_ylabel("Baisse depuis le plus haut", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda y, _p: f"{fr(y, 0)} %")
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="lower left")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_weights_history(canvas: ChartCanvas, weights: pd.DataFrame,
                         end: pd.Timestamp | None = None) -> None:
    """Pondérations cibles à chaque rééquilibrage (aires empilées, en escalier)."""
    if weights.empty:
        canvas.empty("Aucun rééquilibrage effectué.")
        return
    ax = canvas.new_axes()
    w = weights.loc[:, weights.max() > 1e-4].clip(lower=0).sort_index()
    if end is not None and end > w.index[-1]:      # dernière allocation tenue jusqu'à la fin
        w = pd.concat([w, w.iloc[[-1]].set_axis([end])])
    ax.stackplot(w.index, (w.T * 100).to_numpy(), labels=[str(c) for c in w.columns],
                 colors=[PALETTE[i % len(PALETTE)] for i in range(w.shape[1])], alpha=0.9,
                 step="post")
    ax.set_ylim(0, 100)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda y, _p: f"{fr(y, 0)} %")
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, ncols=min(w.shape[1], 8),
              loc="lower center", bbox_to_anchor=(0.5, 1.0))
    canvas.draw_idle()


# --------------------------------------------------------------------------- portefeuilles

def draw_value_vs_contrib(canvas: ChartCanvas, value: pd.Series, contrib: pd.Series,
                          labels: tuple[str, str] = ("Valeur du portefeuille",
                                                     "Apports nets cumulés")) -> None:
    if value.empty:
        canvas.empty("Aucune opération.")
        return
    ax = canvas.new_axes()
    ax.plot(value.index, value.to_numpy() / 1e6, color=theme.BLUE, linewidth=2,
            label=labels[0])
    ax.step(contrib.index, contrib.to_numpy() / 1e6, where="post", color=theme.MUTED,
            linewidth=1.3, linestyle="--", label=labels[1])
    ax.fill_between(value.index, value.to_numpy() / 1e6, contrib.to_numpy() / 1e6,
                    where=value.to_numpy() >= contrib.to_numpy(), color=theme.GREEN,
                    alpha=0.15, interpolate=True)
    ax.fill_between(value.index, value.to_numpy() / 1e6, contrib.to_numpy() / 1e6,
                    where=value.to_numpy() < contrib.to_numpy(), color=theme.RED,
                    alpha=0.15, interpolate=True)
    ax.set_ylabel("Millions FCFA", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda y, _p: fr(y, 2))
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="upper left")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_simulations(canvas: ChartCanvas, curves: dict[str, pd.Series],
                     invested: pd.Series) -> None:
    ax = canvas.new_axes()
    for i, (name, v) in enumerate(curves.items()):
        ax.plot(v.index, v.to_numpy() / 1e6, color=PALETTE[i % len(PALETTE)], linewidth=1.8,
                label=name)
    ax.step(invested.index, invested.to_numpy() / 1e6, where="post", color=theme.MUTED,
            linewidth=1.2, linestyle="--", label="Montant investi cumulé")
    ax.set_ylabel("Millions FCFA", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.yaxis.set_major_formatter(lambda y, _p: fr(y, 1))
    ax.legend(fontsize=7.5, frameon=False, labelcolor=theme.TEXT, loc="upper left")
    ax.grid(color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()


def draw_signed_bars(canvas: ChartCanvas, items: Sequence[tuple[str, float]],
                     empty: str = "Aucune ligne valorisée.") -> None:
    """Barres horizontales en %, vertes si positives, rouges sinon (valeurs en fraction)."""
    if not items:
        canvas.empty(empty)
        return
    ax = canvas.new_axes()
    labels = [s for s, _ in items][::-1]
    values = [v * 100 for _, v in items][::-1]
    colors = [theme.GREEN if v >= 0 else theme.RED for v in values]
    bars = ax.barh(labels, values, color=colors, height=0.6)
    ax.axvline(0, color=theme.LINE, linewidth=1)
    lim = max(abs(v) for v in values) * 1.45 or 1.0
    lo = -lim if min(values) < 0 else 0.0
    hi = lim if max(values) > 0 else 0.0
    ax.set_xlim(lo if lo else -lim * 0.05, hi if hi else lim * 0.05)
    ax.tick_params(axis="y", labelsize=8.5, colors=theme.TEXT, length=0)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.xaxis.set_major_formatter(lambda v, _p: f"{fr(v, 0, True)} %")
    for b, v in zip(bars, values, strict=True):
        ax.text(v + (lim * 0.02 if v >= 0 else -lim * 0.02), b.get_y() + b.get_height() / 2,
                f"{fr(v, 2, True)} %", va="center", ha="left" if v >= 0 else "right",
                fontsize=8, color=theme.TEXT, fontweight="bold")
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()
