"""Rapports PDF et Excel : contenu recalculé, cohérent et marqué."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from acpo.core.config import RiskFreeRate, Settings
from acpo.core.enums import DataMode
from acpo.core.errors import ACPOError
from acpo.persistence.db import Database
from acpo.persistence.repositories import PortfolioRepository
from acpo.portfolio.ledger import Transaction, TxnKind
from acpo.reporting.excel import write_excel
from acpo.reporting.pdf import write_pdf
from acpo.services.demo_data import generate_demo_data
from acpo.services.report_service import ReportRequest, build_report, portfolio_weights

END = date(2026, 12, 18)
W = {"DMBNK": 0.3, "DMTEL": 0.3, "DMAGR": 0.2, "DMENR": 0.2}


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Database:
    db = Database.open(tmp_path_factory.mktemp("rep") / "d.sqlite", DataMode.DEMO)
    generate_demo_data(db, end=END)
    return db


def settings(rf: bool = True) -> Settings:
    s = replace(Settings(), data_mode=DataMode.DEMO)
    return replace(s, risk_free=RiskFreeRate(0.045, date(2026, 12, 1), "Taux FICTIF")) if rf \
        else s


def test_bundle_is_consistent(demo: Database) -> None:
    b = build_report(demo, settings(), ReportRequest(W, "Test", "test", capital=1e7))
    a = b.allocation
    assert a["Poids"].sum() == pytest.approx(1.0)
    assert a["Montant (FCFA)"].sum() == pytest.approx(1e7)
    assert a["Part du risque"].sum() == pytest.approx(1.0)
    assert a["Contribution au risque"].sum() == pytest.approx(b.metric("Volatilité annualisée"))
    sharpe = b.metric("Ratio de Sharpe")
    mu, vol = b.metric("Rendement annualisé (historique)"), b.metric("Volatilité annualisée")
    assert sharpe == pytest.approx((mu - 0.045) / vol)  # type: ignore[operator]
    assert b.metric("CVaR historique 95 %") >= b.metric("VaR historique 95 %")  # type: ignore[operator]
    assert b.frontier_table is not None and not b.frontier_table.empty
    assert b.demo and "FICTIVES" in b.data_used[0]
    assert len(b.correlation) == 4 and b.recommendations and b.limits


def test_no_sharpe_without_documented_rf(demo: Database) -> None:
    b = build_report(demo, settings(rf=False), ReportRequest(W, "Test", "test",
                                                             with_frontier=False))
    assert b.metric("Ratio de Sharpe") is None
    assert any("non documenté" in r for r in b.recommendations)
    assert b.frontier_table is None


def test_pdf_and_excel_render(demo: Database, tmp_path: Path) -> None:
    b = build_report(demo, settings(), ReportRequest(W, "Portefeuille test", "test"))
    pdf = write_pdf(b, tmp_path / "r.pdf")
    reader = PdfReader(str(pdf))
    text = " ".join(p.extract_text() for p in reader.pages)
    assert len(reader.pages) >= 5
    for needle in ("ANNE CAPITAL ADVISORY", "Synthèse", "Allocation", "Frontière efficiente",
                   "Limites des modèles", "Recommandations quantitatives", "DÉMONSTRATION"):
        assert needle in text, needle
    xl = write_excel(b, tmp_path / "r.xlsx")
    wb = load_workbook(xl)
    assert {"Synthèse", "Allocation", "Secteurs", "Risque", "Corrélation", "Frontière",
            "Rendements", "Méthode et limites"} <= set(wb.sheetnames)
    ws = wb["Allocation"]
    weights = [ws.cell(row=r, column=4).value for r in range(1, ws.max_row + 1)]
    nums = [v for v in weights if isinstance(v, float)]
    assert sum(nums) == pytest.approx(1.0)
    assert ws.cell(row=7, column=4).number_format == "0.00%"
    assert "DÉMONSTRATION" in str(wb["Synthèse"]["A4"].value)


def test_portfolio_weights_exclude_cash(demo: Database) -> None:
    repo = PortfolioRepository(demo)
    pid = repo.create("Rapport")
    d0 = date(2025, 1, 6)
    repo.add(pid, Transaction(d0, TxnKind.DEPOSIT, amount=10_000_000))
    repo.add(pid, Transaction(d0, TxnKind.BUY, "DMBNK", 100, 5000))
    repo.add(pid, Transaction(d0, TxnKind.BUY, "DMTEL", 100, 10000))
    w, src, mv = portfolio_weights(demo, pid, END)
    assert sum(w.values()) == pytest.approx(1.0) and set(w) == {"DMBNK", "DMTEL"}
    assert "trésorerie" in src and mv > 0
    with pytest.raises(ACPOError, match="cible"):
        portfolio_weights(demo, pid, END, target=True)


def test_report_figures_ignore_dark_ui_theme() -> None:
    import io

    import matplotlib as mpl
    import numpy as np
    import pandas as pd
    from PIL import Image

    from acpo.reporting import figures

    with mpl.rc_context({"legend.labelcolor": "#FFFFFF", "text.color": "#FFFFFF",
                         "figure.facecolor": "#000000", "axes.facecolor": "#000000"}):
        png = figures.sectors(pd.Series({"A": 0.6, "B": 0.4}))
    im = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    right = im[:, im.shape[1] // 2:]
    dark = (right.sum(axis=2) < 200).mean()
    assert dark > 0.001  # le texte de légende est sombre sur fond blanc
    assert (im[0, 0] == 255).all()


def test_user_guide_pdf(tmp_path: Path) -> None:
    from acpo.reporting.guide import build_guide, guide_source

    pdf = build_guide(guide_source(), tmp_path / "guide.pdf")
    text = " ".join(p.extract_text() for p in PdfReader(str(pdf)).pages)
    assert "Guide d'utilisation" in text and "Installation" in text and "autotest" in text
