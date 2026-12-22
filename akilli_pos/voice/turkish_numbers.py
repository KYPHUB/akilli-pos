"""Türkçe sayı ve para tutarı ayrıştırma.

"iki yüz elli lira", "1.250,50 TL", "yüz kırk beş buçuk lira",
"üç bin iki yüz lira kırk kuruş", "ikiyüzelli" gibi ifadeleri float tutara çevirir.
"""
from __future__ import annotations

import re

UNITS = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80, "doksan": 90}
SCALES = {"yüz": 100, "bin": 1000, "milyon": 1_000_000}
ALL_WORDS = {**UNITS, **TENS, **SCALES}
# Bitişik yazımları (ikiyüzelli) bölmek için uzundan kısaya sıralı sözcükler
_SORTED = sorted(ALL_WORDS, key=len, reverse=True)

CURRENCY = {"lira", "tl", "₺", "türk", "liralık", "liralik"}
SUBUNIT = {"kuruş", "kurus", "krş"}


def is_subunit(tok: str) -> bool:
    tok = tok.strip(".'’")
    return any(tok.startswith(s) for s in SUBUNIT)


def tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def split_compound(word: str) -> list[str] | None:
    """'ikiyüzelli' -> ['iki','yüz','elli']; sayı sözcüklerine bölünemiyorsa None."""
    out, i = [], 0
    while i < len(word):
        for w in _SORTED:
            if word.startswith(w, i):
                out.append(w)
                i += len(w)
                break
        else:
            return None
    return out


def words_to_number(words: list[str]) -> float | None:
    if not words:
        return None
    total, current, seen = 0, 0, False
    for w in words:
        if w in UNITS or w in TENS:
            current += ALL_WORDS[w]
            seen = True
        elif w == "yüz":
            current = (current or 1) * 100
            seen = True
        elif w in ("bin", "milyon"):
            total += (current or 1) * SCALES[w]
            current = 0
            seen = True
        else:
            return None
    return float(total + current) if seen else None


def parse_digit_token(tok: str) -> float | None:
    """'1.250,50' / '1250.5' / '250' / '250tl' biçimlerini çözer."""
    tok = tok.strip().rstrip(".").lower().replace("₺", "").replace("tl", "")
    if not tok or not re.fullmatch(r"[\d.,]+", tok):
        return None
    if "," in tok and "." in tok:          # 1.250,50
        tok = tok.replace(".", "").replace(",", ".")
    elif "," in tok:                        # 250,50
        tok = tok.replace(",", ".")
    elif tok.count(".") >= 1 and len(tok.split(".")[-1]) == 3:  # 1.250 (binlik ayırıcı)
        tok = tok.replace(".", "")
    try:
        return float(tok)
    except ValueError:
        return None


def tokenize(text: str) -> list[str]:
    text = tr_lower(text)
    text = re.sub(r"(\d)\s*(tl|₺)\b", r"\1 tl", text)
    text = re.sub(r"[!?;:\"()]", " ", text)
    text = re.sub(r",(?!\d)", " ", text)
    # ASR çıktısındaki cümle sonu noktaları / tireler: "yaz." -> "yaz" (ondalık "72.5" korunur)
    toks = [t.rstrip(".…-") if not re.fullmatch(r"[\d.,]+", t) else t.rstrip(".") for t in text.split()]
    return [t for t in toks if t]


def find_amounts(text: str) -> list[dict]:
    """Metindeki sayısal ifadeleri bulur.

    Dönüş: [{'value': 250.0, 'start': i, 'end': j, 'currency': True}, ...]
    (start/end token indeksleridir). Kuruş ve 'buçuk' birleştirilir.
    """
    toks = tokenize(text)
    found, i = [], 0
    while i < len(toks):
        t = toks[i].strip(".'’")
        val, j = parse_digit_token(t), i + 1
        if val is None:
            words = []
            while j - 1 < len(toks):
                w = toks[j - 1].strip(".'’")
                parts = [w] if w in ALL_WORDS else split_compound(w)
                if not parts:
                    break
                words.extend(parts)
                j += 1
            val = words_to_number(words)
            if val is None:
                i += 1
                continue
            j -= 1
        else:
            j = i + 1
            # "3 bin", "2 milyon": rakam + ölçek sözcüğü
            scaled = 0
            while j < len(toks) and toks[j] in ("bin", "milyon"):
                val *= SCALES[toks[j]]
                scaled = SCALES[toks[j]]
                j += 1
            # "2 bin 250": ölçekten sonra gelen küçük kalan eklenir
            if scaled and j < len(toks):
                rest = parse_digit_token(toks[j])
                if rest is None:
                    k, ws = j, []
                    while k < len(toks) and (toks[k] in ALL_WORDS):
                        ws.append(toks[k])
                        k += 1
                    rest = words_to_number(ws)
                else:
                    k = j + 1
                if rest is not None and rest < scaled:
                    val += rest
                    j = k
        # buçuk
        if j < len(toks) and toks[j].startswith("buçuk"):
            val += 0.5
            j += 1
        currency = False
        if j < len(toks) and toks[j].strip(".'’").split("'")[0] in CURRENCY | {"liraya", "liradan", "lirayı", "liranın"}:
            currency = True
            j += 1
            # ardından kuruş gelebilir: "250 lira 50 kuruş"
            if j < len(toks):
                sub_val, k = parse_digit_token(toks[j]), j + 1
                if sub_val is None:
                    w = toks[j]
                    parts = [w] if w in ALL_WORDS else split_compound(w)
                    if parts:
                        ws, k = list(parts), j + 1
                        while k < len(toks) and (toks[k] in ALL_WORDS):
                            ws.append(toks[k])
                            k += 1
                        sub_val = words_to_number(ws)
                if sub_val is not None and k < len(toks) and is_subunit(toks[k]) and sub_val < 100:
                    val += sub_val / 100
                    j = k + 1
        elif j < len(toks) and is_subunit(toks[j]):
            val = val / 100
            currency = True
            j += 1
        found.append({"value": round(val, 2), "start": i, "end": j, "currency": currency})
        i = j
    return found
