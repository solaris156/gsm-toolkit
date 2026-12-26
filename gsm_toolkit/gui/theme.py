"""Motywy QSS: ciemny i jasny (lekki, płaski, nowoczesny)."""
from __future__ import annotations

PALETTES = {
    "dark": {"bg": "#14161b", "panel": "#1b1e25", "panel2": "#222631", "border": "#2c3140", "text": "#e6e8ee",
             "muted": "#8b93a7", "accent": "#4f8cff", "accent2": "#3a6fd8", "ok": "#3ecf8e", "warn": "#f5a524",
             "err": "#f04f5f", "sel": "#2a3550", "input": "#161920"},
    "light": {"bg": "#f4f6fa", "panel": "#ffffff", "panel2": "#eef1f6", "border": "#d9dee8", "text": "#1d2330",
              "muted": "#677086", "accent": "#2f6fed", "accent2": "#2459c4", "ok": "#16a36a", "warn": "#c47f00",
              "err": "#d9364a", "sel": "#dfe8fc", "input": "#ffffff"},
}

QSS = """
* {{ font-family: "Inter", "Noto Sans", "Segoe UI", sans-serif; font-size: {fs}pt; color: {text}; }}
QMainWindow, QDialog {{ background: {bg}; }}
QWidget#central, QStackedWidget {{ background: {bg}; }}
QFrame#sidebar {{ background: {panel}; border-right: 1px solid {border}; }}
QLabel#brand {{ font-size: {fs_big}pt; font-weight: 700; padding: 14px 16px 6px 16px; }}
QLabel#brandSub {{ color: {muted}; padding: 0 16px 10px 16px; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; padding: 4px; }}
QListWidget#nav::item {{ padding: 9px 12px; margin: 1px 6px; border-radius: 8px; color: {muted}; }}
QListWidget#nav::item:hover {{ background: {panel2}; color: {text}; }}
QListWidget#nav::item:selected {{ background: {sel}; color: {text}; font-weight: 600; }}
QFrame#card, QGroupBox {{ background: {panel}; border: 1px solid {border}; border-radius: 12px; }}
QGroupBox {{ margin-top: 14px; padding: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {muted}; }}
QLabel#h1 {{ font-size: {fs_big}pt; font-weight: 700; }}
QLabel#muted {{ color: {muted}; }}
QLabel#badge {{ border-radius: 9px; padding: 2px 10px; background: {panel2}; color: {muted}; }}
QLabel#badgeFull {{ border-radius: 9px; padding: 2px 10px; background: {ok}; color: #ffffff; }}
QLabel#badgeExt {{ border-radius: 9px; padding: 2px 10px; background: {warn}; color: #ffffff; }}
QLabel#badgeDanger {{ border-radius: 9px; padding: 2px 10px; background: {err}; color: #ffffff; }}
QListWidget#actions {{ background: {panel}; border: 1px solid {border}; border-radius: 12px; padding: 6px; outline: none; }}
QListWidget#actions::item {{ padding: 8px 10px; border-radius: 8px; }}
QListWidget#actions::item:hover {{ background: {panel2}; }}
QListWidget#actions::item:selected {{ background: {sel}; color: {text}; }}
QPushButton {{ background: {panel2}; border: 1px solid {border}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton:disabled {{ color: {muted}; }}
QPushButton#primary {{ background: {accent}; border: none; color: #ffffff; font-weight: 600; }}
QPushButton#primary:hover {{ background: {accent2}; }}
QPushButton#danger {{ background: {err}; border: none; color: #ffffff; font-weight: 600; }}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {input}; border: 1px solid {border};
    border-radius: 8px; padding: 5px 8px; selection-background-color: {accent}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
QComboBox QAbstractItemView {{ background: {panel}; border: 1px solid {border}; selection-background-color: {sel}; }}
QTreeWidget, QTableWidget {{ background: {input}; border: 1px solid {border}; border-radius: 8px; alternate-background-color: {panel2}; }}
QHeaderView::section {{ background: {panel2}; border: none; padding: 5px; color: {muted}; }}
QPlainTextEdit#console {{ font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace; font-size: {fs_small}pt; }}
QProgressBar {{ background: {panel2}; border: none; border-radius: 6px; height: 10px; text-align: center; color: {muted}; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 6px; }}
QStatusBar {{ background: {panel}; border-top: 1px solid {border}; }}
QToolBar {{ background: {panel}; border-bottom: 1px solid {border}; spacing: 8px; padding: 4px 8px; }}
QDockWidget::title {{ background: {panel}; padding: 6px; }}
QTabWidget::pane {{ border: 1px solid {border}; border-radius: 8px; }}
QTabBar::tab {{ background: transparent; padding: 6px 14px; color: {muted}; }}
QTabBar::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 5px; min-height: 24px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget#paramForm {{ background: transparent; }}
QToolBar::separator {{ background: {border}; width: 1px; margin: 4px 6px; }}
QSplitter::handle {{ background: transparent; }}
QDockWidget {{ color: {muted}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QFrame#toast {{ background: {panel2}; border: 1px solid {border}; border-left: 4px solid {accent}; border-radius: 10px; }}
QFrame#toast[level="success"] {{ border-left-color: {ok}; }}
QFrame#toast[level="warning"] {{ border-left-color: {warn}; }}
QFrame#toast[level="error"] {{ border-left-color: {err}; }}
QFrame#devicePanel {{ background: {panel2}; border: 1px solid {border}; border-radius: 10px; margin: 8px; }}
"""


def stylesheet(theme: str = "dark", font_size: int = 10) -> str:
    pal = PALETTES.get(theme, PALETTES["dark"])
    return QSS.format(fs=font_size, fs_big=font_size + 5, fs_small=max(8, font_size - 1), **pal)


def color(theme: str, key: str) -> str:
    return PALETTES.get(theme, PALETTES["dark"])[key]
