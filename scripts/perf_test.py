"""Performans ve yük testleri.

1. Barkod sorgusu: demo veritabanı ve 100.000 ürünlü yük veritabanı
2. Satış kaydı (5 kalem, transaction) gecikmesi ve saniyedeki satış sayısı
3. Rapor sorguları (60 bin fiş, 177 bin kalem)
4. Tahmin modeli eğitim / tahmin süresi
5. YOLOv8 çıkarım süresi (GPU ve CPU) ve GPU güç tüketimi
Çıktı: results/perf.json
"""
from __future__ import annotations

import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from akilli_pos.db import Database  # noqa: E402
from akilli_pos.services import auth, products, sales, stock  # noqa: E402


def timed(fn, n):
    ts = []
    for i in range(n):
        t0 = time.perf_counter()
        fn(i)
        ts.append((time.perf_counter() - t0) * 1000)
    ts.sort()
    return {"ort_ms": round(statistics.mean(ts), 3), "p95_ms": round(ts[int(0.95 * len(ts)) - 1], 3),
            "maks_ms": round(ts[-1], 3), "n": n}


class PowerSampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.samples, self.stop = [], False

    def run(self):
        while not self.stop:
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=power.draw,utilization.gpu", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout.strip().split(",")
                self.samples.append((float(out[0]), float(out[1])))
            except Exception:
                pass
            time.sleep(0.2)


def gpu_idle_power(seconds=4):
    s = PowerSampler()
    s.start()
    time.sleep(seconds)
    s.stop = True
    s.join()
    return round(statistics.mean(p for p, _ in s.samples), 1) if s.samples else None


def main():
    res = {}
    tmp = Path(tempfile.mkdtemp())
    demo = tmp / "demo.db"
    shutil.copy(ROOT / "data" / "akilli_pos.db", demo)
    db = Database(demo)
    user = auth.login(db, "kasa1", "Kasa2026!")
    codes = [r["barcode"] for r in db.query("SELECT barcode FROM products WHERE barcode IS NOT NULL")]
    res["barkod_sorgu_demo"] = timed(lambda i: products.get_by_barcode(db, codes[i % len(codes)]), 5000)

    # 100.000 ürünlü yük veritabanı
    big = Database(tmp / "big.db")
    rows = [(products.make_ean13(f"86{i:010d}"), f"Ürün {i}", 10.0, 100.0) for i in range(100_000)]
    big.conn.executemany("INSERT INTO products(barcode, name, sale_price, stock_qty) VALUES (?,?,?,?)", rows)
    big.conn.commit()
    rng = np.random.default_rng(0)
    pick = [rows[j][0] for j in rng.integers(0, len(rows), 5000)]
    res["barkod_sorgu_100bin_urun"] = timed(lambda i: products.get_by_barcode(big, pick[i]), 5000)
    t0 = time.perf_counter()
    products.search(big, "Ürün 9999")
    res["urun_arama_100bin_LIKE_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # satış kaydı
    prods = db.query("SELECT * FROM products WHERE unit='adet'")
    def one_sale(i):
        cart = sales.Cart()
        for k in range(5):
            cart.add(prods[(i * 5 + k) % len(prods)], 1, "barkod")
        sales.complete_sale(db, user, cart, "kart", allow_negative_stock=True)
    res["satis_kaydi_5_kalem"] = timed(one_sale, 500)
    res["satis_kaydi_5_kalem"]["satis_per_sn"] = round(1000 / res["satis_kaydi_5_kalem"]["ort_ms"], 1)
    res["stok_tutarlilik_hatasi"] = len(stock.check_consistency(db))

    # rapor sorguları
    res["rapor_gunluk_ciro_30g"] = timed(lambda i: stock.revenue_by_day(db, 30), 20)
    res["rapor_en_cok_satan_30g"] = timed(lambda i: stock.top_products(db, 30), 20)
    res["rapor_cari_bakiyeler"] = timed(lambda i: db.query("SELECT * FROM customer_balances"), 50)
    res["veritabani"] = {"fis": db.scalar("SELECT COUNT(*) FROM sales"), "kalem": db.scalar("SELECT COUNT(*) FROM sale_items"),
                         "boyut_mb": round((ROOT / "data" / "akilli_pos.db").stat().st_size / 1e6, 1)}

    # tahmin
    from akilli_pos.forecast import service
    t0 = time.perf_counter()
    m = service.train(db, path=tmp / "m.joblib")
    res["tahmin_model_egitim_sn"] = round(time.perf_counter() - t0, 2)
    t0 = time.perf_counter()
    service.forecast_all(db, m)
    res["tahmin_36_urun_14_gun_sn"] = round(time.perf_counter() - t0, 2)

    # YOLO
    import cv2
    from akilli_pos.vision.detector import ProductDetector
    imgs = [cv2.imread(str(p)) for p in sorted(Path("D:/datasets/urun5/images/test").glob("*.jpg"))[:40]]
    res["gpu_bosta_guc_w"] = gpu_idle_power()
    for dev in ("0", "cpu"):
        det = ProductDetector(device=dev)
        det.detect(imgs[0])
        sampler = PowerSampler()
        sampler.start()
        r = timed(lambda i: det.detect(imgs[i % len(imgs)]), 200)
        sampler.stop = True
        sampler.join()
        r["fps"] = round(1000 / r["ort_ms"], 1)
        if dev == "0" and sampler.samples:
            r["gpu_guc_ort_w"] = round(statistics.mean(p for p, _ in sampler.samples), 1)
            r["gpu_kullanim_ort_yuzde"] = round(statistics.mean(u for _, u in sampler.samples), 1)
        res[f"yolo_cikarim_{'gpu' if dev == '0' else 'cpu'}"] = r
    res["yolo_agirlik"] = Path(det.weights).name
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
    except Exception:
        gpu = "-"
    import platform
    res["donanim"] = {"cpu": platform.processor(), "gpu": gpu, "python": platform.python_version()}
    (ROOT / "results" / "perf.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    db.close()
    big.close()


if __name__ == "__main__":
    main()
