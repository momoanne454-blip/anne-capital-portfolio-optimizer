"""Vue « Gestion des risques » : tableau de bord des risques d'un portefeuille donné."""

from __future__ import annotations

from html import escape

import pandas as pd
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from acpo.core.enums import Frequency
from acpo.persistence.repositories import SecurityRepository
from acpo.quant.covariance import CovarianceMethod
from acpo.services.app_context import AppContext
from acpo.services.optimization_service import sector_label
from acpo.services.risk_service import RiskOutcome, RiskRequest, run_risk
from acpo.ui import charts
from acpo.ui.views.base import View
from acpo.ui.widgets.common import ChartCard, DataTable, KpiCard, hrow, notice, section
from acpo.ui.widgets.portfolio_editor import PortfolioEditor
from acpo.ui.workers import run_task

UNITS = {Frequency.DAILY: "séances", Frequency.WEEKLY: "semaines", Frequency.MONTHLY: "mois"}


def fpct(x: float | None, d: int = 2, sign: bool = False) -> str:
    if x is None or pd.isna(x):
        return "n.d."
    return (f"{x * 100:+.{d}f} %" if sign else f"{x * 100:.{d}f} %").replace(".", ",")


def fnum(x: float, d: int = 0) -> str:
    return f"{x:,.{d}f}".replace(",", "\u202f").replace(".", ",")


