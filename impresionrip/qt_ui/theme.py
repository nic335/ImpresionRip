"""Dark / light theme: color tokens + one Qt stylesheet built from them."""

from __future__ import annotations
from dataclasses import dataclass
from PySide6.QtGui import QColor, QPalette, QFont
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str          # window background
    surface: str     # cards / docks
    surface2: str    # inputs, hover
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_text: str
    danger: str
    canvas: str      # around the image


DARK = Theme("dark", bg="#141518", surface="#1c1e23", surface2="#262931", border="#30343d",
             text="#e7e8eb", muted="#9097a3", accent="#5b8cff", accent_hover="#7aa2ff",
             accent_text="#ffffff", danger="#ff6470", canvas="#101114")
LIGHT = Theme("light", bg="#eef0f3", surface="#ffffff", surface2="#f1f3f6", border="#d9dde3",
              text="#1b1d21", muted="#677080", accent="#3a6cf4", accent_hover="#2f5ee0",
              accent_text="#ffffff", danger="#e0394a", canvas="#e3e6ea")

THEMES = {"dark": DARK, "light": LIGHT}

_current: Theme = DARK


def current() -> Theme:
    """The active theme (icons and custom-painted widgets read their colors here)."""
    return _current


def stylesheet(t: Theme) -> str:
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {t.text}; font-size: 10pt; }}
QMainWindow, QDialog, QWizard {{ background: {t.bg}; }}
QMainWindow::separator {{ background: {t.bg}; width: 6px; height: 6px; }}

QToolTip {{ background: {t.surface2}; color: {t.text}; border: 1px solid {t.border};
            border-radius: 6px; padding: 6px 8px; }}

/* ---- tool bar ---- */
QToolBar {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border};
            padding: 6px 8px; spacing: 4px; }}
QToolBar::separator {{ background: {t.border}; width: 1px; margin: 6px 6px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px;
               padding: 5px 7px; }}
QToolButton:hover {{ background: {t.surface2}; border-color: {t.border}; }}
QToolButton:pressed, QToolButton:checked {{ background: {t.surface2}; border-color: {t.accent}; }}
QToolButton:disabled {{ color: {t.muted}; }}
QToolButton#segment {{ border-radius: 0; border: 1px solid {t.border}; padding: 5px 10px; }}
QToolButton#segmentFirst {{ border: 1px solid {t.border}; border-top-left-radius: 8px;
                             border-bottom-left-radius: 8px; padding: 5px 10px; }}
QToolButton#segmentLast {{ border: 1px solid {t.border}; border-top-right-radius: 8px;
                            border-bottom-right-radius: 8px; padding: 5px 10px; }}
QToolButton#segment:checked, QToolButton#segmentFirst:checked, QToolButton#segmentLast:checked {{
    background: {t.accent}; color: {t.accent_text}; border-color: {t.accent}; }}

/* ---- menus ---- */
QMenuBar {{ background: {t.surface}; padding: 2px 4px; }}
QMenuBar::item {{ padding: 5px 10px; border-radius: 6px; background: transparent; }}
QMenuBar::item:selected {{ background: {t.surface2}; }}
QMenu {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 5px 8px; }}

/* ---- docks ---- */
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {t.bg}; padding: 10px 12px 6px 12px; text-align: left;
                      font-weight: 600; color: {t.muted}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t.bg}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t.muted}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.border}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- cards ---- */
QFrame#card {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 12px; }}
QFrame#card[disabledCard="true"] {{ background: {t.bg}; }}
QFrame#subcard {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 10px; }}
QWidget#paneHeader {{ background: {t.surface}; border-bottom: 1px solid {t.border}; }}
QSplitter::handle {{ background: {t.border}; }}
QSplitter::handle:hover {{ background: {t.accent}; }}
QLabel#cardTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#section {{ color: {t.accent}; font-weight: 600; font-size: 9pt; padding-top: 6px; }}
QLabel#muted, QLabel[muted="true"] {{ color: {t.muted}; font-size: 9pt; }}
QLabel#warn {{ color: #f0b45a; font-size: 9pt; }}
QLabel#welcomeTitle {{ font-size: 22pt; font-weight: 700; }}
QLabel#welcomeSub {{ color: {t.muted}; font-size: 11pt; }}

