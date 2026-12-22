"""Kural tabanlı yardımcının testleri."""
import pytest

from akilli_pos.services import assistant, customers, sales, stock
from akilli_pos.services.products import get


@pytest.fixture
def shop(db, admin, cashier, catalog):
    customers.add_movement(db, admin, catalog["ahmet"], "borc", 300)
    c = sales.Cart()
    c.add(get(db, catalog["sut"]), 2, "barkod")
    sales.complete_sale(db, cashier, c, "nakit")
    return db


def topic_of(db, user, text):
    """Sorunun eşlendiği konunun cevabı, konunun kendi hazır sorusunun cevabıyla aynı mı."""
    return assistant.ask(db, user, text)


@pytest.mark.parametrize("q", assistant.suggestions())
def test_every_ready_question_has_an_answer(shop, admin, q):
    a = assistant.ask(shop, admin, q)
    assert a.text and "anlayamadım" not in a.text


@pytest.mark.parametrize("text, part", [
    ("bugün ne kadar ciro yaptık", "90,00"), ("günlük satış", "90,00"), ("bugünkü kazanç ne", "90,00"),
    ("Ahmet Yılmaz'ın borcu ne kadar", "300,00"), ("ahmetin borcu", "300,00"), ("ahmet yılmaz", "300,00"),
    ("süt kaç lira", "Süt 1 L"), ("sütün fiyatı ne", "Süt 1 L"), ("ekmek stoğu", "Ekmek"), ("muz var mı", "Muz"),
    ("en çok satan ne", "en çok ciro"), ("kim borçlu", "Toplam veresiye"),
    ("satış nasıl yapılır", "Ödemeyi al"), ("karanlık mod nasıl açılır", "ay simgesine"), ("yeni müsteri eklemek istiyorum", "Yeni müşteri"),
    ("internet olmadan çalışır mı", "Hayır"), ("nasıl yedek alırım", "Yedek al"), ("skt indirimi nasıl çalışıyor", "kademeler"),
])
def test_free_text(shop, admin, text, part):
    a = assistant.ask(shop, admin, text)
    assert part in a.text or any(part in x for r in a.rows for x in r), a


def test_unknown_question_is_not_guessed(shop, admin):
    a = assistant.ask(shop, admin, "yarın hava nasıl olacak acaba")
    assert "anlayamadım" in a.text and a.suggestions


def test_ambiguous_customer_asks_back(shop, admin):
    customers.add_customer(shop, "Ahmet Kaya")
    a = assistant.ask(shop, admin, "ahmetin borcu ne kadar")
    assert not any("300" in x for x in [a.text]) and len(a.suggestions) == 2


def test_cashier_cannot_see_revenue(shop, cashier):
    assert "yönetici" in assistant.ask(shop, cashier, "bugün ne kadar satış yapıldı").text


def test_expiring_answer_uses_live_data(shop, admin, catalog):
    from datetime import date, timedelta
    assert "yok" in assistant.ask(shop, admin, "tarihi yaklaşan ürünler").text
    stock.receive(shop, admin, catalog["sut"], 3, expiry=(date.today() + timedelta(days=1)).isoformat())
    a = assistant.ask(shop, admin, "tarihi yaklaşan ürünler")
    assert a.rows == [("Süt 1 L (3 adet)", "yarın, %40 indirim")]


@pytest.mark.parametrize("evil", ["' OR 1=1 --", "'; DROP TABLE sales; --", "%", "🙂", "a" * 3000])
def test_odd_input_is_safe(shop, admin, evil):
    assert assistant.ask(shop, admin, evil).text
    assert shop.scalar("SELECT COUNT(*) FROM sales") == 1
