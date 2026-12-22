"""Konuşma tanıma (ASR): faster-whisper ile yerel (çevrimdışı) Türkçe ses->metin.

Model ilk kullanımda yüklenir (tembel yükleme). Müşteri adları `initial_prompt`
ile modele bağlam olarak verilir; bu, özel isimlerin doğru yazılma olasılığını artırır.
"""
from __future__ import annotations

import time

import numpy as np

from ..config import RECORD_SECONDS, SAMPLE_RATE, WHISPER_LANGUAGE, WHISPER_MODEL

_model = None
_model_name = None


def get_model(name: str = WHISPER_MODEL):
    global _model, _model_name
    if _model is None or _model_name != name:
        from faster_whisper import WhisperModel
        try:
            import torch
            cuda = torch.cuda.is_available()
        except Exception:  # pragma: no cover
            cuda = False
        _model = WhisperModel(name, device="cuda" if cuda else "cpu",
                              compute_type="float16" if cuda else "int8")
        _model_name = name
    return _model


def record(seconds: float = RECORD_SECONDS, samplerate: int = SAMPLE_RATE) -> np.ndarray:
    import sounddevice as sd
    audio = sd.rec(int(seconds * samplerate), samplerate=samplerate, channels=1, dtype="float32")
    sd.wait()
    return audio.flatten()


def transcribe(audio, customer_names: list[str] | None = None, model_name: str = WHISPER_MODEL) -> dict:
    """audio: dosya yolu ya da 16 kHz mono float32 numpy dizisi."""
    model = get_model(model_name)
    prompt = None
    if customer_names:
        prompt = "Cari hesap işlemi. Müşteriler: " + ", ".join(customer_names) + "."
    t0 = time.perf_counter()
    segments, info = model.transcribe(audio, language=WHISPER_LANGUAGE, beam_size=5, vad_filter=True,
                                      initial_prompt=prompt, condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "seconds": time.perf_counter() - t0, "duration": info.duration}
