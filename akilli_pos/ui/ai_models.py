"""Yapay zekâ modellerinin arka planda önceden yüklenmesi.

Görüntü (YOLO) ve ses (Whisper) modelleri ilk kullanımda yüklenirse arayüz 10-20 saniye
donar. Bu sınıf modelleri uygulama açılır açılmaz ayrı bir iş parçacığında yükler ve küçük bir
deneme çıkarımıyla ısıtır. Arayüz hazır olma durumunu `changed` sinyalinden izler.
"""
from __future__ import annotations

import sys
import threading

from PyQt6.QtCore import QObject, pyqtSignal


class AIModels(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.detector = None
        self.whisper_ready = False
        self.vision_error = None
        self.voice_error = None
        self.state = {"vision": "bekliyor", "voice": "bekliyor"}
        self._lock = threading.Lock()

    # ---------------------------------------------------------- yükleme
    def preload(self) -> None:
        # modeller yüklenirken arayüz iş parçacığı sırasını 5 ms yerine 0,2 ms'de geri alır, pencere takılmaz
        sys.setswitchinterval(0.0002)
        threading.Thread(target=self._load_all, daemon=True, name="ai-preload").start()

    def _load_all(self) -> None:
        try:  # tahmin ekranı ilk açılışta kütüphane yüklenmesini beklemesin
            from ..forecast import service  # noqa: F401
        except Exception as e:  # noqa: BLE001 - hata olursa tahmin ekranı da gösterir
            print("Tahmin modülü önceden yüklenemedi:", e)
        self._load_vision()
        self._load_voice()

    def _load_vision(self) -> None:
        self.state["vision"] = "yükleniyor"
        self.changed.emit()
        try:
            import numpy as np
            from ..vision.detector import ProductDetector
            det = ProductDetector()
            det.detect(np.zeros((480, 640, 3), dtype=np.uint8))  # ısıtma (GPU/CPU ilk çağrı maliyeti)
            self.detector = det
            self.state["vision"] = "hazır"
        except Exception as e:  # noqa: BLE001
            self.vision_error = str(e)
            self.state["vision"] = "hata"
        self.changed.emit()

    def _load_voice(self) -> None:
        self.state["voice"] = "yükleniyor"
        self.changed.emit()
        try:
            import numpy as np
            from ..voice import asr
            asr.get_model()
            asr.transcribe(np.zeros(16000, dtype="float32"))  # ısıtma
            self.whisper_ready = True
            self.state["voice"] = "hazır"
        except Exception as e:  # noqa: BLE001
            self.voice_error = str(e)
            self.state["voice"] = "hata"
        self.changed.emit()

    # ---------------------------------------------------------- erişim
    def get_detector(self):
        """Hazırsa hazır modeli, değilse (yükleme bitmeden çağrıldıysa) bekleyerek modeli döndürür."""
        with self._lock:
            if self.detector is None:
                from ..vision.detector import ProductDetector
                self.detector = ProductDetector()
            return self.detector

    def summary(self) -> str:
        return f"Görüntü modeli: {self.state['vision']}   |   Ses modeli: {self.state['voice']}"


MODELS = AIModels()
