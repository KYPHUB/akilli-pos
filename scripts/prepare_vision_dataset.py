"""Barkodsuz ürün tanıma için veri seti hazırlama.

COCO 2017 doğrulama kümesinden (5000 görüntü) manav ürünü sınıflarını içeren
görüntüler seçilir, YOLO formatına dönüştürülür ve sabit tohumla
%70 eğitim / %15 doğrulama / %15 test olarak ayrılır.

Ayrıca ön-eğitimli 80 sınıflı modeli aynı test görüntülerinde karşılaştırmak için
test etiketlerinin COCO-80 sınıf indeksli bir kopyası üretilir.

Kullanım:  python scripts/prepare_vision_dataset.py --coco D:/datasets/coco --out D:/datasets/urun5
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path

# COCO kategori id -> (yeni sınıf id, Türkçe ad, COCO-80 YOLO indeksi)
CLASS_MAP = {
    52: (0, "muz", 46),
    53: (1, "elma", 47),
    55: (2, "portakal", 49),
    56: (3, "brokoli", 50),
    57: (4, "havuc", 51),
}
MIN_BOX_AREA_FRAC = 0.0005  # çok küçük (≈ 15x15 px altı) kutular etiket gürültüsü sayılır


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coco", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    coco = Path(args.coco)
    out = Path(args.out)
    ann = json.loads((coco / "annotations" / "instances_val2017.json").read_text(encoding="utf-8"))
    images = {im["id"]: im for im in ann["images"]}
    coco80_names = [c["name"] for c in sorted(ann["categories"], key=lambda c: c["id"])]

    boxes = defaultdict(list)
    for a in ann["annotations"]:
        if a["category_id"] not in CLASS_MAP or a.get("iscrowd", 0):
            continue
        im = images[a["image_id"]]
        x, y, w, h = a["bbox"]
        if (w * h) / (im["width"] * im["height"]) < MIN_BOX_AREA_FRAC:
            continue
        boxes[a["image_id"]].append((a["category_id"], (x + w / 2) / im["width"], (y + h / 2) / im["height"],
                                     w / im["width"], h / im["height"]))

    ids = sorted(boxes)
    random.Random(args.seed).shuffle(ids)
    n = len(ids)
    splits = {"train": ids[: int(n * 0.70)], "val": ids[int(n * 0.70): int(n * 0.85)], "test": ids[int(n * 0.85):]}

    if out.exists():
        shutil.rmtree(out)
    stats = {}
    for split, sid in splits.items():
        for sub in ("images", "labels", "labels80"):
            (out / sub / split).mkdir(parents=True, exist_ok=True)
        cnt = Counter()
        for iid in sid:
            fname = images[iid]["file_name"]
            shutil.copy(coco / "val2017" / fname, out / "images" / split / fname)
            lines, lines80 = [], []
            for cat, cx, cy, w, h in boxes[iid]:
                new_id, name, idx80 = CLASS_MAP[cat]
                cnt[name] += 1
                lines.append(f"{new_id} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")
                lines80.append(f"{idx80} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")
            stem = Path(fname).stem
            (out / "labels" / split / f"{stem}.txt").write_text("\n".join(lines), encoding="utf-8")
            (out / "labels80" / split / f"{stem}.txt").write_text("\n".join(lines80), encoding="utf-8")
        stats[split] = {"goruntu": len(sid), "nesne": dict(cnt)}

    names = [v[1] for v in sorted(CLASS_MAP.values())]
    (out / "urun5.yaml").write_text(
        f"path: {out.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n" + "".join(f"  {i}: {nm}\n" for i, nm in enumerate(names)), encoding="utf-8")

    # COCO-80 indeksli test kopyası (ön-eğitimli model karşılaştırması için)
    t80 = out / "test80"
    (t80 / "images" / "test").mkdir(parents=True, exist_ok=True)
    (t80 / "labels" / "test").mkdir(parents=True, exist_ok=True)
    for f in (out / "images" / "test").iterdir():
        shutil.copy(f, t80 / "images" / "test" / f.name)
    for f in (out / "labels80" / "test").iterdir():
        shutil.copy(f, t80 / "labels" / "test" / f.name)
    (out / "coco80_test.yaml").write_text(
        f"path: {t80.as_posix()}\ntrain: images/test\nval: images/test\n"
        f"names:\n" + "".join(f"  {i}: {nm}\n" for i, nm in enumerate(coco80_names)), encoding="utf-8")

    (out / "dataset_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
