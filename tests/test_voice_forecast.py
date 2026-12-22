"""Sesli komut ayrıştırma ve stok tahmini birim testleri."""
import numpy as np
import pandas as pd
import pytest

from akilli_pos.forecast.data_gen import ProductProfile, simulate
from akilli_pos.forecast.models import MLForecaster, baseline_forecast, make_features, metrics, reorder_suggestion
from akilli_pos.voice.command_parser import parse_command
from akilli_pos.voice.turkish_numbers import find_amounts

CUSTOMERS = [(1, "Ahmet Yılmaz"), (2, "Mehmet Demir"), (3, "Ali Öztürk"), (4, "Ali Kara")]


@pytest.mark.parametrize("text,value", [
    ("iki yüz elli lira", 250), ("bin lira", 1000), ("üç bin iki yüz", 3200), ("1.250,50 TL", 1250.5),
    ("yüz kırk beş buçuk lira", 145.5), ("75 lira 50 kuruş", 75.5), ("ikiyüzelli lira", 250),
    ("3 bin lira", 3000), ("on iki bin", 12000), ("89,90 lira", 89.9),
])
def test_turkish_amounts(text, value):
    assert find_amounts(text)[0]["value"] == pytest.approx(value)


def test_parse_debt_command():
    c = parse_command("Ahmet Yılmaz'ın hesabına 250 lira borç yaz", CUSTOMERS)
    assert (c.intent, c.amount, c.customer_id) == ("borc", 250, 1) and c.complete


def test_parse_payment_command():
    c = parse_command("Mehmet Demir'den 1500 TL tahsil edildi", CUSTOMERS)
    assert (c.intent, c.amount, c.customer_id) == ("tahsilat", 1500, 2)


def test_ambiguous_first_name_flagged():
    c = parse_command("Ali'ye 100 lira veresiye yaz", CUSTOMERS)
    assert any("Birden fazla" in w for w in c.warnings)


def test_missing_amount_reported():
    c = parse_command("Ahmet Yılmaz'a borç yaz", CUSTOMERS)
    assert "tutar" in c.missing and not c.complete and c.confidence == 0


def test_unknown_customer_reported():
    c = parse_command("Kemal Sunal 100 lira ödedi", CUSTOMERS)
    assert "müşteri" in c.missing


def test_cancel_word_blocks_intent():
    assert parse_command("Ahmet Yılmaz 100 lira borç yazma iptal", CUSTOMERS).intent is None


# --- tahmin -----------------------------------------------------------------
@pytest.fixture(scope="module")
def sim():
    return simulate([ProductProfile("A", 20, 0.3), ProductProfile("B", 3, 0.1)], "2025-01-01", "2026-06-30", seed=1)


def test_simulation_is_reproducible(sim):
    again = simulate([ProductProfile("A", 20, 0.3), ProductProfile("B", 3, 0.1)], "2025-01-01", "2026-06-30", seed=1)
    pd.testing.assert_frame_equal(sim, again)


def test_features_have_no_leakage(sim):
    f = make_features(sim)
    a = f[f["product"] == "A"].reset_index(drop=True)
    # lag14 değeri 14 gün önceki gerçek satış olmalı
    assert a.loc[100, "lag14"] == a.loc[86, "qty"]
    assert a.loc[100, "roll7_h"] == pytest.approx(a.loc[80:86, "qty"].mean())


def test_ml_model_fits_and_beats_naive(sim):
    f = make_features(sim)
    cut = f["day"].max() - pd.Timedelta(days=28)
    tr, te = f[f["day"] <= cut], f[f["day"] > cut].dropna(subset=["lag35", "roll28_h"])
    p = MLForecaster("hgb").fit(tr).predict(te)
    assert (p >= 0).all()
    assert metrics(te["qty"].values, p)["MAE"] < metrics(te["qty"].values, te["lag14"].values)["MAE"]


def test_baselines_shapes():
    h = np.arange(60, dtype=float)
    assert (baseline_forecast(h, 14, "naif") == 59).all()
    assert baseline_forecast(h, 14, "mevsimsel_naif")[7] == 53
    assert baseline_forecast(h, 14, "hareketli_ort")[0] == pytest.approx(h[-28:].mean())


def test_reorder_suggestion():
    r = reorder_suggestion(np.full(14, 10.0), sigma_daily=3.0, stock=20, lead_time=4, review_days=7, z=1.65)
    assert r["guvenlik_stogu"] == pytest.approx(1.65 * 3 * 2)
    assert r["yeniden_siparis_noktasi"] == pytest.approx(40 + 9.9)
    assert r["siparis_miktari"] == pytest.approx(110 + 9.9 - 20)
    assert r["siparis_gerekli"]
