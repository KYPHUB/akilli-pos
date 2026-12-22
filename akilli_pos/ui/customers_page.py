"""Cari hesaplar: müşteri listesi, borç durumu, hesap hareketleri ve ödeme alma."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QFont, QPainter, QPixmap
from PyQt6.QtWidgets import QDoubleSpinBox, QFrame, QLineEdit, QProgressBar, QWidget

from ..services import customers
from .kit import (Modal, Segmented, button, card, clear, date_str, empty_state, fill_table, hbox, label, make_table, row_data, tl, toast, vbox)
from .theme import T


def avatar(name: str, size: int = 38) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    g = QPainter(pm)
    g.setRenderHint(QPainter.RenderHint.Antialiasing)
    g.setPen(Qt.PenStyle.NoPen)
    g.setBrush(T.q("soft"))
    g.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    f = QFont("Segoe UI")
    f.setPixelSize(int(size * .36))
    f.setBold(True)
    g.setFont(f)
    g.setPen(T.q("accent"))
    g.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "".join(w[0] for w in name.split()[:2]))
    g.end()
    return pm


def money(value: float = 0) -> QDoubleSpinBox:
    w = QDoubleSpinBox()
    w.setRange(0, 1_000_000)
    w.setDecimals(2)
    w.setSuffix(" ₺")
    w.setGroupSeparatorShown(True)
    w.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
    w.setValue(value)
    return w


class CustomersPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.sel = ctx, None
        self.search = QLineEdit()
        self.search.setPlaceholderText("Müşteri adı")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show)
        self.seg = Segmented([("all", "Tümü"), ("debt", "Borçlu"), ("limit", "Limiti dolmak üzere")], "chip")
        self.seg.changed.connect(self._show)
        self.sum = label("", "muted")
        self.table = make_table(["Müşteri", "Telefon", "Borç"], row_h=52)
        self.table.itemSelectionChanged.connect(lambda: self.select(row_data(self.table)))
        self.none = empty_state("users", "Müşteri yok", "Bu aramaya uyan müşteri bulunamadı.")
        left = card(hbox((self.search, 1), button("Yeni müşteri", "plus", self.on_new, "primary")), hbox(self.seg, self.sum), (self.table, 1), (self.none, 1))
        self.right = vbox(spacing=12, margins=(20, 18, 20, 16))
        panel = QFrame()
        panel.setObjectName("card")
        panel.setLayout(self.right)
        self.setLayout(hbox((left, 5), (panel, 6), spacing=14, margins=(24, 4, 20, 20)))
        self.refresh()

    def refresh(self):
        self.items = {c["id"]: c for c in customers.list_with_balance(self.ctx.db)}
        self._show()
        if self.sel is None and self.items:
            self.table.selectRow(0)
        else:
            self.select(self.sel)

    def _show(self, *_):
        q, k = self.search.text().strip().casefold(), self.seg.value
        L = [c for c in self.items.values() if q in c["name"].casefold() and (
            k == "all" or (k == "debt" and c["balance"] > 0) or (k == "limit" and c["credit_limit"] and c["balance"] >= c["credit_limit"] * .8))]
        self.table.blockSignals(True)
        fill_table(self.table, [[c["name"], c["phone"], tl(c["balance"])] for c in L], {2}, [c["id"] for c in L], [avatar(c["name"]) for c in L],
                   {(r, 2): "danger" for r, c in enumerate(L) if c["credit_limit"] and c["balance"] >= c["credit_limit"] * .8})
        self.table.clearSelection()
        for r, c in enumerate(L):
            if c["id"] == self.sel:
                self.table.selectRow(r)
        self.table.blockSignals(False)
        self.table.setVisible(bool(L))
        self.none.setVisible(not L)
        self.sum.setText(f"Toplam alacak {tl(sum(max(0, c['balance']) for c in L))}")

    def select(self, cid):
        if cid is None and self.sel in self.items:
            cid = self.sel
        self.sel = cid
        clear(self.right)
        if cid is None:
            self.right.addWidget(empty_state("users", "Müşteri seçin", "Borcunu ve hesap hareketlerini burada görürsünüz."))
            return
        c = self.items[cid]
        pic = label()
        pic.setPixmap(avatar(c["name"], 52))
        self.right.addLayout(hbox(pic, (vbox(label(c["name"], "h2"), label(c["phone"] or "Telefon yok", "muted"), spacing=0), 1),
                                  button("Borç yaz", "book", lambda: self.on_move("borc")), button("Ödeme al", "wallet", lambda: self.on_move("tahsilat"), "primary"), spacing=10))
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        ratio = min(1.0, max(0.0, c["balance"] / c["credit_limit"])) if c["credit_limit"] else 0
        bar.setValue(int(ratio * 100))
        col = T["danger"] if ratio >= .8 else T["accent"]
        bar.setStyleSheet(f"QProgressBar {{ background: {T['line']}; border: none; border-radius: 4px; }} QProgressBar::chunk {{ background: {col}; border-radius: 4px; }}")
        lim = f"Limit {tl(c['credit_limit'])}, kalan {tl(max(0, c['credit_limit'] - c['balance']))}" if c["credit_limit"] else "Limit tanımlı değil"
        self.right.addWidget(card(hbox(vbox(label("Güncel borç", "muted"), label(tl(c["balance"]), "figure"), spacing=0), None, label(lim, "muted")), bar, name="row"))
        self.right.addWidget(label("Hesap hareketleri", "h3"))
        st = make_table(["Tarih", "Açıklama", "Tutar"], stretch_col=1, row_h=40)
        moves = customers.statement(self.ctx.db, cid)[:200]
        src = {"satis": "Kasa", "sesli": "Sesli kayıt", "manuel": "Elle"}
        fill_table(st, [[date_str(m["created_at"]), f"{m['description'] or 'Kayıt'}  ({src.get(m['source'], '')})",
                         ("+" if m["type"] == "borc" else "-") + tl(m["amount"])] for m in moves], {2},
                   colors={(r, 2): "accent" for r, m in enumerate(moves) if m["type"] == "tahsilat"})
        self.right.addWidget(st, 1)

    def on_move(self, kind: str):
        c = self.items[self.sel]
        pay = kind == "tahsilat"
        m = Modal(self, "Ödeme al" if pay else "Borç yaz", ok="Ödemeyi kaydet" if pay else "Borcu kaydet", width=400)
        amt, note = money(), QLineEdit()
        note.setPlaceholderText("İsteğe bağlı")
        m.add(hbox(label(c["name"], "strong"), None, label(f"Borcu {tl(c['balance'])}", "muted")))
        m.field("Tutar", amt)
        if pay and c["balance"] > 0:
            m.add(hbox(*[button(t, on=lambda v=v: amt.setValue(round(v, 2)), kind="chip") for t, v in (("Tamamı", c["balance"]), ("Yarısı", c["balance"] / 2))], None))
        m.field("Açıklama", note)

        def go():
            if pay and amt.value() > c["balance"] + 0.005:
                raise ValueError(f"Tutar borçtan fazla olamaz (borç {tl(c['balance'])}).")
            customers.add_movement(self.ctx.db, self.ctx.user, self.sel, kind, amt.value(), note.text().strip() or ("Ödeme" if pay else "Elle borç kaydı"))
        m.on_submit = go
        if m.exec():
            self.refresh()
            self.ctx.window.data_changed("customers")
            toast(self, f"{c['name']}: {'ödeme alındı' if pay else 'borç yazıldı'}, {tl(amt.value())}.", "ok")

    def on_new(self):
        m = Modal(self, "Yeni müşteri", width=420)
        name, phone, addr, lim = QLineEdit(), QLineEdit(), QLineEdit(), money()
        m.field("Ad soyad", name)
        m.field("Telefon", phone)
        m.field("Adres", addr)
        m.field("Veresiye limiti", lim, "0 bırakırsanız limit uygulanmaz.")
        m.on_submit = lambda: setattr(m, "cid", customers.add_customer(self.ctx.db, name.text(), phone.text(), addr.text(), lim.value()))
        if m.exec():
            self.sel = m.cid
            self.refresh()
            self.ctx.window.data_changed("customers")
            toast(self, "Müşteri eklendi.", "ok")

    def on_theme(self):
        self._show()
        self.select(self.sel)
