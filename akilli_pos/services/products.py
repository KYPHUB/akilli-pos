"""Ürün yönetimi ve barkod doğrulama (GS1 EAN-13 / EAN-8)."""
from __future__ import annotations

from ..db import Database
from .auth import User, require


class ProductError(Exception):
    pass


def gs1_check_digit(digits: str) -> int:
    """GS1 kontrol basamağını hesaplar (EAN-8/EAN-13/UPC-A için ortak algoritma).

    Sağdan başlayarak tek konumdaki basamaklar 3, çift konumdakiler 1 ile çarpılır.
    """
    total = 0
    for i, ch in enumerate(reversed(digits)):
        total += int(ch) * (3 if i % 2 == 0 else 1)
    return (10 - total % 10) % 10


def is_valid_barcode(code: str) -> bool:
    code = code.strip()
    if not code.isdigit() or len(code) not in (8, 12, 13):
        return False
    return gs1_check_digit(code[:-1]) == int(code[-1])


def make_ean13(body12: str) -> str:
    return body12 + str(gs1_check_digit(body12))


def get_by_barcode(db: Database, barcode: str):
    return db.one("SELECT * FROM products WHERE barcode = ? AND is_active = 1", (barcode.strip(),))


def get_by_vision_label(db: Database, label: str):
    return db.one("SELECT * FROM products WHERE vision_label = ? AND is_active = 1", (label,))


def get(db: Database, product_id: int):
    return db.one("SELECT * FROM products WHERE id = ?", (product_id,))


def search(db: Database, text: str = "", limit: int = 500):
    like = f"%{text.strip()}%"
    return db.query(
        """SELECT p.*, c.name AS category FROM products p
           LEFT JOIN categories c ON c.id = p.category_id
           WHERE p.is_active = 1 AND (p.name LIKE ? OR IFNULL(p.barcode,'') LIKE ?)
           ORDER BY p.name LIMIT ?""",
        (like, like, limit),
    )


def category_id(db: Database, name: str) -> int:
    row = db.one("SELECT id FROM categories WHERE name = ?", (name,))
    if row:
        return row["id"]
    return db.execute("INSERT INTO categories(name) VALUES (?)", (name,))


def save(db: Database, user: User | None, *, name: str, sale_price: float, barcode: str | None = None,
         category: str | None = None, unit: str = "adet", purchase_price: float = 0.0,
         stock_qty: float = 0.0, min_stock: float = 0.0, lead_time_days: int = 3,
         vision_label: str | None = None, product_id: int | None = None,
         image_path: str | None = None) -> int:
    require(user, "urun_duzenle")
    name = name.strip()
    if not name:
        raise ProductError("Ürün adı boş olamaz.")
    if sale_price < 0 or purchase_price < 0:
        raise ProductError("Fiyatlar negatif olamaz.")
    if unit not in ("adet", "kg"):
        raise ProductError("Birim 'adet' veya 'kg' olmalıdır.")
    barcode = (barcode or "").strip() or None
    if barcode and not is_valid_barcode(barcode):
        raise ProductError("Barkod geçersiz (GS1 kontrol basamağı hatalı).")
    if barcode is None and not vision_label and unit == "adet":
        # barkodsuz ürünler kamera ile tanınır ya da elle seçilir; uyarı değil bilgi
        pass
    cat_id = category_id(db, category) if category else None
    params = (barcode, name, cat_id, unit, purchase_price, sale_price, min_stock, lead_time_days, vision_label or None,
              image_path or None)
    if product_id is None:
        pid = db.execute(
            """INSERT INTO products(barcode, name, category_id, unit, purchase_price, sale_price,
                                    min_stock, lead_time_days, vision_label, image_path, stock_qty)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            params + (stock_qty,),
        )
        if stock_qty:
            db.execute("INSERT INTO stock_movements(product_id, qty_change, type) VALUES (?, ?, 'alis')",
                       (pid, stock_qty))
        db.audit(user.id if user else None, "urun_ekle", f"id={pid} ad={name}")
        return pid
    db.execute(
        """UPDATE products SET barcode=?, name=?, category_id=?, unit=?, purchase_price=?, sale_price=?,
                                min_stock=?, lead_time_days=?, vision_label=?, image_path=? WHERE id=?""",
        params + (product_id,),
    )
    db.audit(user.id if user else None, "urun_guncelle", f"id={product_id} fiyat={sale_price}")
    return product_id


def deactivate(db: Database, user: User | None, product_id: int) -> None:
    require(user, "urun_duzenle")
    db.execute("UPDATE products SET is_active = 0 WHERE id = ?", (product_id,))
    db.audit(user.id if user else None, "urun_pasif", f"id={product_id}")
