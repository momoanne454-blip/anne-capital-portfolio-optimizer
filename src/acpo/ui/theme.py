"""Charte graphique ANNE CAPITAL ADVISORY : bleu nuit, blanc, gris, accents vert et bleu."""

from __future__ import annotations

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

NAVY = "#0B1F3A"
NAVY_2 = "#132C4F"
NAVY_3 = "#1C3A63"
BLUE = "#2F80ED"
GREEN = "#1FA971"
RED = "#D64545"
AMBER = "#E0A100"
GREY_BG = "#F3F5F8"
GREY_LINE = "#DDE2EA"
GREY_TEXT = "#5B6B82"
TEXT = "#1B2738"
WHITE = "#FFFFFF"
FONT_STACK = '"Segoe UI", "Inter", "DejaVu Sans", sans-serif'

STYLESHEET = f"""
* {{ font-family: {FONT_STACK}; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#content {{ background: {GREY_BG}; }}
QWidget#sidebar {{ background: {NAVY}; }}
QLabel#brand {{ color: {WHITE}; font-size: 13pt; font-weight: 700; padding: 18px 16px 2px 16px; }}
QLabel#brandSub {{ color: #8FA6C6; font-size: 8.5pt; padding: 0 16px 16px 16px;
                   letter-spacing: 1px; }}
QListWidget#nav {{ background: {NAVY}; border: none; outline: none; padding: 4px 8px; }}
QListWidget#nav::item {{ color: #C9D6EA; padding: 9px 10px; border-radius: 6px; margin: 1px 0; }}
QListWidget#nav::item:hover {{ background: {NAVY_2}; color: {WHITE}; }}
QListWidget#nav::item:selected {{ background: {NAVY_3}; color: {WHITE};
                                  border-left: 3px solid {GREEN}; }}
QLabel#sidebarFooter {{ color: #7F93B2; font-size: 8pt; padding: 12px 16px; }}
QWidget#topbar {{ background: {WHITE}; border-bottom: 1px solid {GREY_LINE}; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 700; color: {NAVY}; }}
QLabel#pageSubtitle {{ color: {GREY_TEXT}; }}
QLabel#badgeProd {{ background: #E7F6EF; color: {GREEN}; border-radius: 10px;
                    padding: 3px 10px; font-weight: 600; font-size: 8.5pt; }}
QLabel#badgeDemo {{ background: #FFF4D6; color: #9A6B00; border-radius: 10px;
                    padding: 3px 10px; font-weight: 700; font-size: 8.5pt; }}
QFrame#card {{ background: {WHITE}; border: 1px solid {GREY_LINE}; border-radius: 10px; }}
QLabel#cardLabel {{ color: {GREY_TEXT}; font-size: 8.5pt; text-transform: uppercase; }}
QLabel#cardValue {{ font-size: 18pt; font-weight: 700; color: {NAVY}; }}
QLabel#cardNote {{ color: {GREY_TEXT}; font-size: 8.5pt; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 700; color: {NAVY}; }}
QLabel#notice {{ background: #EEF4FD; border: 1px solid #CFE0FA; border-radius: 8px;
                 padding: 10px 12px; color: {NAVY_3}; }}
QLabel#warning {{ background: #FFF8E6; border: 1px solid #F2DDA4; border-radius: 8px;
                  padding: 10px 12px; color: #7A5A00; }}
QPushButton {{ background: {WHITE}; border: 1px solid {GREY_LINE}; border-radius: 6px;
               padding: 7px 14px; }}
QPushButton:hover {{ border-color: {BLUE}; color: {BLUE}; }}
QPushButton#primary {{ background: {BLUE}; color: {WHITE}; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: #1F6FDB; color: {WHITE}; }}
QPushButton:disabled {{ color: #A9B4C4; background: #F0F2F5; }}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QDateEdit {{
    background: {WHITE}; border: 1px solid {GREY_LINE}; border-radius: 6px; padding: 5px 8px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {BLUE}; }}
QTableWidget {{ background: {WHITE}; border: 1px solid {GREY_LINE}; border-radius: 8px;
                gridline-color: #EEF1F5; selection-background-color: #E3EDFC;
                selection-color: {TEXT}; alternate-background-color: #FAFBFD; }}
QHeaderView::section {{ background: #F7F9FC; color: {GREY_TEXT}; font-weight: 600;
                        border: none; border-bottom: 1px solid {GREY_LINE}; padding: 7px; }}
QStatusBar {{ background: {WHITE}; border-top: 1px solid {GREY_LINE}; color: {GREY_TEXT}; }}
QScrollArea {{ border: none; background: transparent; }}
"""


def apply(app: QApplication) -> None:
    """Applique la charte et la locale française (virgule décimale) à l'application."""
    QLocale.setDefault(QLocale(QLocale.Language.French, QLocale.Country.France))
    app.setStyleSheet(STYLESHEET)
