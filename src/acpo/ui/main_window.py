from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from acpo import OWNER, __version__
from acpo.services.app_context import AppContext
from acpo.ui.views.base import View
from acpo.ui.views.dashboard import DashboardView
from acpo.ui.views.market_data import MarketDataView
from acpo.ui.views.placeholder import PlannedView
from acpo.ui.views.settings_view import SettingsView
from acpo.ui.views.universe import UniverseView

PLANNED = {
    "Analyse quantitative": ("Phase 4", "Rendements, volatilité, bêta, alpha de Jensen, Sharpe, "
                             "Sortino, drawdown, VaR/CVaR historiques, skewness, kurtosis, avec "
                             "interprétation automatique de chaque indicateur."),
    "Matrice de corrélation": ("Phase 4", "Corrélations et covariance (échantillon, Ledoit-Wolf, "
                               "OAS), contrôle du conditionnement et des données communes."),
    "Optimisation du portefeuille": ("Phase 5", "Variance minimale, Sharpe maximal, rendement "
                                     "cible, risque maximal, CVaR, Black-Litterman, sous "
                                     "contraintes, avec vérification de chaque solution."),
    "Frontière efficiente": ("Phase 7", "Frontière de Markowitz interactive : portefeuille de "
                             "variance minimale, portefeuille de Sharpe maximal, composition au "
                             "clic."),
    "Gestion des risques": ("Phase 6", "VaR et CVaR 95 %/99 %, contributions au risque, "
                            "concentration sectorielle, exposition aux titres peu liquides, "
                            "stress tests."),
    "Simulation Monte Carlo": ("Phase 6", "Simulations normale, Student-t et bootstrap par "
                               "blocs, avec hypothèses et limites affichées."),
    "Mes portefeuilles": ("Phase 9", "Création de portefeuilles, transactions, dividendes, "
                          "plus-values, performance TWR/TRI, rééquilibrage."),
    "Backtesting": ("Phase 8", "Stratégies testées sans biais d'anticipation ni de survivance, "
                    "avec coûts de transaction et comparaison aux indices BRVM."),
    "Rapports financiers": ("Phase 10", "Rapports PDF et Excel à la charte ANNE CAPITAL "
                            "ADVISORY."),
}
NAV = ["Tableau de bord", "Univers BRVM", "Données de marché", "Analyse quantitative",
       "Matrice de corrélation", "Optimisation du portefeuille", "Frontière efficiente",
       "Gestion des risques", "Simulation Monte Carlo", "Mes portefeuilles", "Backtesting",
       "Rapports financiers", "Paramètres"]


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"ANNE CAPITAL PORTFOLIO OPTIMIZER — {OWNER}")
        self.resize(1440, 900)
        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(250)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("ANNE CAPITAL")
        brand.setObjectName("brand")
        sub = QLabel("PORTFOLIO OPTIMIZER · BRVM")
        sub.setObjectName("brandAccent")
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        for i, name in enumerate(NAV, start=1):
            item = QListWidgetItem(f"{i:>2}.  {name}")
            self.nav.addItem(item)
        footer = QLabel(f"{OWNER}\nACPO v{__version__}")
        footer.setObjectName("sidebarFooter")
        sl.addWidget(brand)
        sl.addWidget(sub)
        sl.addWidget(self.nav, 1)
        sl.addWidget(footer)

        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)
        top = QWidget()
        top.setObjectName("topbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(24, 14, 24, 14)
        titles = QVBoxLayout()
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        self.page_sub = QLabel()
        self.page_sub.setObjectName("pageSubtitle")
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_sub)
        tl.addLayout(titles, 1)
        badge = QLabel("DÉMONSTRATION — données fictives" if ctx.is_demo
                       else "PRODUCTION · données réelles")
        badge.setObjectName("badgeDemo" if ctx.is_demo else "badgeProd")
        tl.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.stack = QStackedWidget()
        ml.addWidget(top)
        ml.addWidget(self.stack, 1)

        lay.addWidget(side)
        lay.addWidget(main, 1)
        self.setCentralWidget(root)

        self.views: list[View] = []
        for name in NAV:
            view: View
            if name == "Tableau de bord":
                view = DashboardView(ctx)
            elif name == "Univers BRVM":
                view = UniverseView(ctx)
            elif name == "Données de marché":
                view = MarketDataView(ctx)
            elif name == "Paramètres":
                view = SettingsView(ctx)
            else:
                phase, desc = PLANNED[name]
                view = PlannedView(ctx, name, phase, desc)
            self.views.append(view)
            self.stack.addWidget(view)
        self.nav.currentRowChanged.connect(self.show_page)
        self.statusBar().showMessage(f"Base : {ctx.db_path}")
        self.nav.setCurrentRow(0)

    def show_page(self, index: int) -> None:
        view = self.views[index]
        self.stack.setCurrentIndex(index)
        self.page_title.setText(view.title)
        self.page_sub.setText(view.subtitle)
        view.refresh()
