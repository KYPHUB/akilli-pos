"""YOLOv8 ince ayar (fine-tuning) ve ön-eğitimli modelle karşılaştırmalı değerlendirme.

Kullanım:  python scripts/train_vision.py --data D:/datasets/urun5 --epochs 80
Çıktılar:  models/urun_yolov8n.pt, results/vision_eval.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
RESULTS = ROOT / "results"
FRUIT80 = [46, 47, 49, 50, 51]
NAMES = ["muz", "elma", "portakal", "brokoli", "havuc"]


def metrics_dict(m, class_ids):
    per = {}
    for i, cid in enumerate(class_ids):
        p, r, ap50, ap = m.box.class_result(list(m.box.ap_class_index).index(cid))
        per[NAMES[i]] = {"precision": round(float(p), 4), "recall": round(float(r), 4),
                         "mAP50": round(float(ap50), 4), "mAP50_95": round(float(ap), 4)}
    mean = {k: round(sum(v[k] for v in per.values()) / len(per), 4) for k in next(iter(per.values()))}
    return {"sinif_bazli": per, "ortalama": mean, "hiz_ms": {k: round(v, 2) for k, v in m.speed.items()}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--model", default="yolov8n.pt")
    args = ap.parse_args()
    data = Path(args.data)
    MODELS.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    base_path = MODELS / args.model
    base = YOLO(str(base_path) if base_path.exists() else args.model)
    if not base_path.exists() and Path(args.model).exists():
        shutil.move(args.model, base_path)

    # 1) Ön-eğitimli (COCO-80) model, test kümesinde yalnızca 5 manav sınıfı
    m0 = base.val(data=str(data / "coco80_test.yaml"), split="val", classes=FRUIT80, imgsz=640,
                  batch=16, plots=False, verbose=False, project=str(RESULTS / "runs"), name="pretrained_test",
                  exist_ok=True)
    pre = metrics_dict(m0, FRUIT80)

    # 2) İnce ayar
    t0 = time.time()
    model = YOLO(str(base_path))
    model.train(data=str(data / "urun5.yaml"), epochs=args.epochs, imgsz=640, batch=16, patience=25,
                seed=42, deterministic=True, project=str(RESULTS / "runs"), name="finetune", exist_ok=True,
                plots=True, verbose=False, workers=2)
    train_min = (time.time() - t0) / 60
    best = RESULTS / "runs" / "finetune" / "weights" / "best.pt"
    shutil.copy(best, MODELS / "urun_yolov8n.pt")

    # 3) İnce ayarlı model test kümesinde
    ft = YOLO(str(MODELS / "urun_yolov8n.pt"))
    m1 = ft.val(data=str(data / "urun5.yaml"), split="test", imgsz=640, batch=16, plots=True, verbose=False,
                project=str(RESULTS / "runs"), name="finetune_test", exist_ok=True)
    fin = metrics_dict(m1, list(range(5)))

    stats = json.loads((data / "dataset_stats.json").read_text(encoding="utf-8"))
    out = {"veri_seti": stats, "epoch": args.epochs, "egitim_suresi_dk": round(train_min, 1),
           "on_egitimli_yolov8n": pre, "ince_ayarli_yolov8n": fin}
    (RESULTS / "vision_eval.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
