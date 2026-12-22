"""Güvenlik / sızma testleri (uygulama katmanı).

 - SQL enjeksiyonu: tüm metin girdisi alan servis fonksiyonlarına saldırı yükleri
 - Kimlik doğrulama: parola özeti, hatalı giriş kilidi, kullanıcı numaralandırma
 - Yetkilendirme: kasiyer rolünün yönetici işlemlerine erişememesi
 - Girdi doğrulama: negatif/aşırı tutarlar, geçersiz tipler
"""
from datetime import datetime, timedelta

import pytest

from akilli_pos.services import auth, customers, products, sales

SQLI = [
    "' OR '1'='1", "admin'--", "'; DROP TABLE products; --", "\" OR \"\"=\"", "1; DELETE FROM users",
    "' UNION SELECT username, password_hash FROM users --", "%' AND 1=1 --", "Robert'); DROP TABLE customers;--",
]


@pytest.mark.parametrize("payload", SQLI)
def test_login_sql_injection(db, payload):
    with pytest.raises(auth.AuthError):
        auth.login(db, payload, payload)
    with pytest.raises(auth.AuthError):
        auth.login(db, "admin", payload)
    assert db.scalar("SELECT COUNT(*) FROM users") == 2


@pytest.mark.parametrize("payload", SQLI)
def test_search_sql_injection(db, catalog, payload):
    rows = products.search(db, payload)
    assert len(rows) == 0  # saldırı yükü tüm kayıtları döndürmemeli
    assert products.get_by_barcode(db, payload) is None
    assert len(customers.list_with_balance(db, payload)) == 0
    assert db.scalar("SELECT COUNT(*) FROM products") == 3


@pytest.mark.parametrize("payload", SQLI)
def test_stored_payload_is_inert(db, admin, cashier, payload):
    cid = customers.add_customer(db, payload)
    customers.add_movement(db, cashier, cid, "borc", 10, description=payload)
    assert db.one("SELECT name FROM customers WHERE id=?", (cid,))["name"] == " ".join(payload.split())
    assert {"users", "products", "customers"} <= {r[0] for r in db.query("SELECT name FROM sqlite_master")}


def test_password_not_stored_in_plaintext(db):
    row = db.one("SELECT password_hash, salt FROM users WHERE username='admin'")
    assert "Admin2026!" not in row["password_hash"] and len(row["password_hash"]) == 64 and len(row["salt"]) == 32


def test_same_password_different_hash(db):
    auth.create_user(db, "kasa2", "K2", "Kasa2026!", "kasiyer")
    h = [r["password_hash"] for r in db.query("SELECT password_hash FROM users WHERE username IN ('kasa1','kasa2')")]
    assert h[0] != h[1]  # tuz sayesinde


def test_account_lockout(db):
    for _ in range(5):
        with pytest.raises(auth.AuthError):
            auth.login(db, "kasa1", "yanlis")
    with pytest.raises(auth.AuthError, match="kilitlendi"):
        auth.login(db, "kasa1", "Kasa2026!")   # doğru parola bile kabul edilmez
    later = datetime.now() + timedelta(minutes=11)
    assert auth.login(db, "kasa1", "Kasa2026!", now=later).username == "kasa1"


def test_no_user_enumeration(db):
    with pytest.raises(auth.AuthError) as e1:
        auth.login(db, "olmayan", "x")
    with pytest.raises(auth.AuthError) as e2:
        auth.login(db, "admin", "x")
    assert str(e1.value) == str(e2.value)


@pytest.mark.parametrize("pw", ["kisa1", "sadeceharf", "12345678"])
def test_password_policy(db, pw):
    with pytest.raises(auth.AuthError):
        auth.create_user(db, "yeni", "Yeni", pw, "kasiyer")


def test_role_escalation_blocked(db):
    with pytest.raises(auth.AuthError):
        auth.create_user(db, "hacker", "H", "Parola123", "superuser")


def test_cashier_permissions(cashier):
    assert cashier.can("satis") and cashier.can("cari")
    assert not cashier.can("urun_duzenle") and not cashier.can("fiyat_degistir") and not cashier.can("rapor")


def test_unauthenticated_sale_blocked(db, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["sut"]), 1)
    with pytest.raises(auth.AuthError):
        sales.complete_sale(db, None, cart, "nakit")


def test_negative_price_rejected(db, admin):
    with pytest.raises(products.ProductError):
        products.save(db, admin, name="X", sale_price=-1)


def test_audit_log_records_events(db, admin):
    products.save(db, admin, name="Denetim", sale_price=5)
    actions = {r["action"] for r in db.query("SELECT action FROM audit_log")}
    assert {"giris", "urun_ekle"} <= actions


def test_change_password(db, cashier):
    with pytest.raises(auth.AuthError):
        auth.change_password(db, cashier, "yanlis", "Yeni2026!")
    with pytest.raises(auth.AuthError):
        auth.change_password(db, cashier, "Kasa2026!", "kisa")
    auth.change_password(db, cashier, "Kasa2026!", "Yeni2026!")
    assert auth.login(db, "kasa1", "Yeni2026!").id == cashier.id
    with pytest.raises(auth.AuthError):
        auth.login(db, "kasa1", "Kasa2026!")
