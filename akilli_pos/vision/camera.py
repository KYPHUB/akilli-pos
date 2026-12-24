"""Kamera kaynağı: bilgisayara bağlı kamera ya da aynı ağdaki telefon (örn. DroidCam).

Kareler ayrı iş parçacığında okunur; ekran her zaman en son kareyi alır, ağ gecikmesi arayüzü dondurmaz.
"""
from __future__ import annotations

import os
import threading
import time

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")   # Windows'ta kameranın geç açılmasını önler

import cv2  # noqa: E402

FIRST_FRAME_SECONDS = 6
MAX_INDEX = 3


def phone_url(text: str) -> str:
    """Telefon uygulamasında yazan adresi tam bağlantıya çevirir: 192.168.1.20 -> http://192.168.1.20:4747/video"""
    t = text.strip().rstrip("/")
    if not t:
        raise ValueError("Telefonda yazan adresi girin.")
    if "://" not in t:
        t = "http://" + t
    scheme, rest = t.split("://", 1)
    if scheme not in ("http", "https") or not rest or any(c.isspace() for c in rest):
        raise ValueError("Adres 192.168.1.20 biçiminde olmalı.")
    host, _, path = rest.partition("/")
    if ":" not in host:
        host += ":4747"
    return f"{scheme}://{host}/{path or 'video'}"


class Camera:
    def __init__(self, url: str | None = None):
        self.url, self.frame, self.error = url, None, ""
        self._stop = threading.Event()
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _sources(self):
        if self.url:
            yield self.url, cv2.CAP_FFMPEG
            return
        for backend in (cv2.CAP_MSMF, cv2.CAP_DSHOW):
            for i in range(MAX_INDEX):
                yield i, backend

    def _run(self):
        for src, backend in self._sources():
            if self._stop.is_set():
                return
            cap = None
            try:
                cap = cv2.VideoCapture(src, backend)
                misses, limit = 0, time.monotonic() + FIRST_FRAME_SECONDS
                while cap.isOpened() and not self._stop.is_set():
                    ok, frame = cap.read()
                    if ok:
                        self.frame, misses = frame, 0
                        self._ready.set()
                        continue
                    misses += 1
                    if (self.frame is None and time.monotonic() > limit) or (self.frame is not None and misses > 50):
                        break
                    time.sleep(0.05)
            except cv2.error:
                pass
            finally:
                if cap is not None:
                    cap.release()
            if self.frame is not None:
                break
        if not self._stop.is_set():
            self.error = "Kamera bağlantısı kesildi." if self.frame is not None else "Kamera bulunamadı."
        self._ready.set()

    def wait(self, seconds: float = 20) -> bool:
        """İlk kareyi bekler; görüntü geldiyse True."""
        self._ready.wait(seconds)
        return self.frame is not None

    def release(self):
        self._stop.set()
