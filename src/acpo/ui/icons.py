"""Icônes de navigation, dessinées au trait avec QPainter.

Aucun fichier image ni module Qt supplémentaire : rendu net à toute résolution et
rien de plus à embarquer dans l'exécutable. Chaque icône est tracée sur une grille
de 24 × 24 unités.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from acpo.ui import theme

Painter = Callable[[QPainter], None]


def _dashboard(p: QPainter) -> None:
    for x, y, w, h in ((3, 3, 8, 10), (13, 3, 8, 6), (13, 11, 8, 10), (3, 15, 8, 6)):
        p.drawRoundedRect(QRectF(x, y, w, h), 1.5, 1.5)


def _bank(p: QPainter) -> None:
    roof = QPainterPath(QPointF(2.5, 9))
    roof.lineTo(12, 3)
    roof.lineTo(21.5, 9)
    roof.closeSubpath()
    p.drawPath(roof)
    for x in (5.5, 10, 14, 18.5):
        p.drawLine(QPointF(x, 11.5), QPointF(x, 17.5))
    p.drawLine(QPointF(3, 20.5), QPointF(21, 20.5))


def _database(p: QPainter) -> None:
    p.drawEllipse(QRectF(4, 3, 16, 5))
    p.drawLine(QPointF(4, 5.5), QPointF(4, 18.5))
    p.drawLine(QPointF(20, 5.5), QPointF(20, 18.5))
    p.drawArc(QRectF(4, 9.5, 16, 5), 180 * 16, 180 * 16)
    p.drawArc(QRectF(4, 16, 16, 5), 180 * 16, 180 * 16)


def _bars(p: QPainter) -> None:
    p.drawLine(QPointF(3, 3), QPointF(3, 21))
    p.drawLine(QPointF(3, 21), QPointF(21, 21))
    for x, top in ((8, 13), (13, 8), (18, 4)):
        p.drawLine(QPointF(x, 17.5), QPointF(x, top))


def _matrix(p: QPainter) -> None:
    for i in range(3):
        for j in range(3):
            p.drawRoundedRect(QRectF(3 + 6.5 * i, 3 + 6.5 * j, 5, 5), 1, 1)


def _target(p: QPainter) -> None:
    for r in (9, 5.5):
        p.drawEllipse(QPointF(12, 12), r, r)
    p.drawEllipse(QPointF(12, 12), 1.6, 1.6)


def _frontier(p: QPainter) -> None:
    p.drawLine(QPointF(3, 3), QPointF(3, 21))
    p.drawLine(QPointF(3, 21), QPointF(21, 21))
    curve = QPainterPath(QPointF(7, 18))
    curve.cubicTo(QPointF(7, 9), QPointF(12, 5.5), QPointF(20, 4.5))
    p.drawPath(curve)
    p.drawEllipse(QPointF(10.5, 10), 1.3, 1.3)


def _shield(p: QPainter) -> None:
    path = QPainterPath(QPointF(12, 2.5))
    path.lineTo(20, 5.5)
    path.lineTo(20, 11)
    path.cubicTo(QPointF(20, 16), QPointF(16.5, 19.5), QPointF(12, 21.5))
    path.cubicTo(QPointF(7.5, 19.5), QPointF(4, 16), QPointF(4, 11))
    path.lineTo(4, 5.5)
    path.closeSubpath()
    p.drawPath(path)
    check = QPainterPath(QPointF(8.5, 12))
    check.lineTo(11, 14.5)
    check.lineTo(15.5, 9.5)
    p.drawPath(check)


def _dice(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(3.5, 3.5, 17, 17), 3, 3)
    pen = p.pen()
    p.setBrush(pen.color())
    for x, y in ((8.5, 8.5), (12, 12), (15.5, 15.5), (15.5, 8.5), (8.5, 15.5)):
        p.drawEllipse(QPointF(x, y), 0.9, 0.9)
    p.setBrush(Qt.BrushStyle.NoBrush)


def _briefcase(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(3, 7, 18, 13), 2, 2)
    p.drawRoundedRect(QRectF(8.5, 3.5, 7, 3.5), 1, 1)
    p.drawLine(QPointF(3, 13), QPointF(21, 13))


def _history(p: QPainter) -> None:
    # Horloge avec flèche de retour : rejouer le passé.
    p.drawArc(QRectF(3.5, 3.5, 17, 17), 150 * 16, -300 * 16)
    arrow = QPainterPath(QPointF(3.2, 4.8))
    arrow.lineTo(4.6, 9.2)
    arrow.lineTo(9, 8)
    p.drawPath(arrow)
    p.drawLine(QPointF(12, 7.5), QPointF(12, 12))
    p.drawLine(QPointF(12, 12), QPointF(15, 14))


def _report(p: QPainter) -> None:
    page = QPainterPath(QPointF(5, 2.5))
    page.lineTo(14.5, 2.5)
    page.lineTo(19.5, 7.5)
    page.lineTo(19.5, 21.5)
    page.lineTo(5, 21.5)
    page.closeSubpath()
    p.drawPath(page)
    fold = QPainterPath(QPointF(14.5, 2.5))
    fold.lineTo(14.5, 7.5)
    fold.lineTo(19.5, 7.5)
    p.drawPath(fold)
    for y in (12, 15.5, 19):
        p.drawLine(QPointF(8.5, y), QPointF(16, y))


def _sliders(p: QPainter) -> None:
    for y, knob in ((6, 15), (12, 8), (18, 13)):
        p.drawLine(QPointF(3, y), QPointF(21, y))
        p.setBrush(QColor(theme.SIDEBAR))
        p.drawEllipse(QPointF(knob, y), 2.2, 2.2)
        p.setBrush(Qt.BrushStyle.NoBrush)


NAV_ICONS: dict[str, Painter] = {
    "Tableau de bord": _dashboard,
    "Univers BRVM": _bank,
    "Données de marché": _database,
    "Analyse quantitative": _bars,
    "Matrice de corrélation": _matrix,
    "Optimisation du portefeuille": _target,
    "Frontière efficiente": _frontier,
    "Gestion des risques": _shield,
    "Simulation Monte Carlo": _dice,
    "Mes portefeuilles": _briefcase,
    "Backtesting": _history,
    "Rapports financiers": _report,
    "Paramètres": _sliders,
}


def _pixmap(draw: Painter, color: str, size: int, ratio: float) -> QPixmap:
    px = QPixmap(int(size * ratio), int(size * ratio))
    px.setDevicePixelRatio(ratio)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    draw(p)
    p.end()
    return px


def nav_icon(name: str, size: int = 18, ratio: float = 2.0) -> QIcon:
    """Icône d'une rubrique : grise au repos, claire au survol, verte si active."""
    draw = NAV_ICONS[name]
    icon = QIcon()
    for mode, color in ((QIcon.Mode.Normal, theme.MUTED), (QIcon.Mode.Active, theme.TEXT),
                        (QIcon.Mode.Selected, theme.GREEN)):
        icon.addPixmap(_pixmap(draw, color, size, ratio), mode)
    return icon
