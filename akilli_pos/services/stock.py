"""Stok girişi, sayım düzeltmesi ve raporlama sorguları."""
from __future__ import annotations

from datetime import date

import pandas as pd

from ..db import Database
from .auth import User, require


class StockError(Exception):
    pass


def receive(db: Database, user: User | None, product_id: int, qty: float, note: str = "", expiry: str | None = None) -> None:
    """Mal kabul (alış) ile stok artırır. expiry (YYYY-AA-GG) verilirse miktar bir SKT partisi olarak da kaydedilir."""
    require(user, "urun_duzenle")
    if qty <= 0:
        raise StockError("Giriş miktarı sıfırdan büyük olmalıdır.")
    if expiry is not None:
        try:
            expiry = date.fromisoformat(expiry).isoformat()
        except ValueError as e:
            raise StockError("Son kullanma tarihi geçersiz.") from e
    with db.transaction() as conn:
        conn.execute("UPDATE products SET stock_qty = stock_qty + ? WHERE id = ?", (qty, product_id))
        conn.execute("INSERT INTO stock_movements(product_id, qty_change, type) VALUES (?, ?, 'alis')",
                     (product_id, qty))
        if expiry is not None:
            conn.execute("INSERT INTO batches(product_id, qty, expiry_date) VALUES (?, ?, ?)", (product_id, qty, expiry))
    db.audit(user.id if user else None, "stok_giris", f"urun={product_id} miktar={qty} {note}")


def adjust(db: Database, user: User | None, product_id: int, counted_qty: float) -> float:
    """Sayım sonucu stok düzeltmesi; farkı döndürür."""
    require(user, "urun_duzenle")
    if counted_qty < 0:
        raise StockError("Sayım miktarı negatif olamaz.")
    with db.transaction() as conn:
        cur = conn.execute("SELECT stock_qty FROM products WHERE id = ?", (product_id,)).fetchone()
        if cur is None:
            raise StockError("Ürün bulunamadı.")
        diff = counted_qty - cur["stock_qty"]
        conn.execute("UPDATE products SET stock_qty = ? WHERE id = ?", (counted_qty, product_id))
        conn.execute("INSERT INTO stock_movements(product_id, qty_change, type) VALUES (?, ?, 'duzeltme')",
                     (product_id, diff))
        # partiler toplamı stoğu geçemez: eksik çıkan miktar tarihi en yakın partilerden düşülür
        extra = conn.execute("SELECT COALESCE(SUM(qty), 0) FROM batches WHERE product_id = ?", (product_id,)).fetchone()[0] - counted_qty
        for lot in conn.execute("SELECT id, qty FROM batches WHERE product_id = ? AND qty > 0 ORDER BY expiry_date, id",
                                (product_id,)).fetchall():
            if extra <= 1e-9:
                break
            cut = min(extra, lot["qty"])
            conn.execute("UPDATE batches SET qty = ROUND(qty - ?, 3) WHERE id = ?", (cut, lot["id"]))
            extra -= cut
    return diff


def low_stock(db: Database):
    return db.query(
        "SELECT * FROM products WHERE is_active = 1 AND stock_qty <= min_stock ORDER BY stock_qty - min_stock"
    )


def check_consistency(db: Database) -> list[str]:
    """Stok miktarının hareket tablosuyla tutarlılığını denetler (bütünlük testi).

    Her ürün için: başlangıç stoğu + Σ(hareketler) == mevcut stok olmalıdır. Başlangıç
    stoğu 'alis' tipinde ilk hareket olarak kaydedildiğinden Σ(hareket) == stok beklenir.
    """
    rows = db.query(
        """SELECT p.id, p.name, p.stock_qty, COALESCE(SUM(m.qty_change), 0) AS mv
           FROM products p LEFT JOIN stock_movements m ON m.product_id = p.id
           GROUP BY p.id"""
    )
    return [f"{r['name']}: stok={r['stock_qty']:.3f} hareket={r['mv']:.3f}"
            for r in rows if abs(r["stock_qty"] - r["mv"]) > 1e-6]


def daily_sales(db: Database, product_id: int | None = None) -> pd.DataFrame:
    """Ürün bazında günlük satış miktarı (tahmin modülünün girdisi)."""
    sql = """SELECT date(s.created_at) AS day, si.product_id, SUM(si.qty) AS qty, SUM(si.line_total) AS revenue
             FROM sale_items si JOIN sales s ON s.id = si.sale_id"""
    params: tuple = ()
    if product_id is not None:
        sql += " WHERE si.product_id = ?"
        params = (product_id,)
    sql += " GROUP BY day, si.product_id ORDER BY day"
    df = pd.read_sql_query(sql, db.conn, params=params)
    if not df.empty:
        df["day"] = pd.to_datetime(df["day"])
    return df


def revenue_by_day(db: Database, days: int = 30) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT date(created_at) AS day, SUM(total) AS ciro, COUNT(*) AS fis
           FROM sales WHERE date(created_at) >= date((SELECT MAX(created_at) FROM sales), ?)
           GROUP BY day ORDER BY day""",
        db.conn, params=(f"-{days} day",),
    )


def top_products(db: Database, days: int = 30, limit: int = 10) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT p.name, SUM(si.qty) AS miktar, SUM(si.line_total) AS ciro
           FROM sale_items si JOIN sales s ON s.id = si.sale_id JOIN products p ON p.id = si.product_id
           WHERE date(s.created_at) >= date((SELECT MAX(created_at) FROM sales), ?)
           GROUP BY p.id ORDER BY ciro DESC LIMIT ?""",
        db.conn, params=(f"-{days} day", limit),
    )
