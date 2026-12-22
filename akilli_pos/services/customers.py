"""Müşteri ve cari hesap (veresiye) işlemleri."""
from __future__ import annotations

from ..db import Database
from .auth import User, require


class AccountError(Exception):
    pass


def add_customer(db: Database, name: str, phone: str = "", address: str = "", credit_limit: float = 0.0) -> int:
    name = " ".join(name.split())
    if len(name) < 2:
        raise AccountError("Müşteri adı en az 2 karakter olmalıdır.")
    if phone and not phone.replace(" ", "").replace("+", "").isdigit():
        raise AccountError("Telefon numarası yalnızca rakam içermelidir.")
    return db.execute(
        "INSERT INTO customers(name, phone, address, credit_limit) VALUES (?, ?, ?, ?)",
        (name, phone.strip(), address.strip(), credit_limit),
    )


def list_with_balance(db: Database, text: str = ""):
    return db.query(
        "SELECT * FROM customer_balances WHERE name LIKE ? ORDER BY name",
        (f"%{text.strip()}%",),
    )


def all_names(db: Database) -> list[tuple[int, str]]:
    return [(r["id"], r["name"]) for r in db.query("SELECT id, name FROM customers ORDER BY name")]


def balance(db: Database, customer_id: int) -> float:
    return float(db.scalar("SELECT balance FROM customer_balances WHERE id = ?", (customer_id,)) or 0.0)


def add_movement(db: Database, user: User | None, customer_id: int, mtype: str, amount: float,
                 description: str = "", source: str = "manuel", sale_id: int | None = None,
                 conn=None) -> int:
    require(user, "cari")
    if mtype not in ("borc", "tahsilat"):
        raise AccountError("Hareket tipi 'borc' veya 'tahsilat' olmalıdır.")
    if amount is None or amount <= 0:
        raise AccountError("Tutar sıfırdan büyük olmalıdır.")
    if amount > 1_000_000:
        raise AccountError("Tutar makul sınırın (1.000.000 TL) üzerinde.")
    c = conn or db.conn
    if c.execute("SELECT 1 FROM customers WHERE id = ?", (customer_id,)).fetchone() is None:
        raise AccountError("Müşteri bulunamadı.")
    cur = c.execute(
        """INSERT INTO account_movements(customer_id, type, amount, description, source, sale_id, user_id)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (customer_id, mtype, round(amount, 2), description, source, sale_id, user.id if user else None),
    )
    if conn is None:
        db.conn.commit()
    return cur.lastrowid


def statement(db: Database, customer_id: int):
    return db.query(
        """SELECT created_at, type, amount, description, source FROM account_movements
           WHERE customer_id = ? ORDER BY created_at DESC, id DESC""",
        (customer_id,),
    )
