"""Charte graphique ANNE CAPITAL ADVISORY — thème « salle des marchés ».

Bleu nuit profond, surfaces sombres, texte clair ; vert = hausse, rouge = baisse,
bleu = accent ; chiffres en police tabulaire.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

SIDEBAR = "#060D19"
BG = "#0A1322"
SURFACE = "#101C2F"
SURFACE_2 = "#162740"
LINE = "#20324D"
TEXT = "#E6EDF7"
MUTED = "#8DA2BF"
BLUE = "#3B82F6"
GREEN = "#22C55E"
RED = "#EF4444"
AMBER = "#F5B700"
GREY = "#64748B"
# Compatibilité avec les vues existantes.
NAVY, GREY_TEXT, WHITE = SIDEBAR, MUTED, "#FFFFFF"
FONT_STACK = '"Segoe UI", "Inter", "DejaVu Sans", sans-serif'

STYLESHEET = f"""
* {{ font-family: {FONT_STACK}; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#content, QStackedWidget {{ background: {BG}; }}
QWidget#sidebar {{ background: {SIDEBAR}; border-right: 1px solid {LINE}; }}
QLabel#brand {{ color: {TEXT}; font-size: 14pt; font-weight: 800; padding: 20px 18px 0 18px;
               letter-spacing: 1px; }}
QLabel#brandAccent {{ color: {GREEN}; font-size: 7.5pt; font-weight: 700;
                     padding: 2px 18px 18px 18px; letter-spacing: 1px; }}
QListWidget#nav {{ background: {SIDEBAR}; border: none; outline: none; padding: 4px 10px; }}
QListWidget#nav::item {{ color: {MUTED}; padding: 9px 10px; border-radius: 6px; margin: 1px 0; }}
QListWidget#nav::item:hover {{ background: {SURFACE}; color: {TEXT}; }}
QListWidget#nav::item:selected {{ background: {SURFACE_2}; color: {TEXT};
                                  border-left: 3px solid {GREEN}; }}
QLabel#sidebarFooter {{ color: {GREY}; font-size: 8pt; padding: 12px 18px; }}
QWidget#topbar {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
QLabel#pageTitle {{ font-size: 17pt; font-weight: 800; color: {TEXT}; }}
QLabel#pageSubtitle {{ color: {MUTED}; }}
QLabel#badgeProd {{ background: rgba(34,197,94,0.12); color: {GREEN}; border: 1px solid
                    rgba(34,197,94,0.35); border-radius: 11px; padding: 3px 12px;
                    font-weight: 700; font-size: 8.5pt; }}
QLabel#badgeDemo {{ background: rgba(245,183,0,0.12); color: {AMBER}; border: 1px solid
                    rgba(245,183,0,0.4); border-radius: 11px; padding: 3px 12px;
                    font-weight: 800; font-size: 8.5pt; }}
QWidget#ticker {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; }}
QLabel#tickName {{ color: {MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
QLabel#tickValue {{ font-size: 13pt; font-weight: 800; }}
QLabel#tickUp {{ color: {GREEN}; font-weight: 700; }}
QLabel#tickDown {{ color: {RED}; font-weight: 700; }}
QLabel#tickFlat {{ color: {MUTED}; font-weight: 700; }}
QFrame#tickSep {{ background: {LINE}; max-width: 1px; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; }}
QLabel#cardLabel {{ color: {MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
QLabel#cardValue {{ font-size: 19pt; font-weight: 800; color: {TEXT}; }}
QLabel#cardNote {{ color: {MUTED}; font-size: 8.5pt; }}
QLabel#chartTitle {{ font-size: 10.5pt; font-weight: 700; color: {TEXT}; }}
QLabel#chartNote {{ color: {MUTED}; font-size: 8pt; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 700; color: {TEXT}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#notice {{ background: rgba(59,130,246,0.10); border: 1px solid rgba(59,130,246,0.35);
                 border-radius: 8px; padding: 10px 12px; color: #C7D7F2; }}
QLabel#warning {{ background: rgba(245,183,0,0.10); border: 1px solid rgba(245,183,0,0.4);
                  border-radius: 8px; padding: 10px 12px; color: #F3D98A; }}
QLabel#success {{ background: rgba(34,197,94,0.10); border: 1px solid rgba(34,197,94,0.45);
                  border-radius: 8px; padding: 10px 12px; color: #A7F3C0; }}
QLabel#danger {{ background: rgba(239,68,68,0.10); border: 1px solid rgba(239,68,68,0.45);
                 border-radius: 8px; padding: 10px 12px; color: #FCA5A5; }}
QPushButton {{ background: {SURFACE_2}; border: 1px solid {LINE}; border-radius: 6px;
               padding: 7px 14px; color: {TEXT}; }}
