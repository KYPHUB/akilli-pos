"""SKT takibi, FEFO stok düşümü ve kademeli indirim testleri."""
from datetime import date, timedelta

import pytest

from akilli_pos.services import expiry, sales, settings, stock
from akilli_pos.services.auth import AuthError
from akilli_pos.services.products import get

D = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731


def lots(db):
    return {r["expiry_date"]: r["qty"] for r in db.query("SELECT expiry_date, qty FROM batches")}


def cart_of(db, pid, *qty):
    c = sales.Cart()
    for q, src in zip(qty, ("barkod", "manuel")):
        c.add(get(db, pid), q, src)
    c.reprice(db)
    return c


@pytest.mark.parametrize("days, rate", [(0, 40), (1, 40), (2, 25), (3, 25), (4, 10), (7, 10), (8, 0)])
def test_rate_steps(db, days, rate):
    assert expiry.rate_for(days, expiry.rules(db)) == rate


def test_discount_applies_only_to_expiring_part(db, admin, catalog):
    """20 süt stokta; yarın bitecek 2 adet %40 indirimli, üçüncü adet tam fiyat."""
    stock.receive(db, admin, catalog["sut"], 2, expiry=D(1))
    c = cart_of(db, catalog["sut"], 3)
    assert c.discount == pytest.approx(2 * 45 * .4) and c.total == pytest.approx(3 * 45 - 36)


def test_sale_consumes_nearest_expiry_first(db, admin, cashier, catalog):
    stock.receive(db, admin, catalog["sut"], 5, expiry=D(30))
    stock.receive(db, admin, catalog["sut"], 2, expiry=D(2))
    c = cart_of(db, catalog["sut"], 3)
    sid = sales.complete_sale(db, cashier, c, "nakit")
    assert lots(db) == {D(30): 4, D(2): 0}
    head, items = sales.sale_detail(db, sid)
    assert items[0]["discount"] == pytest.approx(2 * 45 * .25) and head["total"] == pytest.approx(135 - 22.5)
    assert not stock.check_consistency(db)


def test_two_lines_do_not_share_the_same_discounted_items(db, admin, catalog):
    stock.receive(db, admin, catalog["sut"], 2, expiry=D(1))
    c = cart_of(db, catalog["sut"], 2, 2)
    assert [i.discount for i in c.items] == [36.0, 0.0]


def test_expired_stock_cannot_be_sold(db, admin, cashier, catalog):
    db.execute("UPDATE products SET stock_qty = 0 WHERE id = ?", (catalog["sut"],))
    stock.receive(db, admin, catalog["sut"], 4, expiry=D(-1))
    stock.receive(db, admin, catalog["sut"], 1, expiry=D(20))
    with pytest.raises(sales.SaleError, match="son kullanma"):
        sales.complete_sale(db, cashier, cart_of(db, catalog["sut"], 2), "nakit")
    sales.complete_sale(db, cashier, cart_of(db, catalog["sut"], 1), "nakit")
    assert lots(db) == {D(-1): 4, D(20): 0}


def test_write_off_reduces_stock_and_keeps_ledger(db, admin, cashier, catalog):
    stock.receive(db, admin, catalog["sut"], 4, expiry=D(-1))
    b = expiry.list_batches(db)[0]
    with pytest.raises(AuthError):
        expiry.write_off(db, cashier, b["id"])
    assert expiry.write_off(db, admin, b["id"]) == 4
    assert get(db, catalog["sut"])["stock_qty"] == 20 and not stock.check_consistency(db)


def test_stock_count_below_batches_trims_them(db, admin, catalog):
    stock.receive(db, admin, catalog["sut"], 5, expiry=D(2))
    stock.adjust(db, admin, catalog["sut"], 3)
    assert lots(db) == {D(2): 3}


def test_price_change_between_display_and_payment_is_caught(db, admin, cashier, catalog):
    stock.receive(db, admin, catalog["sut"], 2, expiry=D(1))
    c = cart_of(db, catalog["sut"], 1)
    expiry.set_rules(db, admin, [(7, 10)])
    with pytest.raises(sales.SaleError, match="değişti"):
        sales.complete_sale(db, cashier, c, "nakit")
    assert db.scalar("SELECT COUNT(*) FROM sales") == 0


def test_rules_validation_and_switch(db, admin, cashier, catalog):
    for bad in ([(3, 10), (7, 20)], [(3, 95)], [(3, 10), (3, 20)]):
        with pytest.raises(expiry.ExpiryError):
            expiry.set_rules(db, admin, bad)
    with pytest.raises(AuthError):
        expiry.set_rules(db, cashier, [(3, 10)])
    stock.receive(db, admin, catalog["sut"], 2, expiry=D(1))
    assert expiry.current_offers(db) == {catalog["sut"]: (40.0, 1)}
    settings.put(db, "expiry_enabled", False)
    assert expiry.current_offers(db) == {} and cart_of(db, catalog["sut"], 1).discount == 0


def test_invalid_expiry_rejected(db, admin, catalog):
    with pytest.raises(stock.StockError):
        stock.receive(db, admin, catalog["sut"], 1, expiry="31.12.2026")
    assert get(db, catalog["sut"])["stock_qty"] == 20


def test_old_database_is_migrated(tmp_path):
    import sqlite3

    from akilli_pos.db import Database
    f = tmp_path / "eski.db"
    c = sqlite3.connect(f)
    c.executescript("""CREATE TABLE products(id INTEGER PRIMARY KEY, barcode TEXT, name TEXT, category_id INT, unit TEXT,
        purchase_price REAL, sale_price REAL, stock_qty REAL, min_stock REAL, lead_time_days INT, vision_label TEXT, is_active INT);
        CREATE TABLE sale_items(id INTEGER PRIMARY KEY, sale_id INT, product_id INT, qty REAL, unit_price REAL, line_total REAL, source TEXT);
        INSERT INTO sale_items VALUES (1, 1, 1, 2, 5, 10, 'barkod');""")
    c.commit()
    c.close()
    d = Database(f)
    assert d.scalar("SELECT discount FROM sale_items WHERE id = 1") == 0 and "image_path" in d._columns("products")
    d.close()
