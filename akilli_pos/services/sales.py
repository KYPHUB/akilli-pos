"""Satış (sepet) işlemleri.

Bir satış tek bir veritabanı işleminde (transaction) kaydedilir: satış başlığı,
satış kalemleri, stok düşümü, stok hareketi ve veresiye ise cari borç kaydı.
Herhangi bir adım başarısız olursa hiçbir kayıt yazılmaz.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ..db import Database
from . import customers as cust
from . import expiry
from .auth import User, require


class SaleError(Exception):
    pass


@dataclass
class CartItem:
    product_id: int
    name: str
    unit: str
    unit_price: float
    qty: float
    source: str = "manuel"
    discount: float = 0.0          # SKT indirimi (₺)
    parts: list = field(default_factory=list)   # indirimli parçalar: (miktar, oran, kalan gün)

    @property
    def gross(self) -> float:
        return round(self.unit_price * self.qty, 2)

    @property
    def line_total(self) -> float:
        return round(self.gross - self.discount, 2)


@dataclass
class Cart:
    items: list[CartItem] = field(default_factory=list)
    priced: bool = False           # fiyatı kullanıcıya gösterilmiş sepet

    def add(self, product, qty: float = 1.0, source: str = "manuel") -> CartItem:
        if qty <= 0:
            raise SaleError("Miktar sıfırdan büyük olmalıdır.")
        if product["unit"] == "adet" and abs(qty - round(qty)) > 1e-9:
            raise SaleError("Adetle satılan ürünlerde miktar tam sayı olmalıdır.")
        for it in self.items:
            if it.product_id == product["id"] and it.source == source:
                it.qty = round(it.qty + qty, 3)
                return it
        item = CartItem(product["id"], product["name"], product["unit"], float(product["sale_price"]), qty, source)
        self.items.append(item)
        return item

    def remove(self, index: int) -> None:
        del self.items[index]

    def clear(self) -> None:
        self.items.clear()

    @property
    def total(self) -> float:
        return round(sum(i.line_total for i in self.items), 2)

    @property
    def discount(self) -> float:
        return round(sum(i.discount for i in self.items), 2)

    def reprice(self, db: Database, today: date | None = None) -> None:
        """Son kullanma tarihi yaklaşan partilere göre satır indirimlerini hesaplar."""
        used: dict[int, float] = {}
        for it in self.items:
            skip = used.get(it.product_id, 0.0)
            parts = expiry.allocate(db, it.product_id, it.qty, today, skip=skip)
            used[it.product_id] = skip + it.qty
            it.parts = [(p.qty, p.rate, p.days) for p in parts if p.rate]
            it.discount = round(sum(it.unit_price * p.qty * p.rate / 100 for p in parts), 2)
        self.priced = True


def complete_sale(db: Database, user: User | None, cart: Cart, payment_type: str,
                  customer_id: int | None = None, allow_negative_stock: bool = False,
                  created_at: str | None = None) -> int:
    require(user, "satis")
    if not cart.items:
        raise SaleError("Sepet boş.")
    if payment_type not in ("nakit", "kart", "veresiye"):
        raise SaleError("Geçersiz ödeme tipi.")
    if payment_type == "veresiye" and customer_id is None:
        raise SaleError("Veresiye satış için müşteri seçilmelidir.")
    shown = cart.total if cart.priced else None
    cart.reprice(db)
    if shown is not None and abs(shown - cart.total) > 0.005:
        raise SaleError("İndirimler az önce değişti. Yeni tutarı kontrol edip tekrar onaylayın.")

    with db.transaction() as conn:
        for it in cart.items:
            row = conn.execute("SELECT stock_qty, name FROM products WHERE id = ?", (it.product_id,)).fetchone()
            if row is None:
                raise SaleError(f"Ürün bulunamadı: {it.name}")
            if not allow_negative_stock and row["stock_qty"] < it.qty - 1e-9:
                raise SaleError(f"Yetersiz stok: {row['name']} (mevcut {row['stock_qty']:g})")
            expired = expiry.expired_qty(db, it.product_id)
            need = sum(i.qty for i in cart.items if i.product_id == it.product_id)
            if not allow_negative_stock and expired and row["stock_qty"] - expired < need - 1e-9:
                raise SaleError(f"{row['name']}: {expired:g} {it.unit} ürünün son kullanma tarihi geçmiş, satılamaz "
                                f"(satılabilir {max(0, row['stock_qty'] - expired):g}).")
        if payment_type == "veresiye":
            lim = conn.execute(
                "SELECT credit_limit, balance FROM customer_balances WHERE id = ?", (customer_id,)
            ).fetchone()
            if lim is None:
                raise SaleError("Müşteri bulunamadı.")
            if lim["credit_limit"] > 0 and lim["balance"] + cart.total > lim["credit_limit"] + 1e-9:
                raise SaleError("Müşterinin veresiye limiti aşılıyor.")
        sale_id = conn.execute(
            """INSERT INTO sales(user_id, customer_id, payment_type, total, created_at)
               VALUES (?, ?, ?, ?, COALESCE(?, datetime('now', 'localtime')))""",
            (user.id if user else None, customer_id, payment_type, cart.total, created_at),
        ).lastrowid
        for it in cart.items:
            conn.execute(
                """INSERT INTO sale_items(sale_id, product_id, qty, unit_price, line_total, source, discount)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (sale_id, it.product_id, it.qty, it.unit_price, it.line_total, it.source, it.discount),
            )
            expiry.consume(db, conn, it.product_id, it.qty)
            conn.execute("UPDATE products SET stock_qty = stock_qty - ? WHERE id = ?", (it.qty, it.product_id))
            conn.execute(
                """INSERT INTO stock_movements(product_id, qty_change, type, ref_id, created_at)
                   VALUES (?, ?, 'satis', ?, COALESCE(?, datetime('now', 'localtime')))""",
                (it.product_id, -it.qty, sale_id, created_at),
            )
        if payment_type == "veresiye":
            cust.add_movement(db, user, customer_id, "borc", cart.total,
                              f"Satış #{sale_id}", source="satis", sale_id=sale_id, conn=conn)
    return sale_id


def sale_detail(db: Database, sale_id: int):
    head = db.one("SELECT * FROM sales WHERE id = ?", (sale_id,))
    items = db.query(
        """SELECT si.*, p.name FROM sale_items si JOIN products p ON p.id = si.product_id
           WHERE si.sale_id = ?""", (sale_id,))
    return head, items
