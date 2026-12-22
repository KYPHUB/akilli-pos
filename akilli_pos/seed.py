"""Demo veritabanı oluşturma: kullanıcılar, ürün kataloğu, müşteriler ve
sentetik iki yıllık satış geçmişi (varsayılan: bugünden iki yıl önce .. dün).
Demo veritabanı her üretildiğinde geçmiş "dün"e kadar uzanır; böylece bugün yapılan satışlar kesintisiz devam eder.

Kullanım:  python -m akilli_pos.seed [--db data/akilli_pos.db]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .config import DB_PATH
from .db import Database
from .forecast.data_gen import ProductProfile, simulate
from .services import auth
from .services.products import make_ean13

# ad, kategori, birim, alış, satış, min stok, tedarik süresi, profil parametreleri, görüntü etiketi
CATALOG = [
    ("Ekmek 250 g", "Fırın", "adet", 9.0, 15.0, 40, 1, dict(base=55, yearly_amp=0.05, dispersion=20)),
    ("Süt 1 L", "Süt Ürünleri", "adet", 34.0, 45.0, 20, 2, dict(base=18, yearly_amp=0.08, dispersion=12)),
    ("Yoğurt 1 kg", "Süt Ürünleri", "adet", 62.0, 80.0, 10, 2, dict(base=10, yearly_amp=0.15, peak_doy=190)),
    ("Beyaz Peynir 500 g", "Süt Ürünleri", "adet", 145.0, 185.0, 6, 3, dict(base=5, yearly_amp=0.1, holiday_boost=1.6)),
    ("Yumurta 10'lu", "Kahvaltılık", "adet", 68.0, 89.0, 10, 2, dict(base=8, yearly_amp=0.08, holiday_boost=1.5)),
    ("Siyah Çay 1 kg", "Kahvaltılık", "adet", 255.0, 320.0, 5, 5, dict(base=4, yearly_amp=0.25, peak_doy=15)),
    ("Türk Kahvesi 100 g", "Kahvaltılık", "adet", 58.0, 75.0, 4, 5, dict(base=3, yearly_amp=0.1, peak_doy=30)),
    ("Toz Şeker 1 kg", "Temel Gıda", "adet", 38.0, 49.0, 8, 4, dict(base=5, yearly_amp=0.1, holiday_boost=2.0)),
    ("Buğday Unu 1 kg", "Temel Gıda", "adet", 27.0, 36.0, 6, 4, dict(base=4, yearly_amp=0.12, peak_doy=350, holiday_boost=2.0)),
    ("Makarna 500 g", "Temel Gıda", "adet", 17.0, 24.0, 12, 4, dict(base=9, yearly_amp=0.1, peak_doy=20, trend=0.08)),
    ("Pirinç 1 kg", "Temel Gıda", "adet", 62.0, 79.0, 5, 4, dict(base=4, yearly_amp=0.08, holiday_boost=1.7)),
    ("Kırmızı Mercimek 1 kg", "Temel Gıda", "adet", 58.0, 74.0, 4, 4, dict(base=2.5, yearly_amp=0.35, peak_doy=15)),
    ("Ayçiçek Yağı 1 L", "Temel Gıda", "adet", 78.0, 99.0, 5, 4, dict(base=3, yearly_amp=0.08, holiday_boost=1.8)),
    ("Zeytinyağı 1 L", "Temel Gıda", "adet", 310.0, 389.0, 3, 6, dict(base=1.2, yearly_amp=0.1, dispersion=4)),
    ("Domates Salçası 830 g", "Temel Gıda", "adet", 72.0, 92.0, 4, 4, dict(base=3, yearly_amp=0.12, peak_doy=40)),
    ("Su 0,5 L", "İçecek", "adet", 4.5, 8.0, 48, 2, dict(base=38, yearly_amp=0.45, peak_doy=205, dispersion=10)),
    ("Su 5 L", "İçecek", "adet", 22.0, 35.0, 10, 2, dict(base=6, yearly_amp=0.35, peak_doy=205)),
    ("Kola 1 L", "İçecek", "adet", 32.0, 45.0, 10, 3, dict(base=9, yearly_amp=0.3, peak_doy=200, holiday_boost=1.8)),
    ("Ayran 300 ml", "İçecek", "adet", 11.0, 18.0, 15, 2, dict(base=12, yearly_amp=0.4, peak_doy=200)),
    ("Meyve Suyu 1 L", "İçecek", "adet", 38.0, 52.0, 6, 3, dict(base=4, yearly_amp=0.2, peak_doy=190, holiday_boost=1.6)),
    ("Dondurma Kornet", "Dondurma", "adet", 18.0, 30.0, 10, 3, dict(base=7, yearly_amp=0.85, peak_doy=205, dispersion=5)),
    ("Patates Cipsi 150 g", "Atıştırmalık", "adet", 28.0, 40.0, 8, 4, dict(base=6, yearly_amp=0.15, peak_doy=200, trend=0.1)),
    ("Bisküvi 300 g", "Atıştırmalık", "adet", 21.0, 30.0, 12, 4, dict(base=10, yearly_amp=0.1, peak_doy=320)),
    ("Sütlü Çikolata 80 g", "Atıştırmalık", "adet", 24.0, 35.0, 15, 4, dict(base=12, yearly_amp=0.2, peak_doy=30, holiday_boost=2.2)),
    ("Salep 200 g", "Kahvaltılık", "adet", 48.0, 65.0, 2, 6, dict(base=0.8, yearly_amp=0.9, peak_doy=20, dispersion=3)),
    ("Çamaşır Deterjanı 3 kg", "Temizlik", "adet", 210.0, 269.0, 3, 7, dict(base=1.5, yearly_amp=0.05, dispersion=4)),
    ("Bulaşık Deterjanı 750 ml", "Temizlik", "adet", 48.0, 64.0, 4, 7, dict(base=2, yearly_amp=0.05, dispersion=5)),
    ("Tuvalet Kağıdı 32'li", "Temizlik", "adet", 245.0, 315.0, 3, 7, dict(base=1.5, yearly_amp=0.05, dispersion=4)),
    ("Kağıt Peçete 100'lü", "Temizlik", "adet", 19.0, 28.0, 5, 7, dict(base=2, yearly_amp=0.1, holiday_boost=1.6)),
    ("Diş Macunu 75 ml", "Kişisel Bakım", "adet", 52.0, 72.0, 3, 7, dict(base=1.2, yearly_amp=0.05, dispersion=4)),
    ("Şampuan 400 ml", "Kişisel Bakım", "adet", 88.0, 119.0, 3, 7, dict(base=1.0, yearly_amp=0.05, dispersion=4)),
    # Barkodsuz manav ürünleri (kg) - kamera ile tanınır
    ("Muz", "Manav", "kg", 52.0, 75.0, 8, 2, dict(base=6, yearly_amp=0.1, peak_doy=60)),
    ("Elma", "Manav", "kg", 22.0, 35.0, 10, 2, dict(base=9, yearly_amp=0.2, peak_doy=300)),
    ("Portakal", "Manav", "kg", 18.0, 30.0, 10, 2, dict(base=8, yearly_amp=0.55, peak_doy=15)),
    ("Brokoli", "Manav", "kg", 38.0, 55.0, 3, 2, dict(base=2, yearly_amp=0.5, peak_doy=10, dispersion=4)),
    ("Havuç", "Manav", "kg", 15.0, 25.0, 5, 2, dict(base=4, yearly_amp=0.3, peak_doy=10)),
]
VISION_LABELS = {"Muz": "muz", "Elma": "elma", "Portakal": "portakal", "Brokoli": "brokoli", "Havuç": "havuc"}

CUSTOMERS = [
    ("Ahmet Yılmaz", "05321112233", 5000), ("Mehmet Demir", "05332223344", 3000), ("Ayşe Kaya", "05443334455", 2500),
    ("Fatma Çelik", "05054445566", 2000), ("Mustafa Şahin", "05365556677", 4000), ("Emine Yıldız", "05426667788", 1500),
    ("Ali Öztürk", "05377778899", 3000), ("Hatice Aydın", "05058889900", 2000), ("Hüseyin Arslan", "05319990011", 5000),
    ("Zeynep Doğan", "05441112244", 2500), ("İbrahim Kılıç", "05352223355", 4000), ("Elif Aslan", "05063334466", 1500),
    ("Murat Çetin", "05384445577", 3000), ("Selin Koç", "05455556688", 2000), ("Hasan Kurt", "05326667799", 3500),
    ("Ali Kara", "05337778800", 2000),
]

DEMO_USERS = [("admin", "Sistem Yöneticisi", "Admin2026!", "yonetici"), ("kasa1", "Kasiyer 1", "Kasa2026!", "kasiyer")]


def build(db_path: Path, seed: int = 2026, start: str | None = None, end: str | None = None) -> Database:
    import datetime as _dt
    end = end or (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
    start = start or (_dt.date.fromisoformat(end) - _dt.timedelta(days=729)).isoformat()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    db = Database(db_path)
    rng = np.random.default_rng(seed)
    for u in DEMO_USERS:
        auth.create_user(db, *u)
    admin = auth.login(db, "admin", "Admin2026!")

    conn = db.conn
    cat_ids, prod_ids, prices, units = {}, {}, {}, {}
    for i, (name, cat, unit, buy, sell, mn, lead, prof, ) in enumerate(CATALOG):
        if cat not in cat_ids:
            cat_ids[cat] = conn.execute("INSERT INTO categories(name) VALUES (?)", (cat,)).lastrowid
        barcode = None if unit == "kg" else make_ean13(f"8690{rng.integers(100, 999)}{i + 1:05d}")
        pid = conn.execute(
            """INSERT INTO products(barcode, name, category_id, unit, purchase_price, sale_price, stock_qty,
                                    min_stock, lead_time_days, vision_label) VALUES (?,?,?,?,?,?,0,?,?,?)""",
            (barcode, name, cat_ids[cat], unit, buy, sell, mn, lead, VISION_LABELS.get(name)),
        ).lastrowid
        prod_ids[name], prices[name], units[name] = pid, sell, unit
    cust_ids = [conn.execute("INSERT INTO customers(name, phone, credit_limit) VALUES (?,?,?)", c).lastrowid
                for c in CUSTOMERS]
    conn.commit()

    profiles = [ProductProfile(name=c[0], **c[7]) for c in CATALOG]
    demand = simulate(profiles, start, end, seed=seed)
    # kg ürünlerde miktar 100 g çözünürlükte
    kg_mask = demand["product"].map(units).eq("kg")
    demand.loc[kg_mask, "qty"] = demand.loc[kg_mask, "qty"] * rng.uniform(0.85, 1.15, kg_mask.sum())
    demand["qty"] = np.where(kg_mask, demand["qty"].round(1), demand["qty"])

    # Stok simülasyonu: haftalık (Salı) tedarik, hedef stok = 12 günlük ortalama talep
    base = {p.name: p.base for p in profiles}
    stock = {n: (round(base[n] * 14, 1) if units[n] == 'kg' else float(round(base[n] * 14))) for n in prod_ids}
    stock_mv, sales_rows, item_rows, acct_rows = [], [], [], []
    start_ts = pd.Timestamp(start)
    for n, q in stock.items():
        stock_mv.append((prod_ids[n], q, "alis", None, (start_ts - pd.Timedelta(days=1)).strftime("%Y-%m-%d 08:00:00")))

    sale_id = 0
    by_day = demand.groupby("day")
    for day, g in by_day:
        if day.dayofweek == 1:  # Salı günleri tedarik
            for n in prod_ids:
                target = base[n] * 12
                if stock[n] < target:
                    q = round(target - stock[n], 1 if units[n] == "kg" else 0)
                    stock[n] += q
                    stock_mv.append((prod_ids[n], q, "alis", None, day.strftime("%Y-%m-%d 07:30:00")))
        # günün talebini fişlere dağıt
        n_receipts = max(10, int(rng.poisson(g["qty"].sum() / 3.2)))
        receipts = [[] for _ in range(n_receipts)]
        for _, r in g.iterrows():
            q = min(r["qty"], stock[r["product"]])  # stok yoksa satış kaybı
            if q <= 0:
                continue
            if units[r["product"]] == "kg":
                parts = max(1, int(q // 1.2))
                splits = rng.dirichlet(np.ones(parts)) * q
                chunks = [round(s, 2) for s in splits if s >= 0.05]
            else:
                k = int(q)
                idx = rng.integers(0, n_receipts, k)
                chunks = list(np.bincount(idx, minlength=n_receipts)[np.bincount(idx, minlength=n_receipts) > 0].astype(float))
            for ch in chunks:
                receipts[rng.integers(0, n_receipts)].append((r["product"], float(ch)))
            stock[r["product"]] = round(stock[r["product"]] - sum(chunks), 3)
        open_sec = 8 * 3600
        times = np.sort(rng.integers(open_sec, 22 * 3600, n_receipts))
        for rec, sec in zip(receipts, times):
            if not rec:
                continue
            sale_id += 1
            ts = (day + pd.Timedelta(seconds=int(sec))).strftime("%Y-%m-%d %H:%M:%S")
            total = round(sum(prices[p] * q for p, q in rec), 2)
            u = rng.random()
            ptype = "kart" if u < 0.56 else ("nakit" if u < 0.93 else "veresiye")
            cid = int(rng.choice(cust_ids)) if ptype == "veresiye" else None
            sales_rows.append((sale_id, ts, 2, cid, ptype, total))
            for p, q in rec:
                src = "kamera" if units[p] == "kg" else "barkod"
                item_rows.append((sale_id, prod_ids[p], q, prices[p], round(prices[p] * q, 2), src))
                stock_mv.append((prod_ids[p], -q, "satis", sale_id, ts))
            if ptype == "veresiye":
                acct_rows.append((cid, "borc", total, f"Satış #{sale_id}", "satis", sale_id, 2, ts))
        # haftalık tahsilatlar (Cumartesi): borçların bir kısmı ödenir
        if day.dayofweek == 5:
            for cid in cust_ids:
                if rng.random() < 0.45:
                    acct_rows.append((cid, "tahsilat", -1, "Tahsilat", "manuel", None, 2,
                                      day.strftime("%Y-%m-%d 18:00:00")))

    conn.executemany("INSERT INTO sales(id, created_at, user_id, customer_id, payment_type, total) VALUES (?,?,?,?,?,?)",
                     sales_rows)
    conn.executemany("INSERT INTO sale_items(sale_id, product_id, qty, unit_price, line_total, source) VALUES (?,?,?,?,?,?)",
                     item_rows)
    conn.executemany("INSERT INTO stock_movements(product_id, qty_change, type, ref_id, created_at) VALUES (?,?,?,?,?)",
                     stock_mv)
    # tahsilat tutarları: o ana kadarki bakiyenin %40-90'ı, yuvarlanmış
    balances = {c: 0.0 for c in cust_ids}
    final_rows = []
    for row in sorted(acct_rows, key=lambda r: r[7]):
        cid, typ, amt = row[0], row[1], row[2]
        if typ == "tahsilat":
            amt = round(balances[cid] * rng.uniform(0.4, 0.9) / 10) * 10
            if amt <= 0:
                continue
            balances[cid] -= amt
        else:
            balances[cid] += amt
        final_rows.append((cid, typ, amt) + row[3:])
    conn.executemany("""INSERT INTO account_movements(customer_id, type, amount, description, source, sale_id, user_id, created_at)
                        VALUES (?,?,?,?,?,?,?,?)""", final_rows)
    for n, pid in prod_ids.items():
        conn.execute("UPDATE products SET stock_qty = (SELECT ROUND(SUM(qty_change), 3) FROM stock_movements WHERE product_id = ?) WHERE id = ?",
                     (pid, pid))
    conn.commit()
    db.audit(admin.id, "demo_veri", f"satis={sale_id}")
    from .services import expiry
    expiry.demo_batches(db)
    demand.to_csv(db_path.parent / "talep_simulasyonu.csv", index=False, encoding="utf-8")
    from .forecast import service
    if Path(db_path).resolve() == Path(DB_PATH).resolve():   # başka bir veritabanı uygulamanın modelini ezmesin
        service.train(db)
    service.export_sample(db, db_path.parent / "ornek_satis.csv")
    return db


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--start", default=None, help="YYYY-AA-GG (varsayılan: bitişten 2 yıl önce)")
    ap.add_argument("--end", default=None, help="YYYY-AA-GG (varsayılan: dün). Rapordaki sonuçlar: 2026-11-30")
    a = ap.parse_args()
    d = build(Path(a.db), start=a.start, end=a.end)
    print("satış:", d.scalar("SELECT COUNT(*) FROM sales"), "kalem:", d.scalar("SELECT COUNT(*) FROM sale_items"),
          "ciro:", round(d.scalar("SELECT SUM(total) FROM sales")), "TL")
