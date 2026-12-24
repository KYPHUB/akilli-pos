"""Barkodsuz ürün tanıma ve sayma (YOLOv8).

İki çalışma kipi desteklenir:
 - 'ozel'  : 5 sınıflı ince ayarlı model (models/urun_yolov8n.pt)
 - 'coco'  : COCO-80 ön-eğitimli model; yalnızca manav sınıfları süzülür
Hangisinin kullanılacağı models/vision_model.json dosyasındaki seçimle belirlenir
(bkz. scripts/vision_experiments.py). Dosya yoksa ön-eğitimli model kullanılır.
"""
from __future__ import annotations

import json
import time
from collections import Counter, deque
from dataclasses import dataclass
from statistics import median_low

import numpy as np

from ..config import COUNT_WINDOW, MODELS_DIR, VISION_CONF_THRESHOLD, VISION_DUP_IOU

COCO_TO_LABEL = {"banana": "muz", "apple": "elma", "orange": "portakal", "broccoli": "brokoli", "carrot": "havuc"}
CUSTOM_NAMES = {"muz", "elma", "portakal", "brokoli", "havuc"}


@dataclass
class Detection:
    label: str
    confidence: float
    box: tuple[int, int, int, int]  # x1, y1, x2, y2


def _area(b) -> int:
    return (b[2] - b[0]) * (b[3] - b[1])


def _overlap(a, b) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b) -> float:
    """İki kutunun kesişim / birleşim oranı."""
    inter = _overlap(a, b)
    union = _area(a) + _area(b) - inter
    return inter / union if union else 0.0


def is_group(d: Detection, dets: list[Detection]) -> bool:
    """Kutu tek ürünü değil bir yığını mı gösteriyor: içinde aynı üründen en az iki küçük kutu varsa evet."""
    inner = [o for o in dets if o is not d and o.label == d.label and _area(o.box) < 0.6 * _area(d.box)
             and _overlap(d.box, o.box) >= 0.8 * _area(o.box)]
    return len(inner) >= 2


def select(dets: list[Detection], conf: float = VISION_CONF_THRESHOLD, dup_iou: float = VISION_DUP_IOU) -> list[Detection]:
    """Ham tespitlerden sayılacak nesneleri seçer.

    Güveni conf altında kalan kutular elenir. Aynı nesneye ait çift kutulardan (örn. hem elma hem portakal
    denmiş) yalnızca güveni yüksek olan kalır. Bir yığının tamamını çevreleyen grup kutuları sayılmaz.
    """
    kept: list[Detection] = []
    for d in sorted(dets, key=lambda d: -d.confidence):
        if d.confidence >= conf and all(iou(d.box, k.box) < dup_iou for k in kept):
            kept.append(d)
    return [d for d in kept if not is_group(d, kept)]


def count(dets: list[Detection]) -> dict[str, int]:
    """Ürün etiketi başına nesne sayısı."""
    return dict(Counter(d.label for d in dets))


# Bir tanenin yaklaşık ağırlık aralığı (kg). Yalnızca uyarı içindir, fiyatı etkilemez.
PIECE_KG = {"muz": (0.08, 0.30), "elma": (0.08, 0.35), "portakal": (0.05, 0.40), "brokoli": (0.20, 0.90), "havuc": (0.03, 0.30)}


def weight_warning(label: str | None, n: float, kg: float) -> str:
    """Terazideki ağırlık sayılan adetle uyuşmuyorsa uyarı metni, uyuşuyorsa boş metin döndürür."""
    if label not in PIECE_KG or n <= 0:
        return ""
    lo, hi = (n * x for x in PIECE_KG[label])
    if lo <= kg <= hi:
        return ""
    aralik = f"{lo:.2f}-{hi:.2f} kg".replace(".", ",")
    return f"Ağırlık {n:.0f} adet için {'az' if kg < lo else 'fazla'} görünüyor (yaklaşık {aralik} beklenir). Teraziyi ve adedi kontrol edin."


class CountSmoother:
    """Kamerada kareden kareye oynayan sayıyı son karelerin ortancasıyla sabitler."""

    def __init__(self, window: int = COUNT_WINDOW):
        self.frames: deque[dict[str, int]] = deque(maxlen=window)

    def add(self, counts: dict[str, int]) -> dict[str, int]:
        self.frames.append(counts)
        labels = {k for f in self.frames for k in f}
        med = {k: median_low([f.get(k, 0) for f in self.frames]) for k in labels}
        return {k: v for k, v in med.items() if v > 0}

    def reset(self) -> None:
        self.frames.clear()


class ProductDetector:
    def __init__(self, weights: str | None = None, conf: float = VISION_CONF_THRESHOLD, device: str | None = None):
        from ultralytics import YOLO
        sel_file = MODELS_DIR / "vision_model.json"
        if weights is None and sel_file.exists():
            weights = str(MODELS_DIR / json.loads(sel_file.read_text(encoding="utf-8"))["weights"])
        weights = weights or str(MODELS_DIR / "yolov8s.pt")
        self.model = YOLO(weights)
        self.weights = weights
        self.conf = conf
        self.device = device
        names = self.model.names
        self.class_map = {}
        for idx, nm in names.items():
            if nm in COCO_TO_LABEL:
                self.class_map[idx] = COCO_TO_LABEL[nm]
            elif nm in CUSTOM_NAMES:
                self.class_map[idx] = nm
        self.classes = sorted(self.class_map)
        self.last_ms = 0.0

    def detect(self, frame: np.ndarray) -> list[Detection]:
        """Görüntüdeki ürünleri bulur; dönen her kutu sayıma katılan bir nesnedir."""
        t0 = time.perf_counter()
        out = select(self.raw(frame, self.conf), self.conf)
        self.last_ms = (time.perf_counter() - t0) * 1000
        return out

    def raw(self, frame: np.ndarray, conf: float) -> list[Detection]:
        res = self.model.predict(frame, conf=conf, classes=self.classes, verbose=False, device=self.device)[0]
        out = []
        for b in res.boxes:
            cls = int(b.cls)
            x1, y1, x2, y2 = (int(v) for v in b.xyxy[0].tolist())
            out.append(Detection(self.class_map[cls], float(b.conf), (x1, y1, x2, y2)))
        return out

    @staticmethod
    def summarize(dets: list[Detection]) -> dict[str, float]:
        """Etiket başına en yüksek güven (sepete eklenecek ürün önerileri)."""
        best: dict[str, float] = {}
        for d in dets:
            best[d.label] = max(best.get(d.label, 0.0), d.confidence)
        return dict(sorted(best.items(), key=lambda kv: -kv[1]))


def draw(frame: np.ndarray, dets: list[Detection]) -> np.ndarray:
    """Kutuları çizer; her ürün kendi içinde soldan sağa numaralanır (elma 1, elma 2 …)."""
    import cv2
    img = frame.copy()
    no: Counter = Counter()
    for d in sorted(dets, key=lambda d: d.box[0] + d.box[2]):
        no[d.label] += 1
        x1, y1, x2, y2 = d.box
        cv2.rectangle(img, (x1, y1), (x2, y2), (40, 120, 30), 2)
        text = f"{d.label} {no[d.label]}"
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        y = max(y1, th + 8)
        cv2.rectangle(img, (x1, y - th - 8), (x1 + tw + 8, y), (40, 120, 30), -1)
        cv2.putText(img, text, (x1 + 4, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return img
