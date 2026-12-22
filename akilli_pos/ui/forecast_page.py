"""Stok tahmini ve sipariş önerisi (mağaza verisi veya kullanıcının satış dosyası)."""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pandas as pd
from PyQt6.QtWidgets import QFileDialog, QWidget

from ..config import DATA_DIR
from .charts import ForecastChart
from .kit import Segmented, button, card, empty_state, error, fill_table, hbox, label, make_table, pix, row_data, run_async, toast, vbox

SAMPLE = DATA_DIR / "ornek_satis.csv"


class ForecastPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.mode, self.rec = ctx, "store", None
        self.daily = self.hist = None
        self.names: dict = {}
        self.b_store = button("Yeniden hesapla", "refresh", self.compute)
        self.b_file = button("Kendi dosyamı kullan", "file", self.load_file, tip="CSV veya Excel. Sütunlar: tarih, urun, miktar. En az 42 günlük veri gerekir.")
        self.b_sample = button("Örnek dosya indir", "save", self.save_sample, "quiet")
        self.b_export = button("Sipariş listesini kaydet", "save", self.export, "primary")
        self.head, self.info = label("Sipariş önerileri", "h2"), label("", "muted", wrap=True)
        self.seg = Segmented([("need", "Sipariş gerekenler"), ("all", "Bütün ürünler")], "chip")
        self.seg.changed.connect(self._show)
        self.table = make_table([""], row_h=50)
        self.table.itemSelectionChanged.connect(self.plot)
        self.none = empty_state("trend", "Tahmin hazırlanıyor", "Geçmiş satışlar inceleniyor.")
        self.chart = ForecastChart(lambda v: f"{v:.1f}".replace(".", ","), lambda v: f"{v:.0f}", height=210)
        self.ctitle, self.cinfo = label("", "h3"), label("Gri çizgi geçmiş satış, yeşil bölüm önümüzdeki 14 günün tahmini.", "small")
        top = card(hbox((vbox(self.head, self.info, spacing=2), 1), self.b_sample, self.b_file, self.b_store, self.b_export), self.seg, (self.table, 1), (self.none, 1))
        self.setLayout(vbox((top, 3), (card(hbox(self.ctitle, None, self.cinfo), (self.chart, 1), spacing=6), 2), spacing=14, margins=(24, 4, 20, 20)))
        self.started = False
        self.table.hide()

    def on_show(self):
        if not self.started:
            self.started = True
            self.compute()

    # ---------------------------------------------------- hesaplama
    def _busy(self, on, msg=""):
        for b in (self.b_store, self.b_file):
            b.setEnabled(not on)
        if msg:
            self.info.setText(msg)

    def compute(self):
        from ..forecast import service
        self._busy(True, "Hesaplanıyor…")

        def work():
            daily, rec = service.forecast_all(self.ctx.db)
            return daily, rec, service.history_frame(self.ctx.db)

        run_async(work, on_done=self._show_store, on_error=self._fail)

    def _fail(self, msg):
        self._busy(False, "Tahmin üretilemedi.")
        error(self, msg.split(": ", 1)[-1])

    def _show_store(self, res):
        self._busy(False)
        self.daily, self.rec, self.hist = res
        self.mode = "store"
        self.names = dict(zip(self.rec["product_id"], self.rec["urun"]))
        self.pics = {p["id"]: p for p in self.ctx.db.query("SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id")}
        n = int(self.rec["siparis_gerekli"].sum())
        self.info.setText(f"{n} ürün için sipariş vermeniz öneriliyor." if n else "Stoklar yeterli, şu an sipariş gerekmiyor.")
        if not n:
            self.seg.set("all", emit=False)
        self._show()

    def _show(self, *_):
        store = self.mode == "store"
        self.seg.setVisible(store)
        self.b_export.setVisible(store)
        if self.rec is None:
            return
        self.none.hide()
        self.table.show()
        rows = [r for _, r in self.rec.iterrows()]
        if store:
            heads = ["Ürün", "Şu anki stok", "Son 14 gün satış", "Gelecek 14 gün tahmini", "Sipariş noktası", "Önerilen sipariş"]
            rows = [r for r in rows if self.seg.value == "all" or r["siparis_gerekli"]]

            def f(r, k):
                return (f"{r[k]:.1f}".replace(".", ",") + " kg") if r["birim"] == "kg" else f"{r[k]:.0f}"
            data = [r["product_id"] for r in rows]
            vals = [[r["urun"], f(r, "stok"), f(r, "gecmis_14g"), f(r, "tahmin_14g"), f(r, "yeniden_siparis_noktasi"),
                     f(r, "siparis_miktari") if r["siparis_gerekli"] else "gerekmiyor"] for r in rows]
            pics = [pix(self.pics[i], 40) for i in data]
        else:
            heads = ["Ürün", "Son 14 gün satış", "Gelecek 7 gün tahmini", "Gelecek 14 gün tahmini"]
            data = [r["urun"] for r in rows]
            vals = [[r["urun"], f"{r['gecmis_14g']:.0f}", f"{r['tahmin_7g']:.0f}", f"{r['tahmin_14g']:.0f}"] for r in rows]
            from . import art
            pics = [art.product_pixmap(str(d), size=40) for d in data]
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        from PyQt6.QtWidgets import QHeaderView
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        fill_table(self.table, vals, set(range(1, len(heads))), data, pics,
                   {(i, 5): "accent" for i, r in enumerate(rows) if store and r["siparis_gerekli"]})
        if rows:
            self.table.selectRow(0)
            self.plot()

    # ---------------------------------------------------- dosyadan
    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Satış dosyası seç", str(Path.home()), "Satış verisi (*.csv *.xlsx *.xls *.txt)")
        if path:
            self.process_file(path)

    def process_file(self, path: str):
        from ..forecast import service
        self.started = True
        self._busy(True, f"{Path(path).name} okunuyor…")
        run_async(lambda: service.forecast_file(path, service.load_or_train(self.ctx.db)), on_done=lambda r: self._show_file(path, r), on_error=self._fail)

    def _show_file(self, path, res):
        self._busy(False)
        self.hist, self.daily, self.rec = res
        self.mode = "file"
        self.names = {p: p for p in self.rec["urun"]}
        d0, d1 = self.hist["day"].min(), self.hist["day"].max()
        self.info.setText(f"{Path(path).name}: {len(self.rec)} ürün, {d0:%d.%m.%Y} ile {d1:%d.%m.%Y} arası okundu. "
                          "Dosyada stok bilgisi olmadığı için sipariş miktarı hesaplanmadı. Mağazaya dönmek için “Yeniden hesapla”ya basın.")
        self._show()

    def save_sample(self):
        from ..forecast import service
        if not SAMPLE.exists():
            service.export_sample(self.ctx.db, SAMPLE)
        path, _ = QFileDialog.getSaveFileName(self, "Örnek dosyayı kaydet", str(Path.home() / "ornek_satis.csv"), "CSV (*.csv)")
        if path:
            shutil.copy(SAMPLE, path)
            toast(self, "Örnek dosya kaydedildi.", "ok")

    def export(self):
        if self.rec is None or self.mode != "store":
            return
        path, _ = QFileDialog.getSaveFileName(self, "Sipariş listesini kaydet", str(Path.home() / "siparis_listesi.csv"), "CSV (*.csv)")
        if path:
            self.write_orders(path)
            toast(self, "Sipariş listesi kaydedildi.", "ok")

    def write_orders(self, path: str) -> None:
        need = self.rec[self.rec["siparis_gerekli"]]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Ürün", "Stok", "Önerilen sipariş", "Birim"])
            w.writerows([r["urun"], f"{r['stok']:g}".replace(".", ","), f"{r['siparis_miktari']:g}".replace(".", ","), r["birim"]] for _, r in need.iterrows())

    # ---------------------------------------------------- grafik
    def plot(self):
        key = row_data(self.table)
        if key is None or self.daily is None:
            return
        h = self.hist[self.hist["product"] == key].sort_values("day").tail(56)
        f = self.daily[self.daily["product"] == key].sort_values("day")
        self.ctitle.setText(str(self.names.get(key, key)))
        days = list(pd.concat([h["day"], f["day"]]).dt.strftime("%d.%m"))
        self.chart.set_data(days, [float(v) for v in h["qty"]], [float(v) for v in f["tahmin"]])
