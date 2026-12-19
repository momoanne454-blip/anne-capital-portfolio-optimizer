from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QGridLayout, QWidget

from acpo.core.enums import Sector
from acpo.persistence.repositories import IndexRepository, PriceRepository, SecurityRepository
from acpo.services.app_context import AppContext
from acpo.ui import theme
from acpo.ui.views.base import View
from acpo.ui.widgets.common import DataTable, KpiCard, fmt_number, notice, section


class DashboardView(View):
    title = "Tableau de bord"
    subtitle = "Vue d'ensemble des données et des portefeuilles"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.body.addWidget(section("Données de marché"))
        grid_w = QWidget()
        grid = QGridLayout(grid_w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        self.k_universe = KpiCard("Titres au référentiel")
        self.k_session = KpiCard("Dernière séance en base")
        self.k_obs = KpiCard("Observations de cours")
        self.k_fresh = KpiCard("Fraîcheur des données")
        self.k_idx = {code: KpiCard(name) for code, name in
                      (("BRVM-C", "BRVM Composite"), ("BRVM-30", "BRVM 30"),
                       ("BRVM-PRES", "BRVM Prestige"))}
        cards = [self.k_universe, self.k_session, self.k_obs, self.k_fresh, *self.k_idx.values()]
        for i, c in enumerate(cards):
            grid.addWidget(c, i // 4, i % 4)
        self.body.addWidget(grid_w)

        self.body.addWidget(section("Portefeuille"))
        self.body.addWidget(notice(
            "Valeur, performance globale, rendement annualisé, volatilité, ratio de Sharpe, VaR "
            "et évolution historique du portefeuille s'afficheront ici dès qu'un portefeuille "
            "aura été créé (modules livrés en Phases 4 à 6 et 10). Ces indicateurs exigent un "
            "historique de cours suffisant : importez vos historiques dans « Données de marché »."))

        self.body.addWidget(section("Répartition de l'univers par secteur"))
        self.sector_table = DataTable(["Secteur", "Nombre de titres", "Part de l'univers (%)"],
                                      stretch_column=0)
        self.sector_table.setMinimumHeight(260)
        self.body.addWidget(self.sector_table)
        self.body.addStretch(1)

    def refresh(self) -> None:
        db = self.ctx.db
        secs = SecurityRepository(db).find()
        n_valid = sum(s.status.usable for s in secs)
        self.k_universe.set(str(len(secs)), f"{n_valid} validé(s), {len(secs) - n_valid} à "
                            "valider" if secs else "Synchronisez avec brvm.org")
        row = db.conn.execute("SELECT MAX(obs_date), COUNT(*), COUNT(DISTINCT symbol) "
                              "FROM price_obs").fetchone()
        if row[0]:
            last = date.fromisoformat(row[0])
            age = (self.ctx.today - last).days
            self.k_session.set(last.strftime("%d/%m/%Y"), f"il y a {age} jour(s)",
                               theme.AMBER if age > self.ctx.settings.data_quality.stale_after_days
                               else None)
        else:
            self.k_session.set("—", "Aucun cours en base")
        n_sessions = db.conn.execute("SELECT COUNT(DISTINCT obs_date) FROM price_obs").fetchone()[0]
        self.k_obs.set(fmt_number(row[1]), f"{row[2]} titre(s), {n_sessions} séance(s)")
        if secs:
            fr = PriceRepository(db).freshness([s.symbol for s in secs], self.ctx.today,
                                               self.ctx.settings.data_quality.stale_after_days)
            ok = sum(f.state == "à jour" for f in fr)
            old = sum(f.state == "ancienne" for f in fr)
            miss = sum(f.state == "manquante" for f in fr)
            color = theme.GREEN if ok == len(fr) else theme.AMBER
            self.k_fresh.set(f"{ok}/{len(fr)}", f"à jour · {old} ancienne(s) · {miss} "
                             "manquante(s)", color)
        else:
            self.k_fresh.set("—", "")
        idx = IndexRepository(db)
        for code, card in self.k_idx.items():
            s = idx.series(code)
            if s.empty:
                card.set("—", "Aucune valeur en base")
                continue
            note = f"au {s.index[-1].strftime('%d/%m/%Y')} · {len(s)} obs."
            if len(s) >= 2:
                ch = s.iloc[-1] / s.iloc[-2] - 1
                note = f"{ch:+.2%} · ".replace(".", ",") + note
            card.set(fmt_number(float(s.iloc[-1]), 2), note)
        counts = {sec: 0 for sec in Sector}
        unknown = 0
        for sec_obj in secs:
            if sec_obj.sector is None:
                unknown += 1
            else:
                counts[sec_obj.sector] += 1
        rows: list[list[object]] = [[sec.label, n, round(100 * n / len(secs), 1)]
                                    for sec, n in counts.items()] if secs else []
        if unknown:
            rows.append(["Non renseigné", unknown, round(100 * unknown / len(secs), 1)])
        rows.sort(key=lambda r: -int(r[1]))  # type: ignore[call-overload]
        self.sector_table.fill(rows)
