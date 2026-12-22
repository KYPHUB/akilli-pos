"""Kullanıcı kimlik doğrulama ve yetkilendirme.

Parolalar PBKDF2-HMAC-SHA256 (200.000 tur) ve kullanıcıya özgü 16 baytlık tuz
ile saklanır. Art arda 5 hatalı girişte hesap 10 dakika kilitlenir.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..config import LOCK_MINUTES, MAX_FAILED_LOGINS, PBKDF2_ITERATIONS
from ..db import Database

ROLES = ("yonetici", "kasiyer")

# Rol bazlı yetki tablosu
PERMISSIONS = {
    "yonetici": {"satis", "urun_duzenle", "fiyat_degistir", "cari", "stok", "rapor", "kullanici"},
    "kasiyer": {"satis", "cari", "stok_goruntule"},
}


class AuthError(Exception):
    pass


@dataclass
class User:
    id: int
    username: str
    full_name: str
    role: str

    def can(self, permission: str) -> bool:
        return permission in PERMISSIONS.get(self.role, set())


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return digest.hex(), salt


def validate_password_policy(password: str) -> None:
    if len(password) < 8:
        raise AuthError("Parola en az 8 karakter olmalıdır.")
    if not any(c.isdigit() for c in password) or not any(c.isalpha() for c in password):
        raise AuthError("Parola en az bir harf ve bir rakam içermelidir.")


def create_user(db: Database, username: str, full_name: str, password: str, role: str) -> int:
    if role not in ROLES:
        raise AuthError("Geçersiz rol.")
    username = username.strip().lower()
    if not username.isalnum():
        raise AuthError("Kullanıcı adı yalnızca harf ve rakamdan oluşmalıdır.")
    validate_password_policy(password)
    pw_hash, salt = hash_password(password)
    return db.execute(
        "INSERT INTO users(username, full_name, password_hash, salt, role) VALUES (?, ?, ?, ?, ?)",
        (username, full_name.strip(), pw_hash, salt, role),
    )


def login(db: Database, username: str, password: str, now: datetime | None = None) -> User:
    now = now or datetime.now()
    row = db.one("SELECT * FROM users WHERE username = ?", (username.strip().lower(),))
    if row is None:
        # Kullanıcı var/yok bilgisini sızdırmamak için aynı mesaj
        hash_password(password)  # zamanlama farkını azalt
        raise AuthError("Kullanıcı adı veya parola hatalı.")
    if row["locked_until"] and datetime.fromisoformat(row["locked_until"]) > now:
        raise AuthError("Hesap geçici olarak kilitlendi. Lütfen daha sonra tekrar deneyin.")
    candidate, _ = hash_password(password, row["salt"])
    if not hmac.compare_digest(candidate, row["password_hash"]):
        failed = row["failed_logins"] + 1
        locked = (now + timedelta(minutes=LOCK_MINUTES)).isoformat() if failed >= MAX_FAILED_LOGINS else None
        db.execute(
            "UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?",
            (0 if locked else failed, locked, row["id"]),
        )
        db.audit(row["id"], "giris_hatali", f"deneme={failed}")
        raise AuthError("Kullanıcı adı veya parola hatalı.")
    db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", (row["id"],))
    db.audit(row["id"], "giris", "")
    return User(row["id"], row["username"], row["full_name"], row["role"])


def change_password(db: Database, user: User, old: str, new: str) -> None:
    row = db.one("SELECT password_hash, salt FROM users WHERE id = ?", (user.id,))
    if not hmac.compare_digest(hash_password(old, row["salt"])[0], row["password_hash"]):
        db.audit(user.id, "parola_hatali", "")
        raise AuthError("Şimdiki parola hatalı.")
    validate_password_policy(new)
    pw_hash, salt = hash_password(new)
    db.execute("UPDATE users SET password_hash = ?, salt = ? WHERE id = ?", (pw_hash, salt, user.id))
    db.audit(user.id, "parola_degisti", "")


def require(user: User | None, permission: str) -> None:
    if user is None or not user.can(permission):
        raise AuthError("Bu işlem için yetkiniz bulunmuyor.")
