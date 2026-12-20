"""Classeur Excel du rapport (OpenPyXL) : valeurs numériques réelles, formats français."""

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from acpo.reporting import figures
from acpo.services.report_service import ReportBundle

NAVY = "0B1F3A"
BLUE = "1F6FEB"
AMBER = "B45309"
PCT = "0.00%"
FCFA = '#,##0" FCFA"'
NUM = "0.00"
HEAD_FILL = PatternFill("solid", fgColor=NAVY)
HEAD_FONT = Font(bold=True, color="FFFFFF")
FORMATS = {"pct": PCT, "fcfa": FCFA, "num": NUM, "int": "0"}
# Caractères qui font interpréter un texte comme formule par Excel/LibreOffice.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")


def neutralize_formulas(wb: Workbook, trusted: set[tuple[str, str]]) -> int:
    """Rend inertes les textes qui seraient lus comme formules (injection CSV/Excel).

    Les noms de sociétés, de portefeuilles ou de scénarios proviennent de fichiers
    importés, de saisies ou du site de la BRVM : un nom commençant par « = »
    deviendrait sinon une formule active (HYPERLINK, DDE…). Seules les formules
    écrites par ACPO, listées dans ``trusted`` (feuille, cellule), sont conservées.
    Renvoie le nombre de cellules neutralisées.
    """
    n = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if (isinstance(c.value, str) and c.value.startswith(_FORMULA_START)
                        and (ws.title, c.coordinate) not in trusted):
                    c.data_type = "s"   # stocké comme texte : affiché, jamais évalué
                    n += 1
    return n


def _banner(ws: Worksheet, title: str, b: ReportBundle) -> int:
    ws["A1"] = "ANNE CAPITAL ADVISORY"
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = f"{b.request.title} — {title}"
    ws["A2"].font = Font(bold=True, size=11, color=BLUE)
    ws["A3"] = f"{b.request.label} · généré le {b.created:%d/%m/%Y %H:%M}"
    ws["A3"].font = Font(italic=True, color="6B7280")
    row = 4
    if b.demo:
        ws["A4"] = "MODE DÉMONSTRATION — données FICTIVES"
        ws["A4"].font = Font(bold=True, color=AMBER)
        row = 5
    return row + 1


def _header(ws: Worksheet, row: int, cols: Sequence[str]) -> None:
    for j, c in enumerate(cols, start=1):
        cell = ws.cell(row=row, column=j, value=c)
        cell.fill, cell.font = HEAD_FILL, HEAD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _write_frame(ws: Worksheet, row: int, df: pd.DataFrame, formats: dict[str, str],
                 index_label: str | None = None) -> int:
    cols = ([index_label] if index_label else []) + [str(c) for c in df.columns]
    _header(ws, row, cols)
    for i, (idx, r) in enumerate(df.iterrows(), start=row + 1):
        values: list[Any] = ([str(idx)] if index_label else []) + list(r.to_numpy())
        for j, v in enumerate(values, start=1):
            if v is not None and not isinstance(v, str) and pd.isna(v):
                v = None
            elif hasattr(v, "item"):
                v = v.item()
            cell = ws.cell(row=i, column=j, value=v)
            name = cols[j - 1]
            if name in formats:
                cell.number_format = formats[name]
    return row + len(df) + 2


def _lines(ws: Worksheet, row: int, title: str, items: Sequence[str]) -> int:
    ws.cell(row=row, column=1, value=title).font = Font(bold=True, color=BLUE, size=11)
    for k, x in enumerate(items, start=row + 1):
        c = ws.cell(row=k, column=1, value=f"• {x}")
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=k, start_column=1, end_row=k, end_column=8)
        ws.row_dimensions[k].height = 15 * max(1, len(x) // 110 + 1)
    return row + len(items) + 2


def _widths(ws: Worksheet, widths: Sequence[float]) -> None:
    for j, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(j)].width = w


def _image(ws: Worksheet, png: bytes, anchor: str, width_px: int = 640) -> None:
    img = XLImage(io.BytesIO(png))
    ratio = img.height / img.width
    img.width, img.height = width_px, int(width_px * ratio)
    ws.add_image(img, anchor)


