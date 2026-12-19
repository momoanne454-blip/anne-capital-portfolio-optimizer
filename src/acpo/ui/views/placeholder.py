from __future__ import annotations

from acpo.services.app_context import AppContext
from acpo.ui.views.base import View
from acpo.ui.widgets.common import notice


class PlannedView(View):
    """Module non encore livré : l'écran le dit explicitement, sans contenu simulé."""

    def __init__(self, ctx: AppContext, title: str, phase: str, description: str) -> None:
        super().__init__(ctx)
        self.title = title
        self.subtitle = f"Module prévu en {phase}"
        self.body.addWidget(notice(
            f"<b>Module en cours de développement — livraison prévue en {phase}.</b><br><br>"
            f"{description}<br><br>Aucune donnée fictive n'est affichée dans cet écran tant "
            "que les calculs ne sont pas implémentés et testés."))
        self.body.addStretch(1)
