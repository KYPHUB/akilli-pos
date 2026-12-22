"""Veritabanındaki satış geçmişinden talep tahmini ve sipariş önerisi üretimi."""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..config import FORECAST_HORIZON_DAYS, MODELS_DIR, SERVICE_LEVEL_Z
from ..db import Database
from .models import MLForecaster, make_features, reorder_suggestion

MODEL_PATH = MODELS_DIR / "talep_hgb.joblib"


def history_frame(db: Database) -> pd.DataFrame:
    """Ürün x gün tam ızgarası (satış olmayan günler 0)."""
    df = pd.read_sql_query(
        """SELECT date(s.created_at) AS day, si.product_id AS product, SUM(si.qty) AS qty
           FROM sale_items si JOIN sales s ON s.id = si.sale_id GROUP BY day, product""", db.conn)
    if df.empty:
        return df
    df["day"] = pd.to_datetime(df["day"])
    days = pd.date_range(df["day"].min(), df["day"].max(), freq="D")
    prods = df["product"].unique()
    grid = pd.MultiIndex.from_product([days, prods], names=["day", "product"]).to_frame(index=False)
    return grid.merge(df, on=["day", "product"], how="left").fillna({"qty": 0.0})


def train(db: Database, path: Path = MODEL_PATH) -> MLForecaster:
    hist = history_frame(db)
    model = MLForecaster("hgb").fit(make_features(hist))
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return model


def load_or_train(db: Database) -> MLForecaster:
    if MODEL_PATH.exists():
        return joblib.load(MODEL_PATH)
    return train(db)


