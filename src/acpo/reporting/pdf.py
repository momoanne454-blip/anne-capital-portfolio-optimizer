"""Rapport PDF à la charte ANNE CAPITAL ADVISORY (ReportLab)."""

from __future__ import annotations

import io
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import matplotlib
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from acpo.reporting import figures
from acpo.services.report_service import ReportBundle

NAVY = colors.HexColor("#0B1F3A")
BLUE = colors.HexColor("#1F6FEB")
GREEN = colors.HexColor("#16A34A")
GREY = colors.HexColor("#6B7280")
LIGHT = colors.HexColor("#F3F4F6")
AMBER = colors.HexColor("#B45309")
BRAND = "ANNE CAPITAL ADVISORY"

_FONTS_READY = False


def _fonts() -> tuple[str, str]:
    """DejaVu Sans (fournie avec Matplotlib) : couvre −, ≈, σ, Σ, ≤ que Helvetica n'a pas."""
    global _FONTS_READY
    if not _FONTS_READY:
        d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
        pdfmetrics.registerFont(TTFont("ACPO", os.path.join(d, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("ACPO-Bold", os.path.join(d, "DejaVuSans-Bold.ttf")))
        _FONTS_READY = True
    return "ACPO", "ACPO-Bold"


def fmt(v: float | None, kind: str) -> str:
    if v is None or pd.isna(v):
        return "n.d."
    if kind == "pct":
        s = f"{v * 100:.2f} %"
    elif kind == "fcfa":
        s = f"{v:,.0f} FCFA".replace(",", "\u202f")
    elif kind == "int":
        s = f"{v:.0f}"
    else:
        s = f"{v:.2f}"
    return s.replace(".", ",").replace("-", "\u2212")


class _Styles:
    def __init__(self) -> None:
        reg, bold = _fonts()
        self.body = ParagraphStyle("body", fontName=reg, fontSize=9, leading=12.5,
                                   textColor=NAVY, spaceAfter=4)
        self.small = ParagraphStyle("small", parent=self.body, fontSize=7.5, leading=10,
                                    textColor=GREY)
        self.cell = ParagraphStyle("cell", parent=self.body, fontSize=7.5, leading=9.5,
                                   spaceAfter=0)
        self.h1 = ParagraphStyle("h1", fontName=bold, fontSize=14, leading=18, textColor=NAVY,
                                 spaceBefore=6, spaceAfter=8)
        self.h2 = ParagraphStyle("h2", fontName=bold, fontSize=10.5, leading=14,
                                 textColor=BLUE, spaceBefore=8, spaceAfter=4)
        self.bullet = ParagraphStyle("bullet", parent=self.body, leftIndent=10,
                                     bulletIndent=0)
        self.cover_brand = ParagraphStyle("cb", fontName=bold, fontSize=26, leading=32,
                                          textColor=NAVY, alignment=TA_CENTER)
        self.cover_sub = ParagraphStyle("cs", fontName=reg, fontSize=12, leading=16,
                                        textColor=GREY, alignment=TA_CENTER)
        self.cover_title = ParagraphStyle("ct", fontName=bold, fontSize=18, leading=24,
                                          textColor=BLUE, alignment=TA_CENTER)
        self.warn = ParagraphStyle("warn", parent=self.body, textColor=AMBER)
        self.reg, self.bold = reg, bold


def _table(data: list[list[Any]], st: _Styles, widths: Sequence[float] | None = None,
           align_right_from: int = 1) -> Table:
    rows = [[Paragraph(escape(str(c)), st.cell) if isinstance(c, str) and len(c) > 20 else c
             for c in r] for r in data]
    t = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), st.bold),
        ("FONTNAME", (0, 1), (-1, -1), st.reg),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 1), (-1, -1), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("ALIGN", (align_right_from, 1), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, BLUE),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _img(png: bytes, width: float) -> Image:
    im = Image(io.BytesIO(png))
    ratio = im.imageHeight / im.imageWidth
    im.drawWidth, im.drawHeight = width, width * ratio
    return im


def _bullets(items: Sequence[str], st: _Styles, style: ParagraphStyle | None = None
             ) -> list[Paragraph]:
    return [Paragraph(escape(x), style or st.bullet, bulletText="•") for x in items]


