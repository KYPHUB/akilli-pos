"""Satış ekranı: ürün rafı, sepet, SKT indirimi, bekleyen sepetler ve ödeme."""
from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QDialog, QDoubleSpinBox, QFrame, QLineEdit, QMenu, QWidget

from ..services import customers, expiry, products, sales
from ..voice.command_parser import fold
from .kit import (Modal, ProductTile, Segmented, Stepper, TileGrid, button, chosen, clear, confirm, customer_box, days_text, empty_state, error,
                  fill_customers, hbox, holder, label, line, make_table, fill_table, pix, qty_str, row_data, scroll, thumb, tl, toast, vbox)


class WeightDialog(Modal):
    """Kg ile satılan ürün için ağırlık girişi."""

    def __init__(self, parent, product):
        super().__init__(parent, product["name"], ok="Sepete ekle", width=380)
        self.p = product
        self.step = Stepper(1.0, "kg", wide=True)
        self.total = label(tl(product["sale_price"]), "figure")
        self.step.changed.connect(lambda v: self.total.setText(tl(v * product["sale_price"])))
        quick = hbox(*[button(t, on=lambda v=v: self.step.setValue(v), kind="chip") for t, v in
                       (("250 g", .25), ("500 g", .5), ("1 kg", 1), ("2 kg", 2))], None, spacing=6)
        self.add(hbox(thumb(product, 84), vbox(label("Terazideki ağırlık", "strong"), self.step, spacing=6), None, spacing=16), quick,
                 hbox(label(f"{tl(product['sale_price'])} / kg", "muted"), None, self.total))
        self.step.spin.setFocus()
        self.step.spin.selectAll()


