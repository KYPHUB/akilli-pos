"""Açık ve koyu tema: renkler, genel stil sayfası ve çalışırken tema değiştirme."""
from __future__ import annotations

import weakref
from pathlib import Path

from PyQt6.QtCore import QDir, QObject, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication, QStyleFactory

from . import icons

LIGHT = dict(bg="#F1F3F2", surface="#FFFFFF", raised="#F7F9F8", line="#E1E6E3", strong="#C9D1CD", text="#15201B", body="#33403A",
             muted="#66736D", accent="#0B7A4B", accent2="#096340", soft="#E0F2E8", on="#FFFFFF", tag="#FFD12E", tagtext="#332600",
             danger="#C5362B", dangersoft="#FBE9E7", warn="#9A5D00", warnsoft="#FFF1D6", shade="#15201B", tile="#F4F6F5")
DARK = dict(bg="#0F1412", surface="#171D1A", raised="#1E2521", line="#2A332E", strong="#3C4842", text="#EEF3F0", body="#CBD5D0",
            muted="#8F9D96", accent="#3CCB8B", accent2="#5ADBA1", soft="#15362A", on="#04160E", tag="#FFD12E", tagtext="#332600",
            danger="#FF8377", dangersoft="#3B1F1C", warn="#F0B455", warnsoft="#38290F", shade="#000000", tile="#212925")


