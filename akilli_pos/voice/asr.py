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


VIRTUAL = ("droidcam", "virtual", "sanal", "stereo mix", "stereo kar", "birincil ses", "primary sound")
SILENCE_PEAK = 0.002     # tepe değeri bunun altındaysa mikrofondan ses gelmiyordur
level = 0.0              # kayıt sırasında o anki ses tepe değeri (arayüz gösterir)


class NoSound(RuntimeError):
    """Mikrofon açıldı ama ses gelmedi."""


def input_devices() -> list[tuple[int, str]]:
    """Kullanılabilir mikrofonlar (numara, ad). Sanal aygıtlar listenin sonundadır."""
    import sounddevice as sd
    sd._terminate()      # uygulama açıkken takılan mikrofon da görünsün
    sd._initialize()
    apis = [a["name"] for a in sd.query_hostapis()]
    api = next((i for i, n in enumerate(apis) if "DirectSound" in n), sd.default.hostapi)
    found = [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["hostapi"] == api and d["max_input_channels"] > 0
             and not d["name"].lower().startswith(("birincil", "primary"))]
    return sorted(found, key=lambda x: is_virtual(x[1]))


def is_virtual(name: str) -> bool:
    return any(v in name.lower() for v in VIRTUAL)


def record(seconds: float = RECORD_SECONDS, samplerate: int = SAMPLE_RATE, device: int | None = None) -> np.ndarray:
    global level
    import sounddevice as sd
    parts, need, got = [], int(seconds * samplerate), 0
    try:
        with sd.InputStream(samplerate=samplerate, channels=1, dtype="float32", device=device) as st:
            while got < need:
                data, _ = st.read(min(samplerate // 10, need - got))
                parts.append(data[:, 0].copy())
                got += len(data)
                level = float(np.abs(data).max())
    finally:
        level = 0.0
    return prepare(np.concatenate(parts))


def prepare(audio: np.ndarray) -> np.ndarray:
    """Ses gelmediyse uyarır, kısık sesi yükseltir."""
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    if peak < SILENCE_PEAK:
        raise NoSound("Mikrofondan ses gelmedi. Başka bir mikrofon seçin ya da klavyedeki mikrofon kapatma tuşunu kontrol edin.")
    return audio * min(0.5 / peak, 40.0) if peak < 0.3 else audio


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
