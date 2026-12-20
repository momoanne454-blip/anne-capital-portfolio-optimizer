from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QWidget

from acpo.core.errors import ACPOError
from acpo.persistence.repositories import (
    PortfolioRepository,
    PriceRepository,
    SecurityRepository,
    SnapshotRepository,
)
from acpo.services import portfolio_service as ps
from acpo.services.app_context import AppContext
from acpo.ui import charts, theme
from acpo.ui.views.base import View
from acpo.ui.widgets.common import ChartCard, KpiCard, TickerBar, notice, section

INDEX_NAMES = {"BRVM-C": "BRVM Composite", "BRVM-30": "BRVM 30", "BRVM-PRES": "BRVM Prestige"}


def _arrow(pct: float | None) -> tuple[str, str]:
    if pct is None:
        return "", ""
    if abs(pct) < 1e-12:
        return "■ 0,00 %", "flat"
    return (f"▲ {charts.fr(pct, 2, True)} %", "up") if pct > 0 else (
        f"▼ {charts.fr(pct, 2, True)} %", "down")


def _billions(v: float) -> str:
    return f"{charts.fr(v / 1e9, 2 if v < 1e11 else 0)} Mds FCFA"


class DashboardView(View):
    title = "Tableau de bord"
    subtitle = "Séance BRVM, état du marché et des données"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.ticker = TickerBar()
        self.body.addWidget(self.ticker)

        kpis = QWidget()
        kl = QGridLayout(kpis)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(12)
        self.k_cap = KpiCard("CAPITALISATION ACTIONS")
        self.k_val = KpiCard("VALEUR DES TRANSACTIONS")
        self.k_breadth = KpiCard("HAUSSES · BAISSES · INCHANGÉS")
        self.k_data = KpiCard("TITRES SUIVIS")
        for i, k in enumerate((self.k_cap, self.k_val, self.k_breadth, self.k_data)):
            kl.addWidget(k, 0, i)
        self.body.addWidget(kpis)

        grid_w = QWidget()
        grid = QGridLayout(grid_w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        self.c_map = charts.ChartCanvas(400)
        self.c_breadth = charts.ChartCanvas(400)
        self.c_up = charts.ChartCanvas(240)
        self.c_down = charts.ChartCanvas(240)
        self.c_sector = charts.ChartCanvas(240)
        self.card_map = ChartCard("Carte du marché — variation du jour par secteur", self.c_map)
        self.card_breadth = ChartCard("Largeur du marché", self.c_breadth)
        self.card_up = ChartCard("Plus fortes hausses", self.c_up)
        self.card_down = ChartCard("Plus fortes baisses", self.c_down)
        self.card_sector = ChartCard("Secteurs — nombre de titres et variation moyenne",
                                     self.c_sector)
        grid.addWidget(self.card_map, 0, 0, 1, 2)
        grid.addWidget(self.card_breadth, 0, 2)
        grid.addWidget(self.card_up, 1, 0)
        grid.addWidget(self.card_down, 1, 1)
        grid.addWidget(self.card_sector, 1, 2)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        self.body.addWidget(grid_w)

        self.body.addWidget(section("Mon portefeuille"))
        self.pf_pick = QComboBox()
        self.pf_pick.setMinimumWidth(260)
        self.pf_pick.currentIndexChanged.connect(lambda _i: self._refresh_portfolio())
        self.pf_info = QLabel()
        self.pf_info.setWordWrap(True)
        pf_row = QWidget()
        pf_lay = QHBoxLayout(pf_row)
        pf_lay.setContentsMargins(0, 0, 0, 0)
        pf_lay.setSpacing(12)
        pf_lay.addWidget(QLabel("Portefeuille :"))
        pf_lay.addWidget(self.pf_pick)
        pf_lay.addWidget(self.pf_info, 1)  # le texte prend la place restante
        self.body.addWidget(pf_row)
        self.pf_empty = notice(
            "Aucun portefeuille. Créez-en un et saisissez vos opérations dans "
            "« Mes portefeuilles » : valeur, performance, volatilité, Sharpe, VaR et "
            "évolution historique s'afficheront ici.")
        self.body.addWidget(self.pf_empty)
        self.pf_box = QWidget()
        pg = QGridLayout(self.pf_box)
        pg.setContentsMargins(0, 0, 0, 0)
        pg.setSpacing(12)
        self.p_value = KpiCard("VALEUR TOTALE")
        self.p_perf = KpiCard("PERFORMANCE GLOBALE")
        self.p_annual = KpiCard("RENDEMENT ANNUALISÉ (TWR)")
        self.p_vol = KpiCard("VOLATILITÉ ANNUALISÉE")
        self.p_sharpe = KpiCard("RATIO DE SHARPE")
        self.p_var = KpiCard("VaR 95 % (1 SÉANCE)")
        for i, k in enumerate((self.p_value, self.p_perf, self.p_annual, self.p_vol,
                               self.p_sharpe, self.p_var)):
            pg.addWidget(k, i // 3, i % 3)
        self.c_pvalue = charts.ChartCanvas(260)
        self.c_psector = charts.ChartCanvas(260)
        self.c_pbest = charts.ChartCanvas(220)
        self.c_pworst = charts.ChartCanvas(220)
        pg.addWidget(ChartCard("Évolution historique — valeur et apports nets",
                               self.c_pvalue), 2, 0, 1, 2)
        pg.addWidget(ChartCard("Répartition sectorielle", self.c_psector), 2, 2)
        pg.addWidget(ChartCard("Meilleures lignes (plus-value latente)", self.c_pbest), 3, 0)
        pg.addWidget(ChartCard("Moins bonnes lignes", self.c_pworst), 3, 1)
        self.pf_note = QLabel()
        self.pf_note.setWordWrap(True)
        self.pf_note.setStyleSheet(f"color:{theme.MUTED}; font-size:11px;")
        pg.addWidget(self.pf_note, 3, 2)
        for c in range(3):
            pg.setColumnStretch(c, 1)
        self.body.addWidget(self.pf_box)
        self.body.addStretch(1)

    def refresh(self) -> None:
        db = self.ctx.db
        snaps = SnapshotRepository(db)
        session = snaps.latest_session()
        secs = SecurityRepository(db).find()
        sector_of = {s.symbol: (s.sector.label if s.sector else "Non classé") for s in secs}

        # Bandeau et agrégats de séance (valeurs publiées par la source).
        items: list[tuple[str, str, str, str]] = []
        stocks, stats = [], {}
        if session is not None:
            for r in snaps.session(session, "indice"):
                if r.value is not None:
                    ch, style = _arrow(r.change_pct)
                    items.append((INDEX_NAMES.get(r.code, r.code), charts.fr(r.value), ch, style))
            stats = {r.code: r.value for r in snaps.session(session, "marche")}
            stocks = snaps.session(session, "action")
            items.append(("Séance", session.strftime("%d/%m/%Y"), "source : brvm.org", ""))
        elif self.ctx.is_demo:
            items.append(("Mode démonstration", "—",
                          "les séances BRVM ne sont disponibles qu'en mode production", ""))
        else:
            items.append(("Aucune séance en base", "—", "Univers BRVM → Synchroniser", ""))
        self.ticker.set_items(items)

        cap = stats.get("CAPITALISATION_ACTIONS")
        val = stats.get("VALEUR_TRANSACTIONS")
        self.k_cap.set(_billions(cap) if cap else "—", "publiée par la BRVM" if cap else "")
        self.k_val.set(_billions(val) if val else "—", "séance du " + session.strftime(
            "%d/%m/%Y") if val and session else "")
        changes = [(r.code, r.change_pct) for r in stocks if r.change_pct is not None]
        up = sum(c > 0 for _, c in changes)
        down = sum(c < 0 for _, c in changes)
        flat = len(changes) - up - down
        if changes:
            self.k_breadth.set(f"{up} · {down} · {flat}", f"sur {len(changes)} titres cotés",
                               theme.GREEN if up > down else theme.RED if down > up else None)
        else:
            self.k_breadth.set("—", "")
        if secs:
            fr_rows = PriceRepository(db).freshness([s.symbol for s in secs], self.ctx.today,
                                                    self.ctx.settings.data_quality.stale_after_days)
            ok = sum(f.state == "à jour" for f in fr_rows)
            n_sessions = db.conn.execute(
                "SELECT COUNT(DISTINCT obs_date) FROM price_obs").fetchone()[0]
            self.k_data.set(str(len(secs)), f"{ok} à jour · {n_sessions} séance(s) d'historique")
        else:
            self.k_data.set("0", "Synchronisez avec brvm.org")

        # Graphiques.
        charts.draw_market_map(self.c_map, [
            charts.Tile(r.code, sector_of.get(r.code, "Non classé"), r.change_pct)
            for r in stocks])
        if not stocks and self.ctx.is_demo:
            self.c_map.empty("Mode démonstration : les données de séance BRVM ne sont "
                             "disponibles qu'en mode production.")
        charts.draw_breadth(self.c_breadth, up, down, flat)
        ranked = sorted(changes, key=lambda t: t[1] or 0.0)
        charts.draw_movers(self.c_up, [(s, c) for s, c in ranked[::-1] if c and c > 0][:5],
                           up=True)
        charts.draw_movers(self.c_down, [(s, c) for s, c in ranked if c and c < 0][:5],
                           up=False)
        by_sector: dict[str, list[float]] = {}
        for s in secs:
            by_sector.setdefault(sector_of[s.symbol], [])
        for code, c in changes:
            if code in sector_of:
                by_sector[sector_of[code]].append(c or 0.0)
        counts = {k: sum(1 for s in secs if sector_of[s.symbol] == k) for k in by_sector}
        charts.draw_sector_bars(self.c_sector, [
            (k, counts[k], (sum(v) / len(v)) if v else None) for k, v in by_sector.items()])
        src = f"Source : brvm.org, séance du {session.strftime('%d/%m/%Y')}." if session else ""
        self.card_map.note.setText(src + " Une tuile par titre ; taille identique (la "
                                   "capitalisation par titre n'est pas publiée sur la page).")
        for card in (self.card_breadth, self.card_up, self.card_down):
            card.note.setText(src + " Variations publiées.")
        self.card_sector.note.setText(src + " Variation moyenne simple (non pondérée).")
        _ = date
        self._load_portfolios()

    # ----------------------------------------------------------------- portefeuille
    def _load_portfolios(self) -> None:
        recs = PortfolioRepository(self.ctx.db).all()
        current = self.pf_pick.currentData()
        self.pf_pick.blockSignals(True)
        self.pf_pick.clear()
        for r in recs:
            self.pf_pick.addItem(r.name, r.portfolio_id)
        idx = self.pf_pick.findData(current)
        self.pf_pick.setCurrentIndex(max(idx, 0))
        self.pf_pick.blockSignals(False)
        self._refresh_portfolio()

    def _refresh_portfolio(self) -> None:
        pid = self.pf_pick.currentData()
        has = pid is not None
        self.pf_empty.setVisible(not has)
        self.pf_box.setVisible(has)
        self.pf_pick.setEnabled(has)
        if not has:
            self.pf_info.setText("")
            return
        try:
            snap = ps.snapshot(self.ctx.db, int(pid), self.ctx.today)
        except ACPOError as exc:
            self.pf_info.setText(f"Portefeuille non évaluable : {exc}")
            self.pf_box.setVisible(False)
            return
        v, perf = snap.valuation, snap.performance
        risk = ps.risk_summary(snap, self.ctx.settings)

        def pct(x: float | None) -> str:
            return "—" if x is None else f"{charts.fr(x * 100, 2, True)} %"

        def col(x: float | None) -> str | None:
            if x is None or abs(x) < 1e-12:
                return None
            return theme.GREEN if x > 0 else theme.RED

        self.p_value.set(f"{charts.fr(v.total, 0)} FCFA",
                         f"Titres {charts.fr(v.market_value, 0)} · trésorerie "
                         f"{charts.fr(snap.state.cash, 0)}")
        self.p_perf.set(pct(perf.total_return),
                        f"Gain {charts.fr(perf.gain, 0, True)} FCFA sur apports nets",
                        col(perf.total_return))
        self.p_annual.set(pct(perf.twr_annual),
                          "Performance de marché, hors flux" if perf.twr_annual is not None
                          else "Non annualisé : moins de 30 jours d'historique",
                          col(perf.twr_annual))
        self.p_vol.set(pct(risk.volatility).replace("+", ""),
                       f"{risk.observations} rendements quotidiens")
        self.p_sharpe.set("—" if risk.sharpe is None else charts.fr(risk.sharpe, 2),
                          "Taux sans risque documenté" if risk.sharpe is not None
                          else "Taux sans risque non documenté")
        self.p_var.set("—" if risk.var95 is None else (
            f"{charts.fr(risk.var95 * 100, 2)} %" if risk.var95 > 0 else "Aucune perte"),
            "" if risk.var95 is None or risk.var95 <= 0
            else f"≈ {charts.fr(risk.var95 * v.total, 0)} FCFA sur la valeur actuelle")

        h = snap.history
        charts.draw_value_vs_contrib(self.c_pvalue, h.value, h.contributions)
        split = ps.sector_split(snap)
        charts.draw_donut(self.c_psector, split / split.sum() if split.sum() > 0 else split,
                          f"{len(split)}", "secteur(s)")
        lp = ps.line_performance(snap)
        items = [(str(k), float(x)) for k, x in lp.items()]
        k = min(5, (len(items) + 1) // 2)  # meilleures et moins bonnes : sans recouvrement
        charts.draw_signed_bars(self.c_pbest, items[:k])
        charts.draw_signed_bars(self.c_pworst, items[::-1][:len(items) - k][:5])

        dates = [d for _p, d in snap.prices.values()]
        last = max(dates).strftime("%d/%m/%Y") if dates else "aucun cours"
        self.pf_info.setText(f"Dernier cours utilisé : {last} · "
                             f"{len(snap.transactions)} opération(s) au journal.")
        notes = [risk.note, *snap.warnings]
        self.pf_note.setText("<br>".join(f"• {n}" for n in notes))