def write_pdf(b: ReportBundle, path: Path) -> Path:
    st = _Styles()
    path.parent.mkdir(parents=True, exist_ok=True)
    width = A4[0] - 36 * mm
    demo = b.demo

    def page(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, A4[1] - 14 * mm, A4[0], 14 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont(st.bold, 9)
        canvas.drawString(18 * mm, A4[1] - 9 * mm, BRAND)
        canvas.setFont(st.reg, 8)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 9 * mm, b.request.title)
        canvas.setFillColor(GREY)
        canvas.setFont(st.reg, 7)
        canvas.drawString(18 * mm, 10 * mm, f"ACPO — {b.created:%d/%m/%Y %H:%M} — Analyse "
                          "quantitative ; ne constitue pas un conseil en investissement "
                          "personnalisé.")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        if demo:
            canvas.setFillColor(colors.Color(0.85, 0.47, 0.02, alpha=0.18))
            canvas.setFont(st.bold, 44)
            canvas.translate(A4[0] / 2, A4[1] / 2)
            canvas.rotate(40)
            canvas.drawCentredString(0, 0, "DÉMONSTRATION")
            canvas.setFont(st.bold, 20)
            canvas.drawCentredString(0, -30, "données fictives")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=22 * mm, bottomMargin=18 * mm, title=b.request.title,
                            author=b.request.author, subject=b.request.label,
                            creator="ANNE CAPITAL PORTFOLIO OPTIMIZER")
    s: list[Any] = []

    # Couverture et présentation.
    s += [Spacer(1, 40 * mm), Paragraph(BRAND, st.cover_brand), Spacer(1, 4 * mm),
          Paragraph("Gestion quantitative d'actifs — BRVM / UEMOA", st.cover_sub),
          Spacer(1, 18 * mm), Paragraph(escape(b.request.title), st.cover_title),
          Spacer(1, 4 * mm), Paragraph(escape(b.request.label), st.cover_sub),
          Spacer(1, 16 * mm)]
    if demo:
        s.append(Paragraph("MODE DÉMONSTRATION — toutes les données de ce rapport sont "
                           "fictives et ne décrivent aucune société réelle.", st.warn))
    s.append(_table([["Élément", "Valeur"], *[[k, v] for k, v in b.presentation]], st,
                    [45 * mm, width - 45 * mm], align_right_from=2))
    s.append(PageBreak())

    n = 0

    def h(title: str) -> Paragraph:
        nonlocal n
        n += 1
        return Paragraph(f"{n}. {escape(title)}", st.h1)

    s.append(h("Synthèse"))
    s.append(_table([["Indicateur", "Valeur"],
                     *[[lab, fmt(v, k)] for lab, v, k in b.metrics]], st,
                    [95 * mm, 45 * mm]))
    s.append(Paragraph("Rendement et volatilité annualisés à partir des rendements observés ; "
                       "VaR/CVaR exprimées en perte positive sur une période de la fréquence "
                       "d'analyse.", st.small))
    s.append(Paragraph("Recommandations quantitatives", st.h2))
    s += _bullets(b.recommendations, st)
    s.append(Paragraph("Constats issus de règles explicites (seuils indiqués) ; ils ne "
                       "remplacent pas l'analyse fondamentale ni le jugement du gérant.",
                       st.small))
    if b.warnings:
        s.append(Paragraph("Avertissements", st.h2))
        s += _bullets(b.warnings, st, st.warn)

    s.append(h("Allocation"))
    a = b.allocation
    s.append(_table([["Symbole", "Société", "Secteur", "Poids", "Montant", "Bêta",
                      "Part du risque"],
                     *[[str(i), str(r["Société"]), str(r["Secteur"]), fmt(r["Poids"], "pct"),
                        fmt(r["Montant (FCFA)"], "fcfa"),
                        fmt(r["Bêta"], "num") if r["Bêta"] is not None else "n.d.",
                        fmt(r["Part du risque"], "pct")] for i, r in a.iterrows()]], st,
                    [16 * mm, 36 * mm, 33 * mm, 16 * mm, 28 * mm, 13 * mm, 25 * mm],
                    align_right_from=3))
    s.append(Spacer(1, 3 * mm))
    s.append(_img(figures.allocation(a["Poids"]), width * 0.9))

    s.append(h("Analyse sectorielle"))
    s.append(_table([["Secteur", "Poids"], *[[str(k), fmt(float(v), "pct")]
                                            for k, v in b.sectors.items()]], st,
                    [80 * mm, 30 * mm]))
    s.append(_img(figures.sectors(b.sectors), width * 0.85))

    s.append(h("Analyse des risques"))
    s.append(Paragraph("VaR et CVaR", st.h2))
    rl = b.risk_levels
    s.append(_table([list(rl.columns), *[[r["Niveau"], r["Horizon"],
                                          *[fmt(r[c], "pct") for c in rl.columns[2:]]]
                                         for _i, r in rl.iterrows()]], st,
                    align_right_from=2))
    s.append(KeepTogether([Paragraph("Contributions au risque", st.h2),
                           _img(figures.risk_contributions(a), width * 0.85)]))
    s.append(KeepTogether([Paragraph("Performance historique et replis", st.h2),
                           _img(figures.wealth(b.portfolio_returns), width * 0.9)]))
    s.append(Paragraph("Valeur simulée à pondérations constantes sur la période "
                       "d'estimation (base 100) — ce n'est pas la performance réelle d'un "
                       "portefeuille géré.", st.small))
    if not b.stresses.empty:
        s.append(Paragraph("Stress tests et scénarios", st.h2))
        s.append(_table([["Scénario", "Rendement", "Perte"],
                         *[[str(r["Scénario"]), fmt(r["Rendement du portefeuille"], "pct"),
                            fmt(r["Perte (FCFA)"], "fcfa")]
                           for _i, r in b.stresses.iterrows()]], st,
                        [90 * mm, 28 * mm, 38 * mm]))
        s.append(KeepTogether([_img(figures.stresses(b.stresses), width * 0.85)]))
    if b.corr_sensitivity is not None and not b.corr_sensitivity.empty:
        cs = b.corr_sensitivity
        s.append(Paragraph("Sensibilité aux corrélations", st.h2))
        s.append(_table([["λ", "Corrélation moyenne", "Volatilité", "VaR normale 95 %"],
                         *[[fmt(float(str(lam)), "num"), fmt(r["correlation_moyenne"], "num"),
                            fmt(r["volatilite"], "pct"), fmt(r["var95"], "pct")]
                           for lam, r in cs.iterrows()]], st, align_right_from=0))
        s.append(Paragraph("ρ(λ) = (1 − λ)·ρ + λ : λ = 1 simule la disparition de la "
                           "diversification observée lors des crises.", st.small))

    s.append(KeepTogether([h("Matrice de corrélation"),
                           _img(figures.correlation(b.correlation), min(width, 140 * mm))]))
    s.append(Paragraph("Corrélations des rendements de la période d'estimation (paires de "
                       "dates communes).", st.small))

    if b.frontier_table is not None and not b.frontier_table.empty:
        s.append(KeepTogether([h("Frontière efficiente"), _img(figures.frontier(
            b.frontier_table, b.frontier_points, b.request.label), width * 0.95)]))
        if b.frontier_points is not None:
            s.append(_table([["Portefeuille", "Volatilité", "Rendement espéré"],
                             *[[str(r["Portefeuille"]), fmt(r["Volatilité"], "pct"),
                                fmt(r["Rendement espéré"], "pct")]
                               for _i, r in b.frontier_points.iterrows()]], st,
                            [80 * mm, 30 * mm, 35 * mm]))
        s.append(Paragraph("Seuls les points dont le solveur a convergé et dont toutes les "
                           "contraintes ont été vérifiées sont tracés.", st.small))

    s.append(h("Méthodologie d'optimisation et de mesure"))
    s += _bullets(b.methodology, st)
    s.append(h("Données utilisées"))
    s += _bullets(b.data_used, st)
    s.append(h("Hypothèses"))
    s += _bullets(b.hypotheses, st)
    s.append(KeepTogether([h("Limites des modèles"), *_bullets(b.limits, st)]))

    doc.build(s, onFirstPage=page, onLaterPages=page)
    return path
