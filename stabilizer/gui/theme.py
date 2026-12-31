"""Vzhled programu: barvy motivů a styl oken.

Barvy i pravidla jsou převzaté z programu BEAMER (Apache 2.0), aby vypadaly stejně.
Pozadí kreslí jen kontejnery, ``QLabel`` je průhledný. Motiv nastavuje :func:`apply_theme`.
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

# shell = nabídka a stavový řádek, s0 = pracovní plocha, s1 = hlavičky, s2 = vstupní pole
GREY = {
    "shell": "#c6cad0", "s0": "#e9ebee", "s1": "#d4d7dc", "s2": "#f8f9fa",
    "border": "#bfc4cb", "border_strong": "#a4abb4",
    "text": "#181d23", "text2": "#3d4650", "muted": "#48525c",
    "accent": "#1b5da6", "accent_bg": "#cddff1", "accent_fg": "#0f4680",
    "on_accent": "#ffffff",
    "ok_fg": "#14532f", "ok_bg": "#cfe3d6", "ok_border": "#7fa68d",
    "danger_fg": "#8f1a13", "danger_bg": "#f0d4d0", "danger_border": "#c98e86",
    "warn_fg": "#74390a",
    "attn_fg": "#6e3a00", "attn_bg": "#f2dfc2",
}
LIGHT = {
    "shell": "#e6e9ed", "s0": "#ffffff", "s1": "#f1f3f5", "s2": "#ffffff",
    "border": "#d2d7dd", "border_strong": "#b4bcc5",
    "text": "#181d23", "text2": "#414b56", "muted": "#59636e",
    "accent": "#1b5da6", "accent_bg": "#dceafa", "accent_fg": "#0f4680",
    "on_accent": "#ffffff",
    "ok_fg": "#1a683b", "ok_bg": "#e2f0e7", "ok_border": "#8fb69a",
    "danger_fg": "#a8241b", "danger_bg": "#fbe3e0", "danger_border": "#d39a92",
    "warn_fg": "#8f430c",
    "attn_fg": "#7d4300", "attn_bg": "#fdecd2",
}
DARK = {
    "shell": "#111316", "s0": "#1d2126", "s1": "#171a1e", "s2": "#282d34",
    "border": "#343a43", "border_strong": "#4a525d",
    "text": "#e2e6eb", "text2": "#b4bcc6", "muted": "#949eaa",
    "accent": "#6aaae8", "accent_bg": "#1c3652", "accent_fg": "#b9d8f7",
    "on_accent": "#0c1a28",
    "ok_fg": "#7fcf9a", "ok_bg": "#20382a", "ok_border": "#4f765c",
    "danger_fg": "#f0998c", "danger_bg": "#442420", "danger_border": "#8a5a53",
    "warn_fg": "#e8b07f",
    "attn_fg": "#edb768", "attn_bg": "#3e301a",
}
_TOKENS = {"grey": GREY, "light": LIGHT, "dark": DARK}

# Barvy výkresu a grafu: díl, sousední díl, podepření, kóty, zatížení, křivky, vlna nahoru a dolů.
_CANVAS = {
    "grey": {"canvas": "#f4f5f7", "grid": "#dfe3e8", "axes": "#8d97a3", "line": "#3f4d5c", "part": "#c3d2e2", "other": "#d9d3c4",
             "edge": "#9aa5b1", "dim": "#56616d", "force": "#b3261e", "curve": "#9aa5b1", "chosen": "#1b5da6",
             "point": "#b3261e", "fail": "#c2410c", "up": "#d97a5b", "down": "#5b8fd0"},
    "light": {"canvas": "#ffffff", "grid": "#e9edf1", "axes": "#98a2ae", "line": "#3f4d5c", "part": "#cddcec", "other": "#e6e0d1",
              "edge": "#a8b2bd", "dim": "#56616d", "force": "#b3261e", "curve": "#a4aeb9", "chosen": "#1b5da6",
              "point": "#b3261e", "fail": "#c2410c", "up": "#d97a5b", "down": "#5b8fd0"},
    "dark": {"canvas": "#15181c", "grid": "#272d34", "axes": "#5d6875", "line": "#a9b8c8", "part": "#33475c", "other": "#4b4535",
             "edge": "#5b6672", "dim": "#a3aebb", "force": "#ff8a7d", "curve": "#566270", "chosen": "#6aaae8",
             "point": "#ff8a7d", "fail": "#ff9d5c", "up": "#c9684a", "down": "#4a7fc0"},
}
for _name, _colors in _CANVAS.items():
    _TOKENS[_name].update(_colors)


def resolve(theme: str) -> str:
    """Přeloží 'system' na 'light'/'dark' podle Windows, neznámý motiv na 'grey'."""
    if theme != "system":
        return theme if theme in _TOKENS else "grey"
    # ne podle palety aplikace: tu už přebarvil dříve zvolený motiv
    app = QGuiApplication.instance()
    dark = app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return "dark" if dark else "light"


def tokens(theme: str) -> dict:
    return _TOKENS[resolve(theme)]


def _svg(color: str, name: str) -> str:
    """Zapíše tenkou šipku dolů nebo fajfku v barvě `color` jako SVG a vrátí cestu
    pro QSS `url(...)`. Cache per barva v temp adresáři; nejde-li zapsat, vrátí ""."""
    shape = {"down": "M3 4.5 L6 7.5 L9 4.5", "tick": "M2.5 6.2 L5 8.7 L9.5 3.5"}[name]
    cache = (Path(tempfile.gettempdir()) / "stabilizer_theme"
             / hashlib.md5(color.encode()).hexdigest()[:8])
    svg = cache / f"{name}.svg"
    try:
        if not svg.exists():
            cache.mkdir(parents=True, exist_ok=True)
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12" fill="none" '
                f'stroke="{color}" stroke-width="1.5" stroke-linecap="round" '
                f'stroke-linejoin="round"><path d="{shape}"/></svg>',
                encoding="utf-8")
    except OSError:
        return ""
    return str(svg).replace("\\", "/")


def build_qss(theme: str) -> str:
    t = tokens(theme)
    chev, tick = _svg(t["text2"], "down"), _svg(t["on_accent"], "tick")
    arrow = (f'QComboBox::down-arrow {{ image: url("{chev}"); width: 10px; height: 10px; }}'
             if chev else "")
    check = f'image: url("{tick}");' if tick else ""
    return f"""
    /* Základ: barva textu všude; pozadí kreslí jen kontejnery, QLabel je průhledný,
       takže text vždy odpovídá panelu za ním (čitelnost v tmavém režimu). */
    QWidget {{ color: {t['text']}; }}
    QMainWindow, QDialog {{ background: {t['s0']}; }}
    QLabel {{ background: transparent; }}
    QLabel#hint {{ color: {t['muted']}; font-size: 11px; }}
    QLabel#dirty {{ color: {t['danger_fg']}; font-weight: bold; }}
    QLabel#notice {{ background: {t['attn_bg']}; color: {t['attn_fg']};
        padding: 4px; font-size: 11px; }}
    QLabel#groupTitle {{ color: {t['text']}; font-weight: 600; font-size: 17px;
        padding: 2px 0 6px 0; }}
    QToolTip {{ background: {t['s2']}; color: {t['text']}; border: 1px solid {t['border']}; }}

    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QAbstractSpinBox {{
        background: {t['s2']}; color: {t['text']};
        border: 1px solid {t['border_strong']}; border-radius: 3px;
        padding: 2px 7px; selection-background-color: {t['accent']};
        selection-color: {t['on_accent']};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QComboBox:focus,
    QAbstractSpinBox:focus {{ border: 1px solid {t['accent']}; }}
    QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
        color: {t['muted']}; background: {t['s1']}; border-color: {t['border']}; }}
    QComboBox {{ padding-right: 18px; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right;
        width: 18px; border: none; background: transparent; }}
    {arrow}
    QComboBox QAbstractItemView {{
        background: {t['s2']}; color: {t['text']}; border: 1px solid {t['border']};
        selection-background-color: {t['accent_bg']}; selection-color: {t['accent_fg']};
    }}

    QPushButton {{
        background: {t['s2']}; color: {t['text']};
        border: 1px solid {t['border_strong']}; border-radius: 4px; padding: 4px 12px;
    }}
    QPushButton:hover {{ background: {t['s1']}; border-color: {t['accent']}; }}
    QPushButton:pressed {{ background: {t['accent_bg']}; }}
    QPushButton:disabled {{ color: {t['muted']}; border-color: {t['border']}; }}
    QPushButton#choice:checked {{ background: {t['accent_bg']}; color: {t['accent_fg']};
        border: 1px solid {t['accent']}; }}
    QPushButton#relation {{ padding: 3px 2px; min-width: 0; }}
    QPushButton#primary {{ background: {t['accent']}; color: {t['on_accent']}; border: none;
        font-weight: bold; padding: 6px 16px; }}
    QPushButton#primary:hover {{ background: {t['accent_fg']}; }}
    QPushButton#primary:disabled {{ background: {t['border']}; color: {t['muted']}; }}
    QProgressBar {{ background: {t['s2']}; color: {t['text']}; text-align: center;
        border: 1px solid {t['border_strong']}; border-radius: 3px; }}
    QProgressBar::chunk {{ background: {t['accent_bg']}; }}

    /* Oddělovače: seznam vs. tlačítka „+ Přidat" */
    QFrame#panelSep {{ background: {t['border']}; border: none; }}

    /* Karty: ploché, otevřenou značí čára pod názvem */
    QTabWidget::pane {{ border: none; border-top: 1px solid {t['border']}; }}
    QTabBar {{ qproperty-drawBase: 0; }}
    QTabBar::tab {{ background: transparent; color: {t['text2']}; padding: 6px 12px;
        border: none; border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {t['accent_fg']}; border-bottom-color: {t['accent']}; }}
    QTabBar::tab:hover:!selected {{ color: {t['text']}; border-bottom-color: {t['border_strong']}; }}

    QTableWidget, QTableView, QTreeView, QListWidget {{
        background: {t['s0']}; alternate-background-color: {t['s0']};
        border: 1px solid {t['border']}; gridline-color: {t['border']};
        selection-background-color: {t['accent_bg']}; selection-color: {t['accent_fg']}; }}
    QTableWidget#resultTable {{ outline: 0; }}
    QTableWidget#resultTable::item {{ padding: 2px 5px; }}
    QTableWidget#resultTable::item:selected {{ background: {t['accent_bg']}; color: {t['accent_fg']}; }}
    QHeaderView::section {{ background: {t['s1']}; color: {t['text2']}; padding: 4px 8px;
        border: none; border-bottom: 1px solid {t['border']}; }}
    QTableCornerButton::section {{ background: {t['s1']}; border: none; }}

    QMenuBar {{ background: {t['shell']}; border-bottom: 1px solid {t['border']}; }}
    QMenuBar::item {{ background: transparent; padding: 5px 10px; }}
    QMenuBar::item:selected {{ background: {t['accent_bg']}; color: {t['accent_fg']}; }}
    QMenu {{ background: {t['s2']}; color: {t['text']}; border: 1px solid {t['border']}; }}
    QMenu::item {{ padding: 5px 22px; }}
    QMenu::item:selected {{ background: {t['accent_bg']}; color: {t['accent_fg']}; }}
    QMenu::item:disabled {{ color: {t['muted']}; }}
    QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 8px; }}
    QStatusBar, QStatusBar QLabel {{ background: {t['shell']}; color: {t['text2']}; }}

    QGroupBox {{ border: none; border-top: 1px solid {t['border']}; margin-top: 10px;
        padding-top: 6px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 0px; padding: 0 6px 0 0;
        color: {t['text']}; font-weight: 600; }}

    /* Sbalitelné sekce levého panelu */
    QToolButton#collapsibleHeader {{ background: {t['s1']}; border: none;
        border-top: 1px solid {t['border']}; font-weight: 600;
        text-align: left; padding: 5px 6px; margin-top: 3px; }}
    QToolButton#collapsibleHeader:hover {{ background: {t['accent_bg']}; }}

    QScrollArea {{ border: none; background: {t['s0']}; }}
    QSplitter::handle {{ background: {t['border']}; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {t['border_strong']}; border-radius: 4px; min-height: 24px; }}
    QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {t['muted']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
    QScrollBar::handle:horizontal {{ background: {t['border_strong']}; border-radius: 4px; min-width: 24px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

    QCheckBox, QRadioButton {{ background: transparent; spacing: 6px; }}
    QCheckBox:disabled, QRadioButton:disabled {{ color: {t['muted']}; }}
    QCheckBox::indicator, QRadioButton::indicator {{ width: 13px; height: 13px;
        border: 1px solid {t['muted']}; border-radius: 3px; background: {t['s2']}; }}
    QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t['accent']}; }}
    QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; {check} }}
    QRadioButton::indicator {{ border-radius: 7px; }}
    QRadioButton::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
    QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
        border-color: {t['border']}; background: {t['s1']}; }}
    QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{
        background: {t['muted']}; }}

    QToolBar {{ background: {t['s1']}; border: none; border-right: 1px solid {t['border']}; spacing: 1px;
        padding: 3px; }}
    QToolBar#top {{ border-right: none; border-bottom: 1px solid {t['border']}; }}
    QToolBar::separator {{ background: {t['border_strong']}; width: 1px; height: 1px; margin: 4px; }}
    QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 4px; }}
    QToolButton:hover {{ background: {t['s2']}; border-color: {t['border']}; }}
    QToolButton:checked {{ background: {t['accent_bg']}; border-color: {t['accent']}; color: {t['accent_fg']}; }}
    QToolButton:disabled {{ color: {t['muted']}; }}
    QLineEdit[invalid="true"] {{ border: 1px solid {t['danger_fg']}; background: {t['danger_bg']}; }}
    QLabel#value {{ color: {t['muted']}; }}
    QLabel#panelTitle {{ font-weight: 600; padding: 6px 8px 2px 8px; }}
    QLabel#verdict {{ font-weight: 700; font-size: 15px; padding: 8px 10px; border-radius: 4px; }}
    QLabel#verdict[state="ok"] {{ background: {t['ok_bg']}; color: {t['ok_fg']}; border: 1px solid {t['ok_border']}; }}
    QLabel#verdict[state="bad"] {{ background: {t['danger_bg']}; color: {t['danger_fg']};
        border: 1px solid {t['danger_border']}; }}
    QLabel#verdict[state="open"] {{ background: {t['attn_bg']}; color: {t['attn_fg']}; border: 1px solid {t['attn_fg']}; }}
    QLabel#errors {{ background: {t['danger_bg']}; color: {t['danger_fg']}; padding: 6px 10px; }}
    """


def _apply_palette(app, theme: str) -> None:
    """Nastaví QPalette dle motivu – aby i nestylované plochy (pozadí karet,
    vstupní pole) měly správnou barvu (samotný QSS je neobarví)."""
    t = tokens(theme)
    C = QColor
    p = QPalette()
    role = QPalette.ColorRole
    p.setColor(role.Window, C(t["s0"]))
    p.setColor(role.WindowText, C(t["text"]))
    p.setColor(role.Base, C(t["s2"]))
    p.setColor(role.AlternateBase, C(t["s1"]))
    p.setColor(role.Text, C(t["text"]))
    p.setColor(role.Button, C(t["s2"]))
    p.setColor(role.ButtonText, C(t["text"]))
    p.setColor(role.ToolTipBase, C(t["s2"]))
    p.setColor(role.ToolTipText, C(t["text"]))
    p.setColor(role.PlaceholderText, C(t["muted"]))
    p.setColor(role.Highlight, C(t["accent"]))
    p.setColor(role.HighlightedText, C(t["on_accent"]))
    for text in (role.WindowText, role.Text, role.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, text, C(t["muted"]))
    app.setPalette(p)


def apply_theme(app: QApplication | None, theme: str) -> None:
    """Aplikuje paletu + QSS motivu na QApplication + zachová platnou velikost fontu."""
    if app is None:
        return
    qss = build_qss(theme)
    if app.styleSheet() == qss:
        return
    _apply_palette(app, theme)
    app.setStyleSheet(qss)
    font = app.font()
    if font.pointSize() <= 0:
        font.setPointSize(10)
    app.setFont(font)