class DemoBarcodes(QDialog):
    """Barkod okuyucu olmadan deneme yapabilmek için kayıtlı barkodlar."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Örnek barkodlar")
        self.resize(560, 600)
        self.code = None
        self.table = make_table(["Ürün", "Barkod", "Fiyat"])
        rows = db.query("""SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id
                           WHERE barcode IS NOT NULL AND is_active = 1 ORDER BY p.name""")
        fill_table(self.table, [[p["name"], p["barcode"], tl(p["sale_price"])] for p in rows], {2}, [p["barcode"] for p in rows], [pix(p, 34) for p in rows])
        self.table.doubleClicked.connect(self.pick)
        self.setLayout(vbox(label("Örnek barkodlar", "h2"), label("Bir ürüne çift tıklayın; barkodu okutulmuş gibi işlenir.", "muted"), self.table,
                            margins=(20, 16, 20, 16)))

    def pick(self):
        self.code = row_data(self.table)
        if self.code:
            self.accept()


class CartRow(QFrame):
    def __init__(self, page, index: int, item, product):
        super().__init__()
        self.setObjectName("rowHover")
        step = Stepper(item.qty, item.unit)
        step.changed.connect(lambda v: page.set_qty(index, v))
        name = label(item.name, "strong", wrap=True)
        info = vbox(hbox((name, 1), label(tl(item.line_total), "strong")), spacing=1)
        if item.discount:
            q, rate, days = item.parts[0]
            tag = label(f"%{rate:.0f} SKT indirimi", "tag")
            tag.setToolTip("\n".join(f"{qty_str(a, item.unit)}: %{b:.0f} indirim, SKT {days_text(c).lower()}" for a, b, c in item.parts))
            info.addLayout(hbox(tag, label(f"-{tl(item.discount)}", "small"), None, spacing=6))
        info.addLayout(hbox(label(f"{tl(item.unit_price)} / {item.unit}", "small"), None, step,
                            button("", "trash", lambda: page.remove(index), "quiet", "Sepetten çıkar", size=16), spacing=2))
        self.setLayout(hbox(thumb(product, 46), (info, 1), spacing=10, margins=(6, 7, 2, 7)))


class SalesPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.cart = sales.Cart()
        self.held: list[tuple[str, sales.Cart]] = []
        self.tiles: dict[int, ProductTile] = {}
        self.category = None

        # ---------------------------------------------------- sol: raf
        self.scan = QLineEdit()
        self.scan.setObjectName("scan")
        self.scan.setPlaceholderText("Barkodu okutun ya da ürün adı yazın")
        self.scan.setClearButtonEnabled(True)
        self.scan.textChanged.connect(self.filter)
        self.scan.returnPressed.connect(self.on_scan)
        self.b_cam = button("Kamerayla tanı", "camera", lambda: ctx.window.go("vision"), tip="Barkodsuz meyve ve sebze için (F3)")
        self.b_demo = button("Örnek barkod", "scan", self.on_demo, tip="Barkod okuyucu olmadan denemek için")
        self.chips = hbox(spacing=6)
        self.chip_box = holder(self.chips)
        self.grid = TileGrid()
        self.none = empty_state("search", "Ürün bulunamadı", "Yazdığınız ada uyan ürün yok. Yazımı kontrol edin ya da barkodu okutun.")
        self.none.hide()
        self.shelf = scroll(holder(vbox(self.grid, self.none, None, margins=(2, 2, 10, 16))))
        left = vbox(hbox((self.scan, 1), self.b_cam, self.b_demo, spacing=8, margins=(0, 0, 10, 0)), self.chip_box, (self.shelf, 1), spacing=11,
                    margins=(24, 4, 6, 0))

        # ---------------------------------------------------- sağ: sepet ve ödeme
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setFixedWidth(392)
        self.head = label("Sepet", "h2")
        self.b_hold = button("Beklet", "pause", self.hold, "quiet", "Sepeti sakla, sıradaki müşteriye geç", size=16)
        self.b_held = button("", None, self.show_held, "quiet", "Bekleyen sepetler")
        self.b_clear = button("", "trash", self.on_clear, "quiet", "Sepeti boşalt", size=17)
        self.rows = vbox(spacing=0)
        self.rows_box = scroll(holder(vbox(self.rows, None)))
        self.empty = empty_state("cart", "Sepet boş", "Soldan bir ürünün resmine tıklayın ya da barkodunu okutun.")
        self.save_line = label("", "ok")
        self.total = label(tl(0), "total")
        self.pay = Segmented([("nakit", "Nakit", "cash"), ("kart", "Kart", "card"), ("veresiye", "Veresiye", "book")])
        self.pay.changed.connect(lambda _: self._pay_changed())
        # nakit: alınan para ve para üstü
        self.cash = QDoubleSpinBox()
        self.cash.setRange(0, 1_000_000)
        self.cash.setDecimals(2)
        self.cash.setSuffix(" ₺")
        self.cash.setSpecialValueText("Alınan para")
        self.cash.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.cash.valueChanged.connect(self._change)
        self.change = label("", "strong")
        self.cash_box = holder(vbox(hbox(*[button(f"{v} ₺", on=lambda v=v: self.cash.setValue(v), kind="chip") for v in (50, 100, 200, 500)], None, spacing=5),
                                    hbox((self.cash, 1), self.change, spacing=10), spacing=7))
        # veresiye: müşteri
        self.customer = customer_box(self._customer_info)
        self.cust_info = label("", "small")
        self.cust_box = holder(vbox(self.customer, self.cust_info, spacing=5))
        self.cust_box.hide()
        self.b_pay = button("Ödemeyi al", None, self.on_complete, "pay", "F9")
        foot = vbox(line(), hbox(vbox(label("Toplam", "muted"), self.save_line, spacing=0), None, self.total), self.pay, self.cash_box, self.cust_box, self.b_pay,
                    spacing=10, margins=(18, 0, 18, 16))
        self.panel.setLayout(vbox(hbox(self.head, None, self.b_held, self.b_hold, self.b_clear, spacing=2, margins=(18, 12, 10, 0)),
                                  (holder(vbox(self.rows_box, self.empty, margins=(12, 0, 12, 0))), 1), foot, spacing=6))
        self.setLayout(hbox((left, 1), self.panel, spacing=0))
        self.refresh()
        self.render()

    # ---------------------------------------------------- raf
    def refresh(self):
        db = self.ctx.db
        self.products = {p["id"]: p for p in sorted(products.search(db), key=lambda p: fold(p["name"]))}
        self.offers = expiry.current_offers(db)
        for pid in list(self.tiles):
            if pid not in self.products:
                self.tiles.pop(pid).deleteLater()
        for pid, p in self.products.items():
            if pid in self.tiles:
                self.tiles[pid].update_product(p, self.offers.get(pid))
            else:
                t = self.tiles[pid] = ProductTile(p, self.offers.get(pid))
                t.clicked.connect(lambda _=False, i=pid: self.add_product(self.products[i]))
        cats = sorted({p["category"] or "Diğer" for p in self.products.values()}, key=lambda c: (c != "Manav", fold(c)))
        clear(self.chips)
        opts = [(None, "Tümü")] + ([("@offer", "İndirimde")] if self.offers else []) + [(c, c) for c in cats]
        if self.category not in [o[0] for o in opts]:
            self.category = None
        self.cat_seg = Segmented(opts, "chip")
        self.cat_seg.set(self.category, emit=False)
        self.cat_seg.changed.connect(self._category)
        self.chips.addWidget(self.cat_seg)
        fill_customers(self.customer, customers.all_names(db))
        self._customer_info()
        self.filter()
        self.cart.reprice(db)
        self.render()

    def _category(self, c):
        self.category = c
        self.filter()

    def filter(self, *_):
        q = self.scan.text().strip()
        words = [] if q.isdigit() else fold(q).split()
        shown = [self.tiles[i] for i, p in self.products.items()
                 if all(w in fold(p["name"]) for w in words) and
                 (words or self.category is None or (self.category == "@offer" and i in self.offers) or (p["category"] or "Diğer") == self.category)]
        self.grid.set_items(shown)
        self.none.setVisible(not shown)
        self.shelf.verticalScrollBar().setValue(0)

    def on_show(self):
        self.scan.setFocus()

    def on_scan(self):
        code = self.scan.text().strip()
        if not code:
            return
        if code.isdigit():
            self.scan.clear()
            p = products.get_by_barcode(self.ctx.db, code)
            if p is None:
                toast(self, f"Bu barkodla kayıtlı ürün yok: {code}" if products.is_valid_barcode(code) else
                      f"Geçersiz barkod: {code}. Rakamlar eksik ya da yanlış okunmuş olabilir.", "err")
                return
            self.add_product(p, source="barkod")
        elif len(self.grid.items) == 1:
            p = self.grid.items[0].p
            self.scan.clear()
            self.add_product(p)
        else:
            toast(self, "Birden fazla ürün uyuyor. Resmine tıklayarak seçin." if self.grid.items else "Bu adla ürün yok.", "" if self.grid.items else "err")

    def on_demo(self):
        dlg = DemoBarcodes(self.ctx.db, self)
        if dlg.exec() and dlg.code:
            self.scan.setText(dlg.code)
            self.on_scan()
        self.scan.setFocus()

    # ---------------------------------------------------- sepet
    def add_product(self, product, qty=None, source="manuel") -> bool:
        if product["unit"] == "kg" and qty is None:
            dlg = WeightDialog(self, product)
            if not dlg.exec():
                return False
            qty = dlg.step.value()
        have = sum(i.qty for i in self.cart.items if i.product_id == product["id"])
        free = product["stock_qty"] - expiry.expired_qty(self.ctx.db, product["id"])
        if have + (qty or 1) > free + 1e-9:
            toast(self, f"{product['name']}: satılabilir stok {qty_str(max(0, free), product['unit'])}.", "err")
            return False
        try:
            self.cart.add(product, qty or 1.0, source)
        except sales.SaleError as e:
            error(self, str(e))
            return False
        self._changed()
        QTimer.singleShot(0, lambda: self.rows_box.verticalScrollBar().setValue(self.rows_box.verticalScrollBar().maximum()))
        return True

    def set_qty(self, index: int, qty: float):
        it = self.cart.items[index]
        others = sum(i.qty for k, i in enumerate(self.cart.items) if i.product_id == it.product_id and k != index)
        p = products.get(self.ctx.db, it.product_id)
        free = p["stock_qty"] - expiry.expired_qty(self.ctx.db, it.product_id) - others
        if qty > free + 1e-9:
            toast(self, f"{it.name}: satılabilir stok {qty_str(max(0, free), it.unit)}.", "err")
            qty = free if it.unit == "kg" else float(int(free))
        it.qty = round(max(qty, 0.01 if it.unit == "kg" else 1), 3)
        QTimer.singleShot(0, self._changed)

    def remove(self, index: int):
        self.cart.remove(index)
        QTimer.singleShot(0, self._changed)

    def on_clear(self):
        if self.cart.items and confirm(self, "Sepet boşaltılsın mı?", f"{len(self.cart.items)} kalem sepetten çıkarılacak.", "Boşalt"):
            self.cart = sales.Cart()
            self._changed()

    def _changed(self):
        self.cart.reprice(self.ctx.db)
        self.render()

    def render(self):
        clear(self.rows)
        for i, it in enumerate(self.cart.items):
            self.rows.addWidget(CartRow(self, i, it, self.products.get(it.product_id) or products.get(self.ctx.db, it.product_id)))
        full = bool(self.cart.items)
        self.rows_box.setVisible(full)
        self.empty.setVisible(not full)
        self.head.setText(f"Sepet ({len(self.cart.items)})" if full else "Sepet")
        self.total.setText(tl(self.cart.total))
        self.save_line.setText(f"{tl(self.cart.discount)} indirim" if self.cart.discount else "")
        self.b_pay.setEnabled(full)
        self.b_pay.setText(f"Ödemeyi al   {tl(self.cart.total)}" if full else "Ödemeyi al")
        for b in (self.b_hold, self.b_clear):
            b.setVisible(full)
        self.b_held.setVisible(bool(self.held))
        self.b_held.setText(f"Bekleyen ({len(self.held)})")
        qty = {}
        for it in self.cart.items:
            qty[it.product_id] = qty.get(it.product_id, 0) + it.qty
        for pid, t in self.tiles.items():
            t.set_in_cart(qty.get(pid, 0))
        self._change()

    # ---------------------------------------------------- bekletme
    def hold(self):
        if self.cart.items:
            self.held.append((datetime.now().strftime("%H:%M"), self.cart))
            self.cart = sales.Cart()
            self.render()
            toast(self, "Sepet bekletildi. “Bekleyen” düğmesinden geri çağırabilirsiniz.")

    def show_held(self):
        m = QMenu(self)
        for i, (t, c) in enumerate(self.held):
            m.addAction(f"{t}   {len(c.items)} kalem   {tl(c.total)}", lambda i=i: self.resume(i))
        m.exec(self.b_held.mapToGlobal(self.b_held.rect().bottomLeft()))

    def resume(self, i: int):
        _, cart = self.held.pop(i)
        if self.cart.items:
            self.held.append((datetime.now().strftime("%H:%M"), self.cart))
        self.cart = cart
        self._changed()

    # ---------------------------------------------------- ödeme
    def _pay_changed(self):
        self.cash_box.setVisible(self.pay.value == "nakit")
        self.cust_box.setVisible(self.pay.value == "veresiye")
        if self.pay.value == "veresiye":
            self.customer.setFocus()

    def _change(self, *_):
        c, t = self.cash.value(), self.cart.total
        self.change.setText("" if not c or not t else f"Para üstü {tl(c - t)}" if c >= t else f"{tl(t - c)} eksik")
        self.change.setObjectName("strong" if c >= t else "bad")
        self.change.style().polish(self.change)
        self.change.setVisible(bool(self.change.text()))

    def _customer_info(self, *_):
        cid = chosen(self.customer)
        if cid is None:
            self.cust_info.setText("Listeden bir müşteri seçin." if self.customer.currentText().strip() else "")
            return
        r = self.ctx.db.one("SELECT balance, credit_limit FROM customer_balances WHERE id = ?", (cid,))
        left = f", kalan limit {tl(max(0, r['credit_limit'] - r['balance']))}" if r["credit_limit"] else ""
        self.cust_info.setText(f"Borcu {tl(r['balance'])}{left}")

    def on_complete(self, receipt: bool = True):
        if not self.cart.items:
            toast(self, "Sepet boş. Önce ürün ekleyin.", "err")
            return None
        kind = self.pay.value
        cid = chosen(self.customer) if kind == "veresiye" else None
        if kind == "veresiye" and cid is None:
            toast(self, "Veresiye satış için listeden müşteri seçin.", "err")
            self.customer.setFocus()
            return None
        cash = self.cash.value() if kind == "nakit" else 0
        if cash and cash < self.cart.total - 0.005:
            toast(self, f"Alınan para {tl(self.cart.total - cash)} eksik.", "err")
            self.cash.setFocus()
            return None
        try:
            sid = sales.complete_sale(self.ctx.db, self.ctx.user, self.cart, kind, cid)
        except Exception as e:  # noqa: BLE001 - SaleError / AuthError kullanıcıya gösterilir
            self.render()
            error(self, str(e))
            return None
        self.cart = sales.Cart()
        self.cash.setValue(0)
        self.pay.set("nakit")
        self.customer.setCurrentIndex(-1)
        self.customer.setEditText("")
        self.refresh()
        self.ctx.window.data_changed("sales")
        if receipt:
            from .receipt import ReceiptDialog
            ReceiptDialog(self, self.ctx.db, sid, cash).exec()
        self.scan.setFocus()
        return sid

    def on_theme(self):
        for t in self.tiles.values():
            t.update()
