"""Birim ve entegrasyon testleri: ürün, barkod, satış, stok ve cari hesap."""
import pytest

from akilli_pos.services import auth, customers, products, sales, stock


# --- Barkod (GS1) ----------------------------------------------------------
@pytest.mark.parametrize("code,ok", [
    ("8690504000013", True), ("8690504000014", False), ("4006381333931", True), ("5901234123457", True), ("96385074", True),
    ("036000291452", True), ("4006381333932", False), ("12345", False), ("abcdefghijklm", False), ("", False),
])
def test_barcode_validation(code, ok):
    assert products.is_valid_barcode(code) is ok


def test_make_ean13_produces_valid_code():
    assert products.is_valid_barcode(products.make_ean13("869123456789"))


def test_invalid_barcode_rejected(db, admin):
    with pytest.raises(products.ProductError):
        products.save(db, admin, name="Hatalı", barcode="8690000000000", sale_price=1)


def test_cashier_cannot_edit_products(db, cashier):
    with pytest.raises(auth.AuthError):
        products.save(db, cashier, name="X", sale_price=1)


def test_lookup_by_barcode_and_vision_label(db, catalog):
    p = products.get_by_barcode(db, products.make_ean13("869000000001"))
    assert p["name"] == "Süt 1 L"
    assert products.get_by_vision_label(db, "muz")["id"] == catalog["muz"]


# --- Sepet ----------------------------------------------------------------
def test_cart_merges_same_product(db, catalog):
    cart = sales.Cart()
    p = products.get(db, catalog["sut"])
    cart.add(p, 1, "barkod")
    cart.add(p, 2, "barkod")
    assert len(cart.items) == 1 and cart.items[0].qty == 3
    assert cart.total == 135.0


def test_cart_rejects_fractional_piece_qty(db, catalog):
    with pytest.raises(sales.SaleError):
        sales.Cart().add(products.get(db, catalog["sut"]), 1.5)


def test_cart_kg_product_total(db, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["muz"]), 1.245, "kamera")
    assert cart.total == round(75 * 1.245, 2)


# --- Satış ----------------------------------------------------------------
def test_cash_sale_updates_stock_and_movements(db, cashier, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["sut"]), 2)
    cart.add(products.get(db, catalog["muz"]), 0.75, "kamera")
    sid = sales.complete_sale(db, cashier, cart, "nakit")
    assert products.get(db, catalog["sut"])["stock_qty"] == 18
    assert abs(products.get(db, catalog["muz"])["stock_qty"] - 9.25) < 1e-9
    head, items = sales.sale_detail(db, sid)
    assert head["total"] == round(90 + 56.25, 2) and len(items) == 2
    assert stock.check_consistency(db) == []


def test_insufficient_stock_rolls_back(db, cashier, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["ekmek"]), 1)
    cart.add(products.get(db, catalog["sut"]), 25)  # stok 20
    with pytest.raises(sales.SaleError):
        sales.complete_sale(db, cashier, cart, "kart")
    assert db.scalar("SELECT COUNT(*) FROM sales") == 0
    assert products.get(db, catalog["ekmek"])["stock_qty"] == 50  # atomiklik


def test_credit_sale_creates_debt(db, cashier, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["sut"]), 4)
    sales.complete_sale(db, cashier, cart, "veresiye", catalog["ahmet"])
    assert customers.balance(db, catalog["ahmet"]) == 180.0


def test_credit_sale_requires_customer(db, cashier, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["sut"]), 1)
    with pytest.raises(sales.SaleError):
        sales.complete_sale(db, cashier, cart, "veresiye")


def test_credit_limit_enforced(db, cashier, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["sut"]), 20)
    cart.add(products.get(db, catalog["ekmek"]), 20)  # 900 + 300 = 1200 > 1000
    with pytest.raises(sales.SaleError):
        sales.complete_sale(db, cashier, cart, "veresiye", catalog["ahmet"])


def test_empty_cart_rejected(db, cashier):
    with pytest.raises(sales.SaleError):
        sales.complete_sale(db, cashier, sales.Cart(), "nakit")


# --- Cari hesap ------------------------------------------------------------
def test_payment_reduces_balance(db, cashier, catalog):
    customers.add_movement(db, cashier, catalog["ayse"], "borc", 300)
    customers.add_movement(db, cashier, catalog["ayse"], "tahsilat", 120.5, source="sesli")
    assert customers.balance(db, catalog["ayse"]) == 179.5


@pytest.mark.parametrize("amount", [0, -5, None, 2_000_000])
def test_invalid_amounts_rejected(db, cashier, catalog, amount):
    with pytest.raises(customers.AccountError):
        customers.add_movement(db, cashier, catalog["ayse"], "borc", amount)


def test_unknown_customer_rejected(db, cashier):
    with pytest.raises(customers.AccountError):
        customers.add_movement(db, cashier, 999, "borc", 10)


# --- Stok -------------------------------------------------------------------
def test_receive_and_adjust(db, admin, catalog):
    stock.receive(db, admin, catalog["ekmek"], 10)
    assert products.get(db, catalog["ekmek"])["stock_qty"] == 60
    diff = stock.adjust(db, admin, catalog["ekmek"], 57)
    assert diff == -3 and stock.check_consistency(db) == []


def test_low_stock_report(db, admin, cashier, catalog):
    cart = sales.Cart()
    cart.add(products.get(db, catalog["sut"]), 16)
    sales.complete_sale(db, cashier, cart, "nakit")
    assert [r["name"] for r in stock.low_stock(db)] == ["Süt 1 L"]
