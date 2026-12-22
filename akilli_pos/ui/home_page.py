"""Bugün ekranı: ciro grafiği, yapılacaklar ve sık kullanılan işler."""
from __future__ import annotations

from datetime import date

from PyQt6.QtWidgets import QFrame, QWidget

from ..services import expiry
from .charts import BarChart
from .kit import button, card, clear, date_str, days_text, hbox, holder, icon_label, label, qty_str, scroll, thumb, tl, vbox

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
SHORTCUTS = [("sales", "cart", "Satış yap", "Ürünü seçin, ödemeyi alın"), ("vision", "camera", "Ürünü kameraya göster", "Meyve ve sebzeyi tanır, sayar"),
             ("voice", "mic", "Sesle veresiye yaz", "“Ahmet'e 250 lira yaz” deyin"), ("customers", "wallet", "Ödeme al", "Müşterinin borcunu düşün")]


class HomePage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.can = ctx.user.can("rapor")
        jobs = hbox(spacing=12)
        self.jobs = holder(jobs)
        for key, ico, title, text in SHORTCUTS:
            f = QFrame()
            f.setObjectName("card")
            b = button(title, on=lambda k=key: ctx.window.go(k), kind="link")
            f.setLayout(hbox(icon_label(ico, "accent", 26), (vbox(b, label(text, "small", wrap=True), spacing=0), 1), spacing=12, margins=(14, 10, 12, 10)))
            f.mousePressEvent = lambda _e, k=key: ctx.window.go(k)
            jobs.addWidget(f, 1)

        self.when, self.figure, self.detail = label("", "muted"), label("", "figure"), label("", "muted")
        self.chart = BarChart(tl, lambda v: f"{v / 1000:.0f} bin" if v >= 1000 else f"{v:.0f}", height=230)
        self.rev = card(self.when, self.figure, self.detail, 6, (self.chart, 1), spacing=2)
        self.todo_lay, self.last_lay = vbox(spacing=2), vbox(spacing=2)
        self.todo = card(label("Yapılacaklar", "h2"), label("Tarihi yaklaşan ve azalan ürünler", "small"), 4, self.todo_lay, None)
        self.todo.setFixedWidth(360)
        last = card(label("Son satışlar", "h2"), self.last_lay)
        body = holder(vbox(self.jobs, hbox((self.rev, 1), self.todo, spacing=14), last, None, spacing=14, margins=(24, 4, 20, 20)))
        self.setLayout(vbox(scroll(body)))
        self.refresh()

    def refresh(self):
        db = self.ctx.db
        today = date.today()
        rows = db.query("SELECT date(created_at) AS d, SUM(total) AS c, COUNT(*) AS n FROM sales GROUP BY d ORDER BY d DESC LIMIT 14")[::-1]
        last = rows[-1] if rows else None
        is_today = last is not None and last["d"] == today.isoformat()
        self.when.setText(f"{today.day} {AYLAR[today.month - 1]} {GUNLER[today.weekday()]}" if is_today or last is None else
                          f"Bugün henüz satış yok. Son satış günü: {date_str(last['d'])}")
        if last is None:
            self.figure.setText("Henüz satış yok")
            self.detail.setText("")
        elif self.can:
            self.figure.setText(tl(last["c"]))
            prev = rows[:-1][-7:]
            avg = sum(r["c"] for r in prev) / len(prev) if prev else 0
            diff = f", önceki 7 günün ortalamasından %{abs(last['c'] / avg - 1) * 100:.0f} {'fazla' if last['c'] >= avg else 'az'}" if avg else ""
            self.detail.setText(f"{last['n']} fiş{diff}")
        else:
            self.figure.setText(f"{last['n']} fiş")
            self.detail.setText("Ciro bilgisini yönetici görebilir")
        self.chart.set_data([f"{r['d'][8:10]}.{r['d'][5:7]}" for r in rows], [r["c"] if self.can else r["n"] for r in rows], strong=len(rows) - 1)
        if not self.can:
            self.chart.fmt = lambda v: f"{v:.0f} fiş"
            self.chart.axis = lambda v: f"{v:.0f}"
        self._todo()
        clear(self.last_lay)
        for s in db.query("""SELECT s.id, s.created_at, s.payment_type, s.total, c.name AS customer,
                                    (SELECT REPLACE(GROUP_CONCAT(DISTINCT p.name), ',', ', ') FROM sale_items i JOIN products p ON p.id = i.product_id WHERE i.sale_id = s.id) AS items
                             FROM sales s LEFT JOIN customers c ON c.id = s.customer_id ORDER BY s.created_at DESC, s.id DESC LIMIT 6"""):
            pay = {"nakit": "Nakit", "kart": "Kart", "veresiye": f"Veresiye, {s['customer']}"}[s["payment_type"]]
            what = label(s["items"] if len(s["items"]) < 90 else s["items"][:87] + "…")
            self.last_lay.addLayout(hbox(label(f"Fiş {s['id']}", "strong"), label(date_str(s["created_at"]), "small"), 8, (what, 1), label(pay, "pill"), 8,
                                         label(tl(s["total"]), "strong"), spacing=10, margins=(0, 5, 0, 5)))

    def _todo(self):
        clear(self.todo_lay)
        db, n = self.ctx.db, 0
        cat = "SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id WHERE "
        for b in expiry.list_batches(db, within=3)[:4]:
            p = db.one(cat + "p.id = ?", (b["product_id"],))
            state = "pillBad" if b["days"] < 0 else "pillWarn"
            info = "fireye ayrılmalı" if b["days"] < 0 else f"%{b['rate']:.0f} indirimde" if b["rate"] else "indirim kapalı"
            self._row(p, f"{qty_str(b['qty'], b['unit'])}, {info}", days_text(b["days"]), state, "expiry")
            n += 1
        for p in db.query(cat + "p.is_active = 1 AND p.stock_qty <= p.min_stock ORDER BY p.stock_qty - p.min_stock LIMIT 3"):
            self._row(p, "Stok minimumun altında", qty_str(p["stock_qty"], p["unit"]), "pillWarn", "forecast")
            n += 1
        if not n:
            self.todo_lay.addWidget(label("Her şey yolunda. Tarihi yaklaşan ya da azalan ürün yok.", "muted", wrap=True))
        else:
            self.todo_lay.addWidget(button("Hepsini gör", on=lambda: self.ctx.window.go("expiry"), kind="link"))

    def _row(self, p, text, state, kind, page):
        self.todo_lay.addLayout(hbox(thumb(p, 40), (vbox(label(p["name"], "strong"), label(text, "small"), spacing=0), 1), label(state, kind), margins=(0, 4, 0, 4)))
