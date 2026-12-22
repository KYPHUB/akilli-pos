"""Kamerayla ürün saymanın değerlendirilmesi.

Her görüntüde, görüntüde bulunan her ürün sınıfı için gerçek adet (COCO etiketleri) ile modelin saydığı adet
karşılaştırılır. Sayma eşiği yalnızca doğrulama kümesinde seçilir (en düşük ortalama mutlak hata), sonuç test
kümesinde raporlanır.

Kullanım:  python scripts/eval_count.py --data D:/datasets/urun5
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from akilli_pos.vision.detector import ProductDetector, count, select  # noqa: E402

NAMES = ["muz", "elma", "portakal", "brokoli", "havuc"]
THRESHOLDS = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45]
NEAR = 0.01  # ürünün her nesnesi görüntünün en az %1'i kadarsa "yakın çekim" sayılır
GROUPS = {"1-3": (1, 3), "4-9": (4, 9), "10+": (10, 999)}


def load(det, root: Path, split: str):
    """[(gerçek adetler, sınıf başına en küçük nesnenin görüntüye oranı, ham tespitler)]"""
    out = []
    for f in sorted((root / "images" / split).glob("*.jpg")):
        lab = (root / "labels" / split / f"{f.stem}.txt").read_text(encoding="utf-8").split("\n")
        gt = Counter(NAMES[int(line.split()[0])] for line in lab if line.strip())
        small = {}
        for line in filter(str.strip, lab):
            c, _, _, w, h = line.split()
            small[NAMES[int(c)]] = min(small.get(NAMES[int(c)], 1.0), float(w) * float(h))
        out.append((gt, small, det.raw(cv2.imread(str(f)), min(THRESHOLDS))))
    return out


def pairs(data, thr):
    """(sınıf, gerçek, sayılan, en küçük nesne oranı): görüntüde bulunan veya modelin bulduğu her sınıf için bir satır."""
    rows = []
    for gt, small, raw in data:
        pr = count(select(raw, conf=thr))
        rows += [(k, gt.get(k, 0), pr.get(k, 0), small.get(k, 0)) for k in set(gt) | set(pr)]
    return rows


def metrics(rows):
    g, p = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
    e = np.abs(g - p)
    return {"ornek": len(rows), "gercek_toplam": int(g.sum()), "sayilan_toplam": int(p.sum()),
            "MAE": round(float(e.mean()), 3), "tam_dogru": round(float((e == 0).mean()), 4),
            "en_cok_1_hata": round(float((e <= 1).mean()), 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="D:/datasets/urun5")
    a = ap.parse_args()
    det = ProductDetector()
    val = load(det, Path(a.data), "val")
    sweep = {f"{t:.2f}": metrics(pairs(val, t)) for t in THRESHOLDS}
    best = min(THRESHOLDS, key=lambda t: (sweep[f"{t:.2f}"]["MAE"], -t))
    rows = pairs(load(det, Path(a.data), "test"), best)
    res = {"dogrulama_esik_taramasi": sweep, "secilen_esik": best, "test": metrics(rows),
           "test_adet_grubu": {k: metrics([r for r in rows if lo <= r[1] <= hi]) for k, (lo, hi) in GROUPS.items()},
           "test_yakin_cekim": metrics([r for r in rows if r[3] >= NEAR]),
           "test_yanlis_bulunan_sinif": sum(1 for r in rows if r[1] == 0),
           "test_sinif": {n: metrics([r for r in rows if r[0] == n]) for n in NAMES}}
    (ROOT / "results" / "count_eval.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