def forecast_all(db: Database, model: MLForecaster | None = None,
                 horizon: int = FORECAST_HORIZON_DAYS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tüm ürünler için önümüzdeki `horizon` günün tahmini ve sipariş önerileri.

    Dönüş: (günlük tahmin tablosu, ürün bazlı öneri tablosu)
    """
    model = model or load_or_train(db)
    hist = history_frame(db)
    last = hist["day"].max()
    ff = _predict_future(hist, model, horizon)

    products = {r["id"]: r for r in db.query("SELECT * FROM products WHERE is_active = 1")}
    recs = []
    for pid, g in ff.groupby("product"):
        p = products.get(int(pid))
        if p is None:
            continue
        recent = hist[(hist["product"] == pid) & (hist["day"] > last - pd.Timedelta(days=56))]["qty"]
        sigma = float(recent.std()) if len(recent) > 1 else 0.0
        sug = reorder_suggestion(g["tahmin"].values, sigma, p["stock_qty"], p["lead_time_days"], z=SERVICE_LEVEL_Z)
        recs.append({"product_id": int(pid), "urun": p["name"], "birim": p["unit"], "stok": p["stock_qty"],
                     "tahmin_7g": round(float(g["tahmin"].values[:7].sum()), 1),
                     "tahmin_14g": round(float(g["tahmin"].sum()), 1),
                     "gecmis_14g": round(float(recent.tail(14).sum()), 1), **sug})
    rec = pd.DataFrame(recs).sort_values(["siparis_gerekli", "siparis_miktari"], ascending=[False, False])
    return ff[["day", "product", "tahmin"]], rec


def _predict_future(hist: pd.DataFrame, model: MLForecaster, horizon: int) -> pd.DataFrame:
    last = hist["day"].max()
    future_days = pd.date_range(last + pd.Timedelta(days=1), periods=horizon, freq="D")
    fut = pd.MultiIndex.from_product([future_days, hist["product"].unique()], names=["day", "product"]).to_frame(index=False)
    fut["qty"] = np.nan
    feats = make_features(pd.concat([hist, fut], ignore_index=True), horizon=horizon)
    ff = feats[feats["day"] > last].copy()
    ff["tahmin"] = model.predict(ff)
    return ff


# ---------------------------------------------------------------- dışarıdan veri (CSV / Excel)
MIN_DAYS = 42
_COLS = {
    "day": ("tarih", "date", "gun", "gün", "day", "satis_tarihi"),
    "product": ("urun", "ürün", "urun_adi", "ürün adı", "product", "item", "ad"),
    "qty": ("miktar", "adet", "qty", "quantity", "satis", "satış", "satis_miktari"),
}


class DataError(ValueError):
    pass


def read_sales_file(path: str | Path) -> pd.DataFrame:
    """Kullanıcının satış dosyasını okur ve (day, product, qty) günlük ızgaraya çevirir.

    Beklenen sütunlar: tarih, ürün, miktar (adları Türkçe/İngilizce, büyük/küçük harf fark etmez).
    Aynı gün ve ürün için birden fazla satır varsa toplanır; satış olmayan günler 0 kabul edilir.
    """
    path = Path(path)
    try:
        if path.suffix.lower() in (".xlsx", ".xls"):
            raw = pd.read_excel(path)
        else:
            raw = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig")
    except Exception as e:  # noqa: BLE001
        raise DataError(f"Dosya tablo olarak okunamadı ({type(e).__name__}). CSV veya Excel dosyası seçin.") from e
    lower = {c.strip().lower(): c for c in raw.columns}
    cols = {}
    for key, names in _COLS.items():
        hit = next((lower[n] for n in names if n in lower), None)
        if hit is None:
            raise DataError(f"Dosyada '{names[0]}' sütunu bulunamadı. Gerekli sütunlar: tarih, urun, miktar. "
                            f"Dosyadaki sütunlar: {', '.join(map(str, raw.columns))}")
        cols[key] = hit
    df = raw[[cols["day"], cols["product"], cols["qty"]]].copy()
    df.columns = ["day", "product", "qty"]
    df["day"] = pd.to_datetime(df["day"], dayfirst=True, errors="coerce")
    df["qty"] = pd.to_numeric(df["qty"].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    df["product"] = df["product"].astype(str).str.strip()
    df = df.dropna()
    if df.empty:
        raise DataError("Dosyada okunabilen satır yok. Tarih ve miktar biçimlerini kontrol edin.")
    df["day"] = df["day"].dt.normalize()
    df = df.groupby(["day", "product"], as_index=False)["qty"].sum()
    days = pd.date_range(df["day"].min(), df["day"].max(), freq="D")
    if len(days) < MIN_DAYS:
        raise DataError(f"Tahmin için en az {MIN_DAYS} günlük satış geçmişi gerekir. Dosyada {len(days)} gün var.")
    grid = pd.MultiIndex.from_product([days, df["product"].unique()], names=["day", "product"]).to_frame(index=False)
    return grid.merge(df, on=["day", "product"], how="left").fillna({"qty": 0.0})


def forecast_file(path: str | Path, model: MLForecaster, horizon: int = FORECAST_HORIZON_DAYS):
    """Dışarıdan yüklenen satış verisi için ürün bazında tahmin. Dönüş: (geçmiş, günlük tahmin, özet)."""
    hist = read_sales_file(path)
    ff = _predict_future(hist, model, horizon)
    last = hist["day"].max()
    rows = []
    for prod, g in ff.groupby("product"):
        recent = hist[(hist["product"] == prod) & (hist["day"] > last - pd.Timedelta(days=14))]["qty"]
        rows.append({"urun": prod, "gecmis_14g": round(float(recent.sum()), 1),
                     "tahmin_7g": round(float(g["tahmin"].values[:7].sum()), 1),
                     "tahmin_14g": round(float(g["tahmin"].sum()), 1)})
    summary = pd.DataFrame(rows).sort_values("tahmin_14g", ascending=False)
    return hist, ff[["day", "product", "tahmin"]], summary


def export_sample(db: Database, path: str | Path, days: int = 180, n_products: int = 6) -> Path:
    """Deneme için örnek satış dosyası (tarih, urun, miktar) üretir."""
    hist = history_frame(db)
    names = {r["id"]: r["name"] for r in db.query("SELECT id, name FROM products")}
    last = hist["day"].max()
    pick = (hist[hist["day"] > last - pd.Timedelta(days=days)].groupby("product")["qty"].sum()
            .sort_values(ascending=False).index[:n_products * 3:3])
    out = hist[(hist["day"] > last - pd.Timedelta(days=days)) & hist["product"].isin(pick)].copy()
    out["urun"] = out["product"].map(names)
    out = out.rename(columns={"day": "tarih", "qty": "miktar"})[["tarih", "urun", "miktar"]]
    out["tarih"] = out["tarih"].dt.strftime("%d.%m.%Y")
    path = Path(path)
    out.to_csv(path, index=False, sep=";", encoding="utf-8-sig")
    return path
