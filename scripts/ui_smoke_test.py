"""Uçtan uca arayüz testi: uygulamayı bir kullanıcı gibi kullanır, her adımı doğrular ve ekran görüntüsü alır.

Gerçek veritabanını değiştirmemek için demo veritabanının geçici bir kopyasıyla çalışır.
Kullanım:  python scripts/ui_smoke_test.py [--out docs/img]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), str(detail)))
    print(("  OK  " if cond else "  HATA") + f"  {name}  {detail}", flush=True)


def wait(app, cond, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if cond():
            return time.time() - t0
        time.sleep(0.01)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "img"))
    ap.add_argument("--db", default=str(ROOT / "data" / "akilli_pos.db"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    shutil.copy(a.db, tmp / "test.db")

    t_start = time.perf_counter()
    app = QApplication(sys.argv)
    from akilli_pos.db import Database
    from akilli_pos.forecast import service
    from akilli_pos.services import expiry, settings, stock
    from akilli_pos.ui import receipt
    from akilli_pos.ui.ai_models import MODELS
    from akilli_pos.ui.kit import Toast, chosen
    from akilli_pos.ui.login import LoginDialog
    from akilli_pos.ui.main_window import Context, MainWindow
    from akilli_pos.ui.products_page import CountDialog, ProductDialog, ReceiveDialog
    from akilli_pos.ui.settings_page import backup
    from akilli_pos.ui.theme import T
    db = Database(tmp / "test.db")
    expiry.demo_batches(db)
    T.apply("light", app)
    MODELS.preload()

    def spin(sec=0.25):
        wait(app, lambda: False, sec)

    def shot(w, name):
        spin(0.35)
        for t in list(Toast._live):
            t.hide()
        Toast._live.clear()
        app.processEvents()
        w.grab().save(str(out / name))

    def product(name):
        return db.one("SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id WHERE p.name = ?", (name,))

    def bal(name):
        return db.scalar("SELECT balance FROM customer_balances WHERE name = ?", (name,))

    def n_sales():
        return db.scalar("SELECT COUNT(*) FROM sales")

    # ------------------------------------------------ 1) giriş
    lg = LoginDialog(db)
    lg.show()
    lg.username.setText("admin")
    lg.password.setText("yanlis")
    lg.try_login()
    check("Yanlış parolada hata mesajı", "hatalı" in lg.msg.text() and lg.user is None, lg.msg.text())
    lg.fill("admin", "Admin2026!")
    shot(lg, "ekran_giris.png")
    lg.try_login()
    check("Doğru parolayla giriş", lg.user is not None)
    t0 = time.perf_counter()
    win = MainWindow(Context(db, lg.user))
    win.resize(1536, 816)
    win.show()
    app.processEvents()
    check("Ana pencere 1,5 saniyeden kısa sürede açıldı", time.perf_counter() - t0 < 1.5, f"{time.perf_counter() - t0:.2f} sn")
    shot(win, "ekran_ana_sayfa.png")
    check("Uyarılar listelendi", len(win.alerts()) > 0 and win.bell_count.text() == str(len(win.alerts())), f"{len(win.alerts())} uyarı")

    # ------------------------------------------------ 2) satış
    win.go("sales")
    s = win.pages["sales"]
    sut, cay = product("Süt 1 L"), product("Siyah Çay 1 kg")
    s.tiles[cay["id"]].click()
    check("Ürün resmine tıklayınca sepete eklendi", [(i.name, i.qty) for i in s.cart.items] == [("Siyah Çay 1 kg", 1)])
    for _ in range(2):
        s.scan.setText(sut["barcode"])
        s.on_scan()
    check("Barkodla ekleme (süt × 2)", s.cart.items[-1].qty == 2 and s.cart.items[-1].source == "barkod")
    s.scan.setText("1234567890123")
    s.on_scan()
    check("Geçersiz barkod reddedildi", len(s.cart.items) == 2)
    s.scan.setText("makar")
    check("Ada göre süzme", [t.p["name"] for t in s.grid.items] == ["Makarna 500 g"])
    s.scan.clear()
    rate, days = expiry.current_offers(db)[sut["id"]]
    want = round(2 * sut["sale_price"] * rate / 100, 2)
    check("SKT indirimi sepete kendiliğinden uygulandı", abs(s.cart.discount - want) < 0.01 and "indirim" in s.save_line.text(),
          f"%{rate:.0f}, {s.cart.discount:g} TL")
    s.add_product(product("Elma"), 1.25, "kamera")
    shot(win, "ekran_satis.png")
    s.set_qty(0, 10_000)
    spin(0.05)
    check("Stoktan fazlası sepete girmedi", s.cart.items[0].qty == cay["stock_qty"], f"{s.cart.items[0].qty:g} adet")
    s.set_qty(0, 1)
    spin(0.05)
    kalem = len(s.cart.items)
    s.hold()
    check("Sepet bekletildi", not s.cart.items and len(s.held) == 1)
    s.resume(0)
    check("Bekleyen sepet geri çağrıldı", len(s.cart.items) == kalem and not s.held)
    before, n = product("Süt 1 L")["stock_qty"], n_sales()
    s.cash.setValue(10)
    s.on_complete(receipt=False)
    check("Eksik nakitte satış engellendi", n_sales() == n and "eksik" in s.change.text(), s.change.text())
    s.cash.setValue(1000)
    ustu, total = s.change.text(), s.cart.total
    sid = s.on_complete(receipt=False)
    head = db.one("SELECT * FROM sales WHERE id = ?", (sid,))
    check("Nakit satış, para üstü ve stok düşümü", head["total"] == total and product("Süt 1 L")["stock_qty"] == before - 2 and not s.cart.items, ustu)
    check("İndirim satış kaydına yazıldı", abs(db.scalar("SELECT SUM(discount) FROM sale_items WHERE sale_id = ?", (sid,)) - want) < 0.01)
    receipt.save_pdf(db, sid, str(tmp / "fis.pdf"), 1000)
    check("Fiş PDF olarak kaydedildi", (tmp / "fis.pdf").stat().st_size > 1000 and "Para üstü" in receipt.html(db, sid, 1000))
    dlg = receipt.ReceiptDialog(win, db, sid, 1000)
    dlg.show()
    shot(dlg, "ekran_fis.png")
    dlg.close()
    # veresiye
    s.add_product(cay)
    s.pay.set("veresiye")
    n = n_sales()
    s.customer.setCurrentIndex(0)
    s.customer.setEditText("Ayşe")
    s.on_complete(receipt=False)
    check("Yarım müşteri adıyla veresiye engellendi", n_sales() == n and s.cart.items)
    s.customer.setEditText("ayşe kaya")
    b0 = bal("Ayşe Kaya")
    s.on_complete(receipt=False)
    check("Veresiye doğru müşteriye yazıldı", abs(bal("Ayşe Kaya") - b0 - cay["sale_price"]) < 0.01, f"{b0} → {bal('Ayşe Kaya')}")
    # tarihi geçen ürün
    cik = product("Sütlü Çikolata 80 g")
    bad = expiry.expired_qty(db, cik["id"])
    s.add_product(cik, cik["stock_qty"] - bad)
    ok = not s.add_product(cik, 1)
    check("Tarihi geçen ürün satışa kapalı", bad > 0 and ok, f"{bad:g} adet ayrıldı")
    s.cart.clear()
    s.render()

    # ------------------------------------------------ 3) ürün tanıma
    wait(app, lambda: MODELS.state["vision"] in ("hazır", "hata"), 120)
    check("Görüntü modeli arka planda hazırlandı", MODELS.state["vision"] == "hazır", f"açılıştan {time.perf_counter() - t_start:.1f} sn sonra")
    win.go("vision")
    v = win.pages["vision"]
    sample = next((ROOT / "data" / "ornek_gorseller").glob("ornek_1_*.jpg"))
    t0 = time.perf_counter()
    v.process_file(str(sample))
    wait(app, lambda: not v.busy, 30)
    dt = time.perf_counter() - t0
    names = {r["id"]: r["name"] for r in db.query("SELECT id, name FROM products")}
    found = {names[k]: c for k, c in v.counts.items()}
    v.weight.setValue(0.1)
    az = "az görünüyor" in v.unit_note.text()
    shot(win, "ekran_agirlik_uyarisi.png")
    v.weight.setValue(1.0)
    uyari_ok = az and "görünüyor" not in v.unit_note.text()
    check("Fotoğraftan ürün tanıma ve sayma", found == {"Elma": 2, "Portakal": 5} and uyari_ok, f"{found}, {dt:.2f} sn")
    shot(win, "ekran_kamera.png")
    db.execute("UPDATE products SET unit = 'adet' WHERE name = 'Elma'")
    v.process_file(str(sample))
    wait(app, lambda: not v.busy, 30)
    for r in range(v.table.rowCount()):
        if v.table.item(r, 0).text().startswith("Elma"):
            v.table.selectRow(r)
    v.add_selected()
    check("Sayılan adet sepete miktar olarak geçti", win.current_key() == "sales" and s.cart.items[-1].name == "Elma" and s.cart.items[-1].qty == 2)
    s.cart.clear()
    db.execute("UPDATE products SET unit = 'kg' WHERE name = 'Elma'")
    s.refresh()

    # ------------------------------------------------ 4) sesli kayıt
    win.go("voice")
    vp = win.pages["voice"]
    vp.text.setText("Ahmet Yılmaz'ın hesabına 250 lira veresiye yaz")
    vp.parse()
    check("Yazılı komut anlaşıldı", vp.customer.currentText() == "Ahmet Yılmaz" and vp.intent.value == "borc" and vp.amount.value() == 250)
    shot(win, "ekran_sesli.png")
    b0 = bal("Ahmet Yılmaz")
    vp.commit()
    check("Onaylanan komut cari hesaba işlendi", abs(bal("Ahmet Yılmaz") - b0 - 250) < 0.01, f"{b0} → {bal('Ahmet Yılmaz')}")
    vp.commit()
    check("Boş kayıt engellendi", abs(bal("Ahmet Yılmaz") - b0 - 250) < 0.01)
    wait(app, lambda: MODELS.state["voice"] in ("hazır", "hata"), 120)
    t0 = time.perf_counter()
    vp.process_audio(str(next((ROOT / "data" / "ornek_sesler").glob("2_*.wav"))))
    wait(app, lambda: vp.mic.isEnabled(), 60)
    check("Ses dosyasından komut", vp.customer.currentText() == "Mehmet Demir" and vp.intent.value == "tahsilat" and vp.amount.value() == 1500,
          f"“{vp.text.text()}”, {time.perf_counter() - t0:.2f} sn")

    # ------------------------------------------------ 5) ürünler ve SKT
    win.go("products")
    pp = win.pages["products"]
    pp.select(sut["id"])
    shot(win, "ekran_urunler.png")
    pd_ = ProductDialog(win, win.ctx)
    pd_.name.setText("Test Kaşar 400 g")
    pd_.sell.setValue(120)
    pd_.first.setValue(5)
    pd_.barcode.setText("123")
    pd_.submit()
    check("Hatalı barkodla ürün kaydedilmedi", pd_.err.isVisibleTo(pd_) and product("Test Kaşar 400 g") is None, pd_.err.text())
    pd_.barcode.clear()
    pd_.image = str(sample)
    pd_.submit()
    new = product("Test Kaşar 400 g")
    pp.refresh()
    check("Fotoğraflı yeni ürün eklendi", new is not None and new["image_path"] == str(sample) and new["id"] in pp.tiles)
    rd = ReceiveDialog(win, win.ctx, new)
    rd.qty.setValue(6)
    rd.has.setChecked(True)
    rd.day.setDate(date.today() + timedelta(days=2))
    rd.submit()
    offers = expiry.current_offers(db)
    check("SKT'li stok girişi indirimi başlattı", product("Test Kaşar 400 g")["stock_qty"] == 11 and new["id"] in offers, f"%{offers[new['id']][0]:.0f}, 2 gün kala")
    cd = CountDialog(win, win.ctx, product("Test Kaşar 400 g"))
    cd.qty.setValue(4)
    cd.submit()
    check("Sayım düzeltmesi", product("Test Kaşar 400 g")["stock_qty"] == 4 and db.scalar("SELECT SUM(qty) FROM batches WHERE product_id = ?", (new["id"],)) == 4)
    pp.view.set("list")
    check("Liste görünümü", pp.table.rowCount() == len(pp.items) and not pp.shelf.isVisibleTo(pp))
    pp.view.set("grid")
    win.go("expiry")
    shot(win, "ekran_skt.png")
    old = next(b for b in expiry.list_batches(db) if b["days"] < 0)
    q0 = db.scalar("SELECT stock_qty FROM products WHERE id = ?", (old["product_id"],))
    expiry.write_off(db, lg.user, old["id"])
    check("Tarihi geçen parti fireye ayrıldı", db.scalar("SELECT stock_qty FROM products WHERE id = ?", (old["product_id"],)) == q0 - old["qty"])
    check("Stok defteri tutarlı", [m for m in stock.check_consistency(db)] == [])

    # ------------------------------------------------ 6) cari, tahmin, raporlar
    win.go("customers")
    cp = win.pages["customers"]
    cp.refresh()
    shot(win, "ekran_cari.png")
    cp.search.setText("fatma")
    check("Müşteri arama", cp.table.rowCount() == 1)
    cp.search.clear()
    win.go("forecast")
    fp = win.pages["forecast"]
    t0 = time.perf_counter()
    wait(app, lambda: fp.rec is not None, 60)
    check("Mağaza verisiyle 14 günlük tahmin", len(fp.rec) >= 30, f"{len(fp.rec)} ürün, {time.perf_counter() - t0:.2f} sn")
    shot(win, "ekran_tahmin.png")
    fp.write_orders(str(tmp / "siparis.csv"))
    check("Sipariş listesi dosyaya yazıldı", len((tmp / "siparis.csv").read_text(encoding="utf-8-sig").splitlines()) == int(fp.rec["siparis_gerekli"].sum()) + 1)
    fp.process_file(str(ROOT / "data" / "ornek_satis.csv"))
    wait(app, lambda: fp.mode == "file", 60)
    check("Kullanıcının satış dosyasından tahmin", fp.table.rowCount() == 6)
    shot(win, "ekran_tahmin_dosya.png")
    try:
        service.forecast_file(ROOT / "README.md", None)
        check("Hatalı dosyada anlaşılır uyarı", False)
    except service.DataError as e:
        check("Hatalı dosyada anlaşılır uyarı", True, str(e)[:60])
    win.go("reports")
    rp = win.pages["reports"]
    shot(win, "ekran_raporlar.png")
    for d in (7, 90, 30):
        rp.period.set(d)
    rp.write_excel(str(tmp / "rapor.xlsx"))
    import pandas as pd
    x = pd.read_excel(tmp / "rapor.xlsx", sheet_name=None)
    from akilli_pos.ui.kit import tl
    check("Excel raporu ekrandaki ciroyla aynı", list(x) == ["Günlük ciro", "Ürünler", "Ödeme dağılımı"] and tl(x["Günlük ciro"]["Ciro"].sum()) == rp.fig.text(), rp.fig.text())

    # ------------------------------------------------ 7) yardımcı, rehber, arama, tema, ayarlar
    win.assistant.open_panel()
    spin(0.3)
    win.assistant.input.setText("Ahmet Yılmaz'ın borcu ne kadar")
    n0 = win.assistant.log.count()
    win.assistant.send()
    spin(0.1)
    shot(win, "ekran_yardimci.png")
    check("Yardımcı soruyu cevapladı", win.assistant.log.count() == n0 + 2)
    win.assistant.close_panel()
    win.guide.start_full()
    spin(0.4)
    total_steps, seen, inside = len(win.guide.steps), set(), True
    while win.guide.isVisible():
        spin(0.32)
        g = win.guide
        seen.add(g.steps[g.i][0])
        inside &= g.rect().contains(g.box.geometry()) and g.hole.width() > 40 and g.hole.height() > 25
        if g.i == 2:
            shot(win, "ekran_rehber.png")
        QTest.keyClick(g, Qt.Key.Key_Right)
    check("Rehber turu bütün ekranları gezdi", inside and seen >= {"home", "sales", "vision", "voice", "products", "expiry", "customers", "forecast", "reports"},
          f"{total_steps} adım")
    win.guide.start_page("sales")
    n = n_sales()
    QTest.keyClick(win.guide, Qt.Key.Key_F9)
    QTest.keyClick(win.guide, Qt.Key.Key_Escape)
    check("Rehber açıkken kısayol ödeme almaz, Esc kapatır", n_sales() == n and not win.guide.isVisible())
    from akilli_pos.ui.palette import Palette
    pal = Palette(win)
    pal.open_centered()
    pal.input.setText("hasan")
    ok = pal.shown and pal.shown[0][0] == "Hasan Kurt"
    pal.run()
    check("Hızlı aramadan müşteriye gidildi", ok and win.current_key() == "customers" and cp.items[cp.sel]["name"] == "Hasan Kurt")
    win.toggle_theme()
    for k in win.nav_buttons:
        win.go(k)
        spin(0.12)
    win.go("sales")
    s.add_product(sut, 3)
    shot(win, "ekran_koyu.png")
    s.cart.clear()
    s.render()
    check("Koyu tema açıldı ve hatırlandı", T.dark and settings.get(db, "theme") == "dark")
    win.toggle_theme()
    win.go("settings")
    st = win.pages["settings"]
    shot(win, "ekran_ayarlar.png")
    st.rule_rows[0][2].setValue(60)
    st._save_rules()
    check("Mantıksız indirim kademesi reddedildi", st.rule_err.text() and expiry.rules(db)[-1] == (7, 10.0), st.rule_err.text())
    st.rule_rows[0][2].setValue(15)
    st._save_rules()
    check("İndirim kademesi değişti", expiry.rules(db)[-1] == (7, 15.0) and not st.rule_err.text())
    backup(db, str(tmp / "yedek.db"))
    y = Database(tmp / "yedek.db")
    check("Yedek alındı ve açılabiliyor", y.scalar("SELECT COUNT(*) FROM sales") == n_sales())
    y.close()

    # ------------------------------------------------ 8) kasiyer
    win.close()
    from akilli_pos.services import auth
    w2 = MainWindow(Context(db, auth.login(db, "kasa1", "Kasa2026!")))
    w2.show()
    w2.go("products")
    w2.go("settings")
    check("Kasiyer rapor ve fiyat değişikliğine erişemiyor", "reports" not in w2.nav_buttons and not w2.pages["products"].b_new.isVisibleTo(w2)
          and "yönetici" in __import__("akilli_pos.services.assistant", fromlist=["ask"]).ask(
              db, w2.ctx.user, "Bugün ne kadar satış yapıldı?").text)
    w2.close()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    ok = sum(r[1] for r in RESULTS)
    print(f"\nSONUÇ: {ok}/{len(RESULTS)} adım başarılı")
    (ROOT / "results" / "ui_test.json").write_text(json.dumps(
        {"basarili": ok, "toplam": len(RESULTS), "adimlar": [{"ad": n, "ok": o, "ayrinti": d} for n, o, d in RESULTS]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
