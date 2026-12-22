"""Sesli cari hesap komutlarının ayrıştırılması (kural tabanlı Türkçe NLP).

Girdi: konuşma tanıma çıktısı metin, ör. "Ahmet Yılmaz'ın hesabına 250 lira borç yaz".
Çıktı: işlem tipi (borc / tahsilat), tutar, eşleşen müşteri ve güven skoru.

Aşamalar:
 1. Normalleştirme (Türkçe küçük harf, noktalama temizliği)
 2. Tutar çıkarımı (rakam ve yazıyla sayılar, lira/kuruş/buçuk)
 3. Niyet sınıflandırma (anahtar sözcük sözlüğü + öncelik kuralları)
 4. Müşteri eşleştirme (ek atma + bulanık dize benzerliği, n-gram)
 5. Eksik alan ve güven değerlendirmesi -> kullanıcı onay ekranı
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .turkish_numbers import find_amounts, tokenize, tr_lower

# --- Niyet sözlüğü (kök/biçim -> ağırlık) -------------------------------
TAHSILAT_CUES = {
    "ödeme": 2, "ödedi": 3, "ödeyecek": 0, "öde": 1, "ödendi": 3, "tahsil": 3, "tahsilat": 3, "yatırdı": 3,
    "verdi": 2, "getirdi": 2, "kapattı": 2, "kapat": 2, "düş": 3, "düşür": 3, "mahsup": 3, "aldım": 2,
    "alındı": 2, "ödemesi": 2, "ödemesini": 2, "eksilt": 3, "havale": 3, "eft": 3,
}
BORC_CUES = {
    "borç": 2, "borcu": 1, "borcuna": 2, "borcunu": 0, "borcundan": 0, "veresiye": 3, "yaz": 2, "yazın": 2,
    "yazdır": 2, "ekle": 2, "işle": 1, "kaydet": 1, "aldı": 2, "alışveriş": 2, "götürdü": 3, "hesabına": 1,
    "deftere": 2, "borçlandır": 3, "borçlan": 3, "kaydı": 1,
}
NEGATION = {"değil", "iptal", "vazgeç"}

# Türkçe ad çekim ekleri (uzundan kısaya); kesme işareti olmayan ASR çıktıları için
SUFFIXES = sorted([
    "nın", "nin", "nun", "nün", "ın", "in", "un", "ün",
    "ya", "ye", "na", "ne", "a", "e",
    "dan", "den", "tan", "ten", "ndan", "nden",
    "yı", "yi", "yu", "yü", "ı", "i", "u", "ü", "nı", "ni",
    "la", "le", "yla", "yle", "da", "de", "ta", "te",
    "ın", "ların", "lerin",
], key=len, reverse=True)

FILLER = {"hesabına", "hesabından", "hesaptan", "hesabı", "hesabına", "lütfen", "bey", "hanım", "abi", "abla",
          "amca", "teyze", "olarak", "cari", "müşteri", "müşterinin", "müşteriye", "bugün", "şimdi", "bir", "tane"}

FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def fold(s: str) -> str:
    return tr_lower(s).translate(FOLD)


def strip_suffix(tok: str) -> str:
    tok = tok.replace("’", "'")
    if "'" in tok:
        return tok.split("'")[0]
    for suf in SUFFIXES:
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            return tok[: -len(suf)]
    return tok


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, fold(a), fold(b)).ratio()


@dataclass
class ParsedCommand:
    text: str
    intent: str | None = None           # 'borc' | 'tahsilat'
    amount: float | None = None
    customer_id: int | None = None
    customer_name: str | None = None
    customer_score: float = 0.0
    candidates: list[tuple[int, str, float]] = field(default_factory=list)
    intent_score: float = 0.0
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.missing

    @property
    def confidence(self) -> float:
        if not self.complete:
            return 0.0
        intent_conf = min(1.0, 0.5 + 0.15 * self.intent_score)
        return round(self.customer_score * intent_conf, 3)

    def as_dict(self) -> dict:
        return {"intent": self.intent, "amount": self.amount, "customer_id": self.customer_id,
                "customer_name": self.customer_name, "customer_score": round(self.customer_score, 3),
                "missing": self.missing, "warnings": self.warnings, "confidence": self.confidence}


def _cue_match(base: str, cue: str, min_prefix: int) -> bool:
    if base == cue or (len(cue) >= min_prefix and base.startswith(cue)):
        return True
    # ASR yazım sapmalarına tolerans ("verisiye" ~ "veresiye"): uzun sözcüklerde bulanık eşleşme
    return len(cue) >= 6 and len(base) >= 6 and SequenceMatcher(None, base[:len(cue) + 1], cue).ratio() >= 0.85


def classify_intent(tokens: list[str]) -> tuple[str | None, float]:
    t_score = b_score = 0.0
    joined = " ".join(tokens)
    for tok in tokens:
        base = tok.split("'")[0]
        for cue, w in TAHSILAT_CUES.items():
            if _cue_match(base, cue, 4):
                t_score += w
                break
        if base.startswith("borcun"):
            continue
        for cue, w in BORC_CUES.items():
            if _cue_match(base, cue, 5):
                b_score += w
                break
    # öncelik kuralları
    if re.search(r"borc\w*\s+(öde|kapat)|borcundan\s+düş|borcunu\s+(öde|kapat|kapattı)", joined):
        t_score += 3
    if re.search(r"\w+'?(dan|den|tan|ten)\s+(\S+\s+){0,4}(aldım|alındı|tahsil)", joined):
        t_score += 2
    if any(n in tokens for n in NEGATION):
        return None, 0.0
    if t_score == 0 and b_score == 0:
        return None, 0.0
    if t_score >= b_score:
        return "tahsilat", t_score - b_score + 1
    return "borc", b_score - t_score + 1


def match_customer(tokens: list[str], amount_spans: list[tuple[int, int]],
                   customers: list[tuple[int, str]], threshold: float) -> tuple:
    """Müşteri adı eşleştirme. Dönüş: (id, ad, skor, adaylar, uyarılar)."""
    blocked = {i for s, e in amount_spans for i in range(s, e)}
    words = []
    for i, tok in enumerate(tokens):
        if i in blocked:
            continue
        raw = tok.strip(".,").replace("’", "'")
        base = strip_suffix(raw)
        if base in FILLER or raw in FILLER or len(base) < 2:
            words.append(None)
            continue
        # ek atılmış ve ham biçim birlikte denenir ("kara" -> "kar" hatasını önler)
        words.append((base, raw.split("'")[0]))

    scored = []
    for cid, name in customers:
        parts = tr_lower(name).split()
        n = len(parts)
        best = 0.0
        for i in range(len(words)):
            # tam ad (n sözcük)
            seg = words[i:i + n]
            if len(seg) == n and all(seg):
                sc = sum(max(similarity(v, b) for v in a) for a, b in zip(seg, parts)) / n
                best = max(best, sc)
            # yalnızca ad (ilk sözcük) -> hafif ceza
            if words[i]:
                best = max(best, max(similarity(v, parts[0]) for v in words[i]) * 0.92)
        scored.append((cid, name, round(best, 3)))
    scored.sort(key=lambda x: -x[2])
    warnings = []
    if not scored or scored[0][2] < threshold:
        return None, None, scored[0][2] if scored else 0.0, scored[:3], ["Müşteri adı tanınamadı."]
    top = scored[0]
    # belirsizlik: aynı ada sahip iki müşteri, ya da skorlar çok yakın
    close = [c for c in scored[1:3] if top[2] - c[2] < 0.04]
    if close:
        warnings.append("Birden fazla müşteri eşleşiyor, lütfen onay ekranından seçin.")
    return top[0], top[1], top[2], scored[:3], warnings


def parse_command(text: str, customers: list[tuple[int, str]], threshold: float = 0.72) -> ParsedCommand:
    cmd = ParsedCommand(text=text)
    tokens = tokenize(text)
    amounts = find_amounts(text)
    money = [a for a in amounts if a["currency"]] or amounts
    if money:
        cmd.amount = money[0]["value"]
        if len(money) > 1 and len({a["value"] for a in money}) > 1:
            cmd.warnings.append("Metinde birden fazla tutar var; ilki seçildi.")
    cmd.intent, cmd.intent_score = classify_intent(tokens)
    cid, name, score, cands, warns = match_customer(tokens, [(a["start"], a["end"]) for a in amounts],
                                                     customers, threshold)
    cmd.customer_id, cmd.customer_name, cmd.customer_score, cmd.candidates = cid, name, score, cands
    cmd.warnings.extend(warns)
    if cmd.customer_id is None:
        cmd.missing.append("müşteri")
    if cmd.amount is None or cmd.amount <= 0:
        cmd.missing.append("tutar")
    if cmd.intent is None:
        cmd.missing.append("işlem tipi")
    return cmd
