"""İnce ayar deneyleri: ilk denemede (tüm ağ, lr=0.01) ön-eğitimli modelin gerisinde kalındı.
Bu betik omurga dondurma ve düşük öğrenme oranı ile alternatif yapılandırmaları dener.
Seçim DOĞRULAMA kümesi mAP50 değerine göre yapılır; test kümesi yalnızca seçilen model için raporlanır.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(sys.argv[1] if len(sys.argv) > 1 else "D:/datasets/urun5")
RUNS = ROOT / "results" / "runs"
NAMES = ["muz", "elma", "portakal", "brokoli", "havuc"]

CONFIGS = {
    "A_tum_ag_lr0.01": None,  # ilk deneme (train_vision.py), sonuçları runs/finetune altında
    "B_n_dondur10_lr0.001": dict(model="yolov8n.pt", freeze=10, lr0=0.001, optimizer="AdamW", epochs=60),
    "C_n_dondur10_lr0.001_mozaik": dict(model="yolov8n.pt", freeze=10, lr0=0.001, optimizer="AdamW", epochs=60,
                                        mosaic=1.0, mixup=0.1, degrees=10.0),
    "D_s_dondur10_lr0.001": dict(model="yolov8s.pt", freeze=10, lr0=0.001, optimizer="AdamW", epochs=60),
}


def summary(m):
    return {"mAP50": round(float(m.box.map50), 4), "mAP50_95": round(float(m.box.map), 4),
            "precision": round(float(m.box.mp), 4), "recall": round(float(m.box.mr), 4)}


def main():
    out = {}
    for name, cfg in CONFIGS.items():
        if cfg is None:
            w = RUNS / "finetune" / "weights" / "best.pt"
            t = 0.0
        else:
            base = ROOT / "models" / cfg.pop("model")
            t0 = time.time()
            YOLO(str(base) if base.exists() else base.name).train(
                data=str(DATA / "urun5.yaml"), imgsz=640, batch=16, patience=20, seed=42, deterministic=True,
                project=str(RUNS), name=name, exist_ok=True, plots=False, verbose=False, workers=2, **cfg)
            t = (time.time() - t0) / 60
            w = RUNS / name / "weights" / "best.pt"
        m = YOLO(str(w)).val(data=str(DATA / "urun5.yaml"), split="val", plots=False, verbose=False,
                             project=str(RUNS), name=f"{name}_val", exist_ok=True)
        out[name] = {"dogrulama": summary(m), "egitim_dk": round(t, 1), "agirlik": str(w)}
        print(name, out[name], flush=True)
    best = max(out, key=lambda k: out[k]["dogrulama"]["mAP50"])
    m = YOLO(out[best]["agirlik"]).val(data=str(DATA / "urun5.yaml"), split="test", plots=True, verbose=False,
                                       project=str(RUNS), name="secilen_test", exist_ok=True)
    per = {}
    for i, nm in enumerate(NAMES):
        p, r, ap50, ap = m.box.class_result(list(m.box.ap_class_index).index(i))
        per[nm] = {"precision": round(float(p), 4), "recall": round(float(r), 4), "mAP50": round(float(ap50), 4),
                   "mAP50_95": round(float(ap), 4)}
    res = {"deneyler": out, "secilen": best, "secilen_test": {"ortalama": summary(m), "sinif_bazli": per,
                                                              "hiz_ms": {k: round(v, 2) for k, v in m.speed.items()}}}
    (ROOT / "results" / "vision_experiments.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
