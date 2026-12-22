"""Talep tahmini yöntemlerinin kayan başlangıçlı (rolling-origin) geriye dönük testi.

Son 8 hafta, her biri 14 günlük 4 tahmin penceresine bölünür. Her pencerede modeller
yalnızca pencere başlangıcına kadarki veriyle eğitilir ve sonraki 14 gün tahmin edilir.
Çıktı: results/forecast_eval.json ve results/forecast_*.png
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from akilli_pos.db import Database  # noqa: E402
from akilli_pos.forecast.models import (HORIZON, MLForecaster, baseline_forecast, make_features,  # noqa: E402
                                        metrics)
from akilli_pos.forecast.service import history_frame  # noqa: E402

METHODS = ["naif", "mevsimsel_naif", "hareketli_ort", "ridge", "rf", "hgb"]
LABELS = {"naif": "Naif", "mevsimsel_naif": "Mevsimsel naif", "hareketli_ort": "Hareketli ort. (28g)",
          "ridge": "Ridge regresyon", "rf": "Rastgele orman", "hgb": "Gradyan artırma (HGB)"}


def main() -> None:
    # Raporlardaki sonuçlar sabit tarihli veriyle (2024-12-01 .. 2026-11-30) üretilir
    import tempfile
    from akilli_pos.seed import build
    db = build(Path(tempfile.mkdtemp()) / "eval.db", start="2024-12-01", end="2026-11-30")
    names = {r["id"]: r["name"] for r in db.query("SELECT id, name FROM products")}
    hist = history_frame(db)
    feats = make_features(hist)
    last = hist["day"].max()
    origins = [last - pd.Timedelta(days=14 * k) for k in (4, 3, 2, 1)]
    preds = {m: [] for m in METHODS}
    actual, keys, fit_times = [], [], {}
    for origin in origins:
        window = (feats["day"] > origin) & (feats["day"] <= origin + pd.Timedelta(days=HORIZON))
        test = feats[window].sort_values(["product", "day"])
        actual.append(test["qty"].values)
        keys.append(test[["day", "product"]])
        train = feats[feats["day"] <= origin]
        for kind in ("ridge", "rf", "hgb"):
            t0 = time.perf_counter()
            m = MLForecaster(kind).fit(train)
            fit_times.setdefault(kind, []).append(time.perf_counter() - t0)
            preds[kind].append(m.predict(test))
        for kind in ("naif", "mevsimsel_naif", "hareketli_ort"):
            out = []
            for pid, g in test.groupby("product", sort=False):
                h = hist[(hist["product"] == pid) & (hist["day"] <= origin)].sort_values("day")["qty"].values
                out.append(baseline_forecast(h, len(g), kind))
            preds[kind].append(np.concatenate(out))
    y = np.concatenate(actual)
    k = pd.concat(keys, ignore_index=True)
    res = {LABELS[m]: {kk: round(v, 4) for kk, v in metrics(y, np.concatenate(preds[m])).items()} for m in METHODS}

    # ürün bazında WAPE (HGB vs mevsimsel naif)
    k["y"] = y
    for m in ("hgb", "mevsimsel_naif", "hareketli_ort"):
        k[m] = np.concatenate(preds[m])
    per = {}
    for pid, g in k.groupby("product"):
        per[names[int(pid)]] = {m: round(float(np.abs(g["y"] - g[m]).sum() / max(g["y"].sum(), 1e-9)), 3)
                                for m in ("hgb", "mevsimsel_naif", "hareketli_ort")}
    # 14 günlük toplam talep düzeyinde hata (sipariş kararı bu toplamı kullanır)
    k["win"] = np.repeat(np.arange(len(origins)), [len(a) for a in actual])
    for m in METHODS:
        if m not in k:
            k[m] = np.concatenate(preds[m])
    agg = k.groupby(["win", "product"])[["y"] + METHODS].sum()
    total14 = {LABELS[m]: round(float(np.abs(agg["y"] - agg[m]).sum() / agg["y"].sum()), 4) for m in METHODS}
    better = sum(v["hgb"] < min(v["mevsimsel_naif"], v["hareketli_ort"]) for v in per.values())

    out = {"pencere_sayisi": len(origins), "ufuk_gun": HORIZON, "urun_sayisi": int(hist["product"].nunique()),
           "test_gozlem": int(len(y)), "egitim_gun": int((origins[0] - hist["day"].min()).days),
           "yontemler": res, "toplam14_wape": total14, "egitim_suresi_sn": {kk: round(float(np.mean(v)), 2) for kk, v in fit_times.items()},
           "hgb_en_iyi_urun_sayisi": int(better), "urun_bazli_wape": per}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "forecast_eval.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({kk: v for kk, v in out.items() if kk != "urun_bazli_wape"}, ensure_ascii=False, indent=2))

    # Model seçimi: test pencerelerinden önceki 4 doğrulama penceresi
    secim = {}
    for ad, ks in (("dogrulama", (8, 7, 6, 5)), ("test", (4, 3, 2, 1))):
        parts = []
        for o in [last - pd.Timedelta(days=14 * q) for q in ks]:
            te = feats[(feats["day"] > o) & (feats["day"] <= o + pd.Timedelta(days=14))].sort_values(["product", "day"])
            ma = np.concatenate([baseline_forecast(
                hist[(hist["product"] == pid) & (hist["day"] <= o)].sort_values("day")["qty"].values, len(g),
                "hareketli_ort") for pid, g in te.groupby("product", sort=False)])
            h = MLForecaster("hgb").fit(feats[feats["day"] <= o]).predict(te)
            parts.append(pd.DataFrame({"o": o, "product": te["product"].values, "y": te["qty"].values, "h": h,
                                       "m": ma}))
        t = pd.concat(parts)
        secim[ad] = {}
        for lab, w in (("HGB", 1.0), ("HGB+HO (0.5)", 0.5), ("Hareketli ort.", 0.0)):
            t["p"] = w * t["h"] + (1 - w) * t["m"]
            a = t.groupby(["o", "product"])[["y", "p"]].sum()
            secim[ad][lab] = {"MAE": round(float((t["y"] - t["p"]).abs().mean()), 4),
                              "WAPE14": round(float((a["y"] - a["p"]).abs().sum() / a["y"].sum()), 4)}
    (ROOT / "results" / "forecast_validation.json").write_text(json.dumps(secim, ensure_ascii=False, indent=2),
                                                               encoding="utf-8")
    print(json.dumps(secim, ensure_ascii=False, indent=2))

    # Grafik 1: yöntem karşılaştırması
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    labels = list(res)
    ax.bar(labels, [res[l]["MAE"] for l in labels], color=["#9aa5b1"] * 3 + ["#6c8ebf", "#4f7cbf", "#1f4e8c"])
    for i, l in enumerate(labels):
        ax.text(i, res[l]["MAE"], f"{res[l]['MAE']:.2f}", ha="center", va="bottom", fontsize=8)
    ax.set_ylabel("MAE (birim/gün)")
    ax.set_title("Tahmin yöntemlerinin karşılaştırılması (4 pencere x 14 gün, 36 ürün)", fontsize=10)
    plt.xticks(rotation=20, ha="right", fontsize=8)
    fig.tight_layout()
    fig.savefig(ROOT / "results" / "forecast_comparison.png", dpi=200)

    # Grafik 2: örnek ürünler, gerçek vs tahmin
    fig, axes = plt.subplots(2, 1, figsize=(7.5, 5.2), sharex=True)
    for ax, pname in zip(axes, ("Su 0,5 L", "Siyah Çay 1 kg")):
        pid = [i for i, n in names.items() if n == pname][0]
        g = k[k["product"] == pid].sort_values("day")
        h = hist[(hist["product"] == pid) & (hist["day"] > origins[0] - pd.Timedelta(days=42))]
        ax.plot(h["day"], h["qty"], color="#b0b7bf", lw=1, label="Gerçek satış")
        ax.plot(g["day"], g["hgb"], color="#1f4e8c", lw=1.6, label="HGB tahmini")
        ax.plot(g["day"], g["mevsimsel_naif"], color="#d9822b", lw=1, ls="--", label="Mevsimsel naif")
        for o in origins:
            ax.axvline(o, color="#ddd", lw=0.8)
        ax.set_title(pname, fontsize=9)
        ax.set_ylabel("Adet/gün", fontsize=8)
    axes[0].legend(fontsize=7, loc="upper right")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(ROOT / "results" / "forecast_examples.png", dpi=200)


if __name__ == "__main__":
    main()
