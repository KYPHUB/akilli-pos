"""Ürünler ekranı: resimli katalog, ayrıntı paneli, ürün kartı, stok girişi ve sayım."""
from __future__ import annotations

from datetime import date

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QLineEdit, QSpinBox, QWidget)

from ..services import expiry, products, stock
from ..voice.command_parser import fold
from . import art
from .kit import (Modal, ProductTile, Segmented, Stepper, TileGrid, button, clear, confirm, days_text, date_str, empty_state, fill_table, hbox, holder, label,
                  line, make_table, pix, qty_str, row_data, scroll, thumb, tl, toast, vbox)

IMG = "Resimler (*.jpg *.jpeg *.png *.webp *.bmp)"


class ProductDialog(Modal):
    def __init__(self, parent, ctx, product=None):
        super().__init__(parent, "Ürünü düzenle" if product else "Yeni ürün", width=600)
        self.ctx, self.p = ctx, product
        db = ctx.db
        self.name = QLineEdit(product["name"] if product else "")
        self.barcode = QLineEdit((product["barcode"] or "") if product else "")
        self.barcode.setPlaceholderText("Barkodsuzsa boş bırakın")
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems([r["name"] for r in db.query("SELECT name FROM categories ORDER BY name")])
        self.category.setCurrentText((product["category"] or "") if product else "")
        self.unit = QComboBox()
        self.unit.addItem("Adet", "adet")
        self.unit.addItem("Kilogram", "kg")
        self.buy, self.sell, self.minst, self.first = (QDoubleSpinBox() for _ in range(4))
        for w in (self.buy, self.sell, self.minst, self.first):
            w.setRange(0, 1_000_000)
        for w in (self.buy, self.sell):
            w.setSuffix(" ₺")
        self.lead = QSpinBox()
        self.lead.setRange(1, 60)
        self.lead.setValue(3)
        self.lead.setSuffix(" gün")
        self.vision = QComboBox()
        for k, t in ((None, "Kamera tanımaz"), ("muz", "Muz"), ("elma", "Elma"), ("portakal", "Portakal"), ("brokoli", "Brokoli"), ("havuc", "Havuç")):
            self.vision.addItem(t, k)
        self.image = product["image_path"] if product else None
        if product:
            self.unit.setCurrentIndex(self.unit.findData(product["unit"]))
            self.buy.setValue(product["purchase_price"])
            self.sell.setValue(product["sale_price"])
            self.minst.setValue(product["min_stock"])
            self.lead.setValue(product["lead_time_days"])
            self.vision.setCurrentIndex(max(0, self.vision.findData(product["vision_label"])))
        self.pic = label()
        self.pic.setObjectName("stage")
        self.pic.setFixedSize(150, 150)
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left = vbox(self.pic, button("Fotoğraf seç", "image", self.pick), button("Çizimi kullan", on=self.reset, kind="link"), None, spacing=8)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)
        cells = [("Ürün adı", self.name, 2), ("Barkod", self.barcode, 1), ("Kategori", self.category, 1), ("Satış fiyatı", self.sell, 1), ("Alış fiyatı", self.buy, 1),
                 ("Birim", self.unit, 1), ("Minimum stok", self.minst, 1), ("Tedarik süresi", self.lead, 1), ("Kamerayla tanıma", self.vision, 1)]
        if not product:
            cells.append(("Başlangıç stoğu", self.first, 1))
        r = c = 0
        for text, w, span in cells:
            g.addLayout(vbox(label(text, "strong"), w, spacing=3), r, c, 1, span)
            c += span
            if c >= 2:
                r, c = r + 1, 0
        self.add(hbox(left, (holder(g), 1), spacing=20))
        self.name.textChanged.connect(self._preview)
        self.category.currentTextChanged.connect(self._preview)
        self._preview()
        self.on_submit = self.save

    def _preview(self, *_):
        self.pic.setPixmap(art.product_pixmap(self.name.text() or "?", self.category.currentText(), self.image, 130))

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self, "Ürün fotoğrafı seç", "", IMG)
        if path:
            self.image = path
            self._preview()

    def reset(self):
        self.image = None
        self._preview()

    def save(self):
        self.pid = products.save(
            self.ctx.db, self.ctx.user, name=self.name.text(), barcode=self.barcode.text(), category=self.category.currentText().strip() or None,
            unit=self.unit.currentData(), purchase_price=self.buy.value(), sale_price=self.sell.value(), min_stock=self.minst.value(),
            lead_time_days=self.lead.value(), vision_label=self.vision.currentData(), image_path=self.image, stock_qty=self.first.value(),
            product_id=self.p["id"] if self.p else None)


