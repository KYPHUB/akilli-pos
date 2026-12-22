"""Konuşma tanıma + ayrıştırma uçtan uca değerlendirmesi.

Test sesleri Windows'un Türkçe TTS sesi (Microsoft Tolga) ile üretilmiştir
(scripts/tts_generate.ps1). Mağaza ortamını taklit etmek için ayrıca 10 dB SNR
beyaz gürültü eklenmiş kopyalar da sınanır.

Ölçütler: WER (kelime hata oranı), gerçek zaman faktörü (RTF = işlem süresi / ses süresi),
ayrıştırıcının alan bazlı ve tam doğruluğu.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import jiwer
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_voice_parser import evaluate  # noqa: E402

from akilli_pos.voice import asr  # noqa: E402
from akilli_pos.voice.turkish_numbers import tr_lower  # noqa: E402


def norm(t: str) -> str:
    t = tr_lower(t).replace("’", "'")
    t = re.sub(r"[^\w\s']", " ", t)
    return " ".join(t.split())


def load(path: Path, snr_db: float | None, rng) -> np.ndarray:
    audio, sr = sf.read(path, dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        idx = np.linspace(0, len(audio) - 1, int(len(audio) * 16000 / sr))
        audio = np.interp(idx, np.arange(len(audio)), audio).astype("float32")
    if snr_db is not None:
        p = np.mean(audio ** 2)
        audio = audio + rng.normal(0, np.sqrt(p / 10 ** (snr_db / 10)), len(audio)).astype("float32")
    return audio


def run(model: str, dataset: str, wav_dir: Path, prompt: bool, snr: float | None) -> dict:
    data = json.loads((ROOT / "tests" / "data" / dataset).read_text(encoding="utf-8"))
    names = data["customers"] if prompt else None
    rng = np.random.default_rng(0)
    hyps, refs, proc, dur = [], [], 0.0, 0.0
    asr.get_model(model)  # yükleme süresi ölçüme katılmasın
    for i, case in enumerate(data["commands"]):
        audio = load(wav_dir / f"{i:03d}.wav", snr, rng)
        t0 = time.perf_counter()
        r = asr.transcribe(audio, names, model_name=model)
        proc += time.perf_counter() - t0
        dur += len(audio) / 16000
        hyps.append(r["text"])
        refs.append(case["text"])
    wer = jiwer.wer([norm(x) for x in refs], [norm(x) for x in hyps])
    parse = evaluate(texts_override=hyps, verbose=False, dataset=dataset)
    return {"model": model, "isim_istemi": prompt, "gurultu_snr_db": snr, "WER": round(wer, 4),
            "RTF": round(proc / dur, 3), "ort_sure_sn": round(proc / len(hyps), 2),
            "niyet": parse["intent_dogruluk"], "tutar": parse["amount_dogruluk"],
            "musteri": parse["customer_dogruluk"], "tam": parse["tam_dogruluk"],
            "ornek_cikti": list(zip(refs[:6], hyps[:6])), "hatalar": parse["hatalar"]}


def main():
    out = []
    held = ROOT / "data" / "tts" / "heldout"
    configs = [("base", True, None), ("small", False, None), ("small", True, None), ("medium", True, None),
               ("small", True, 10.0)]
    for model, prompt, snr in configs:
        r = run(model, "voice_commands_heldout.json", held, prompt, snr)
        print({k: v for k, v in r.items() if k not in ("ornek_cikti", "hatalar")}, flush=True)
        out.append(r)
    (ROOT / "results" / "asr_eval.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
