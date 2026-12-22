"""Son kullanma tarihi (SKT) takibi ve kademeli dinamik indirim.

Stok girişinde tarih verilen ürünler parti (batch) olarak tutulur. Satışta tarihi en yakın parti önce düşülür
(FEFO: first expired, first out). SKT yaklaştıkça ayarlardaki kademeye göre indirim uygulanır, tarihi geçen parti
satılamaz ve fireye ayrılır.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ..db import Database
from . import settings
from .auth import User, require


class ExpiryError(Exception):
    pass


@dataclass
class Part:
    batch_id: int | None      # None: tarihi girilmemiş stok
    qty: float
    rate: float               # % indirim
    days: int | None          # SKT'ye kalan gün


def rules(db: Database) -> list[tuple[int, float]]:
    """Kalan güne göre küçükten büyüğe [(gün, % indirim)]."""
    return sorted((int(d), float(r)) for d, r in settings.get(db, "expiry_rules"))


def set_rules(db: Database, user: User | None, new: list[tuple[int, float]]) -> None:
    require(user, "fiyat_degistir")
    new = sorted((int(d), float(r)) for d, r in new)
    if any(d < 0 or not 0 <= r <= 90 for d, r in new):
        raise ExpiryError("Gün negatif olamaz, indirim %0 ile %90 arasında olmalıdır.")
    if len({d for d, _ in new}) != len(new):
        raise ExpiryError("Aynı gün sayısı için iki ayrı kademe olamaz.")
    if any(a[1] < b[1] for a, b in zip(new, new[1:])):
        raise ExpiryError("Tarihe daha az kalan üründe indirim daha düşük olamaz.")
    settings.put(db, "expiry_rules", [list(r) for r in new])
    db.audit(user.id, "indirim_kurali", str(new))


def rate_for(days: int, table: list[tuple[int, float]]) -> float:
    """Kalan güne uyan en yüksek indirim. table: rules() çıktısı."""
    for limit, rate in table:
        if days <= limit:
            return rate
    return 0.0


def _table(db: Database) -> list[tuple[int, float]]:
    return rules(db) if settings.get(db, "expiry_enabled") else []


def allocate(db: Database, product_id: int, qty: float, today: date | None = None, skip: float = 0.0) -> list[Part]:
    """qty miktarın hangi partilerden karşılanacağını ve her parçanın indirimini verir. Stok değiştirmez.

    skip: aynı sepette bu ürünün önceki satırlarının kullandığı miktar.
    """
    today = today or date.today()
    table, out = _table(db), []
    for b in db.query("SELECT id, qty, expiry_date FROM batches WHERE product_id = ? AND qty > 0 ORDER BY expiry_date, id",
                      (product_id,)):
        days = (date.fromisoformat(b["expiry_date"]) - today).days
        if days < 0:
            continue
        free = b["qty"] - skip
        skip = max(0.0, skip - b["qty"])
        if free <= 1e-9:
            continue
        take = min(free, qty)
        out.append(Part(b["id"], round(take, 3), rate_for(days, table), days))
        qty = round(qty - take, 3)
        if qty <= 1e-9:
            return out
    out.append(Part(None, qty, 0.0, None))
    return out


def consume(db: Database, conn, product_id: int, qty: float) -> None:
    """Satılan miktarı partilerden düşer (satış işleminin içinde çağrılır)."""
    for p in allocate(db, product_id, qty):
        if p.batch_id is not None:
            conn.execute("UPDATE batches SET qty = MAX(0, ROUND(qty - ?, 3)) WHERE id = ?", (p.qty, p.batch_id))


def expired_qty(db: Database, product_id: int, today: date | None = None) -> float:
    return float(db.scalar("SELECT COALESCE(SUM(qty), 0) FROM batches WHERE product_id = ? AND expiry_date < ?",
                           (product_id, (today or date.today()).isoformat())))


def current_offers(db: Database, today: date | None = None) -> dict[int, tuple[float, int]]:
    """Şu an indirimde olan ürünler: ürün -> (% indirim, SKT'ye kalan gün)."""
    today = today or date.today()
    table, out = _table(db), {}
    for r in db.query("SELECT product_id, MIN(expiry_date) AS d FROM batches WHERE qty > 0 AND expiry_date >= ? GROUP BY product_id",
                      (today.isoformat(),)):
        days = (date.fromisoformat(r["d"]) - today).days
        rate = rate_for(days, table)
        if rate:
            out[r["product_id"]] = (rate, days)
    return out


def list_batches(db: Database, today: date | None = None, within: int | None = None) -> list[dict]:
    """Stoktaki partiler, tarihi en yakın olan önce. within verilirse yalnızca o kadar gün içinde bitecekler (geçmişler dahil)."""
    today = today or date.today()
    table, out = _table(db), []
    for r in db.query("""SELECT b.id, b.product_id, b.qty, b.expiry_date, p.name, p.unit, p.sale_price, p.purchase_price
                         FROM batches b JOIN products p ON p.id = b.product_id
                         WHERE b.qty > 0 AND p.is_active = 1 ORDER BY b.expiry_date, p.name"""):
        days = (date.fromisoformat(r["expiry_date"]) - today).days
        if within is not None and days > within:
            continue
        rate = rate_for(days, table) if days >= 0 else 0.0
        out.append({**dict(r), "days": days, "rate": rate, "price": round(r["sale_price"] * (1 - rate / 100), 2)})
    return out


def write_off(db: Database, user: User | None, batch_id: int) -> float:
    """Partinin kalanını fireye ayırır: stoktan düşer, hareketi kaydeder. Düşülen miktarı döndürür."""
    require(user, "urun_duzenle")
    with db.transaction() as conn:
        b = conn.execute("SELECT product_id, qty FROM batches WHERE id = ?", (batch_id,)).fetchone()
        if b is None or b["qty"] <= 0:
            raise ExpiryError("Parti bulunamadı veya boş.")
        conn.execute("UPDATE batches SET qty = 0 WHERE id = ?", (batch_id,))
        conn.execute("UPDATE products SET stock_qty = ROUND(stock_qty - ?, 3) WHERE id = ?", (b["qty"], b["product_id"]))
        conn.execute("INSERT INTO stock_movements(product_id, qty_change, type, ref_id) VALUES (?, ?, 'duzeltme', ?)",
                     (b["product_id"], -b["qty"], batch_id))
    db.audit(user.id, "fire", f"parti={batch_id} urun={b['product_id']} miktar={b['qty']:g}")
    return b["qty"]


# ürün -> [(bugünden kaç gün sonra, stoğun oranı)]; yalnızca demo verisi için
DEMO_LOTS = {
    "Süt 1 L": [(1, .06), (3, .12), (9, .5)], "Yoğurt 1 kg": [(2, .08), (12, .6)], "Beyaz Peynir 500 g": [(6, .2), (40, .6)],
    "Ayran 300 ml": [(3, .15), (14, .6)], "Ekmek 250 g": [(0, .03), (1, .3)], "Yumurta 10'lu": [(5, .15), (18, .6)],
    "Sütlü Çikolata 80 g": [(-2, .04), (90, .7)], "Meyve Suyu 1 L": [(7, .2), (120, .6)], "Bisküvi 300 g": [(60, .8)],
    "Dondurma Kornet": [(45, .9)], "Muz": [(1, .15), (4, .5)], "Brokoli": [(2, .25), (5, .5)], "Kola 1 L": [(150, .9)],
}


def demo_batches(db: Database, today: date | None = None) -> int:
    """Demo ürünlerine bugüne göre örnek SKT partileri yazar (varsa eskileri silinir). Yazılan parti sayısını döndürür."""
    today, n = today or date.today(), 0
    with db.transaction() as conn:
        for name, lots in DEMO_LOTS.items():
            p = conn.execute("SELECT id, unit, stock_qty FROM products WHERE name = ? AND is_active = 1", (name,)).fetchone()
            if p is None or p["stock_qty"] <= 0:
                continue
            conn.execute("DELETE FROM batches WHERE product_id = ?", (p["id"],))
            left = p["stock_qty"]
            for days, share in lots:
                q = min(left, round(p["stock_qty"] * share, 1) if p["unit"] == "kg" else float(max(1, round(p["stock_qty"] * share))))
                if q > 0:
                    conn.execute("INSERT INTO batches(product_id, qty, expiry_date) VALUES (?, ?, ?)",
                                 (p["id"], q, (today + timedelta(days=days)).isoformat()))
                    left, n = left - q, n + 1
    return n
