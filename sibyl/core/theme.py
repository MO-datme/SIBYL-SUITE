"""Design tokens and the application style sheet. Every colour the suite uses comes from here."""
from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

ACCENTS = {
    "Iris": "#8B7CF6",
    "Teal": "#2BB8A6",
    "Amber": "#E9A23B",
    "Rose": "#E7699A",
    "Azure": "#4C9AF0",
}


@dataclass(frozen=True)
class Tokens:
    mode: str
    accent: str
    bg: str
    sidebar: str
    surface: str
    surface2: str
    hover: str
    border: str
    text: str
    muted: str
    faint: str
    good: str
    warn: str
    bad: str
    on_accent: str

    def qcolor(self, name: str, alpha: int | None = None) -> QColor:
        c = QColor(getattr(self, name))
        if alpha is not None:
            c.setAlpha(alpha)
        return c


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = QColor(a), QColor(b)
    return QColor(round(ca.red() + (cb.red() - ca.red()) * t), round(ca.green() + (cb.green() - ca.green()) * t),
                  round(ca.blue() + (cb.blue() - ca.blue()) * t)).name()


def make_tokens(mode: str = "dark", accent: str = "Iris") -> Tokens:
    acc = ACCENTS.get(accent, ACCENTS["Iris"])
    if mode == "light":
        return Tokens("light", _mix(acc, "#000000", 0.18), "#F3F4F7", "#EBEDF2", "#FFFFFF", "#F6F7FA", "#E6E8EF",
                      "#D9DCE5", "#14161C", "#505869", "#7A8294", "#1F9D63", "#B7791F", "#D14343", "#FFFFFF")
    return Tokens("dark", acc, "#0E1015", "#12141B", "#171A22", "#1E222C", "#252A36", "#2B303D", "#E9EBF1",
                  "#A1A9BA", "#6F7789", "#3FC98A", "#E8B04A", "#F06A6A", "#0E1015")


_current: Tokens = make_tokens()


def tokens() -> Tokens:
    return _current


def ui_font_family() -> str:
    families = set(QFontDatabase.families())
    prefs = ["Segoe UI Variable Text", "Segoe UI"] if sys.platform.startswith("win") else []
    prefs += ["Inter", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans"]
    for f in prefs:
        if f in families:
            return f
    return QApplication.font().family()


def mono_font_family() -> str:
    families = set(QFontDatabase.families())
    for f in ("Cascadia Mono", "Consolas", "JetBrains Mono", "Hack", "Noto Sans Mono", "DejaVu Sans Mono"):
        if f in families:
            return f
    return "monospace"


def apply(app: QApplication, mode: str = "dark", accent: str = "Iris") -> Tokens:
    global _current
    t = _current = make_tokens(mode, accent)
    app.setStyle("Fusion")
    font = QFont(ui_font_family())
    font.setPointSizeF(10.0)
    app.setFont(font)

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(t.bg))
    pal.setColor(QPalette.WindowText, QColor(t.text))
    pal.setColor(QPalette.Base, QColor(t.surface))
    pal.setColor(QPalette.AlternateBase, QColor(t.surface2))
    pal.setColor(QPalette.Text, QColor(t.text))
    pal.setColor(QPalette.Button, QColor(t.surface2))
    pal.setColor(QPalette.ButtonText, QColor(t.text))
    pal.setColor(QPalette.Highlight, QColor(t.accent))
    pal.setColor(QPalette.HighlightedText, QColor(t.on_accent))
    pal.setColor(QPalette.ToolTipBase, QColor(t.surface2))
    pal.setColor(QPalette.ToolTipText, QColor(t.text))
    pal.setColor(QPalette.PlaceholderText, QColor(t.faint))
    pal.setColor(QPalette.Link, QColor(t.accent))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(t.faint))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(t.faint))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(t.faint))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(t))
    return t


def _arrow(color: str, up: bool = False) -> str:
    """Write a small chevron SVG to the cache folder and return its path for use in the style sheet."""
    from sibyl.core import paths
    d = "M2 7l4-4 4 4" if up else "M2 4l4 4 4-4"
    path = paths.folder("cache", "theme") / f"chevron-{'up' if up else 'down'}-{color.strip('#')}.svg"
    if not path.exists():
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
                        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.6" stroke-linecap="round" '
                        f'stroke-linejoin="round"/></svg>', encoding="utf-8")
    return path.as_posix()


