"""F deneyi: ince ayarsız ön-eğitimli YOLOv8s'in doğrulama ve (seçilirse) test ölçümü.

Sayma özelliği eklenirken YOLOv8s de aday gösterilmiştir. Seçim kuralı öncekiyle aynıdır: en yüksek doğrulama mAP@0,5.
Etiketler ve ölçüm yöntemi vision_experiments2.py ile aynıdır.
"""
from __future__ import annotations

import json
from pathlib import Path

from ultralytics import YOLO
from vision_experiments2 import DST, FRUIT80, ROOT, RUNS, per_class, summary

KEY = "F_on_egitimli_yolov8s"


def main():
    path = ROOT / "results" / "vision_experiments.json"
    res = json.loads(path.read_text(encoding="utf-8"))
    weights = ROOT / "models" / "yolov8s.pt"

    def val(split, plots=False):
        return YOLO(str(weights)).val(data=str(DST / "urun80.yaml"), split=split, classes=FRUIT80, plots=plots, verbose=False,
                                      project=str(RUNS), name=f"F_{split}", exist_ok=True, workers=0)

    res["deneyler"][KEY] = {"dogrulama": summary(val("val")), "egitim_dk": 0.0, "agirlik": str(weights)}
    best = max(res["deneyler"], key=lambda k: res["deneyler"][k]["dogrulama"]["mAP50"])
    print({k: v["dogrulama"]["mAP50"] for k, v in res["deneyler"].items()}, "SEÇİLEN", best)
    if best == KEY:
        m = val("test")
        res["secilen"] = KEY
        res["secilen_test"] = {"ortalama": summary(m), "sinif_bazli": per_class(m),
                               "hiz_ms": {k: round(v, 2) for k, v in m.speed.items()}}
        (ROOT / "models" / "vision_model.json").write_text(json.dumps({"weights": weights.name, "deney": KEY}), encoding="utf-8")
        print(json.dumps(res["secilen_test"], ensure_ascii=False))
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