/* ---- buttons ---- */
QPushButton {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 8px;
               padding: 6px 12px; }}
QPushButton:hover {{ border-color: {t.muted}; }}
QPushButton:pressed {{ background: {t.border}; }}
QPushButton:disabled {{ color: {t.muted}; }}
QPushButton[primary="true"], QPushButton:checked {{ background: {t.accent}; color: {t.accent_text};
                                                    border-color: {t.accent}; }}
QPushButton[primary="true"]:hover, QPushButton:checked:hover {{ background: {t.accent_hover}; }}
QPushButton[small="true"] {{ padding: 3px 9px; font-size: 9pt; border-radius: 7px; }}
QPushButton[danger="true"]:hover {{ border-color: {t.danger}; color: {t.danger}; }}
QToolButton#iconBtn {{ padding: 3px; border-radius: 7px; }}
QToolButton#iconBtn:hover {{ background: {t.surface2}; }}

/* ---- inputs ---- */
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {t.surface2}; border: 1px solid {t.border};
    border-radius: 7px; padding: 4px 8px; min-height: 18px; selection-background-color: {t.accent}; }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{ border-color: {t.muted}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {t.accent}; }}
/* hide spin arrows via style (Qt collapses the text area if ButtonSymbols=NoButtons + a stylesheet) */
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0px; border: none; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px;
                               padding: 4px; selection-background-color: {t.accent}; }}

QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t.text}; width: 14px; height: 14px; margin: -6px 0;
                              border-radius: 7px; border: 2px solid {t.surface}; }}
QSlider::handle:horizontal:hover {{ background: {t.accent_hover}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 30px; height: 16px; border-radius: 8px; background: {t.border}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; }}
QCheckBox::indicator:hover {{ border: 1px solid {t.muted}; }}

/* ---- lists (history) ---- */
QListWidget {{ background: {t.bg}; border: none; padding: 4px; }}
QListWidget::item {{ padding: 7px 10px; border-radius: 7px; margin: 1px 2px; }}
QListWidget::item:hover {{ background: {t.surface2}; }}
QListWidget::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}

/* ---- status bar ---- */
QStatusBar {{ background: {t.surface}; border-top: 1px solid {t.border}; color: {t.muted}; }}
QStatusBar QLabel {{ color: {t.muted}; padding: 0 8px; }}
QStatusBar::item {{ border: none; }}
QProgressBar {{ background: {t.surface2}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}

QRadioButton {{ spacing: 8px; }}
QGroupBox {{ border: 1px solid {t.border}; border-radius: 10px; margin-top: 14px; padding: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: {t.muted}; }}
"""


def apply_theme(app: QApplication, theme: Theme) -> None:
    global _current
    _current = theme
    app.setStyle("Fusion")
    pal = QPalette()
    for role, value in [
        (QPalette.ColorRole.Window, theme.bg), (QPalette.ColorRole.Base, theme.surface2),
        (QPalette.ColorRole.AlternateBase, theme.surface), (QPalette.ColorRole.Text, theme.text),
        (QPalette.ColorRole.WindowText, theme.text), (QPalette.ColorRole.Button, theme.surface2),
        (QPalette.ColorRole.ButtonText, theme.text), (QPalette.ColorRole.Highlight, theme.accent),
        (QPalette.ColorRole.HighlightedText, theme.accent_text),
        (QPalette.ColorRole.ToolTipBase, theme.surface2), (QPalette.ColorRole.ToolTipText, theme.text),
        (QPalette.ColorRole.PlaceholderText, theme.muted),
    ]:
        pal.setColor(role, QColor(value))
    app.setPalette(pal)
    font = QFont("Segoe UI Variable Text")
    if not font.exactMatch():
        font = QFont("Segoe UI")
    font.setPointSizeF(10)
    app.setFont(font)
    app.setStyleSheet(stylesheet(theme))
