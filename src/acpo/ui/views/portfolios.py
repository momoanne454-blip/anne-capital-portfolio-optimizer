"""Vue « Mes portefeuilles » : journal des opérations, valorisation, performances,
dividendes, cible, rééquilibrage et simulation de versements périodiques."""

from __future__ import annotations

from datetime import date
from html import escape

import pandas as pd
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from acpo.core.errors import ACPOError
from acpo.persistence.repositories import PortfolioRepository
from acpo.portfolio.ledger import LedgerError, Transaction, TxnKind
from acpo.services.analytics_service import symbols_with_prices
from acpo.services.app_context import AppContext
from acpo.services.portfolio_service import (
    PortfolioSnapshot,
    plan_rebalance,
    simulate_contributions,
    snapshot,
)
from acpo.ui import charts
from acpo.ui.views.base import View
from acpo.ui.views.risk import capital_spin, fnum, form_card, fpct, pct_spin
from acpo.ui.widgets.common import ChartCard, DataTable, KpiCard, hrow, notice, section


def money(v: float) -> str:
    return fnum(v)


def _amount_spin() -> QDoubleSpinBox:
    sp = QDoubleSpinBox()
    sp.setRange(0, 1e13)
    sp.setDecimals(0)
    sp.setGroupSeparatorShown(True)
    return sp


