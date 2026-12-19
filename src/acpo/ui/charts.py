"""Graphiques financiers (Matplotlib intégré à Qt, rendu fiable sur tout poste)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

import matplotlib

matplotlib.use("QtAgg")

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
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


class ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, height_px: int = 300) -> None:
        # Résolution fixe : sans elle, Matplotlib peut doubler la taille des textes.
        self.figure = Figure(facecolor=theme.SURFACE, layout="constrained", dpi=100)
        super().__init__(self.figure)
        self._height = height_px
        self.setFixedHeight(height_px)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(f"background: {theme.SURFACE};")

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
            if wpx >= 40 and hpx >= 18:
                fs = 8.0 if wpx >= 60 else 7.0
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
    ax.set_xlim(0, max(counts) * 2.0)
    for b, r in zip(bars, rows, strict=True):
        txt = f"{r[1]} titre(s)"
        if r[2] is not None:
            txt += f"  ·  {fr(r[2], 2, True)} %"
        ax.text(b.get_width() + max(counts) * 0.03, b.get_y() + b.get_height() / 2, txt,
                va="center", fontsize=8, color=theme.TEXT)
    ax.grid(axis="x", color=theme.LINE, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    canvas.draw_idle()
