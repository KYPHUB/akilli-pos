import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from akilli_pos.db import Database  # noqa: E402
from akilli_pos.services import auth, customers, products  # noqa: E402


@pytest.fixture
def db():
    d = Database(":memory:")
    auth.create_user(d, "admin", "Yönetici", "Admin2026!", "yonetici")
    auth.create_user(d, "kasa1", "Kasiyer", "Kasa2026!", "kasiyer")
    yield d
    d.close()


@pytest.fixture
def admin(db):
    return auth.login(db, "admin", "Admin2026!")


@pytest.fixture
def cashier(db):
    return auth.login(db, "kasa1", "Kasa2026!")


@pytest.fixture
def catalog(db, admin):
    ids = {
        "sut": products.save(db, admin, name="Süt 1 L", barcode=products.make_ean13("869000000001"),
                             sale_price=45, purchase_price=34, stock_qty=20, min_stock=5),
        "ekmek": products.save(db, admin, name="Ekmek", barcode=products.make_ean13("869000000002"),
                               sale_price=15, stock_qty=50),
        "muz": products.save(db, admin, name="Muz", unit="kg", sale_price=75, stock_qty=10, vision_label="muz"),
    }
    ids["ahmet"] = customers.add_customer(db, "Ahmet Yılmaz", "05321112233", credit_limit=1000)
    ids["ayse"] = customers.add_customer(db, "Ayşe Kaya")
    return ids