def _f2(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def _num(v: object) -> float | str:
    """Valeur numérique pour un DataTable (tri correct), « n.d. » si absente."""
    if v is None:
        return "n.d."
    x = float(v)  # type: ignore[arg-type]
    return "n.d." if pd.isna(x) else x


def form_card() -> tuple[QFrame, QFormLayout]:
    fr = QFrame()
    fr.setObjectName("card")
    lay = QFormLayout(fr)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setHorizontalSpacing(18)
    lay.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    return fr, lay


def pct_spin(lo: float, hi: float, val: float, dec: int = 1) -> QDoubleSpinBox:
    sp = QDoubleSpinBox()
    sp.setRange(lo, hi)
    sp.setDecimals(dec)
    sp.setSuffix(" %")
    sp.setValue(val)
    return sp


def capital_spin() -> QDoubleSpinBox:
    sp = QDoubleSpinBox()
    sp.setRange(10_000, 1e13)
    sp.setDecimals(0)
    sp.setGroupSeparatorShown(True)
    sp.setSuffix(" FCFA")
    sp.setValue(10_000_000)
    return sp


def freq_combo() -> QComboBox:
    c = QComboBox()
    for fq in (Frequency.WEEKLY, Frequency.MONTHLY, Frequency.DAILY):
        c.addItem(fq.label, fq.value)
    return c


def parse_shocks(text: str) -> tuple[float, ...]:
    """« -10 ; -20 » → (-0,10, -0,20). Lève ValueError si un élément est illisible."""
    out = []
    for part in text.replace("%", " ").split(";"):
        p = part.strip().replace(" ", "").replace(",", ".")
        if not p:
            continue
        try:
            out.append(float(p) / 100)
        except ValueError:
            raise ValueError(f"Choc illisible : « {part.strip()} » "
                             "(exemple : -10 ; -20).") from None
    return tuple(out)


class RiskView(View):
    title = "Gestion des risques"
    subtitle = "VaR, CVaR, contributions au risque, concentration, liquidité et stress tests"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.outcome: RiskOutcome | None = None
        self.status = notice("")
        self.body.addWidget(self.status)
        self.body.addWidget(section("Portefeuille analysé"))
        self.editor = PortfolioEditor(ctx)
        self.body.addWidget(self.editor)

        c1, f1 = form_card()
        self.capital = capital_spin()
        self.freq = freq_combo()
        self.cov = QComboBox()
        for cm in CovarianceMethod:
            self.cov.addItem(cm.value, cm.value)
        self.cov.setCurrentIndex(1)
        self.horizon = QSpinBox()
        self.horizon.setRange(1, 260)
        self.horizon.setValue(4)
        self.horizon.setToolTip("VaR paramétrique sur plusieurs périodes (racine du temps).")
        f1.addRow("Capital du portefeuille", self.capital)
        f1.addRow("Fréquence des rendements", self.freq)
        f1.addRow("Estimateur de covariance", self.cov)
        f1.addRow("Horizon de VaR (périodes)", self.horizon)

        c2, f2 = form_card()
        self.liq_on = QCheckBox("Analyser la liquidité")
        self.part = pct_spin(0.1, 100, 10.0)
        self.part.setToolTip("Part maximale de la valeur moyenne échangée par jour que le "
                             "portefeuille peut représenter lors d'une vente.")
        self.days = QDoubleSpinBox()
        self.days.setRange(1, 250)
        self.days.setDecimals(0)
        self.days.setValue(5)
        self.days.setSuffix(" jours")
        self.trade_min = pct_spin(0, 100, 50.0)
        for lw in (self.part, self.days, self.trade_min):
            lw.setEnabled(False)
            self.liq_on.toggled.connect(lw.setEnabled)
        f2.addRow(self.liq_on)
        f2.addRow("Participation au volume", self.part)
        f2.addRow("Délai de liquidation acceptable", self.days)
        f2.addRow("Taux de séances avec échanges min.", self.trade_min)

        c3, f3 = form_card()
        self.shocks = QLineEdit("-10 ; -20 ; -30")
        self.shocks.setToolTip("Baisses uniformes hypothétiques (en %), séparées par « ; ».")
        self.mkt_on = QCheckBox("Choc de marché via les bêtas")
        self.mkt = pct_spin(-99, 50, -20.0)
        self.mkt.setEnabled(False)
        self.mkt_on.setChecked(False)
        self.mkt_on.toggled.connect(self.mkt.setEnabled)
        self.sec_on = QCheckBox("Choc sectoriel")
        self.sec = QComboBox()
        self.sec_shock = pct_spin(-99, 50, -25.0)
        for w in (self.sec, self.sec_shock):
            w.setEnabled(False)
            self.sec_on.toggled.connect(w.setEnabled)
        f3.addRow("Baisses uniformes (%)", self.shocks)
        f3.addRow(hrow(self.mkt_on, self.mkt))
        # Secteur sur sa propre ligne : « Consommation discrétionnaire » reste lisible.
        f3.addRow(self.sec_on)
        f3.addRow(hrow(self.sec, self.sec_shock, stretch_last=True))
        hint = QLabel("Scénarios hypothétiques choisis par l'analyste : ce ne sont pas des "
                      "prévisions. Les pires périodes historiques (1, 4 et 13 périodes) sont "
                      "toujours calculées.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        f3.addRow(hint)
        self.body.addWidget(hrow(self._titled("Paramètres", c1),
                                 self._titled("Liquidité (BRVM)", c2),
                                 self._titled("Stress tests", c3), stretch_last=True))

        self.run_btn = QPushButton("Analyser les risques")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        self.body.addWidget(hrow(self.run_btn))
        self.warn = notice("", "warning")
        self.warn.hide()
        self.body.addWidget(self.warn)

        self.k_vol = KpiCard("Volatilité annuelle")
        self.k_var95 = KpiCard("VaR 95 % historique")
        self.k_cvar95 = KpiCard("CVaR 95 % historique")
        self.k_var99 = KpiCard("VaR 99 % historique")
        self.k_cvar99 = KpiCard("CVaR 99 % historique")
        self.k_dd = KpiCard("Perte maximale (drawdown)")
        self.body.addWidget(hrow(self.k_vol, self.k_var95, self.k_cvar95, self.k_var99,
                                 self.k_cvar99, self.k_dd, stretch_last=True))
        self.k_neff = KpiCard("Nombre effectif de titres")
        self.k_sec = KpiCard("Secteur principal")
        self.k_skew = KpiCard("Asymétrie (skewness)")
        self.k_kurt = KpiCard("Kurtosis excédentaire")
        self.k_illiq = KpiCard("Poids peu liquide")
        self.body.addWidget(hrow(self.k_neff, self.k_sec, self.k_skew, self.k_kurt,
                                 self.k_illiq, stretch_last=True))

        self.body.addWidget(section("VaR et CVaR — trois méthodes"))
        self.var_table = DataTable(["Mesure", "Horizon", "VaR historique", "CVaR historique",
                                    "VaR normale", "CVaR normale", "VaR Cornish-Fisher"],
                                   stretch_column=0, formats={j: fpct for j in range(2, 7)})
        self.var_table.setMinimumHeight(150)
        self.body.addWidget(self.var_table)

        self.contrib_chart = charts.ChartCanvas(330)
        self.sector_chart = charts.ChartCanvas(330)
        self.body.addWidget(hrow(
            ChartCard("Poids et contribution au risque", self.contrib_chart,
                      "Un titre dont la part du risque dépasse son poids concentre le risque."),
            ChartCard("Concentration sectorielle", self.sector_chart), stretch_last=True))
        self.body.addWidget(section("Contributions au risque par titre"))
        self.contrib = DataTable(["Symbole", "Société", "Secteur", "Poids", "Bêta",
                                  "Contribution marginale", "Contribution à la volatilité",
                                  "Part du risque", "Contribution CVaR 95 %"], stretch_column=1,
                                 formats={3: fpct, 4: _f2, 5: fpct, 6: fpct,
                                          7: lambda v: fpct(v, 1), 8: fpct})
        self.contrib.setMinimumHeight(240)
        self.body.addWidget(self.contrib)

        self.body.addWidget(section("Exposition aux titres peu liquides"))
        self.liq_note = QLabel("Cochez « Analyser la liquidité » pour estimer les délais de "
                               "liquidation.")
        self.liq_note.setObjectName("muted")
        self.liq_note.setWordWrap(True)
        self.body.addWidget(self.liq_note)
        self.liq = DataTable(["Symbole", "Poids", "Montant (FCFA)",
                              "Valeur moyenne échangée/jour", "Séances avec échanges",
                              "Jours pour liquider", "Statut"], stretch_column=6,
                             formats={1: fpct, 2: fnum, 3: fnum, 4: lambda v: fpct(v, 0),
                                      5: lambda v: fnum(v, 1)})
        self.liq.setMinimumHeight(220)
        self.body.addWidget(self.liq)

        self.body.addWidget(section("Stress tests et scénarios"))
        self.stress_chart = charts.ChartCanvas(320)
        self.body.addWidget(ChartCard("Rendement du portefeuille par scénario",
                                      self.stress_chart))
        self.stress = DataTable(["Scénario", "Rendement", "Perte (FCFA)", "Description et "
                                 "hypothèses"], stretch_column=3,
                                formats={1: lambda v: fpct(v, 2, sign=True), 2: fnum})
        self.stress.setMinimumHeight(240)
        self.body.addWidget(self.stress)

        self.body.addWidget(section("Sensibilité aux corrélations"))
        self.corr_chart = charts.ChartCanvas(300)
        self.body.addWidget(ChartCard(
            "Risque si les corrélations augmentent", self.corr_chart,
            "En crise, les titres tendent à baisser ensemble : la diversification diminue. "
            "Corrélations déformées ρ(λ) = (1 − λ)·ρ + λ, volatilités inchangées."))
        self.corr = DataTable(["λ", "Corrélation moyenne", "Volatilité annuelle",
                               "VaR 95 % (une période)"], stretch_column=3,
                              formats={0: _f2, 1: _f2, 2: fpct, 3: fpct})
        self.corr.setMinimumHeight(200)
        self.body.addWidget(self.corr)

        self.body.addWidget(section("Hypothèses et limites"))
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setObjectName("muted")
        self.body.addWidget(self.notes)
        self._clear()

    @staticmethod
    def _titled(title: str, w: QFrame) -> QFrame:
        box = QFrame()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(section(title))
        lay.addWidget(w, 1)
        return box

    # ------------------------------------------------------------------ cycle de vie

    def refresh(self) -> None:
        self.editor.refresh()
        n = len(self.editor.symbols())
        self.status.setText(
            f"{n} titre(s) disposent d'un historique suffisant. Saisissez les pondérations ou "
            "reprenez la dernière optimisation." if n else
            "Aucun historique de cours suffisant : importez des données dans « Données de "
            "marché ».")
        current = self.sec.currentText()
        secs = sorted({sector_label(s) for s in SecurityRepository(self.ctx.db).find()})
        self.sec.clear()
        self.sec.addItems(secs)
        if current in secs:
            self.sec.setCurrentText(current)

    def build_request(self) -> RiskRequest:
        weights = self.editor.raw_weights()
        shocks = parse_shocks(self.shocks.text())
        return RiskRequest(
            weights, capital=self.capital.value(), frequency=Frequency(self.freq.currentData()),
            cov_method=CovarianceMethod(self.cov.currentData()), horizon=self.horizon.value(),
            participation=self.part.value() / 100 if self.liq_on.isChecked() else None,
            max_liquidation_days=self.days.value() if self.liq_on.isChecked() else None,
            min_trading_ratio=self.trade_min.value() / 100 if self.liq_on.isChecked() else None,
            uniform_shocks=shocks,
            market_shock=self.mkt.value() / 100 if self.mkt_on.isChecked() else None,
            sector_shocks=({self.sec.currentText(): self.sec_shock.value() / 100}
                           if self.sec_on.isChecked() and self.sec.currentText() else {}))

    def run(self) -> None:
        try:
            req = self.build_request()
        except ValueError as exc:
            QMessageBox.warning(self, "Saisie invalide", str(exc))
            return
        ctx = self.ctx
        self.run_btn.setEnabled(False)
        self.run_btn.setText("Analyse en cours…")

        def job() -> RiskOutcome:
            with ctx.open_worker_db() as wdb:
                return run_risk(wdb, ctx.settings, req)

        run_task(job, self._done, self._failed)

    def _idle(self) -> None:
        self.run_btn.setEnabled(True)
        self.run_btn.setText("Analyser les risques")

    def _failed(self, msg: str) -> None:
        self._idle()
        QMessageBox.warning(self, "Analyse des risques impossible", msg)

    def _done(self, out: RiskOutcome) -> None:
        self._idle()
        self.show_outcome(out)

    # ------------------------------------------------------------------ affichage

    def _clear(self) -> None:
        for k in (self.k_vol, self.k_var95, self.k_cvar95, self.k_var99, self.k_cvar99,
                  self.k_dd, self.k_neff, self.k_sec, self.k_skew, self.k_kurt, self.k_illiq):
            k.set("—", "")
        for c in (self.contrib_chart, self.sector_chart, self.stress_chart, self.corr_chart):
            c.empty("Lancez l'analyse des risques.")

    def show_outcome(self, out: RiskOutcome) -> None:
        self.outcome = out
        rep, req = out.report, out.request
        unit = UNITS[req.frequency]
        per = {"semaines": "semaine", "séances": "séance", "mois": "mois"}[unit]
        cap = req.capital
        if out.warnings:
            self.warn.setText("<br>".join(f"• {escape(w)}" for w in out.warnings))
            self.warn.show()
        else:
            self.warn.hide()
        lv = {round(x.level, 4): x for x in rep.levels}
        l95, l99 = lv.get(0.95), lv.get(0.99)
        self.k_vol.set(fpct(rep.vol_annual), f"{rep.n_obs} périodes, "
                       f"{rep.start:%d/%m/%Y} → {rep.end:%d/%m/%Y}")
        for k, x, attr in ((self.k_var95, l95, "var_hist"), (self.k_cvar95, l95, "cvar_hist"),
                           (self.k_var99, l99, "var_hist"), (self.k_cvar99, l99, "cvar_hist")):
            if x is None:
                k.set("n.d.", "")
            else:
                v = float(getattr(x, attr))
                if v >= 0:
                    k.set(fpct(v), f"perte ≈ {fnum(v * cap)} FCFA sur une {per}", "#EF4444")
                else:
                    k.set("Aucune perte", f"gain de {fpct(-v)} au seuil retenu", "#22C55E")
        self.k_dd.set(fpct(rep.max_drawdown), "sur l'historique analysé", "#EF4444")
        self.k_neff.set(f"{rep.effective_n:.1f}".replace(".", ","),
                        f"HHI = {rep.hhi:.3f} sur {len(out.weights)} titres".replace(".", ","))
        if not rep.sector_weights.empty:
            top = rep.sector_weights.sort_values(ascending=False)
            self.k_sec.set(fpct(float(top.iloc[0]), 1), str(top.index[0]))
        self.k_skew.set(f"{rep.skewness:.2f}".replace(".", ","),
                        "queue gauche plus longue" if rep.skewness < 0 else "")
        self.k_kurt.set(f"{rep.excess_kurtosis:.2f}".replace(".", ","),
                        "queues épaisses" if rep.excess_kurtosis > 1 else "")
        if out.liquidity is not None:
            ill = float(out.liquidity.loc[out.liquidity["peu_liquide"], "poids"].sum())
            self.k_illiq.set(fpct(ill, 1), "du portefeuille", "#F5B700" if ill > 0 else None)
        else:
            self.k_illiq.set("—", "analyse non demandée")

        rows: list[list[object]] = []
        for lst, h in ((rep.levels, f"1 {per}"), (rep.horizon_levels, f"{rep.horizon} {unit}")):
            for x in lst:
                rows.append([f"{x.level * 100:g} %".replace(".", ","), h,
                             *[_num(v) for v in (x.var_hist, x.cvar_hist, x.var_normal,
                                                 x.cvar_normal, x.var_cornish_fisher)]])
        self.var_table.fill(rows)

        ct = rep.contributions
        charts.draw_risk_contrib(self.contrib_chart, ct)
        charts.draw_donut(self.sector_chart, rep.sector_weights, str(len(rep.sector_weights)),
                          "secteurs")
        crow: list[list[object]] = []
        for s, r in ct.sort_values("part_risque", ascending=False).iterrows():
            b = out.betas.get(str(s))
            crow.append([str(s), out.names.get(str(s), str(s)), out.sectors.get(str(s), ""),
                         _num(r["poids"]), _num(b), _num(r["contribution_marginale"]),
                         _num(r["contribution"]), _num(r["part_risque"]),
                         _num(r["contribution_cvar95"])])
        self.contrib.fill(crow)

        if out.liquidity is None:
            self.liq.fill([])
            self.liq_note.setText("Cochez « Analyser la liquidité » pour estimer les délais de "
                                  "liquidation.")
        else:
            self.liq_note.setText(
                f"Délai = montant ÷ ({fnum(req.participation * 100 if req.participation else 0)}"
                " % × valeur moyenne échangée par séance). Un titre est « peu liquide » au-delà "
                f"de {fnum(req.max_liquidation_days or 0)} jours ou si la part de séances avec "
                "échanges est trop faible.")
            lrows: list[list[object]] = []
            colors: dict[tuple[int, int], str] = {}
            for i, (s, r) in enumerate(out.liquidity.iterrows()):
                bad = bool(r["peu_liquide"])
                lrows.append([str(s), *[_num(r[c]) for c in (
                    "poids", "montant", "valeur_moyenne", "taux_echange", "jours_liquidation")],
                    "Peu liquide" if bad else "Liquide"])
                colors[(i, 6)] = "#F5B700" if bad else "#22C55E"
            self.liq.fill(lrows, colors)

        charts.draw_stress(self.stress_chart, [(sr.name, sr.portfolio_return)
                                               for sr in out.stresses])
        srows: list[list[object]] = []
        scol: dict[tuple[int, int], str] = {}
        for i, sr in enumerate(out.stresses):
            srows.append([sr.name, sr.portfolio_return, max(sr.loss(cap), 0.0),
                          " ".join([sr.description, *sr.assumptions])])
            scol[(i, 1)] = "#EF4444" if sr.portfolio_return < 0 else "#22C55E"
        self.stress.fill(srows, scol)
        self.stress.resizeRowsToContents()
        self.stress.fit_height()

        charts.draw_corr_sensitivity(self.corr_chart, out.correlation)
        self.corr.fill([[float(str(lam)), _num(r["correlation_moyenne"]), _num(r["volatilite"]),
                         _num(r["var95"])] for lam, r in out.correlation.iterrows()])
        self.notes.setText("\n".join(f"• {n}" for n in rep.notes))
