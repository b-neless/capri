"""CAPRI's visual identity: deep navy surfaces with a refined cyan accent."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import QApplication

ASSETS = Path(__file__).resolve().parent.parent / "assets"


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    panel: str
    card: str
    border: str
    text: str
    muted: str
    accent: str
    accent_2: str
    danger: str
    success: str
    warning: str
    user_bubble: str


DARK = Palette("dark", "#090D13", "#0E141C", "#131B26", "#1F2B3A", "#E6EDF5", "#8796AA", "#38E1FF", "#3B8BFF",
               "#FF4D5E", "#3DDC84", "#FFB347", "#123447")
LIGHT = Palette("light", "#F3F6FA", "#FFFFFF", "#FFFFFF", "#D6DEE8", "#0E1620", "#56667A", "#0A86C2", "#2F6FE4",
                "#D7263D", "#1E9E5A", "#C77700", "#DDF2FB")

STATE_COLORS = {
    "idle": "#38E1FF", "thinking": "#A970FF", "executing": "#3B8BFF", "listening": "#3DDC84",
    "waiting": "#FFB347", "paused": "#8796AA", "error": "#FF4D5E", "offline": "#56667A", "safe": "#FFB347",
}


def palette_for(name: str) -> Palette:
    return LIGHT if name == "light" else DARK


def app_icon() -> QIcon:
    icon = QIcon()
    for candidate in ("capri.ico", "capri.png"):
        path = ASSETS / candidate
        if path.exists():
            icon.addFile(str(path))
    return icon


def stylesheet(p: Palette) -> str:
    return f"""
    QWidget {{ background: {p.bg}; color: {p.text}; font-size: 10pt; }}
    QMainWindow, #Root {{ background: {p.bg}; }}
    #Sidebar {{ background: {p.panel}; border-right: 1px solid {p.border}; }}
    #Brand {{ font-size: 17pt; font-weight: 700; letter-spacing: 4px; color: {p.accent}; background: transparent; }}
    #NavList {{ background: transparent; border: none; outline: 0; }}
    #NavList::item {{ padding: 10px 14px; margin: 2px 8px; border-radius: 8px; color: {p.muted}; }}
    #NavList::item:selected {{ background: {p.card}; color: {p.text}; border-left: 3px solid {p.accent}; }}
    #NavList::item:hover {{ background: {p.card}; color: {p.text}; }}
    #PageTitle {{ font-size: 18pt; font-weight: 600; background: transparent; }}
    #Subtle, QLabel[subtle="true"] {{ color: {p.muted}; background: transparent; }}
    #Card {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 12px; }}
    #Card QLabel {{ background: transparent; }}
    #CardTitle {{ color: {p.muted}; font-size: 9pt; text-transform: uppercase; letter-spacing: 1px; }}
    #BigNumber {{ font-size: 22pt; font-weight: 600; color: {p.text}; }}
    #Banner {{ background: {p.warning}; color: #10151C; border-radius: 8px; padding: 8px 12px; font-weight: 600; }}
    QPushButton {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 8px; padding: 7px 14px; }}
    QPushButton:hover {{ border-color: {p.accent}; }}
    QPushButton:pressed {{ background: {p.border}; }}
    QPushButton:disabled {{ color: {p.muted}; border-color: {p.border}; }}
    QPushButton#Primary {{ background: {p.accent}; color: #061018; border: none; font-weight: 600; }}
    QPushButton#Primary:hover {{ background: {p.accent_2}; color: white; }}
    QPushButton#Danger {{ color: {p.danger}; }}
    QPushButton#Danger:hover {{ border-color: {p.danger}; }}
    QPushButton#Small {{ padding: 3px 9px; border-radius: 6px; }}
    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {p.panel}; border: 1px solid {p.border}; border-radius: 8px; padding: 7px 9px;
        selection-background-color: {p.accent}; selection-color: #061018; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {p.accent}; }}
    QComboBox QAbstractItemView {{ background: {p.panel}; border: 1px solid {p.border}; }}
    QTableWidget {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; gridline-color: {p.border};
        alternate-background-color: {p.panel}; }}
    QHeaderView::section {{ background: {p.panel}; color: {p.muted}; border: none; padding: 6px; }}
    QTabWidget::pane {{ border: 1px solid {p.border}; border-radius: 10px; top: -1px; background: {p.card}; }}
    QTabBar::tab {{ background: transparent; color: {p.muted}; padding: 8px 14px; }}
    QTabBar::tab:selected {{ color: {p.text}; border-bottom: 2px solid {p.accent}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 5px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QProgressBar {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 6px; text-align: center; }}
    QProgressBar::chunk {{ background: {p.accent}; border-radius: 6px; }}
    QCheckBox {{ background: transparent; spacing: 8px; }}
    #UserBubble {{ background: {p.user_bubble}; border-radius: 12px; }}
    #CapriBubble {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 12px; }}
    #ApprovalCard {{ background: {p.card}; border: 1px solid {p.warning}; border-radius: 12px; }}
    #UserBubble QLabel, #CapriBubble QLabel, #ApprovalCard QLabel {{ background: transparent; }}
    QToolTip {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; }}
    """


def apply_theme(app: QApplication, name: str) -> Palette:
    p = palette_for(name)
    font = QFont("Segoe UI Variable Text" if sys.platform == "win32" else app.font().family(), 10)
    app.setFont(font)
    qpal = app.palette()
    qpal.setColor(QPalette.ColorRole.Window, QColor(p.bg))
    qpal.setColor(QPalette.ColorRole.WindowText, QColor(p.text))
    qpal.setColor(QPalette.ColorRole.Base, QColor(p.panel))
    qpal.setColor(QPalette.ColorRole.Text, QColor(p.text))
    qpal.setColor(QPalette.ColorRole.Highlight, QColor(p.accent))
    app.setPalette(qpal)
    app.setStyleSheet(stylesheet(p))
    return p
