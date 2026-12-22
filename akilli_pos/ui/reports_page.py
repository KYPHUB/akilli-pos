"""Raporlar: ciro grafiği, en çok satanlar, ödeme dağılımı, gün sonu ve Excel aktarımı."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from PyQt6.QtWidgets import QFileDialog, QProgressBar, QWidget

from ..services import stock
from .charts import BarChart, ShareBar
from .kit import Modal, Segmented, button, card, clear, date_str, hbox, holder, label, scroll, thumb, tl, toast, vbox
from .theme import T

PAY = [("nakit", "Nakit", "accent"), ("kart", "Kart", "muted"), ("veresiye", "Veresiye", "tag")]


class ReportsPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.period = Segmented([(7, "Son 7 gün"), (30, "Son 30 gün"), (90, "Son 90 gün")], "chip")
        self.period.set(30, emit=False)
        self.period.changed.connect(lambda _: self.refresh())
        bar = hbox(self.period, button("Gün sonu", "wallet", self.day_end), button("Excel'e aktar", "save", self.export))
        self.fig, self.diff = label("", "figure"), label("", "muted")
        self.chart = BarChart(tl, lambda v: f"{v / 1000:.0f} bin" if v >= 1000 else f"{v:.0f}", height=230)
        self.nums = {k: label("", "h2") for k in ("fis", "avg", "off", "profit")}
        facts = hbox(*[(vbox(label(t, "muted"), self.nums[k], spacing=0), 1) for k, t in
                       (("fis", "Fiş sayısı"), ("avg", "Ortalama sepet"), ("profit", "Brüt kâr"), ("off", "SKT indirimi"))], spacing=14)
        main = card(label("Ciro", "muted"), self.fig, self.diff, (self.chart, 1), facts, spacing=6)
        self.top = vbox(spacing=8)
        best = card(label("En çok ciro yapan ürünler", "h2"), self.top, None)
        self.share, self.legend = ShareBar(), vbox(spacing=7)
        pays = card(label("Ödeme dağılımı", "h2"), self.share, self.legend)
        side = holder(vbox(best, pays, None, spacing=14))
        side.setFixedWidth(380)
        self.setLayout(vbox(scroll(holder(vbox(bar, hbox((main, 1), side, spacing=14), None, spacing=12, margins=(24, 4, 20, 20))))))
        self.refresh()

    def _frames(self, days):
        db = self.ctx.db
        rev, top = stock.revenue_by_day(db, days - 1), stock.top_products(db, days - 1, 6)
        pay = {r["t"]: r["c"] for r in db.query("""SELECT payment_type AS t, SUM(total) AS c FROM sales
                                                   WHERE date(created_at) >= date((SELECT MAX(created_at) FROM sales), ?) GROUP BY t""", (f"-{days - 1} day",))}
        x = db.one("""SELECT COALESCE(SUM(i.discount), 0) AS off, COALESCE(SUM(i.line_total - i.qty * p.purchase_price), 0) AS profit
                      FROM sale_items i JOIN sales s ON s.id = i.sale_id JOIN products p ON p.id = i.product_id
                      WHERE date(s.created_at) >= date((SELECT MAX(created_at) FROM sales), ?)""", (f"-{days - 1} day",))
        return rev, top, pay, x

    def refresh(self):
        days = self.period.value
        rev, top, pay, x = self._frames(days)
        total, fis = float(rev["ciro"].sum()), int(rev["fis"].sum())
        self.fig.setText(tl(total))
        prev = self.ctx.db.scalar("""SELECT COALESCE(SUM(total), 0) FROM sales WHERE date(created_at) < date((SELECT MAX(created_at) FROM sales), ?)
                                     AND date(created_at) >= date((SELECT MAX(created_at) FROM sales), ?)""", (f"-{days - 1} day", f"-{2 * days - 1} day"))
        self.diff.setText(f"Önceki {days} güne göre %{abs(total / prev - 1) * 100:.1f} {'fazla' if total >= prev else 'az'}".replace(".", ",") if prev else "")
        self.chart.set_data([f"{d[8:10]}.{d[5:7]}" for d in rev["day"]], [float(v) for v in rev["ciro"]])
        self.nums["fis"].setText(f"{fis:,}".replace(",", "."))
        self.nums["avg"].setText(tl(total / fis) if fis else "0")
        self.nums["profit"].setText(tl(x["profit"]))
        self.nums["off"].setText(tl(x["off"]))
        clear(self.top)
        info = {p["name"]: p for p in self.ctx.db.query("SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id")}
        best = float(top["ciro"].max()) if len(top) else 1
        for _, r in top.iterrows():
            b = QProgressBar()
            b.setTextVisible(False)
            b.setFixedHeight(6)
            b.setValue(int(r["ciro"] / best * 100))
            b.setStyleSheet(f"QProgressBar {{ background: {T['line']}; border: none; border-radius: 3px; }} QProgressBar::chunk {{ background: {T['accent']}; border-radius: 3px; }}")
            self.top.addLayout(hbox(thumb(info[r["name"]], 38), (vbox(hbox(label(r["name"], "strong"), None, label(tl(r["ciro"]), "small")), b, spacing=4), 1), spacing=10))
        clear(self.legend)
        self.share.set_parts([(n, pay.get(k, 0), c) for k, n, c in PAY])
        for k, n, c in PAY:
            dot = label("")
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {T[c]}; border-radius: 5px;")
            v = pay.get(k, 0)
            self.legend.addLayout(hbox(dot, label(n), None, label(f"%{100 * v / total:.0f}" if total else "%0", "muted"), label(tl(v), "strong"), spacing=9))

    def day_end(self):
        db = self.ctx.db
        day = db.scalar("SELECT date(MAX(created_at)) FROM sales")
        if day is None:
            toast(self, "Henüz satış yok.", "err")
            return
        m = Modal(self, "Gün sonu özeti", ok="Kapat", cancel=None, width=420)
        rows = {r["t"]: r for r in db.query("SELECT payment_type AS t, COUNT(*) AS n, SUM(total) AS c FROM sales WHERE date(created_at) = ? GROUP BY t", (day,))}
        taken = db.scalar("SELECT COALESCE(SUM(amount), 0) FROM account_movements WHERE type = 'tahsilat' AND date(created_at) = ?", (day,))
        off = db.scalar("SELECT COALESCE(SUM(i.discount), 0) FROM sale_items i JOIN sales s ON s.id = i.sale_id WHERE date(s.created_at) = ?", (day,))
        m.add(label(date_str(day), "muted"))
        for k, n, _c in PAY:
            r = rows.get(k)
            m.add(hbox(label(f"{n} ({r['n'] if r else 0} fiş)"), None, label(tl(r["c"] if r else 0), "strong")))
        cash = (rows["nakit"]["c"] if "nakit" in rows else 0) + taken
        for a, b in (("SKT indirimi", off), ("Veresiye ödemesi alınan", taken), ("Kasada olması gereken nakit", cash)):
            m.add(hbox(label(a), None, label(tl(b), "strong")))
        m.add(hbox(label("Toplam ciro", "h2"), None, label(tl(sum(r["c"] for r in rows.values())), "h2")),
              label("Kasadaki nakit, satışlar ve alınan ödemelerin tamamı nakit sayılarak hesaplanır; açılış parası dahil değildir.", "small", wrap=True))
        m.exec()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Raporu kaydet", str(Path.home() / f"rapor_{self.period.value}_gun.xlsx"), "Excel (*.xlsx)")
        if path:
            try:
                self.write_excel(path)
            except PermissionError:
                toast(self, "Dosya açık olduğu için yazılamadı. Excel'de kapatıp tekrar deneyin.", "err")
                return
            toast(self, "Rapor kaydedildi.", "ok")

    def write_excel(self, path: str) -> None:
        rev, _, pay, _ = self._frames(self.period.value)
        top = stock.top_products(self.ctx.db, self.period.value - 1, 1000)
        with pd.ExcelWriter(path) as w:
            rev.rename(columns={"day": "Gün", "ciro": "Ciro", "fis": "Fiş"}).to_excel(w, sheet_name="Günlük ciro", index=False)
            top.rename(columns={"name": "Ürün", "miktar": "Miktar", "ciro": "Ciro"}).to_excel(w, sheet_name="Ürünler", index=False)
            pd.DataFrame([(n, pay.get(k, 0)) for k, n, _ in PAY], columns=["Ödeme", "Tutar"]).to_excel(w, sheet_name="Ödeme dağılımı", index=False)

    def on_theme(self):
        self.refresh()