def stylesheet(t: Tokens) -> str:
    acc_soft = _mix(t.accent, t.surface, 0.78)
    acc_hover = _mix(t.accent, "#FFFFFF", 0.12)
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {t.text}; }}
QMainWindow, QDialog, #Page {{ background: {t.bg}; }}
QToolTip {{ background: {t.surface2}; color: {t.text}; border: 1px solid {t.border}; padding: 6px 8px; border-radius: 6px; }}

/* Sidebar */
#Sidebar {{ background: {t.sidebar}; border-right: 1px solid {t.border}; }}
#Brand {{ font-size: 15pt; font-weight: 700; letter-spacing: 0.5px; }}
#BrandSub {{ color: {t.faint}; font-size: 8.5pt; }}
#NavGroup {{ color: {t.faint}; font-size: 8pt; font-weight: 600; letter-spacing: 1px; padding: 10px 12px 4px 14px; }}
#NavButton {{ text-align: left; padding: 8px 12px; border: none; border-radius: 8px; color: {t.muted}; background: transparent; font-weight: 500; }}
#NavButton:hover {{ background: {t.hover}; color: {t.text}; }}
#NavButton:checked {{ background: {acc_soft}; color: {t.text}; font-weight: 600; }}
#SearchHint {{ text-align: left; padding: 7px 10px; border: 1px solid {t.border}; border-radius: 8px; color: {t.faint}; background: {t.surface}; }}
#SearchHint:hover {{ border-color: {t.accent}; color: {t.muted}; }}

/* Page chrome */
#PageTitle {{ font-size: 20pt; font-weight: 700; }}
#PageSubtitle {{ color: {t.muted}; font-size: 10pt; }}
#BandTitle {{ color: {t.faint}; font-size: 8.5pt; font-weight: 650; letter-spacing: 1.5px; padding: 6px 2px 0 2px; }}
#SectionTitle {{ font-size: 11.5pt; font-weight: 650; }}
#Muted {{ color: {t.muted}; }}
#Faint {{ color: {t.faint}; font-size: 9pt; }}
#Big {{ font-size: 26pt; font-weight: 700; }}
#Huge {{ font-size: 34pt; font-weight: 700; }}
#Quote {{ font-family: "Georgia", "Noto Serif", "DejaVu Serif", serif; font-size: 17pt; }}
#QuoteMark {{ color: {t.accent}; font-family: "Georgia", "Noto Serif", "DejaVu Serif", serif; font-size: 48pt; }}
#Mono {{ font-family: "{mono_font_family()}"; }}
#Card {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 12px; }}
#CardFlat {{ background: {t.surface2}; border: none; border-radius: 10px; }}
#Divider {{ background: {t.border}; max-height: 1px; min-height: 1px; }}
#Badge {{ border-radius: 9px; padding: 2px 8px; font-size: 8.5pt; font-weight: 600; background: {t.surface2}; color: {t.muted}; }}
#Badge[tone="good"] {{ background: {_mix(t.good, t.surface, 0.8)}; color: {t.good}; }}
#Badge[tone="warn"] {{ background: {_mix(t.warn, t.surface, 0.8)}; color: {t.warn}; }}
#Badge[tone="bad"] {{ background: {_mix(t.bad, t.surface, 0.8)}; color: {t.bad}; }}
#Badge[tone="accent"] {{ background: {acc_soft}; color: {t.accent}; }}
#StatusBar {{ background: {t.sidebar}; border-top: 1px solid {t.border}; color: {t.muted}; }}
QStatusBar {{ background: {t.sidebar}; color: {t.muted}; border-top: 1px solid {t.border}; }}
QStatusBar::item {{ border: none; }}

