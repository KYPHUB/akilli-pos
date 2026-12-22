"""Hızlı arama (Ctrl+K): ürün, müşteri, ekran ve sık işler tek kutuda."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import QAbstractItemView, QDialog, QLineEdit, QTableWidget

from ..services import customers, products
from ..voice.command_parser import fold
from . import icons
from .customers_page import avatar
from .kit import fill_table, label, make_table, pix, qty_str, tl, vbox
from .theme import T


class Palette(QDialog):
    def __init__(self, window):
        super().__init__(window, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.w = window
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(620, 470)
        self.input = QLineEdit()
        self.input.setObjectName("scan")
        self.input.setPlaceholderText("Ürün, müşteri ya da ekran adı yazın")
        self.input.textChanged.connect(self.search)
        self.input.installEventFilter(self)
        self.table: QTableWidget = make_table(["", ""], row_h=46)
        self.table.horizontalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.cellClicked.connect(lambda *_: self.run())
        self.setLayout(vbox(self.input, (self.table, 1), label("Seçmek için yukarı ve aşağı ok, açmak için Enter", "small"), margins=(14, 14, 14, 12)))
        db = window.ctx.db
        self.items = [(p[1], "Ekran", icons.padded(p[3], T["body"], 22, 36), lambda k=p[0]: window.go(k)) for p in window.visible_pages()]
        self.items += [("Rehberi başlat", "İşlem", icons.padded("help", T["body"], 22, 36), window.guide.start_full),
                       ("Açık / koyu tema", "İşlem", icons.padded("moon", T["body"], 22, 36), window.toggle_theme),
                       ("Yardımcıya sor", "İşlem", icons.padded("chat", T["body"], 22, 36), window.assistant.open_panel)]
        self.items += [(p["name"], f"{tl(p['sale_price'])}, stok {qty_str(p['stock_qty'], p['unit'])}", pix(p, 36), lambda p=p: self._add(p)) for p in products.search(db)]
        self.items += [(c["name"], f"Borcu {tl(c['balance'])}", avatar(c["name"], 36), lambda c=c: self._customer(c["id"])) for c in customers.list_with_balance(db)]
        self.search("")

    def _add(self, p):
        self.w.add_to_cart(p, None, "manuel")

    def _customer(self, cid):
        self.w.go("customers")
        page = self.w.pages["customers"]
        page.search.clear()
        page.seg.set("all")
        page.sel = cid
        page.refresh()

    def open_centered(self):
        c = self.w.mapToGlobal(self.w.rect().topLeft())
        self.move(c.x() + (self.w.width() - self.width()) // 2, c.y() + 90)
        self.show()
        self.input.setFocus()

    def search(self, text: str):
        words = fold(text).split()
        self.shown = [it for it in self.items if all(w in fold(it[0]) for w in words)]
        self.shown.sort(key=lambda it: not fold(it[0]).startswith(words[0]) if words else 0)
        self.shown = self.shown[:40]
        fill_table(self.table, [[a, b] for a, b, *_ in self.shown], {1}, list(range(len(self.shown))), [i[2] for i in self.shown])
        if self.shown:
            self.table.selectRow(0)

    def eventFilter(self, _o, e):
        if e.type() == QEvent.Type.KeyPress:
            k, r = e.key(), self.table.currentRow()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self.table.selectRow(max(0, min(len(self.shown) - 1, r + (1 if k == Qt.Key.Key_Down else -1))))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run()
                return True
        return False

    def run(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.shown):
            fn = self.shown[r][3]
            self.close()
            fn()
