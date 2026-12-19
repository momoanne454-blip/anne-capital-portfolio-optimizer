from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QGridLayout, QWidget

from acpo.persistence.repositories import PriceRepository, SecurityRepository, SnapshotRepository
from acpo.services.app_context import AppContext
from acpo.ui import charts, theme
from acpo.ui.views.base import View
from acpo.ui.widgets.common import ChartCard, KpiCard, TickerBar, notice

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

        self.body.addWidget(notice(
            "<b>Portefeuille</b> — valeur, performance, rendement annualisé, volatilité, ratio "
            "de Sharpe, VaR et évolution historique s'afficheront ici dès la création d'un "
            "portefeuille (Phases 4 à 6 et 9). Ces indicateurs exigent un historique de cours : "
            "importez vos historiques dans « Données de marché »."))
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