class PortfoliosView(View):
    title = "Mes portefeuilles"
    subtitle = "Journal des opérations, valorisation, performances et rééquilibrage"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.snap: PortfolioSnapshot | None = None
        self.status = notice("")
        self.body.addWidget(self.status)
        self.pick = QComboBox()
        self.pick.setMinimumWidth(260)
        self.pick.currentIndexChanged.connect(self.load)
        new_b = QPushButton("Nouveau portefeuille")
        new_b.clicked.connect(self.new_portfolio)
        ren_b = QPushButton("Renommer")
        ren_b.clicked.connect(self.rename_portfolio)
        del_b = QPushButton("Supprimer")
        del_b.clicked.connect(self.delete_portfolio)
        self.manage = [ren_b, del_b]
        self.body.addWidget(hrow(QLabel("Portefeuille"), self.pick, new_b, ren_b, del_b))
        self.warn = notice("", "warning")
        self.warn.hide()
        self.body.addWidget(self.warn)

        self.k_total = KpiCard("Valeur totale")
        self.k_cash = KpiCard("Liquidités")
        self.k_unreal = KpiCard("Plus-values latentes")
        self.k_real = KpiCard("Plus-values réalisées")
        self.k_div = KpiCard("Dividendes reçus")
        self.body.addWidget(hrow(self.k_total, self.k_cash, self.k_unreal, self.k_real,
                                 self.k_div, stretch_last=True))
        self.k_twr = KpiCard("Performance de marché (TWR)")
        self.k_irr = KpiCard("Rendement des capitaux (TRI)")
        self.k_flow = KpiCard("Effet des flux")
        self.k_tot = KpiCard("Performance totale")
        self.k_fees = KpiCard("Frais payés")
        self.body.addWidget(hrow(self.k_twr, self.k_irr, self.k_flow, self.k_tot, self.k_fees,
                                 stretch_last=True))
        self.hist = charts.ChartCanvas(320)
        self.donut = charts.ChartCanvas(320)
        self.body.addWidget(hrow(
            ChartCard("Valeur et apports", self.hist,
                      "Vert : gain sur les sommes apportées ; rouge : perte."),
            ChartCard("Répartition actuelle", self.donut), stretch_last=True))

        self.body.addWidget(section("Positions"))
        self.positions = DataTable(["Symbole", "Société", "Secteur", "Quantité", "PRU",
                              "Dernier cours",
                              "Date du cours", "Valeur", "Poids", "Plus-value latente",
                              "Poids cible", "Écart"], stretch_column=1,
                             formats={3: lambda v: fnum(v, 0), 4: money, 5: money, 7: money,
                                      8: fpct, 9: money, 10: fpct,
                                      11: lambda v: fpct(v, 2, sign=True)})
        self.positions.setMinimumHeight(220)
        self.body.addWidget(self.positions)

        self.body.addWidget(section("Nouvelle opération"))
        c1, f1 = form_card()
        self.t_date = QDateEdit()
        self.t_date.setCalendarPopup(True)
        self.t_date.setDisplayFormat("dd/MM/yyyy")
        self.t_kind = QComboBox()
        for k in TxnKind:
            self.t_kind.addItem(k.label, k.value)
        self.t_kind.currentIndexChanged.connect(self._kind_changed)
        self.t_sym = QComboBox()
        self.t_qty = QDoubleSpinBox()
        self.t_qty.setRange(0, 1e9)
        self.t_qty.setDecimals(0)
        self.t_price = _amount_spin()
        self.t_fees = _amount_spin()
        self.t_amount = _amount_spin()
        self.t_note = QLineEdit()
        self.fill_price = QPushButton("Dernier cours connu")
        self.fill_price.clicked.connect(self._fill_price)
        f1.addRow("Date", self.t_date)
        f1.addRow("Type", self.t_kind)
        f1.addRow("Titre", self.t_sym)
        f1.addRow("Quantité", self.t_qty)
        f1.addRow("Cours unitaire (FCFA)", hrow(self.t_price, self.fill_price))
        f1.addRow("Frais (FCFA)", self.t_fees)
        f1.addRow("Montant (FCFA)", self.t_amount)
        f1.addRow("Commentaire", self.t_note)
        self.add_btn = QPushButton("Enregistrer l'opération")
        self.add_btn.setObjectName("primary")
        self.add_btn.clicked.connect(self.add_txn)
        f1.addRow(self.add_btn)
        hint = QLabel("Chaque opération est contrôlée : pas de vente à découvert ni de "
                      "trésorerie négative. Achat/vente : quantité, cours et frais ; dépôt, "
                      "retrait, dividende et frais : montant.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        f1.addRow(hint)
        self.body.addWidget(c1)

        self.body.addWidget(section("Journal des opérations"))
        self.txns = DataTable(["N°", "Date", "Type", "Titre", "Quantité", "Cours", "Frais",
                               "Montant", "Flux de trésorerie", "Commentaire"], stretch_column=9,
                              formats={4: lambda v: fnum(v, 0), 5: money, 6: money, 7: money,
                                       8: money})
        self.txns.setMinimumHeight(220)
        self.body.addWidget(self.txns)
        del_t = QPushButton("Supprimer l'opération sélectionnée")
        del_t.clicked.connect(self.delete_txn)
        self.body.addWidget(hrow(del_t))

        self.body.addWidget(section("Dividendes de la base"))
        self.divs = DataTable(["Titre", "Détachement", "Paiement", "Quantité détenue",
                               "Par action", "Montant", "Base", "Journal"], stretch_column=7,
                              formats={3: lambda v: fnum(v, 0), 4: money, 5: money})
        self.divs.setMinimumHeight(150)
        self.body.addWidget(self.divs)
        rec = QPushButton("Enregistrer les dividendes manquants")
        rec.clicked.connect(self.record_dividends)
        self.body.addWidget(hrow(rec))

        self.body.addWidget(section("Allocation cible et rééquilibrage"))
        self.target_info = notice("Aucune cible.")
        self.body.addWidget(self.target_info)
        set_t = QPushButton("Cible = dernière optimisation")
        set_t.clicked.connect(self.set_target)
        clr_t = QPushButton("Supprimer la cible")
        clr_t.clicked.connect(self.clear_target)
        plan_b = QPushButton("Calculer les ordres de rééquilibrage")
        plan_b.clicked.connect(self.plan)
        self.body.addWidget(hrow(set_t, clr_t, plan_b))
        self.orders = DataTable(["Titre", "Poids actuel", "Poids cible", "Quantité actuelle",
                                 "Ordre (+ achat / − vente)", "Cours", "Montant",
                                 "Poids après"], stretch_column=0,
                                formats={1: fpct, 2: fpct, 3: lambda v: fnum(v, 0),
                                         4: lambda v: ("+" if v > 0 else "") + fnum(v, 0),
                                         5: money, 6: money, 7: fpct})
        self.orders.setMinimumHeight(180)
        self.body.addWidget(self.orders)
        self.plan_note = QLabel()
        self.plan_note.setObjectName("muted")
        self.plan_note.setWordWrap(True)
        self.body.addWidget(self.plan_note)

        self.body.addWidget(section("Simulation : investissement initial et versements "
                                    "périodiques (sur la cible)"))
        c2, f2 = form_card()
        self.s_init = capital_spin()
        self.s_per = _amount_spin()
        self.s_per.setValue(500_000)
        self.s_per.setSuffix(" FCFA")
        self.s_every = QSpinBox()
        self.s_every.setRange(1, 12)
        self.s_every.setValue(1)
        self.s_every.setSuffix(" mois")
        self.s_thr = pct_spin(0.5, 50, 5.0)
        f2.addRow("Investissement initial", self.s_init)
        f2.addRow("Versement périodique", self.s_per)
        f2.addRow("Tous les", self.s_every)
        f2.addRow("Seuil de rééquilibrage", self.s_thr)
        sim_b = QPushButton("Simuler et comparer les rééquilibrages")
        sim_b.clicked.connect(self.simulate)
        f2.addRow(sim_b)
        self.body.addWidget(c2)
        self.sim_chart = charts.ChartCanvas(320)
        self.sim_chart.empty("Définissez une cible puis lancez la simulation.")
        self.body.addWidget(ChartCard("Valeur simulée selon la politique de rééquilibrage",
                                      self.sim_chart))
        self.sim = DataTable(["Politique", "Investi", "Valeur finale", "Gain", "TWR",
                              "Coûts", "Opérations"], stretch_column=0,
                             formats={1: money, 2: money, 3: money,
                                      4: lambda v: fpct(v, 2, sign=True), 5: money,
                                      6: lambda v: fnum(v, 0)})
        self.sim.setMinimumHeight(140)
        self.body.addWidget(self.sim)
        self.sim_note = QLabel()
        self.sim_note.setObjectName("muted")
        self.sim_note.setWordWrap(True)
        self.body.addWidget(self.sim_note)
        self.method = notice(
            "Performance de marché (TWR) : rendement des placements, indépendant des dépôts et "
            "retraits. TRI : rendement des sommes réellement investies, qui dépend du moment des "
            "versements. Effet des flux = TRI − TWR annualisés. Performance totale = (valeur − "
            "apports nets) / apports nets. PRU : coût moyen pondéré, frais d'achat inclus.")
        self.body.addWidget(self.method)
        self._kind_changed()
        self._clear()

    # ------------------------------------------------------------------ données

    @property
    def repo(self) -> PortfolioRepository:
        return PortfolioRepository(self.ctx.db)

    def pid(self) -> int | None:
        d = self.pick.currentData()
        return int(d) if d is not None else None

    def refresh(self) -> None:
        self.t_date.setDate(QDate(self.ctx.today.year, self.ctx.today.month, self.ctx.today.day))
        current = self.pid()
        syms = [s for s, _n in symbols_with_prices(self.ctx.db)]
        self.t_sym.clear()
        self.t_sym.addItems(syms)
        self.pick.blockSignals(True)
        self.pick.clear()
        for p in self.repo.all():
            self.pick.addItem(p.name, p.portfolio_id)
        if current is not None and (i := self.pick.findData(current)) >= 0:
            self.pick.setCurrentIndex(i)
        self.pick.blockSignals(False)
        has = self.pick.count() > 0
        for b in self.manage:
            b.setEnabled(has)
        self.add_btn.setEnabled(has)
        self.status.setText(f"{self.pick.count()} portefeuille(s). Les valorisations utilisent "
                            "le dernier cours de la base à la date du jour." if has else
                            "Aucun portefeuille : cliquez sur « Nouveau portefeuille ».")
        self.load()

    def load(self) -> None:
        pid = self.pid()
        if pid is None:
            self.snap = None
            self._clear()
            return
        try:
            self.snap = snapshot(self.ctx.db, pid, self.ctx.today)
        except (ACPOError, LedgerError) as exc:
            QMessageBox.warning(self, "Portefeuille", str(exc))
            return
        self.show_snapshot(self.snap)

    # ------------------------------------------------------------------ affichage

    def _clear(self) -> None:
        for k in (self.k_total, self.k_cash, self.k_unreal, self.k_real, self.k_div,
                  self.k_twr, self.k_irr, self.k_flow, self.k_tot, self.k_fees):
            k.set("—", "")
        self.hist.empty("Aucune opération.")
        self.donut.empty("Aucune position.")
        for t in (self.positions, self.txns, self.divs, self.orders):
            t.fill([])

    def show_snapshot(self, sn: PortfolioSnapshot) -> None:
        st, val, perf = sn.state, sn.valuation, sn.performance
        if sn.warnings:
            self.warn.setText("<br>".join(f"• {escape(w)}" for w in sn.warnings))
            self.warn.show()
        else:
            self.warn.hide()

        def col(v: float) -> str | None:
            return "#22C55E" if v > 0 else "#EF4444" if v < 0 else None

        self.k_total.set(f"{money(val.total)} FCFA",
                         f"apports nets : {money(st.net_contributions)}")
        self.k_cash.set(f"{money(st.cash)} FCFA", fpct(st.cash / val.total, 1)
                        + " du portefeuille" if val.total > 0 else "")
        self.k_unreal.set(f"{money(val.unrealized)} FCFA", "au dernier cours",
                          col(val.unrealized))
        self.k_real.set(f"{money(st.realized)} FCFA", "ventes nettes de frais", col(st.realized))
        self.k_div.set(f"{money(st.dividends)} FCFA", "enregistrés au journal")
        self.k_twr.set(fpct(perf.twr_total, 2, sign=True) if perf.twr_total is not None
                       else "n.d.", ("annualisé " + fpct(perf.twr_annual, 2, sign=True))
                       if perf.twr_annual is not None else "moins de 30 jours d'historique",
                       col(perf.twr_total or 0.0))
        self.k_irr.set(fpct(perf.irr_annual, 2, sign=True) if perf.irr_annual is not None
                       else "n.d.", "annualisé", col(perf.irr_annual or 0.0))
        self.k_flow.set(fpct(perf.flow_effect, 2, sign=True) if perf.flow_effect is not None
                        else "n.d.", "TRI − TWR annualisés")
        self.k_tot.set(fpct(perf.total_return, 2, sign=True) if perf.total_return is not None
                       else "n.d.", f"gain : {money(perf.gain)} FCFA", col(perf.gain))
        self.k_fees.set(f"{money(st.fees)} FCFA", "courtage et frais")
        charts.draw_value_vs_contrib(self.hist, sn.history.value, sn.history.contributions)
        lines = val.lines
        shares = pd.concat([lines["valeur"], pd.Series({"Liquidités": max(st.cash, 0.0)})]) \
            if len(lines) else pd.Series({"Liquidités": max(st.cash, 0.0)})
        if shares.sum() > 0:
            charts.draw_donut(self.donut, shares / shares.sum(), str(len(lines)), "titres")
        else:
            self.donut.empty("Aucune position.")
        target = sn.record.target or {}
        rows: list[list[object]] = []
        for s, r in lines.iterrows():
            tw = target.get(str(s))
            rows.append([str(s), sn.names.get(str(s), str(s)), sn.sectors.get(str(s), ""),
                         float(r["quantite"]), float(r["pru"]),
                         "n.d." if pd.isna(r["cours"]) else float(r["cours"]),
                         "—" if r["date_cours"] is None else f"{r['date_cours']:%d/%m/%Y}",
                         float(r["valeur"]), float(r["poids"]), float(r["latente"]),
                         "—" if tw is None else tw,
                         "—" if tw is None else float(r["poids"]) - tw])
        for s, tw in target.items():
            if s not in lines.index:
                rows.append([s, sn.names.get(s, s), sn.sectors.get(s, ""), 0.0, "—", "—", "—",
                             0.0, 0.0, 0.0, tw, -tw])
        self.positions.fill(rows, {(i, 9): c for i, r in enumerate(rows)
                             if isinstance(r[9], float) and (c := col(r[9]))})
        self.txns.fill([[t.txn_id or 0, f"{t.txn_date:%d/%m/%Y}", t.kind.label,
                         t.symbol or "—", t.quantity if t.quantity else "—",
                         t.price if t.price else "—", t.fees,
                         t.amount if t.amount else "—", t.cash_flow, t.note]
                        for t in reversed(sn.transactions)])
        self.divs.fill([[d.symbol, f"{d.ex_date:%d/%m/%Y}", f"{d.pay_date:%d/%m/%Y}",
                         d.quantity, d.per_share, d.amount, d.basis,
                         "Enregistré" if d.recorded else "À enregistrer"] for d in sn.dividends],
                       {(i, 7): "#22C55E" if d.recorded else "#F5B700"
                        for i, d in enumerate(sn.dividends)})
        self.target_info.setText(
            f"Cible : {escape(sn.record.target_label or 'définie')} — "
            + ", ".join(f"{s} {fpct(w, 1)}" for s, w in sorted(target.items(),
                                                               key=lambda kv: -kv[1]))
            if target else "Aucune cible : utilisez « Cible = dernière optimisation » "
            "(Optimisation, Frontière efficiente).")
        self.orders.fill([])
        self.plan_note.setText("")

    # ------------------------------------------------------------------ actions

    def new_portfolio(self) -> None:
        name, ok = QInputDialog.getText(self, "Nouveau portefeuille", "Nom :")
        if ok and name.strip():
            try:
                pid = self.repo.create(name)
            except ACPOError as exc:
                QMessageBox.warning(self, "Portefeuille", str(exc))
                return
            self.refresh()
            self.pick.setCurrentIndex(self.pick.findData(pid))

    def rename_portfolio(self) -> None:
        pid = self.pid()
        if pid is None:
            return
        name, ok = QInputDialog.getText(self, "Renommer", "Nouveau nom :",
                                        text=self.pick.currentText())
        if ok and name.strip():
            try:
                self.repo.rename(pid, name)
            except ACPOError as exc:
                QMessageBox.warning(self, "Portefeuille", str(exc))
            self.refresh()

    def delete_portfolio(self) -> None:
        pid = self.pid()
        if pid is None:
            return
        if QMessageBox.question(self, "Supprimer", f"Supprimer « {self.pick.currentText()} » et "
                                "tout son journal ?") == QMessageBox.StandardButton.Yes:
            self.repo.delete(pid)
            self.refresh()

    def _kind_changed(self) -> None:
        k = TxnKind(self.t_kind.currentData())
        trade = k in (TxnKind.BUY, TxnKind.SELL)
        for w in (self.t_qty, self.t_price, self.fill_price):
            w.setEnabled(trade)
        self.t_fees.setEnabled(trade)
        self.t_sym.setEnabled(trade or k is TxnKind.DIVIDEND)
        self.t_amount.setEnabled(not trade)

    def _fill_price(self) -> None:
        from acpo.services.portfolio_service import last_prices
        d = self.t_date.date().toPython()
        assert isinstance(d, date)
        px = last_prices(self.ctx.db, [self.t_sym.currentText()], d)
        if px:
            price, pd_ = next(iter(px.values()))
            self.t_price.setValue(price)
            self.t_note.setText(f"Cours de clôture du {pd_:%d/%m/%Y}")

    def build_txn(self) -> Transaction:
        k = TxnKind(self.t_kind.currentData())
        d = self.t_date.date().toPython()
        assert isinstance(d, date)
        trade = k in (TxnKind.BUY, TxnKind.SELL)
        return Transaction(
            d, k, self.t_sym.currentText() if trade or k is TxnKind.DIVIDEND else None,
            self.t_qty.value() if trade else None, self.t_price.value() if trade else None,
            self.t_fees.value() if trade else 0.0,
            None if trade else self.t_amount.value(), self.t_note.text().strip())

    def add_txn(self) -> None:
        pid = self.pid()
        if pid is None:
            return
        try:
            if self.build_txn().txn_date > self.ctx.today:
                raise LedgerError("La date ne peut pas être postérieure à aujourd'hui.")
            self.repo.add(pid, self.build_txn())
        except (ACPOError, LedgerError) as exc:
            QMessageBox.warning(self, "Opération refusée", str(exc))
            return
        self.t_note.clear()
        self.load()

    def delete_txn(self) -> None:
        pid = self.pid()
        row = self.txns.currentRow()
        if pid is None or row < 0 or (item := self.txns.item(row, 0)) is None:
            return
        try:
            self.repo.remove(pid, int(item.data(Qt.ItemDataRole.UserRole)))
        except ACPOError as exc:
            QMessageBox.warning(self, "Suppression refusée", str(exc))
            return
        self.load()

    def record_dividends(self) -> None:
        pid, sn = self.pid(), self.snap
        if pid is None or sn is None:
            return
        done = 0
        for d in sn.dividends:
            if not d.recorded and d.pay_date <= self.ctx.today:
                self.repo.add(pid, Transaction(d.pay_date, TxnKind.DIVIDEND, d.symbol,
                                               amount=round(d.amount, 2), note=d.note))
                done += 1
        self.load()
        QMessageBox.information(self, "Dividendes", f"{done} dividende(s) enregistré(s).")

    def set_target(self) -> None:
        pid = self.pid()
        if pid is None or not self.ctx.last_weights:
            QMessageBox.information(self, "Cible", "Lancez d'abord une optimisation (ou "
                                    "choisissez un point de la frontière efficiente).")
            return
        self.repo.set_target(pid, dict(self.ctx.last_weights), self.ctx.last_weights_label)
        self.load()

    def clear_target(self) -> None:
        pid = self.pid()
        if pid is not None:
            self.repo.set_target(pid, None)
            self.load()

    def plan(self) -> None:
        if self.snap is None:
            return
        try:
            p = plan_rebalance(self.snap, self.ctx.settings)
        except (ACPOError, ValueError) as exc:
            QMessageBox.warning(self, "Rééquilibrage", str(exc))
            return
        self.orders.fill([[str(s), float(r["poids_actuel"]), float(r["poids_cible"]),
                           float(r["quantite_actuelle"]), float(r["ordre"]), float(r["cours"]),
                           float(r["montant"]), float(r["poids_apres"])]
                          for s, r in p.orders.iterrows()])
        self.plan_note.setText(" ".join(
            [f"Liquidités après ordres : {money(p.cash_after)} FCFA ; frais estimés : "
             f"{money(p.fees)} FCFA. Ordres en actions entières, ventes d'abord, sans "
             "découvert. Proposition à valider : rien n'est enregistré au journal.", *p.notes]))

    def simulate(self) -> None:
        sn = self.snap
        target = (sn.record.target if sn is not None and sn.record.target
                  else self.ctx.last_weights)
        if not target:
            QMessageBox.information(self, "Simulation", "Définissez une cible (ou lancez une "
                                    "optimisation) avant de simuler.")
            return
        try:
            res, notes = simulate_contributions(
                self.ctx.db, self.ctx.settings, dict(target), self.s_init.value(),
                self.s_per.value(), self.s_every.value(), self.s_thr.value() / 100)
        except (ACPOError, ValueError) as exc:
            QMessageBox.warning(self, "Simulation impossible", str(exc))
            return
        charts.draw_simulations(self.sim_chart, {r.policy.value: r.value for r in res},
                                res[0].invested)
        self.sim.fill([[r.policy.value, float(r.invested.iloc[-1]), float(r.value.iloc[-1]),
                        float(r.value.iloc[-1] - r.invested.iloc[-1]),
                        float(r.twr.iloc[-1] - 1), r.costs, float(r.trades)] for r in res])
        self.sim_note.setText("\n".join(f"• {n}" for n in notes))