class Theme(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.name = "light"
        self.c = dict(LIGHT)
        self._icons: list = []

    @property
    def dark(self) -> bool:
        return self.name == "dark"

    def __getitem__(self, key: str) -> str:
        return self.c[key]

    def q(self, key: str, alpha: int = 255) -> QColor:
        col = QColor(self.c[key])
        col.setAlpha(alpha)
        return col

    def apply(self, name: str, app: QApplication | None = None) -> None:
        QDir.setSearchPaths("ui", [str(Path(__file__).parent / "assets")])
        self.name = name
        self.c = dict(DARK if name == "dark" else LIGHT)
        app = app or QApplication.instance()
        try:
            app.styleHints().setColorScheme(Qt.ColorScheme.Dark if self.dark else Qt.ColorScheme.Light)
        except AttributeError:  # Qt < 6.8
            pass
        app.setStyle(QStyleFactory.create("Fusion"))
        f = QFont()
        f.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
        f.setPointSizeF(10)
        app.setFont(f)
        p = QPalette()
        for g in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
            dim = g == QPalette.ColorGroup.Disabled
            for role, key in ((QPalette.ColorRole.Window, "bg"), (QPalette.ColorRole.Base, "surface"),
                              (QPalette.ColorRole.AlternateBase, "raised"), (QPalette.ColorRole.Button, "surface"),
                              (QPalette.ColorRole.Text, "muted" if dim else "text"), (QPalette.ColorRole.WindowText, "muted" if dim else "text"),
                              (QPalette.ColorRole.ButtonText, "muted" if dim else "text"), (QPalette.ColorRole.PlaceholderText, "muted"),
                              (QPalette.ColorRole.Highlight, "accent"), (QPalette.ColorRole.HighlightedText, "on"),
                              (QPalette.ColorRole.ToolTipBase, "text"), (QPalette.ColorRole.ToolTipText, "surface"),
                              (QPalette.ColorRole.Link, "accent")):
                p.setColor(g, role, QColor(self.c[key]))
        app.setPalette(p)
        app.setStyleSheet(qss(self.c))
        self._refresh_icons()
        self.changed.emit()

    # --- temaya uyan ikonlar
    def set_icon(self, widget, name: str, color: str = "body", size: int = 20) -> None:
        self._icons = [(r, *rest) for r, *rest in self._icons if r() is not None and r() is not widget]
        self._icons.append((weakref.ref(widget), name, color, size))
        self._paint_icon(widget, name, color, size)

    def _paint_icon(self, w, name, color, size):
        if hasattr(w, "setIcon"):
            w.setIcon(icons.icon(name, self.c.get(color, color), size))
            w.setIconSize(QSize(size, size))
        else:
            w.setPixmap(icons.pixmap(name, self.c.get(color, color), size))

    def _refresh_icons(self):
        alive = []
        for ref, *rest in self._icons:
            w = ref()
            if w is None:
                continue
            try:
                self._paint_icon(w, *rest)
                alive.append((ref, *rest))
            except RuntimeError:  # Qt nesnesi silinmiş
                pass
        self._icons = alive


T = Theme()


def qss(c: dict) -> str:
    n = "dark" if c["bg"] == DARK["bg"] else "light"
    return f"""
* {{ outline: none; }}
QWidget {{ color: {c['body']}; }}
QMainWindow, QDialog, QWidget#page, QScrollArea#page, QWidget#pageBody {{ background: {c['bg']}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QLabel {{ background: transparent; }}
QToolTip {{ color: {c['surface']}; background: {c['text']}; border: none; padding: 5px 8px; }}

QLabel#h1 {{ color: {c['text']}; font-family: 'Segoe UI Variable Display','Segoe UI'; font-size: 19pt; font-weight: 600; }}
QLabel#h2 {{ color: {c['text']}; font-family: 'Segoe UI Variable Display','Segoe UI'; font-size: 13pt; font-weight: 600; }}
QLabel#h3 {{ color: {c['text']}; font-weight: 600; font-size: 10.5pt; }}
QLabel#muted {{ color: {c['muted']}; }}
QLabel#small {{ color: {c['muted']}; font-size: 9pt; }}
QLabel#strong {{ color: {c['text']}; font-weight: 600; }}
QLabel#figure {{ color: {c['text']}; font-family: 'Segoe UI Variable Display','Segoe UI'; font-size: 20pt; font-weight: 600; }}
QLabel#total {{ color: {c['text']}; font-family: 'Segoe UI Variable Display','Segoe UI'; font-size: 26pt; font-weight: 600; }}
QLabel#ok {{ color: {c['accent']}; }}
QLabel#bad {{ color: {c['danger']}; }}
QLabel#tag {{ background: {c['tag']}; color: {c['tagtext']}; border-radius: 4px; padding: 2px 7px; font-weight: 700; font-size: 9pt; }}
QLabel#pill {{ background: {c['raised']}; color: {c['body']}; border: 1px solid {c['line']}; border-radius: 10px; padding: 2px 9px; font-size: 9pt; }}
QLabel#pillBad {{ background: {c['dangersoft']}; color: {c['danger']}; border-radius: 10px; padding: 3px 10px; font-size: 9pt; font-weight: 600; }}
QLabel#pillWarn {{ background: {c['warnsoft']}; color: {c['warn']}; border-radius: 10px; padding: 3px 10px; font-size: 9pt; font-weight: 600; }}
QLabel#pillOk {{ background: {c['soft']}; color: {c['accent']}; border-radius: 10px; padding: 3px 10px; font-size: 9pt; font-weight: 600; }}
QLabel#stage {{ background: {c['raised']}; border: 1px solid {c['line']}; border-radius: 12px; color: {c['muted']}; }}
QLabel#step {{ background: {c['soft']}; color: {c['accent']}; border-radius: 13px; min-width: 26px; max-width: 26px; min-height: 26px;
               max-height: 26px; font-weight: 700; qproperty-alignment: AlignCenter; }}

QFrame#card {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 12px; }}
QFrame#panel {{ background: {c['surface']}; border: none; border-left: 1px solid {c['line']}; }}
QFrame#side {{ background: {c['surface']}; border: none; border-right: 1px solid {c['line']}; }}
QFrame#top {{ background: {c['bg']}; border: none; }}
QFrame#row {{ background: {c['raised']}; border: 1px solid transparent; border-radius: 10px; }}
QFrame#rowHover {{ background: transparent; border: none; border-radius: 10px; }}
QFrame#rowHover:hover {{ background: {c['raised']}; }}
QFrame#line {{ background: {c['line']}; border: none; max-height: 1px; min-height: 1px; }}
QFrame#popup {{ background: {c['surface']}; border: 1px solid {c['strong']}; border-radius: 12px; }}
QFrame#bubbleMe {{ background: {c['accent']}; border-radius: 12px; }}
QFrame#bubbleMe QLabel {{ color: {c['on']}; }}
QFrame#bubble {{ background: {c['raised']}; border-radius: 12px; }}

QPushButton {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['strong']}; border-radius: 8px; padding: 7px 14px; min-height: 20px; }}
QPushButton:hover {{ background: {c['raised']}; border-color: {c['muted']}; }}
QPushButton:pressed {{ background: {c['line']}; }}
QPushButton:focus {{ border: 1px solid {c['accent']}; }}
QPushButton:disabled {{ color: {c['muted']}; border-color: {c['line']}; background: {c['raised']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on']}; border: 1px solid {c['accent']}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {c['accent2']}; border-color: {c['accent2']}; }}
QPushButton#primary:disabled {{ background: {c['line']}; color: {c['muted']}; border-color: {c['line']}; }}
QPushButton#pay {{ background: {c['accent']}; color: {c['on']}; border: none; border-radius: 10px; font-weight: 600; font-size: 13pt; min-height: 34px; padding: 10px; }}
QPushButton#pay:hover {{ background: {c['accent2']}; }}
QPushButton#pay:disabled {{ background: {c['line']}; color: {c['muted']}; }}
QPushButton#danger {{ color: {c['danger']}; }}
QPushButton#danger:disabled {{ color: {c['muted']}; }}
QPushButton#quiet {{ border: none; background: transparent; color: {c['body']}; padding: 6px 9px; }}
QPushButton#quiet:hover {{ background: {c['line']}; }}
QPushButton#link {{ border: none; background: transparent; color: {c['accent']}; padding: 3px 0; font-weight: 600; text-align: left; }}
QPushButton#link:hover {{ color: {c['accent2']}; text-decoration: underline; }}
QPushButton#nav {{ border: none; background: transparent; color: {c['body']}; text-align: left; padding: 8px 10px; border-radius: 8px; }}
QPushButton#nav:hover {{ background: {c['raised']}; }}
QPushButton#nav:checked {{ background: {c['soft']}; color: {c['accent']}; font-weight: 600; }}
QPushButton#chip {{ border-radius: 16px; padding: 5px 13px; border: 1px solid {c['line']}; background: {c['surface']}; color: {c['body']}; }}
QPushButton#chip:hover {{ border-color: {c['muted']}; }}
QPushButton#chip:checked {{ background: {c['text']}; color: {c['surface']}; border-color: {c['text']}; }}
QPushButton#seg {{ border: 1px solid {c['line']}; border-radius: 9px; background: {c['surface']}; padding: 9px 6px; }}
QPushButton#seg:hover {{ border-color: {c['muted']}; }}
QPushButton#seg:checked {{ background: {c['soft']}; border: 1px solid {c['accent']}; color: {c['accent']}; font-weight: 600; }}
QPushButton#searchBox {{ text-align: left; color: {c['muted']}; background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 9px; padding: 8px 12px; }}
QPushButton#searchBox:hover {{ border-color: {c['muted']}; }}
QPushButton#mini {{ border: 1px solid {c['line']}; border-radius: 7px; padding: 0; min-height: 26px; max-height: 26px; min-width: 26px; max-width: 26px; background: {c['surface']}; }}
QPushButton#mini:hover {{ border-color: {c['accent']}; }}

QLineEdit, QPlainTextEdit {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['strong']}; border-radius: 8px; padding: 7px 10px;
    min-height: 20px; selection-background-color: {c['accent']}; selection-color: {c['on']}; }}
QLineEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {c['accent']}; }}
QLineEdit#scan {{ font-size: 12pt; padding: 9px 12px; border-radius: 10px; }}
QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['strong']}; border-radius: 8px;
    min-height: 32px; padding: 0 6px; selection-background-color: {c['accent']}; selection-color: {c['on']}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {{ border: 1px solid {c['accent']}; }}
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled {{ color: {c['muted']}; background: {c['raised']}; border-color: {c['line']}; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url(ui:down_{n}.svg); width: 12px; height: 12px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ border: none; background: transparent; width: 20px; subcontrol-position: top right; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ border: none; background: transparent; width: 20px; subcontrol-position: bottom right; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url(ui:up_{n}.svg); width: 11px; height: 11px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url(ui:down_{n}.svg); width: 11px; height: 11px; }}
QDoubleSpinBox#mini {{ min-height: 26px; max-height: 26px; padding: 0 2px; border-radius: 7px; border-color: {c['line']}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {c['strong']}; border-radius: 5px; background: {c['surface']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url(ui:check_{n}.svg); }}
QComboBox QLineEdit, QSpinBox QLineEdit, QDoubleSpinBox QLineEdit, QDateEdit QLineEdit {{ border: none; padding: 0 3px; background: transparent; min-height: 0; }}
QComboBox QAbstractItemView, QListView {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['strong']}; selection-background-color: {c['soft']}; selection-color: {c['text']}; }}
QCheckBox {{ spacing: 8px; }}

QTableWidget {{ background: {c['surface']}; color: {c['body']}; border: none; gridline-color: {c['line']}; selection-background-color: {c['soft']}; selection-color: {c['text']}; }}
QTableWidget::item {{ border-bottom: 1px solid {c['line']}; padding: 0 8px; }}
QHeaderView {{ background: {c['surface']}; }}
QHeaderView::section {{ background: {c['surface']}; color: {c['muted']}; border: none; border-bottom: 1px solid {c['strong']}; padding: 7px 8px; font-size: 9pt; font-weight: 600; }}
QTableCornerButton::section {{ background: {c['surface']}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['strong']}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['strong']}; border-radius: 3px; min-width: 36px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; border: none; width: 0; height: 0; }}
QMenu {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['strong']}; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['soft']}; }}
QMenu::separator {{ height: 1px; background: {c['line']}; margin: 4px 6px; }}
QTextBrowser {{ background: #FFFFFF; color: #1B1B1B; border: 1px solid {c['line']}; border-radius: 8px; }}
QLabel#toast, QLabel#toastOk, QLabel#toastErr {{ border-radius: 9px; padding: 11px 15px; }}
QLabel#toast {{ background: {c['text']}; color: {c['surface']}; }}
QLabel#toastOk {{ background: {c['accent']}; color: {c['on']}; }}
QLabel#toastErr {{ background: {c['danger']}; color: {'#2A0806' if c['danger'] == '#FF8377' else '#FFFFFF'}; }}
"""