def write_excel(b: ReportBundle, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    trusted: set[tuple[str, str]] = set()

    ws = wb.active
    assert ws is not None
    ws.title = "Synthèse"
    r = _banner(ws, "Synthèse", b)
    _header(ws, r, ["Élément", "Valeur"])
    for k, (lab, val) in enumerate(b.presentation, start=r + 1):
        ws.cell(row=k, column=1, value=lab)
        ws.cell(row=k, column=2, value=val)
    r += len(b.presentation) + 2
    _header(ws, r, ["Indicateur", "Valeur"])
    for k, (lab, v, kind) in enumerate(b.metrics, start=r + 1):
        ws.cell(row=k, column=1, value=lab)
        c = ws.cell(row=k, column=2, value=None if v is None else float(v))
        c.number_format = FORMATS[kind]
        if v is None:
            ws.cell(row=k, column=3, value="non disponible")
    r += len(b.metrics) + 2
    r = _lines(ws, r, "Recommandations quantitatives", b.recommendations)
    if b.warnings:
        _lines(ws, r, "Avertissements", b.warnings)
    _widths(ws, [42, 60, 16, 12, 12, 12, 12, 12])

    ws = wb.create_sheet("Allocation")
    r = _banner(ws, "Allocation", b)
    end = _write_frame(ws, r, b.allocation, {
        "Poids": PCT, "Montant (FCFA)": FCFA, "Bêta": NUM, "Contribution au risque": PCT,
        "Part du risque": PCT}, index_label="Symbole")
    tr = end - 2
    ws.cell(row=tr + 1, column=1, value="Total").font = Font(bold=True)
    for col, fmt_ in ((4, PCT), (5, FCFA), (7, PCT), (8, PCT)):
        letter = get_column_letter(col)
        c = ws.cell(row=tr + 1, column=col,
                    value=f"=SUM({letter}{r + 1}:{letter}{tr})")
        trusted.add((ws.title, c.coordinate))
        c.number_format, c.font = fmt_, Font(bold=True)
    _widths(ws, [12, 30, 28, 11, 18, 9, 14, 14])
    _image(ws, figures.allocation(b.allocation["Poids"]), f"A{tr + 4}")

    ws = wb.create_sheet("Secteurs")
    r = _banner(ws, "Analyse sectorielle", b)
    _write_frame(ws, r, b.sectors.rename("Poids").to_frame(), {"Poids": PCT},
                 index_label="Secteur")
    _widths(ws, [34, 12])
    _image(ws, figures.sectors(b.sectors), "D6", 560)

    ws = wb.create_sheet("Risque")
    r = _banner(ws, "Analyse des risques", b)
    rl = b.risk_levels.set_index("Niveau")
    r = _write_frame(ws, r, rl, {c: PCT for c in rl.columns if c != "Horizon"},
                     index_label="Niveau")
    if not b.stresses.empty:
        ws.cell(row=r, column=1, value="Stress tests").font = Font(bold=True, color=BLUE)
        r = _write_frame(ws, r + 1, b.stresses.set_index("Scénario"), {
            "Rendement du portefeuille": PCT, "Perte (FCFA)": FCFA}, index_label="Scénario")
    if b.corr_sensitivity is not None:
        ws.cell(row=r, column=1, value="Sensibilité aux corrélations (λ)").font = Font(
            bold=True, color=BLUE)
        cs = b.corr_sensitivity.rename(columns={
            "correlation_moyenne": "Corrélation moyenne", "volatilite": "Volatilité",
            "var95": "VaR normale 95 %"})
        r = _write_frame(ws, r + 1, cs, {"Corrélation moyenne": NUM, "Volatilité": PCT,
                                         "VaR normale 95 %": PCT}, index_label="λ")
    _widths(ws, [38, 52, 18, 18, 16, 16, 18])
    _image(ws, figures.risk_contributions(b.allocation), f"A{r + 1}")

    ws = wb.create_sheet("Corrélation")
    r = _banner(ws, "Matrice de corrélation", b)
    corr = b.correlation
    _write_frame(ws, r, corr, {str(c): NUM for c in corr.columns}, index_label="Titre")
    n = len(corr)
    if n:
        rng = f"B{r + 1}:{get_column_letter(n + 1)}{r + n}"
        ws.conditional_formatting.add(rng, ColorScaleRule(
            start_type="num", start_value=-1, start_color="2166AC", mid_type="num",
            mid_value=0, mid_color="FFFFFF", end_type="num", end_value=1, end_color="B2182B"))
    _widths(ws, [12] + [10] * n)

    if b.frontier_table is not None and not b.frontier_table.empty:
        ws = wb.create_sheet("Frontière")
        r = _banner(ws, "Frontière efficiente", b)
        ft = b.frontier_table.rename(columns={
            "cible": "Rendement cible", "rendement": "Rendement espéré",
            "volatilite": "Volatilité", "sharpe": "Sharpe", "titres": "Titres",
            "statut": "Statut solveur"})
        r = _write_frame(ws, r, ft, {"Rendement cible": PCT, "Rendement espéré": PCT,
                                     "Volatilité": PCT, "Sharpe": NUM})
        if b.frontier_points is not None:
            r = _write_frame(ws, r, b.frontier_points.set_index("Portefeuille"),
                             {"Volatilité": PCT, "Rendement espéré": PCT},
                             index_label="Portefeuille")
        _widths(ws, [24, 18, 14, 10, 8, 30])
        _image(ws, figures.frontier(b.frontier_table, b.frontier_points, b.request.label),
               "H6")

    ws = wb.create_sheet("Rendements")
    r = _banner(ws, "Rendements du portefeuille (pondérations constantes)", b)
    pr = b.portfolio_returns.rename("Rendement").to_frame()
    pr["Valeur (base 100)"] = (1 + pr["Rendement"].fillna(0)).cumprod() * 100
    pr.index = [d.date() for d in pd.DatetimeIndex(pr.index)]
    _write_frame(ws, r, pr, {"Rendement": PCT, "Valeur (base 100)": NUM}, index_label="Date")
    for row in ws.iter_rows(min_row=r + 1, max_col=1):
        row[0].number_format = "DD/MM/YYYY"
    _widths(ws, [14, 14, 18])

    ws = wb.create_sheet("Méthode et limites")
    r = _banner(ws, "Méthodologie, données, hypothèses et limites", b)
    r = _lines(ws, r, "Méthodologie", b.methodology)
    r = _lines(ws, r, "Données utilisées", b.data_used)
    r = _lines(ws, r, "Hypothèses", b.hypotheses)
    _lines(ws, r, "Limites des modèles", b.limits)
    _widths(ws, [16] * 8)

    wb.properties.creator = "ANNE CAPITAL ADVISORY"
    wb.properties.title = b.request.title
    neutralize_formulas(wb, trusted)
    wb.save(path)
    return path
