"""Whisper small modelinin ekran kartı olmadan (CPU, int8) komut başına süresi. Çıktı: results/asr_cpu.json"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from faster_whisper import WhisperModel  # noqa: E402

m = WhisperModel("small", device="cpu", compute_type="int8")
files = sorted((ROOT / "data" / "tts" / "heldout").glob("*.wav"))[:20]
run = lambda f: " ".join(s.text for s in m.transcribe(str(f), language="tr", beam_size=5, vad_filter=True)[0])  # noqa: E731
run(files[0])
ts = []
for f in files:
    t = time.perf_counter()
    run(f)
    ts.append(time.perf_counter() - t)
out = {"komut": len(ts), "ort_sn": round(sum(ts) / len(ts), 2), "maks_sn": round(max(ts), 2)}
(ROOT / "results" / "asr_cpu.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print(out)