/* Buttons */
QPushButton, QToolButton {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 8px; padding: 6px 14px; color: {t.text}; }}
QPushButton:hover, QToolButton:hover {{ background: {t.hover}; border-color: {_mix(t.border, t.text, 0.15)}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {t.border}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {t.accent}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {t.faint}; background: {t.surface}; border-color: {t.border}; }}
QPushButton:checked, QToolButton:checked {{ background: {acc_soft}; border-color: {t.accent}; color: {t.text}; }}
QPushButton[primary="true"] {{ background: {t.accent}; color: {t.on_accent}; border: 1px solid {t.accent}; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {acc_hover}; }}
QPushButton[primary="true"]:disabled {{ background: {_mix(t.accent, t.surface, 0.6)}; color: {t.surface}; }}
QPushButton[danger="true"] {{ color: {t.bad}; }}
QPushButton[flat="true"], QToolButton[flat="true"] {{ background: transparent; border: none; padding: 5px; }}
QPushButton[flat="true"]:hover, QToolButton[flat="true"]:hover {{ background: {t.hover}; }}
QPushButton[flat="true"]:checked, QToolButton[flat="true"]:checked {{ background: {acc_soft}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
#PlayButton {{ background: {t.accent}; border: none; border-radius: 20px; min-width: 40px; min-height: 40px; max-width: 40px; max-height: 40px; padding: 0; }}
#PlayButton:hover {{ background: {acc_hover}; }}

/* Segmented control */
#Segmented {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 9px; }}
#Segmented QPushButton {{ background: transparent; border: none; border-radius: 7px; padding: 5px 12px; color: {t.muted}; }}
#Segmented QPushButton:hover {{ color: {t.text}; }}
#Segmented QPushButton:checked {{ background: {t.surface}; color: {t.text}; font-weight: 600; border: 1px solid {t.border}; }}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit, QTimeEdit {{
  background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; padding: 6px 9px; selection-background-color: {t.accent}; selection-color: {t.on_accent}; }}
QTextBrowser {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px; padding: 8px; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QDateEdit:focus {{ border-color: {t.accent}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{_arrow(t.muted)}"); width: 10px; height: 10px; margin-right: 8px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{_arrow(t.muted, up=True)}"); width: 8px; height: 8px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{_arrow(t.muted)}"); width: 8px; height: 8px; }}
QComboBox QAbstractItemView {{ background: {t.surface2}; border: 1px solid {t.border}; selection-background-color: {acc_soft}; selection-color: {t.text}; padding: 4px; outline: 0; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; border: none; background: transparent; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid {_mix(t.border, t.text, 0.25)}; background: {t.surface}; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}

/* Lists and tables */
QTableView, QTreeView, QListView, QTableWidget, QTreeWidget, QListWidget {{
  background: {t.surface}; alternate-background-color: {t.surface2}; border: 1px solid {t.border}; border-radius: 10px;
  selection-background-color: {acc_soft}; selection-color: {t.text}; gridline-color: {t.border}; }}
QTableView::item, QTreeView::item, QListView::item {{ padding: 4px 6px; border: none; }}
QTreeView::item:hover, QListView::item:hover, QTableView::item:hover {{ background: {t.hover}; }}
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected {{ background: {acc_soft}; color: {t.text}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {t.surface}; color: {t.muted}; border: none; border-bottom: 1px solid {t.border}; padding: 6px 8px; font-weight: 600; font-size: 9pt; }}
QTableCornerButton::section {{ background: {t.surface}; border: none; }}

/* Tabs */
QTabWidget::pane {{ border: none; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {t.muted}; padding: 8px 14px; border: none; border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {t.text}; }}
QTabBar::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; font-weight: 600; }}

/* Scrollbars */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {_mix(t.border, t.text, 0.12)}; border-radius: 3px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: {t.faint}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* Sliders and progress */
QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t.text}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }}
QSlider::handle:horizontal:hover {{ background: {t.accent}; }}
QProgressBar {{ background: {t.surface2}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 4px; }}

QMenu {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {acc_soft}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 6px; }}
QGroupBox {{ border: 1px solid {t.border}; border-radius: 10px; margin-top: 14px; padding: 12px 10px 10px 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {t.muted}; font-weight: 600; }}
QSplitter::handle {{ background: {t.border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
#Palette {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 12px; }}
#Palette QLineEdit {{ font-size: 12pt; border: none; border-bottom: 1px solid {t.border}; border-radius: 0; padding: 12px; background: transparent; }}
#Palette QListWidget {{ border: none; background: transparent; }}
"""