QPushButton:hover {{ border-color: {BLUE}; }}
QPushButton#primary {{ background: {BLUE}; color: white; border: none; font-weight: 700; }}
QPushButton#primary:hover {{ background: #2563EB; }}
QPushButton:disabled {{ color: {GREY}; background: {SURFACE}; }}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QDateEdit {{
    background: {SURFACE}; border: 1px solid {LINE}; border-radius: 6px; padding: 5px 8px;
    color: {TEXT}; selection-background-color: {BLUE}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {BLUE}; }}
QLineEdit:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled {{ color: {GREY}; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {LINE};
                               selection-background-color: {SURFACE_2}; }}
QCheckBox {{ color: {TEXT}; }}
QTableWidget {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
                gridline-color: {LINE}; selection-background-color: {SURFACE_2};
                selection-color: {TEXT}; alternate-background-color: #0D182A; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; font-weight: 700;
                        font-size: 8.5pt; border: none; border-bottom: 1px solid {LINE};
                        padding: 8px; }}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}
QStatusBar {{ background: {SIDEBAR}; border-top: 1px solid {LINE}; color: {MUTED}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: {BG}; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 5px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QMessageBox, QInputDialog, QFileDialog {{ background: {SURFACE}; }}
"""


def _arrow_files() -> dict[str, str]:
    """Flèches des champs numériques et listes, dessinées une fois dans un dossier de cache.

    Une feuille de style Qt qui habille ces champs masque leurs flèches natives : il faut
    fournir des images. Elles sont générées ici pour ne rien embarquer de plus.
    """
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap

    folder = Path(tempfile.gettempdir()) / "acpo_theme"
    folder.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}
    for name, color in (("", MUTED), ("_hover", TEXT), ("_off", GREY)):
        for direction in ("up", "down"):
            px = QPixmap(20, 12)
            px.fill(Qt.GlobalColor.transparent)
            p = QPainter(px)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            tri = QPainterPath()
            if direction == "up":
                tri.moveTo(QPointF(4, 9))
                tri.lineTo(QPointF(10, 3))
                tri.lineTo(QPointF(16, 9))
            else:
                tri.moveTo(QPointF(4, 3))
                tri.lineTo(QPointF(10, 9))
                tri.lineTo(QPointF(16, 3))
            tri.closeSubpath()
            p.drawPath(tri)
            p.end()
            f = folder / f"{direction}{name}.png"
            px.save(str(f), "PNG")
            out[f"{direction}{name}"] = f.as_posix()
    return out


def arrow_stylesheet(a: dict[str, str]) -> str:
    def sel(suffix: str) -> str:
        return ", ".join(f"{w}{suffix}" for w in ("QSpinBox", "QDoubleSpinBox", "QDateEdit"))

    return f"""
{sel("::up-button")}, {sel("::down-button")} {{
    subcontrol-origin: border; width: 18px; background: transparent; border: none;
    border-left: 1px solid {LINE}; }}
{sel("::up-button")} {{ subcontrol-position: top right; }}
{sel("::down-button")} {{ subcontrol-position: bottom right; }}
{sel("::up-button:hover")}, {sel("::down-button:hover")} {{ background: {SURFACE_2}; }}
{sel("::up-arrow")} {{ image: url({a["up"]}); width: 10px; height: 6px; }}
{sel("::down-arrow")} {{ image: url({a["down"]}); width: 10px; height: 6px; }}
{sel("::up-arrow:hover")} {{ image: url({a["up_hover"]}); }}
{sel("::down-arrow:hover")} {{ image: url({a["down_hover"]}); }}
{sel("::up-arrow:disabled")}, {sel("::up-arrow:off")} {{ image: url({a["up_off"]}); }}
{sel("::down-arrow:disabled")}, {sel("::down-arrow:off")} {{ image: url({a["down_off"]}); }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;
    width: 22px; border: none; }}
QComboBox::down-arrow {{ image: url({a["down"]}); width: 10px; height: 6px; }}
QComboBox::down-arrow:hover {{ image: url({a["down_hover"]}); }}
QComboBox::down-arrow:disabled {{ image: url({a["down_off"]}); }}
QDateEdit[calendarPopup="true"]::drop-down {{ subcontrol-origin: padding;
    subcontrol-position: top right; width: 22px; border: none;
    border-left: 1px solid {LINE}; }}
QDateEdit[calendarPopup="true"]::down-arrow {{ image: url({a["down"]}); width: 10px;
    height: 6px; }}
"""


def apply(app: QApplication) -> None:
    """Applique la charte et la locale française (virgule décimale) à l'application."""
    QLocale.setDefault(QLocale(QLocale.Language.French, QLocale.Country.France))
    try:
        extra = arrow_stylesheet(_arrow_files())
    except OSError:  # dossier temporaire inaccessible : flèches natives, sans plus
        extra = ""
    app.setStyleSheet(STYLESHEET + extra)


def change_color(pct: float | None) -> str:
    if pct is None or abs(pct) < 1e-12:
        return MUTED
    return GREEN if pct > 0 else RED
