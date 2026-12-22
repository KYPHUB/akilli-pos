"""Sesli komut ayrıştırıcısının metin düzeyinde değerlendirilmesi.

Ölçütler: alan bazlı doğruluk (niyet, tutar, müşteri) ve komut düzeyinde tam doğruluk.
Beklenen değeri null olan alanlarda doğru davranış, alanın 'eksik' işaretlenmesi ya da
belirsiz eşleşme uyarısıyla onaya bırakılmasıdır.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from akilli_pos.voice.command_parser import parse_command  # noqa: E402


def field_ok(cmd, case, field, customers) -> bool:
    exp = case[field]
    if field == "intent":
        return cmd.intent == exp
    if field == "amount":
        return (cmd.amount is None and exp is None) or (cmd.amount is not None and exp is not None
                                                         and abs(cmd.amount - exp) < 0.01)
    # müşteri
    if exp is None:
        return cmd.customer_id is None or any("Birden fazla" in w for w in cmd.warnings)
    return cmd.customer_name == exp and not any("Birden fazla" in w for w in cmd.warnings)


def evaluate(texts_override: list[str] | None = None, verbose: bool = True,
             dataset: str = "voice_commands.json") -> dict:
    data = json.loads((ROOT / "tests" / "data" / dataset).read_text(encoding="utf-8"))
    customers = list(enumerate(data["customers"], start=1))
    res = {"intent": 0, "amount": 0, "customer": 0, "tam": 0}
    errors = []
    for k, case in enumerate(data["commands"]):
        text = texts_override[k] if texts_override else case["text"]
        cmd = parse_command(text, customers)
        oks = {f: field_ok(cmd, case, f, customers) for f in ("intent", "amount", "customer")}
        for f, ok in oks.items():
            res[f] += ok
        res["tam"] += all(oks.values())
        if not all(oks.values()):
            errors.append({"metin": text, "beklenen": {f: case[f] for f in ("intent", "amount", "customer")},
                           "bulunan": {"intent": cmd.intent, "amount": cmd.amount, "customer": cmd.customer_name,
                                       "uyari": cmd.warnings}})
    n = len(data["commands"])
    out = {"komut_sayisi": n, **{f"{k}_dogruluk": round(v / n, 4) for k, v in res.items()}, "hatalar": errors}
    if verbose:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return out


if __name__ == "__main__":
    (ROOT / "results").mkdir(exist_ok=True)
    report = {}
    for name, ds in (("gelistirme_kumesi", "voice_commands.json"), ("ayrik_test_kumesi", "voice_commands_heldout.json")):
        print("==", name)
        report[name] = evaluate(dataset=ds)
    (ROOT / "results" / "voice_parser_eval.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                              encoding="utf-8")
