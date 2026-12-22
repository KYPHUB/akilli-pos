"""Kural tabanlı yardımcı: hazır soruları ve yazılan kısa soruları cevaplar.

Yapay zekâ modeli ve internet kullanmaz. Her konu için anahtar sözcükler tanımlıdır; yazılan soru en çok puan alan
konuya eşlenir. Mağaza sorularının cevabı veritabanından o anda okunur. Emin olunamayan soruda tahmin yürütmez,
yakın konuları önerir.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..db import Database
from ..voice.command_parser import fold, strip_suffix
from ..voice.turkish_numbers import tr_lower
from . import customers, expiry
from .auth import User


@dataclass
class Answer:
    text: str
    rows: list[tuple[str, str]] = field(default_factory=list)      # (sol yazı, sağ yazı)
    action: tuple[str, str] | None = None                           # (düğme yazısı, sayfa anahtarı)
    suggestions: list[str] = field(default_factory=list)


def _tl(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " ₺"


def _qty(q: float, unit: str) -> str:
    return (f"{q:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " kg") if unit == "kg" else f"{q:.0f} adet"


def _day(d: int) -> str:
    return "bugün" if d == 0 else "yarın" if d == 1 else f"{d} gün" if d > 0 else f"{-d} gün geçti"


# ---------------------------------------------------------------- mağaza soruları
def _revenue(db, user, days, label):
    if not user.can("rapor"):
        return Answer("Ciro bilgisini yalnızca yönetici görebilir.")
    r = db.one("SELECT COALESCE(SUM(total), 0) AS c, COUNT(*) AS n FROM sales WHERE date(created_at) > date('now', 'localtime', ?)",
               (f"-{days} day",))
    if not r["n"]:
        last = db.one("SELECT date(created_at) AS d, SUM(total) AS c, COUNT(*) AS n FROM sales GROUP BY d ORDER BY d DESC LIMIT 1")
        if last is None:
            return Answer("Henüz hiç satış kaydı yok.")
        y, m, g = last["d"].split("-")
        return Answer(f"{label} satış yok. Son satış günü {g}.{m}.{y}: {_tl(last['c'])}, {last['n']} fiş.",
                      action=("Raporları aç", "reports"))
    return Answer(f"{label} {r['n']} fişte {_tl(r['c'])} satış yapıldı. Ortalama sepet {_tl(r['c'] / r['n'])}.",
                  action=("Raporları aç", "reports"))


def _today(db, user, _):
    return _revenue(db, user, 1, "Bugün")


def _week(db, user, _):
    return _revenue(db, user, 7, "Son 7 günde")


def _best(db, user, _):
    rows = db.query("""SELECT p.name, p.unit, SUM(si.qty) AS q FROM sale_items si JOIN sales s ON s.id = si.sale_id
                       JOIN products p ON p.id = si.product_id
                       WHERE date(s.created_at) >= date((SELECT MAX(created_at) FROM sales), '-30 day')
                       GROUP BY p.id ORDER BY SUM(si.line_total) DESC LIMIT 5""")
    return Answer("Son 30 günde en çok ciro yapan ürünler:" if rows else "Henüz satış yok.",
                  [(r["name"], _qty(r["q"], r["unit"])) for r in rows], ("Raporları aç", "reports") if user.can("rapor") else None)


def _low(db, user, _):
    rows = db.query("""SELECT name, stock_qty, unit FROM products WHERE is_active = 1 AND stock_qty <= min_stock
                       ORDER BY stock_qty - min_stock LIMIT 8""")
    if not rows:
        return Answer("Minimum stoğun altına düşen ürün yok.", action=("Sipariş önerilerini gör", "forecast"))
    return Answer(f"{len(rows)} ürün minimum stoğun altında:", [(r["name"], _qty(r["stock_qty"], r["unit"])) for r in rows],
                  ("Sipariş önerilerini gör", "forecast"))


def _expiring(db, user, _):
    lots = expiry.list_batches(db, within=7)
    if not lots:
        return Answer("Önümüzdeki 7 günde tarihi dolacak ürün yok.", action=("SKT ekranını aç", "expiry"))
    return Answer("Tarihi geçen ya da 7 gün içinde dolacak ürünler:",
                  [(f"{b['name']} ({_qty(b['qty'], b['unit'])})",
                    _day(b["days"]) + (f", %{b['rate']:.0f} indirim" if b["rate"] else "")) for b in lots[:8]],
                  ("SKT ekranını aç", "expiry"))


def _offers(db, user, _):
    lots = [b for b in expiry.list_batches(db) if b["rate"]]
    if not lots:
        return Answer("Şu an SKT indirimi uygulanan ürün yok.", action=("SKT ekranını aç", "expiry"))
    return Answer("Şu an indirimli satılan ürünler:",
                  [(b["name"], f"%{b['rate']:.0f}  {_tl(b['sale_price'])} yerine {_tl(b['price'])}") for b in lots[:8]],
                  ("SKT ekranını aç", "expiry"))


def _debtors(db, user, _):
    rows = db.query("SELECT name, balance FROM customer_balances WHERE balance > 0 ORDER BY balance DESC")
    if not rows:
        return Answer("Borcu olan müşteri yok.")
    return Answer(f"Toplam veresiye alacağı {_tl(sum(r['balance'] for r in rows))} ({len(rows)} müşteri). En yüksek borçlar:",
                  [(r["name"], _tl(r["balance"])) for r in rows[:5]], ("Cari hesapları aç", "customers"))


def _customer(db, user, ent):
    if ent.get("customer") is None:
        return Answer("Hangi müşteri? Adını yazın, örneğin “Ahmet Yılmaz'ın borcu ne kadar”.", action=("Cari hesapları aç", "customers"))
    cid, name = ent["customer"]
    lim = db.scalar("SELECT credit_limit FROM customers WHERE id = ?", (cid,))
    last = db.one("SELECT created_at, amount FROM account_movements WHERE customer_id = ? AND type = 'tahsilat' "
                  "ORDER BY created_at DESC LIMIT 1", (cid,))
    rows = [("Veresiye limiti", _tl(lim) if lim else "yok")]
    if last:
        rows.append(("Son ödeme", f"{_tl(last['amount'])}, {last['created_at'][8:10]}.{last['created_at'][5:7]}.{last['created_at'][:4]}"))
    return Answer(f"{name} adlı müşterinin güncel borcu {_tl(customers.balance(db, cid))}.", rows, ("Cari hesapları aç", "customers"))


def _product(db, user, ent):
    if ent.get("product") is None:
        return Answer("Hangi ürün? Adını yazın, örneğin “süt kaç lira” ya da “makarna stoğu”.", action=("Ürünleri aç", "products"))
    p = db.one("SELECT * FROM products WHERE id = ?", (ent["product"][0],))
    rows = [("Fiyat", f"{_tl(p['sale_price'])} / {p['unit']}"), ("Stok", _qty(p["stock_qty"], p["unit"]))]
    offer = expiry.current_offers(db).get(p["id"])
    if offer:
        rows.append(("SKT indirimi", f"%{offer[0]:.0f}, indirimli fiyat {_tl(p['sale_price'] * (1 - offer[0] / 100))}"))
    return Answer(f"{p['name']} bilgileri:", rows, ("Ürünleri aç", "products"))


def _howto(text, action=None):
    return lambda db, user, _: Answer(text, action=action)


@dataclass
class Topic:
    question: str
    group: str
    words: tuple[str, ...]        # her biri "a|b" biçiminde eş anlamlılar; eşleşen grup sayısı puandır
    handler: object


TOPICS = [
    Topic("Bugün ne kadar satış yapıldı?", "Mağaza", ("bugun|bugunku|gunluk", "satis|ciro|kazanc|hasilat"), _today),
    Topic("Bu haftanın cirosu ne kadar?", "Mağaza", ("hafta|haftalik|haftanin", "satis|ciro|kazanc|hasilat"), _week),
    Topic("En çok satan ürünler hangileri?", "Mağaza", ("cok|populer", "satan|satilan"), _best),
    Topic("Stoğu azalan ürünler hangileri?", "Mağaza", ("stok|urun", "azalan|biten|kritik|bitmek|eksik|az|minimum"), _low),
    Topic("Tarihi yaklaşan ürünler hangileri?", "Mağaza", ("skt|tarih|kullanma", "yaklasan|gecen|dolan|gecmis|biten|hangi|hangileri"), _expiring),
    Topic("Şu an hangi ürünler indirimde?", "Mağaza", ("indirim|indirimli|indirimde|kampanya", "hangi|hangileri|urun|su|var"), _offers),
    Topic("Toplam veresiye alacağım ne kadar?", "Mağaza", ("veresiye|borc|borclu|alacak", "toplam|en|kim|kimler|cok"), _debtors),
    Topic("Bir müşterinin borcu ne kadar?", "Mağaza", ("borc|bakiye|hesap|limit", "musteri|@customer"), _customer),
    Topic("Bir ürünün fiyatı ve stoğu nedir?", "Mağaza", ("fiyat|lira|kac|stok|tane|var|kadar", "@product"), _product),
    Topic("Satış nasıl yapılır?", "Nasıl yapılır", ("satis|satarim|satilir|kasa", "nasil|yapilir|yaparim"),
          _howto("1. Satış ekranında ürünün resmine tıklayın ya da barkodunu okutun.\n2. Sağdaki sepette adetleri kontrol edin.\n"
                 "3. Nakit, Kart veya Veresiye seçin.\n4. “Ödemeyi al” düğmesine basın (F9).", ("Satışa git", "sales"))),
    Topic("Barkodu olmayan ürünü nasıl satarım?", "Nasıl yapılır", ("barkodsuz|manav|tartili|kamera|fotograf|tanima", "nasil|urun|olmayan|satarim"),
          _howto("Ürün tanıma ekranında kamerayı açın ya da fotoğraf seçin. Program muz, elma, portakal, brokoli ve havucu tanır, adedini "
                 "sayar. Ağırlığı girip sepete ekleyin. Diğer ürünleri satış ekranında resminden seçebilirsiniz.", ("Ürün tanımaya git", "vision"))),
    Topic("Sesle veresiye nasıl yazılır?", "Nasıl yapılır", ("ses|sesli|sesle|mikrofon|konusarak", "nasil|veresiye|yazilir|kayit|komut"),
          _howto("Sesli kayıt ekranında mikrofona basıp “Ahmet Yılmaz'ın hesabına 250 lira veresiye yaz” deyin. Program müşteriyi, tutarı ve "
                 "işlemi doldurur. Siz onaylamadan hiçbir şey kaydedilmez.", ("Sesli kayda git", "voice"))),
    Topic("Müşteriden ödeme nasıl alınır?", "Nasıl yapılır", ("odeme|tahsilat", "musteri|nasil|borc|veresiye|alinir|alirim"),
          _howto("Cari hesaplar ekranında müşteriyi seçip “Ödeme al” düğmesine basın ve tutarı girin. Borcu hemen düşer.",
                 ("Cari hesapları aç", "customers"))),
    Topic("Yeni müşteri nasıl eklenir?", "Nasıl yapılır", ("musteri", "yeni|ekle|eklenir|eklerim|kaydederim"),
          _howto("Cari hesaplar ekranında “Yeni müşteri” düğmesine basın. Veresiye limiti yazarsanız satışta bu limit aşılamaz.",
                 ("Cari hesapları aç", "customers"))),
    Topic("Yeni ürün ve resmi nasıl eklenir?", "Nasıl yapılır", ("urun|resim|resmi|foto|fotograf", "yeni|ekle|eklenir|eklerim|degistir|duzenle"),
          _howto("Ürünler ekranında “Yeni ürün” düğmesine basın, ad, barkod ve fiyatı girin. Resim alanından kendi fotoğrafınızı seçebilirsiniz; "
                 "seçmezseniz program ürüne uygun bir çizim gösterir. Bunu yalnızca yönetici yapabilir.", ("Ürünleri aç", "products"))),
    Topic("Stok girişi nasıl yapılır?", "Nasıl yapılır", ("stok|mal", "giris|girisi|nasil|gelen|eklerim|kabul"),
          _howto("Ürünler ekranında ürüne tıklayıp “Stok girişi”ni seçin. Gelen miktarı ve varsa son kullanma tarihini yazın. Tarih girerseniz "
                 "program SKT yaklaşınca indirimi kendisi uygular.", ("Ürünleri aç", "products"))),
    Topic("SKT indirimi nasıl çalışır?", "Nasıl yapılır", ("skt|tarih|kullanma|otomatik|dinamik", "indirim|calisir|nasil"),
          lambda db, user, _: Answer(
              "Son kullanma tarihi yaklaşan ürün kasada kendiliğinden ucuzlar. Önce tarihi en yakın olan satılır, tarihi geçen satılamaz. "
              "Geçerli kademeler:", [(f"{d} gün ve daha az kala", f"%{r:.0f} indirim") for d, r in reversed(expiry.rules(db))],
              ("SKT ekranını aç", "expiry"))),
    Topic("Ne kadar sipariş vermeliyim?", "Nasıl yapılır", ("siparis|tahmin", "ne|kadar|vermeliyim|nasil|oneri|stok"),
          _howto("Stok tahmini ekranı geçmiş satışlardan önümüzdeki 14 günü tahmin eder ve her ürün için önerilen sipariş miktarını gösterir.",
                 ("Stok tahminini aç", "forecast"))),
    Topic("Sepeti nasıl bekletirim?", "Nasıl yapılır", ("sepet|fis", "beklet|bekletirim|beklemeye|askiya"),
          _howto("Satış ekranında “Beklet” düğmesine basın, yeni müşteriye geçin. Bekleyen sepetler aynı yerden geri çağrılır.",
                 ("Satışa git", "sales"))),
    Topic("Fiş yazdırabilir miyim?", "Nasıl yapılır", ("fis|makbuz", "yazdir|yazdirabilir|pdf|cikti|kaydet"),
          _howto("Satış bitince fiş açılır; oradan yazdırabilir ya da PDF olarak kaydedebilirsiniz. Bu bir bilgi fişidir, mali değeri yoktur.",
                 ("Satışa git", "sales"))),
    Topic("Koyu tema nasıl açılır?", "Program", ("koyu|karanlik|dark|gece|tema", "nasil|acilir|tema|mod|mode"),
          _howto("Üst çubuktaki ay simgesine basın. Tercihiniz hatırlanır.", ("Ayarları aç", "settings"))),
    Topic("Hangi kısayollar var?", "Program", ("kisayol|kisayollar|klavye|tus|tuslar", "hangi|var|nedir|kisayollar|kisayol"),
          lambda db, user, _: Answer("Klavye kısayolları:", [("Hızlı arama", "Ctrl + K"), ("Satış", "F2"), ("Ürün tanıma", "F3"),
                                                            ("Sesli kayıt", "F4"), ("Ödemeyi al", "F9"), ("Yardımcı", "F1")])),
    Topic("Verilerimi nasıl yedeklerim?", "Program", ("yedek|yedekle|yedeklerim|yedekleme|veri", "nasil|al|alirim|yedeklerim|yedekle"),
          _howto("Ayarlar ekranındaki “Yedek al” düğmesi veritabanının bir kopyasını seçtiğiniz klasöre kaydeder.", ("Ayarları aç", "settings"))),
    Topic("İnternet gerekiyor mu?", "Program", ("internet|cevrimdisi|baglanti|gizlilik|bulut", "gerekiyor|gerekli|mu|calisir|var"),
          _howto("Hayır. Satış, görüntü tanıma, ses ve tahmin bu bilgisayarda çalışır. Müşteri bilgisi, ses ve görüntü dışarı gönderilmez.")),
    Topic("Programı baştan anlatır mısın?", "Program", ("rehber|tanitim|anlat|anlatir|ogren|baslangic", "program|bastan|misin|nasil|rehber"),
          lambda db, user, _: Answer("Rehber bütün ekranları sırayla gösterir.", action=("Rehberi başlat", "@guide"))),
]


# ---------------------------------------------------------------- eşleme
def _tokens(text: str) -> list[str]:
    clean = "".join(ch if ch.isalnum() else " " for ch in fold(tr_lower(text.replace("'", " ").replace("’", " "))))
    return clean.split()


def _hit(tok: str, words: str) -> float:
    """Sözcük bir eş anlamlıya uyuyor mu: tam 1, ekli hâli 0,9, yazım hatası 0,75."""
    best = 0.0
    for w in words.split("|"):
        if tok == w:
            return 1.0
        if len(w) >= 4 and tok.startswith(w):
            best = max(best, 0.9)
        elif len(w) >= 5 and len(tok) >= 5 and SequenceMatcher(None, tok, w).ratio() >= 0.84:
            best = max(best, 0.75)
    return best


def _find_customer(db: Database, toks: list[str]):
    stems = set(toks) | {strip_suffix(t) for t in toks}
    found = []
    for cid, name in customers.all_names(db):
        parts = _tokens(name)
        hit = sum(any(p == s or (len(p) >= 4 and s.startswith(p)) for s in stems) for p in parts)
        if hit:
            found.append((hit / len(parts), cid, name))
    found.sort(key=lambda f: -f[0])
    if not found or (len(found) > 1 and found[0][0] == found[1][0]):
        return None, [n for _, _, n in found[:4]]
    return (found[0][1], found[0][2]), []


def _find_product(db: Database, toks: list[str]):
    found = []
    for r in db.query("SELECT id, name FROM products WHERE is_active = 1"):
        parts = [t for t in _tokens(r["name"]) if not t[0].isdigit() and len(t) > 2]
        hit = sum(any(t == p or (len(p) >= 3 and t.startswith(p) and len(t) - len(p) <= 4) for t in toks) for p in parts)
        if hit:
            first = any(t.startswith(parts[0]) for t in toks)
            found.append((hit, first, -len(parts), r["id"], r["name"]))
    found.sort(reverse=True)
    if not found:
        return None, []
    if len(found) > 1 and found[0][:2] == found[1][:2] and found[0][0] < -found[0][2]:
        return None, [f[4] for f in found[:4]]
    return (found[0][3], found[0][4]), []


def suggestions(group: str | None = None) -> list[str]:
    return [t.question for t in TOPICS if group in (None, t.group)]


def groups() -> list[str]:
    return list(dict.fromkeys(t.group for t in TOPICS))


def ask(db: Database, user: User, text: str) -> Answer:
    """Hazır bir soruyu ya da serbest yazılmış kısa bir soruyu cevaplar."""
    toks = _tokens(text)
    if not toks:
        return Answer("Bir soru yazın ya da aşağıdakilerden birini seçin.", suggestions=suggestions("Mağaza")[:4])
    for t in TOPICS:
        if _tokens(t.question) == toks:
            return t.handler(db, user, {})
    if len(toks) <= 3 and any(_hit(t, "merhaba|selam|gunaydin|iyi") for t in toks):
        return Answer("Merhaba. Mağazanızla ya da programla ilgili soru sorabilirsiniz.", suggestions=suggestions("Mağaza")[:4])
    if len(toks) <= 3 and any(_hit(t, "tesekkur|tesekkurler|sagol") for t in toks):
        return Answer("Rica ederim.")

    cust, cust_opts = _find_customer(db, toks)
    prod, prod_opts = _find_product(db, toks)
    ent = {"customer": cust, "product": prod}
    scored = []
    for t in TOPICS:
        hits = []
        for w in t.words:
            words = [x for x in w.split("|") if not x.startswith("@")]
            s = max((_hit(tok, "|".join(words)) for tok in toks), default=0.0) if words else 0.0
            if "@customer" in w and cust:
                s = 1.6
            if "@product" in w and prod:
                s = 1.4
            hits.append(s)
        scored.append((sum(hits), sum(h > 0 for h in hits) == len(hits), t))
    scored.sort(key=lambda s: (s[1], s[0]), reverse=True)
    score, full, topic = scored[0]
    if not full:
        if cust and len(toks) <= 3:
            return _customer(db, user, ent)
        if prod and len(toks) <= 4:
            return _product(db, user, ent)
        if cust_opts and any(_hit(t, "borc|bakiye|hesap") for t in toks):
            return Answer("Birden fazla müşteri uyuyor. Hangisi?", suggestions=[f"{n} borcu ne kadar" for n in cust_opts])
        if prod_opts:
            return Answer("Birden fazla ürün uyuyor. Hangisi?", suggestions=[f"{n} fiyatı" for n in prod_opts])
        near = [t.question for s, _, t in scored if s >= 0.75][:4]
        return Answer("Bu soruyu anlayamadım. " + ("Şunlardan birini mi demek istediniz?" if near else
                      "Aşağıdaki sorulardan birini seçebilirsiniz."), suggestions=near or suggestions("Mağaza")[:4])
    return topic.handler(db, user, ent)
