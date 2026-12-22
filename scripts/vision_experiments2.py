"""İnce ayar deneyi E: COCO-80 sınıf başlığı korunarak ince ayar + ön-eğitimli modelin doğrulama skoru.

A-D deneylerinde 5 sınıflı yeni bir çıkış katmanı sıfırdan öğrenildiği için 210 eğitim
görüntüsü yetersiz kaldı ve ön-eğitimli modelin gerisinde kalındı. E deneyinde etiketler COCO-80
indeksleriyle verilir; böylece ön-eğitimli sınıf ağırlıkları korunur ve yalnızca uyarlanır.
Tüm adaylar aynı doğrulama kümesinde karşılaştırılır; test kümesi yalnızca seçilen model için raporlanır.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent.parent
SRC = Path("D:/datasets/urun5")
DST = Path("D:/datasets/urun80")
RUNS = ROOT / "results" / "runs"
FRUIT80 = [46, 47, 49, 50, 51]
NAMES = ["muz", "elma", "portakal", "brokoli", "havuc"]


def build():
    if DST.exists():
        shutil.rmtree(DST)
    for split in ("train", "val", "test"):
        shutil.copytree(SRC / "images" / split, DST / "images" / split)
        shutil.copytree(SRC / "labels80" / split, DST / "labels" / split)
    names80 = (SRC / "coco80_test.yaml").read_text(encoding="utf-8").split("names:\n", 1)[1]
    (DST / "urun80.yaml").write_text(f"path: {DST.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\nnames:\n{names80}",
                                     encoding="utf-8")


def summary(m):
    return {"mAP50": round(float(m.box.map50), 4), "mAP50_95": round(float(m.box.map), 4),
            "precision": round(float(m.box.mp), 4), "recall": round(float(m.box.mr), 4)}


def per_class(m):
    out = {}
    for i, cid in enumerate(FRUIT80):
        p, r, ap50, ap = m.box.class_result(list(m.box.ap_class_index).index(cid))
        out[NAMES[i]] = {"precision": round(float(p), 4), "recall": round(float(r), 4), "mAP50": round(float(ap50), 4),
                         "mAP50_95": round(float(ap), 4)}
    return out


def main():
    build()
    data = str(DST / "urun80.yaml")
    res = json.loads((ROOT / "results" / "vision_experiments.json").read_text(encoding="utf-8"))
    pre = YOLO(str(ROOT / "models" / "yolov8n.pt"))
    m = pre.val(data=data, split="val", classes=FRUIT80, plots=False, verbose=False, project=str(RUNS), name="P_val", exist_ok=True)
    res["deneyler"]["P_on_egitimli_coco"] = {"dogrulama": summary(m), "egitim_dk": 0.0, "agirlik": str(ROOT / "models" / "yolov8n.pt")}
    import time
    t0 = time.time()
    YOLO(str(ROOT / "models" / "yolov8n.pt")).train(
        data=data, epochs=40, imgsz=640, batch=16, freeze=10, lr0=0.0005, optimizer="AdamW", patience=15, seed=42,
        deterministic=True, project=str(RUNS), name="E_n_coco80_bas_korunur", exist_ok=True, plots=False, verbose=False,
        workers=2, classes=FRUIT80)
    w = RUNS / "E_n_coco80_bas_korunur" / "weights" / "best.pt"
    m = YOLO(str(w)).val(data=data, split="val", classes=FRUIT80, plots=False, verbose=False, project=str(RUNS),
                         name="E_val", exist_ok=True)
    res["deneyler"]["E_n_coco80_bas_korunur"] = {"dogrulama": summary(m), "egitim_dk": round((time.time() - t0) / 60, 1),
                                                 "agirlik": str(w)}
    for k, v in res["deneyler"].items():
        print(k, v["dogrulama"], flush=True)
    best = max(res["deneyler"], key=lambda k: res["deneyler"][k]["dogrulama"]["mAP50"])
    bw = res["deneyler"][best]["agirlik"]
    coco_space = best in ("P_on_egitimli_coco", "E_n_coco80_bas_korunur")
    if coco_space:
        mt = YOLO(bw).val(data=data, split="test", classes=FRUIT80, plots=True, verbose=False, project=str(RUNS),
                          name="secilen_test", exist_ok=True)
        pc = per_class(mt)
    else:
        mt = YOLO(bw).val(data=str(SRC / "urun5.yaml"), split="test", plots=True, verbose=False, project=str(RUNS),
                          name="secilen_test", exist_ok=True)
        pc = {NAMES[i]: dict(zip(("precision", "recall", "mAP50", "mAP50_95"),
                                 [round(float(x), 4) for x in mt.box.class_result(i)])) for i in range(5)}
    # E ve P için test sonuçları (karşılaştırma tablosu için, seçimi etkilemez)
    extra = {}
    for k in ("P_on_egitimli_coco", "E_n_coco80_bas_korunur"):
        mm = YOLO(res["deneyler"][k]["agirlik"]).val(data=data, split="test", classes=FRUIT80, plots=False, verbose=False,
                                                     project=str(RUNS), name=f"{k}_test", exist_ok=True)
        extra[k] = summary(mm)
    res["secilen"] = best
    res["secilen_test"] = {"ortalama": summary(mt), "sinif_bazli": pc, "hiz_ms": {k: round(v, 2) for k, v in mt.speed.items()}}
    res["bilgi_amacli_test"] = extra
    (ROOT / "results" / "vision_experiments.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    # uygulamanın kullanacağı model
    target = ROOT / "models" / "urun_yolov8n.pt"
    if Path(bw).resolve() != (ROOT / "models" / "yolov8n.pt").resolve():
        shutil.copy(bw, target)
        sel = {"weights": "urun_yolov8n.pt", "deney": best}
    else:
        sel = {"weights": "yolov8n.pt", "deney": best}
    (ROOT / "models" / "vision_model.json").write_text(json.dumps(sel, ensure_ascii=False), encoding="utf-8")
    print("SECILEN", best, res["secilen_test"]["ortalama"], extra)


if __name__ == "__main__":
    main()
