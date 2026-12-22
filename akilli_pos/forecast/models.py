"""Stok talep tahmini modelleri.

Doğrudan (direct) çok adımlı tahmin yaklaşımı kullanılır: h = 14 günlük ufuk için
tüm gecikme (lag) öznitelikleri en az h gün geriden alınır. Böylece tahmin anında
henüz gerçekleşmemiş bir değer modele asla girmez (veri sızıntısı olmaz).

Karşılaştırılan yöntemler:
 - Naif (son gözlem)            - Mevsimsel naif (7 gün önce)
 - Hareketli ortalama (28 gün)  - Ridge regresyon
 - Rastgele orman               - Histogram tabanlı gradyan artırma (HGB)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data_gen import holiday_flags

HORIZON = 14
FEATURES = ["lag14", "lag21", "lag28", "lag35", "roll7_h", "roll28_h", "roll91_h", "std28_h",
            "dow", "month", "doy_sin", "doy_cos", "eve", "holiday", "level"]


def make_features(df: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """df: day, product, qty (günlük, eksiksiz tarih dizisi)."""
    out = []
    for prod, g in df.sort_values("day").groupby("product", sort=False):
        g = g.copy()
        q = g["qty"]
        for lag in (14, 21, 28, 35):
            g[f"lag{lag}"] = q.shift(max(lag, horizon))
        shifted = q.shift(horizon)
        g["roll7_h"] = shifted.rolling(7).mean()
        g["roll28_h"] = shifted.rolling(28).mean()
        g["roll91_h"] = shifted.rolling(91, min_periods=28).mean()
        g["std28_h"] = shifted.rolling(28).std()
        # ürün düzeyi: ölçek bağımsız öğrenme için hedef ve gecikmeler bu değere bölünür
        g["level"] = g["roll91_h"].clip(lower=0.1)
        out.append(g)
    f = pd.concat(out, ignore_index=True)
    f["dow"] = f["day"].dt.dayofweek
    f["month"] = f["day"].dt.month
    doy = f["day"].dt.dayofyear
    f["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    f["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    eve, hol = holiday_flags(pd.DatetimeIndex(f["day"]))
    f["eve"], f["holiday"] = eve, hol
    return f


def _scaled(X: pd.DataFrame) -> pd.DataFrame:
    X = X.copy()
    for c in ("lag14", "lag21", "lag28", "lag35", "roll7_h", "roll28_h", "roll91_h", "std28_h"):
        X[c] = X[c] / X["level"]
    return X


class MLForecaster:
    """Tüm ürünler için tek (global) model; hedef ürün düzeyine göre ölçeklenir."""

    def __init__(self, kind: str = "hgb", seed: int = 42):
        self.kind = kind
        if kind == "hgb":
            self.model = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                                       l2_regularization=1.0, random_state=seed)
        elif kind == "rf":
            self.model = RandomForestRegressor(n_estimators=300, min_samples_leaf=5, n_jobs=-1, random_state=seed)
        elif kind == "ridge":
            self.model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
        else:
            raise ValueError(kind)

    def fit(self, feats: pd.DataFrame) -> "MLForecaster":
        d = feats.dropna(subset=FEATURES + ["qty"])
        self.model.fit(_scaled(d[FEATURES]), d["qty"] / d["level"])
        return self

    def predict(self, feats: pd.DataFrame) -> np.ndarray:
        X = feats[FEATURES]
        return np.clip(self.model.predict(_scaled(X)) * X["level"].values, 0, None)


def baseline_forecast(history: np.ndarray, horizon: int, kind: str) -> np.ndarray:
    """Tahmin anına (origin) kadarki geçmişten h günlük temel yöntem tahmini."""
    if kind == "naif":
        return np.full(horizon, history[-1], dtype=float)
    if kind == "mevsimsel_naif":            # geçen haftanın aynı günü
        week = history[-7:]
        return np.array([week[i % 7] for i in range(horizon)], dtype=float)
    if kind == "hareketli_ort":
        return np.full(horizon, history[-28:].mean(), dtype=float)
    raise ValueError(kind)


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    e = y - p
    return {"MAE": float(np.mean(np.abs(e))), "RMSE": float(np.sqrt(np.mean(e ** 2))),
            "WAPE": float(np.sum(np.abs(e)) / max(np.sum(y), 1e-9))}


def reorder_suggestion(daily_forecast: np.ndarray, sigma_daily: float, stock: float, lead_time: int,
                       review_days: int = 7, z: float = 1.65) -> dict:
    """Güvenlik stoğu ve sipariş önerisi.

    SS  = z * σ_d * sqrt(L)
    ROP = Σ_{i<L} talep_i + SS
    Q   = max(0, Σ_{i<L+R} talep_i + SS - stok)
    """
    L = max(1, int(lead_time))
    horizon = min(len(daily_forecast), L + review_days)
    ss = z * sigma_daily * np.sqrt(L)
    rop = float(np.sum(daily_forecast[:L]) + ss)
    need = float(np.sum(daily_forecast[:horizon]) + ss - stock)
    return {"guvenlik_stogu": round(float(ss), 2), "yeniden_siparis_noktasi": round(rop, 2),
            "siparis_miktari": round(max(0.0, need), 2), "siparis_gerekli": stock <= rop}
