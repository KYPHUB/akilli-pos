"""SKT ve indirim ekranı: tarihi yaklaşan partiler, uygulanan indirim ve fire."""
from __future__ import annotations

from PyQt6.QtWidgets import QWidget

from ..services import expiry, settings
from .kit import (Segmented, button, card, confirm, date_str, days_text, empty_state, fill_table, hbox, label, make_table, pix, qty_str, row_data, tl, toast, vbox)


class ExpiryPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.steps = hbox(spacing=10)
        self.off = label("", "pillWarn")
        self.rules = card(hbox(label("Tarih yaklaştıkça indirim artar", "h2"), self.off, None, button("Kademeleri değiştir", "settings", lambda: ctx.window.go("settings"))),
                          label("Kasada önce tarihi en yakın ürün satılır ve indirimi kendiliğinden uygulanır. Tarihi geçen ürün satılamaz.", "muted", wrap=True), 4, self.steps)
        self.seg = Segmented([("soon", "Yakında bitecekler"), ("past", "Tarihi geçenler"), ("all", "Tümü")], "chip")
        self.seg.changed.connect(self._show)
        self.table = make_table(["Ürün", "Miktar", "Son kullanma", "Kalan", "Normal fiyat", "İndirim", "Kasadaki fiyat"], row_h=52)
        self.table.itemSelectionChanged.connect(self._sel)
        self.none = empty_state("check", "Burada ürün yok", "Bu süzgece uyan parti bulunmuyor. Tarihli stok girişi Ürünler ekranından yapılır.")
        self.b_waste = button("Fireye ayır", "trash", self.on_waste, "danger", "Seçili partiyi stoktan düşer")
        self.info = label("", "muted")
        box = card(hbox(self.seg, self.info, self.b_waste), (self.table, 1), (self.none, 1))
        self.setLayout(vbox(self.rules, (box, 1), spacing=14, margins=(24, 4, 20, 20)))
        self.refresh()

    def refresh(self):
        from .kit import clear
        db = self.ctx.db
        clear(self.steps)
        on = settings.get(db, "expiry_enabled")
        self.off.setVisible(not on)
        self.off.setText("Otomatik indirim kapalı")
        rules = expiry.rules(db)
        for d, r in reversed(rules):
            when = "Son gün ve öncesi" if d == 0 else f"{d} gün kala" if d > 1 else "Son 1 gün"
            self.steps.addWidget(card(hbox(label(f"%{r:.0f}", "tag"), label(when, "strong"), None, spacing=10), margins=(14, 11, 14, 11), name="row"), 1)
        self.steps.addWidget(card(hbox(label("Satılmaz", "pillBad"), label("Tarihi geçince", "strong"), None, spacing=10), margins=(14, 11, 14, 11), name="row"), 1)
        self.lots = expiry.list_batches(db)
        self._show()

    def _show(self, *_):
        limit = max([d for d, _ in expiry.rules(self.ctx.db)], default=7)
        k = self.seg.value
        L = [b for b in self.lots if (k == "all") or (k == "past" and b["days"] < 0) or (k == "soon" and 0 <= b["days"] <= limit)]
        cats = {p["id"]: p for p in self.ctx.db.query("SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id")}
        colors = {}
        for r, b in enumerate(L):
            colors[r, 3] = "danger" if b["days"] <= 1 else "warn" if b["rate"] else "body"
            if b["rate"]:
                colors[r, 6] = "accent"
        fill_table(self.table, [[b["name"], qty_str(b["qty"], b["unit"]), date_str(b["expiry_date"]), days_text(b["days"]), tl(b["sale_price"]),
                                 f"%{b['rate']:.0f}" if b["rate"] else "yok", "Satılamaz" if b["days"] < 0 else tl(b["price"])] for b in L],
                   {1, 4, 5, 6}, [b["id"] for b in L], [pix(cats[b["product_id"]], 42) for b in L], colors)
        self.table.setVisible(bool(L))
        self.none.setVisible(not L)
        risk = sum(b["qty"] * b["purchase_price"] for b in L)
        self.info.setText(f"{len(L)} parti, alış değeri {tl(risk)}" if L and self.ctx.user.can("rapor") else f"{len(L)} parti" if L else "")
        self._sel()

    def _sel(self):
        self.b_waste.setVisible(self.ctx.user.can("urun_duzenle"))
        self.b_waste.setEnabled(row_data(self.table) is not None)

    def on_waste(self):
        b = next(x for x in self.lots if x["id"] == row_data(self.table))
        if confirm(self, "Fireye ayrılsın mı?", f"{b['name']}, {qty_str(b['qty'], b['unit'])} stoktan düşülecek (SKT {date_str(b['expiry_date'])}).", "Fireye ayır"):
            expiry.write_off(self.ctx.db, self.ctx.user, b["id"])
            self.refresh()
            self.ctx.window.data_changed("expiry")
            toast(self, f"{b['name']} fireye ayrıldı.", "ok")

    def on_theme(self):
        self._show()
