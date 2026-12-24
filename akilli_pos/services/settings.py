"""Anahtar-değer biçiminde uygulama ayarları."""
from __future__ import annotations

import json

from ..db import Database

DEFAULTS = {
    "theme": "light",
    "store_name": "Akıllı Market",
    "guide_seen": False,
    "microphone": "",        # boşsa uygun mikrofon kendiliğinden seçilir
    "camera_url": "",        # telefon kamerasının ağ adresi
    "expiry_enabled": True,
    "expiry_rules": [[7, 10], [3, 25], [1, 40]],   # SKT'ye en çok n gün kaldıysa % indirim
}


def get(db: Database, key: str):
    raw = db.scalar("SELECT value FROM settings WHERE key = ?", (key,))
    return DEFAULTS.get(key) if raw is None else json.loads(raw)


def put(db: Database, key: str, value) -> None:
    db.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, json.dumps(value, ensure_ascii=False)))