class ReceiveDialog(Modal):
    """Stok girişi: miktar ve isteğe bağlı son kullanma tarihi."""

    def __init__(self, parent, ctx, product):
        super().__init__(parent, "Stok girişi", ok="Stoğa ekle", width=420)
        self.qty = Stepper(1, product["unit"], wide=True)
        self.has = QCheckBox("Son kullanma tarihi var")
        self.day = QDateEdit(QDate.currentDate().addDays(10))
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("dd.MM.yyyy")
        self.day.setEnabled(False)
        self.has.toggled.connect(self.day.setEnabled)
        quick = hbox(*[button(t, on=lambda n=n: (self.has.setChecked(True), self.day.setDate(QDate.currentDate().addDays(n))), kind="chip") for t, n in
                       (("3 gün", 3), ("1 hafta", 7), ("1 ay", 30), ("1 yıl", 365))], None, spacing=6)
        self.add(hbox(thumb(product, 60), vbox(label(product["name"], "strong"), label(f"Şu anki stok {qty_str(product['stock_qty'], product['unit'])}", "small"),
                                               spacing=0), None, spacing=12))
        self.field("Gelen miktar", self.qty)
        self.add(self.has, self.day, quick, label("Tarih yaklaşınca program indirimi kendisi uygular ve önce bu partiyi satar.", "small", wrap=True))

        def go():
            d = self.day.date().toPyDate() if self.has.isChecked() else None
            if d is not None and d < date.today():
                raise ValueError("Son kullanma tarihi geçmiş bir ürün stoğa eklenemez.")
            stock.receive(ctx.db, ctx.user, product["id"], self.qty.value(), expiry=d.isoformat() if d else None)
        self.on_submit = go


class CountDialog(Modal):
    def __init__(self, parent, ctx, product):
        super().__init__(parent, "Sayım düzeltme", ok="Stoğu güncelle", width=400)
        self.qty = Stepper(product["stock_qty"], product["unit"], minimum=0, wide=True)
        self.diff = label("Fark yok", "small")
        self.qty.changed.connect(lambda v: self.diff.setText("Fark yok" if abs(v - product["stock_qty"]) < 1e-6 else
                                                             f"Fark: {v - product['stock_qty']:+g} {product['unit']}".replace(".", ",")))
        self.add(hbox(thumb(product, 60), vbox(label(product["name"], "strong"), label(f"Kayıtlı stok {qty_str(product['stock_qty'], product['unit'])}", "small"),
                                               spacing=0), None, spacing=12))
        self.field("Rafta saydığınız miktar", self.qty)
        self.add(self.diff)
        self.on_submit = lambda: stock.adjust(ctx.db, ctx.user, product["id"], self.qty.value())


class ProductsPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.edit = ctx.user.can("urun_duzenle")
        self.sel = None
        self.tiles: dict[int, ProductTile] = {}
        self.search = QLineEdit()
        self.search.setPlaceholderText("Ürün adı veya barkod")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show)
        self.view = Segmented([("grid", "Resimli"), ("list", "Liste")], spacing=4)
        self.view.setFixedWidth(180)
        self.view.changed.connect(self._show)
        self.state = Segmented([("all", "Tümü"), ("low", "Stoğu azalan"), ("offer", "İndirimde"), ("none", "Tükenen")], "chip")
        self.state.changed.connect(self._show)
        self.b_new = button("Yeni ürün", "plus", self.on_new, "primary")
        self.b_new.setVisible(self.edit)
        self.grid = TileGrid()
        self.none = empty_state("box", "Ürün yok", "Bu aramaya ya da süzgece uyan ürün bulunamadı.")
        self.shelf = scroll(holder(vbox(self.grid, self.none, None, margins=(2, 2, 10, 16))))
        self.table = make_table(["Ürün", "Barkod", "Kategori", "Alış", "Satış", "Stok", "Minimum"], row_h=48)
        self.table.itemSelectionChanged.connect(lambda: self.select(row_data(self.table)))
        self.table.doubleClicked.connect(lambda _: self.on_edit())
        left = vbox(hbox((self.search, 1), self.view, self.b_new, margins=(0, 0, 10, 0)), self.state, (self.shelf, 1), (self.table, 1), spacing=11, margins=(24, 4, 6, 0))
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setFixedWidth(330)
        self.detail = vbox(spacing=10, margins=(20, 16, 20, 16))
        self.panel.setLayout(vbox(scroll(holder(self.detail))))
        self.setLayout(hbox((left, 1), self.panel, spacing=0))
        self.refresh()

    def refresh(self):
        db = self.ctx.db
        self.items = {p["id"]: p for p in sorted(products.search(db), key=lambda p: fold(p["name"]))}
        self.offers = expiry.current_offers(db)
        for pid in list(self.tiles):
            if pid not in self.items:
                self.tiles.pop(pid).deleteLater()
        for pid, p in self.items.items():
            if pid in self.tiles:
                self.tiles[pid].update_product(p, self.offers.get(pid))
            else:
                t = self.tiles[pid] = ProductTile(p, self.offers.get(pid))
                t.setCheckable(False)
                t.clicked.connect(lambda _=False, i=pid: self.select(i))
        self._show()
        self.select(self.sel if self.sel in self.items else None)

    def _show(self, *_):
        q, st = fold(self.search.text().strip()), self.state.value
        ids = [i for i, p in self.items.items() if (q in fold(p["name"]) or q in (p["barcode"] or "")) and (
            st == "all" or (st == "low" and p["stock_qty"] <= p["min_stock"]) or (st == "offer" and i in self.offers) or (st == "none" and p["stock_qty"] <= 0))]
        grid = self.view.value == "grid"
        self.shelf.setVisible(grid)
        self.table.setVisible(not grid)
        self.none.setVisible(not ids)
        if grid:
            self.grid.set_items([self.tiles[i] for i in ids])
        else:
            P = [self.items[i] for i in ids]
            fill_table(self.table, [[p["name"], p["barcode"] or "yok", p["category"], tl(p["purchase_price"]), tl(p["sale_price"]),
                                     qty_str(p["stock_qty"], p["unit"]), qty_str(p["min_stock"], p["unit"])] for p in P], {3, 4, 5, 6}, ids, [pix(p, 38) for p in P],
                       {(r, 5): "danger" for r, p in enumerate(P) if p["stock_qty"] <= p["min_stock"]})

    def select(self, pid):
        self.sel = pid
        clear(self.detail)
        if pid is None:
            self.detail.addWidget(empty_state("box", "Ürün seçin", "Ayrıntıları, stok hareketlerini ve son kullanma tarihlerini burada görürsünüz."))
            return
        p, offer = self.items[pid], self.offers.get(pid)
        pic = label()
        pic.setObjectName("stage")
        pic.setFixedHeight(190)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pic.setPixmap(pix(p, 160))
        self.detail.addWidget(pic)
        self.detail.addLayout(vbox(label(p["name"], "h2", wrap=True), label(f"{p['category'] or 'Kategorisiz'}   {p['barcode'] or 'Barkodsuz'}", "small"), spacing=2))
        price = hbox(label(tl(p["sale_price"] * (1 - (offer[0] if offer else 0) / 100)), "figure"), label(f"/ {p['unit']}", "muted"))
        if offer:
            price.addWidget(label(f"%{offer[0]:.0f}", "tag"))
            price.addWidget(label(f"<s>{tl(p['sale_price'])}</s>", "small"))
        price.addStretch(1)
        self.detail.addLayout(price)
        low = p["stock_qty"] <= p["min_stock"]
        for a, b, kind in (("Stok", qty_str(p["stock_qty"], p["unit"]), "bad" if low else "strong"), ("Minimum stok", qty_str(p["min_stock"], p["unit"]), "strong"),
                           ("Alış fiyatı", tl(p["purchase_price"]), "strong"),
                           ("Kâr", tl(p["sale_price"] - p["purchase_price"]) + (f"  (%{(p['sale_price'] / p['purchase_price'] - 1) * 100:.0f})" if p["purchase_price"] else ""), "strong")):
            if not self.edit and a in ("Alış fiyatı", "Kâr"):
                continue
            self.detail.addLayout(hbox(label(a, "muted"), None, label(b, kind)))
        lots = [b for b in expiry.list_batches(self.ctx.db) if b["product_id"] == pid]
        if lots:
            self.detail.addWidget(line())
            self.detail.addWidget(label("Son kullanma tarihleri", "h3"))
            for b in lots:
                kind = "pillBad" if b["days"] < 0 else "pillWarn" if b["rate"] else "pillOk"
                self.detail.addLayout(hbox(vbox(label(date_str(b["expiry_date"]), "strong"), label(qty_str(b["qty"], b["unit"]), "small"), spacing=0), None,
                                           label(days_text(b["days"]) + (f", %{b['rate']:.0f}" if b["rate"] else ""), kind)))
        self.detail.addWidget(line())
        if self.edit:
            self.detail.addWidget(button("Stok girişi", "truck", self.on_receive, "primary"))
            self.detail.addLayout(hbox((button("Sayım", "count", self.on_count), 1), (button("Düzenle", "edit", self.on_edit), 1)))
            self.detail.addWidget(button("Satıştan kaldır", on=self.on_remove, kind="link", color="danger"))
        else:
            self.detail.addWidget(label("Fiyat ve stok değişikliğini yalnızca yönetici yapabilir.", "small", wrap=True))
        self.detail.addStretch(1)

    def _done(self, msg):
        self.refresh()
        self.ctx.window.data_changed("products")
        toast(self, msg, "ok")

    def on_new(self):
        d = ProductDialog(self, self.ctx)
        if d.exec():
            self.sel = d.pid
            self._done("Ürün eklendi.")

    def on_edit(self):
        if self.edit and self.sel and ProductDialog(self, self.ctx, self.items[self.sel]).exec():
            self._done("Ürün güncellendi.")

    def on_receive(self):
        if ReceiveDialog(self, self.ctx, self.items[self.sel]).exec():
            self._done("Stok girişi kaydedildi.")

    def on_count(self):
        if CountDialog(self, self.ctx, self.items[self.sel]).exec():
            self._done("Stok sayıma göre güncellendi.")

    def on_remove(self):
        p = self.items[self.sel]
        if confirm(self, "Ürün satıştan kaldırılsın mı?", f"{p['name']} artık satış ekranında görünmez. Geçmiş satışları silinmez.", "Kaldır"):
            products.deactivate(self.ctx.db, self.ctx.user, self.sel)
            self.sel = None
            self._done("Ürün satıştan kaldırıldı.")

    def on_theme(self):
        self._show()
        self.select(self.sel)
