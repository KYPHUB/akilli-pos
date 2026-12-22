"""Sentetik satış geçmişi üreticisi.

Gerçek bir işletmenin satış verisine erişilemediğinden, prototipi ve tahmin
modellerini sınamak için KOBİ ölçekli bir marketi taklit eden günlük satış verisi
üretilir. Model bileşenleri:

    talep(t) = taban * trend(t) * haftalık(gün) * yıllık(t) * bayram(t) * kampanya(t) * gürültü

 - trend: ürün bazında yıllık -%10 .. +%15 doğrusal değişim
 - haftalık: Cuma-Cumartesi yüksek, Pazartesi düşük profil
 - yıllık: ürüne özgü genlik ve faz (ör. dondurma yazın, çay/salep kışın)
 - bayram: dini bayram arifesinde artış, bayram günlerinde düşüş
 - kampanya: rastgele 5-7 günlük indirim dönemleri (%30-60 artış)
 - gürültü: negatif binom dağılımı (aşırı yayılımlı sayım verisi)

Tüm rastgelelik sabit tohumla (seed) üretilir; sonuçlar tekrarlanabilirdir.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Ramazan ve Kurban bayramları (Diyanet takvimi)
HOLIDAYS = [
    ("2025-03-30", "2025-04-01"), ("2025-06-06", "2025-06-09"),
    ("2026-03-20", "2026-03-22"), ("2026-05-27", "2026-05-30"),
    ("2027-03-09", "2027-03-11"), ("2027-05-16", "2027-05-19"),
]
WEEKLY = np.array([0.85, 0.92, 0.95, 1.00, 1.12, 1.25, 0.91])  # Pzt..Paz


@dataclass
class ProductProfile:
    name: str
    base: float              # ortalama günlük satış (adet ya da kg)
    yearly_amp: float = 0.1  # yıllık mevsimsellik genliği
    peak_doy: int = 200      # mevsimsel tepe günü (yılın günü)
    trend: float = 0.0       # yıllık oransal değişim
    holiday_boost: float = 1.4
    dispersion: float = 8.0  # negatif binom r parametresi (küçük -> daha gürültülü)


def holiday_factor(dates: pd.DatetimeIndex, boost: float) -> np.ndarray:
    f = np.ones(len(dates))
    for start, end in HOLIDAYS:
        s, e = pd.Timestamp(start), pd.Timestamp(end)
        eve = (dates >= s - pd.Timedelta(days=3)) & (dates < s)
        during = (dates >= s) & (dates <= e)
        f[eve] *= boost
        f[during] *= 0.7
    return f


def holiday_flags(dates: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    eve = np.zeros(len(dates), dtype=int)
    during = np.zeros(len(dates), dtype=int)
    for start, end in HOLIDAYS:
        s, e = pd.Timestamp(start), pd.Timestamp(end)
        eve |= ((dates >= s - pd.Timedelta(days=3)) & (dates < s)).astype(int)
        during |= ((dates >= s) & (dates <= e)).astype(int)
    return eve, during


def simulate(profiles: list[ProductProfile], start: str = "2024-12-01", end: str = "2026-11-30",
             seed: int = 2026) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, end, freq="D")
    n = len(dates)
    t_years = np.arange(n) / 365.0
    doy = dates.dayofyear.values
    rows = []
    for p in profiles:
        trend = 1 + p.trend * t_years
        yearly = 1 + p.yearly_amp * np.cos(2 * np.pi * (doy - p.peak_doy) / 365.25)
        weekly = WEEKLY[dates.dayofweek.values]
        promo = np.ones(n)
        for _ in range(rng.integers(3, 7)):
            s = rng.integers(0, n - 7)
            promo[s:s + rng.integers(5, 8)] *= rng.uniform(1.3, 1.6)
        mu = p.base * trend * yearly * weekly * holiday_factor(dates, p.holiday_boost) * promo
        mu = np.clip(mu, 0.05, None)
        # negatif binom: ortalama mu, aşırı yayılım r
        r = p.dispersion
        qty = rng.negative_binomial(r, r / (r + mu))
        rows.append(pd.DataFrame({"day": dates, "product": p.name, "qty": qty.astype(float), "promo": (promo > 1).astype(int)}))
    return pd.concat(rows, ignore_index=True)
