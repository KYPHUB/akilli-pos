"""Ana pencere: sol menü, üst çubuk, sayfaların ilk açılışta oluşturulması ve uygulama başlatıcı."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field

from PyQt6.QtCore import QEvent, QEventLoop, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QFrame, QMainWindow, QMenu, QStackedWidget, QWidget

from .. import __version__
from ..config import DB_PATH, ROOT
from ..db import Database
from ..services import expiry, settings
from ..services.auth import User
from .ai_models import MODELS
from .kit import button, days_text, hbox, icon_label, label, line, qty_str, thumb, vbox
from .theme import T

# (anahtar, menü yazısı, açıklama, ikon, modül, sınıf, grup, yalnızca yönetici mi)
PAGES = [
    ("home", "Bugün", "Mağazanın özeti ve yapılacaklar", "home", "home_page", "HomePage", "", False),
    ("sales", "Satış", "Ürüne tıklayın veya barkodu okutun", "cart", "sales_page", "SalesPage", "Kasa", False),
    ("vision", "Ürün tanıma", "Barkodsuz ürünü kamerayla tanır ve sayar", "camera", "vision_page", "VisionPage", "Kasa", False),
    ("voice", "Sesli kayıt", "Veresiyeyi konuşarak yazın", "mic", "voice_page", "VoicePage", "Kasa", False),
    ("products", "Ürünler", "Fiyat, stok ve ürün resimleri", "box", "products_page", "ProductsPage", "Mağaza", False),
    ("expiry", "SKT ve indirim", "Tarihi yaklaşan ürünler kendiliğinden ucuzlar", "calendar", "expiry_page", "ExpiryPage", "Mağaza", False),
    ("customers", "Cari hesaplar", "Müşteriler, borçlar ve ödemeler", "users", "customers_page", "CustomersPage", "Mağaza", False),
    ("forecast", "Stok tahmini", "Hangi üründen ne kadar sipariş verilmeli", "trend", "forecast_page", "ForecastPage", "Analiz", False),
    ("reports", "Raporlar", "Ciro, en çok satanlar ve gün sonu", "chart", "reports_page", "ReportsPage", "Analiz", True),
    ("settings", "Ayarlar", "Tema, indirim kademeleri ve yedek", "settings", "settings_page", "SettingsPage", "", False),
]


@dataclass
class Context:
    db: Database
    user: User
    window: "MainWindow" = None
    models: object = field(default_factory=lambda: MODELS)


class MainWindow(QMainWindow):
    closed = pyqtSignal()

    def __init__(self, ctx: Context):
        super().__init__()
        self.ctx = ctx
        ctx.window = self
        self.logged_out = False
        self.setWindowTitle(f"Akıllı POS {__version__}")
        self.resize(1360, 780)
        self.setMinimumSize(1120, 660)
        self.pages: dict[str, QWidget] = {}
        self.dirty: set[str] = set()
        self.meta = {p[0]: p for p in PAGES}

        self.stack = QStackedWidget()
        self.placeholders = {}
        for key, *_ in self.visible_pages():
            ph = QWidget()
            self.placeholders[key] = ph
            self.stack.addWidget(ph)
        root = QWidget()
        root.setObjectName("page")
        root.setLayout(hbox(self._sidebar(), (vbox(self._topbar(), (self.stack, 1), spacing=0), 1), spacing=0))
        self.setCentralWidget(root)

        from .assistant_panel import AssistantPanel
        from .guide import Guide
        self.assistant = AssistantPanel(self)
        self.guide = Guide(self)
        for keys, fn in (("F1", self.toggle_assistant), ("F2", lambda: self.go("sales")), ("F3", lambda: self.go("vision")),
                         ("F4", lambda: self.go("voice")), ("F9", self._pay), ("Ctrl+K", self.open_palette), ("Ctrl+D", self.toggle_theme)):
            QShortcut(QKeySequence(keys), self, fn)
        MODELS.changed.connect(self._update_ai_status)
        T.changed.connect(self._theme_changed)
        self._update_ai_status()
        self._theme_changed()
        self.go("home")

    # ---------------------------------------------------------- iskelet
    def visible_pages(self):
        return [p for p in PAGES if not p[7] or self.ctx.user.can("rapor")]

    def _sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(204)
        lay = vbox(hbox(icon_label("tag", "accent", 24), label("Akıllı POS", "h2"), None, spacing=9, margins=(8, 0, 0, 0)), 14, spacing=2,
                   margins=(12, 18, 12, 12))
        self.nav_buttons, group = {}, ""
        for key, text, tip, ico, _m, _c, grp, _a in self.visible_pages():
            if key == "settings":
                lay.addStretch(1)
                self.b_assistant = button("Yardımcı", "chat", self.toggle_assistant, "nav", "Hazır sorular ve cevaplar (F1)", size=19)
                lay.addWidget(self.b_assistant)
            if grp and grp != group:
                lay.addSpacing(12)
                cap = label(grp, "small")
                cap.setContentsMargins(10, 0, 0, 3)
                lay.addWidget(cap)
                group = grp
            b = button(text, ico, lambda k=key: self.go(k), "nav", tip, size=19)
            b.setCheckable(True)
            self.nav_buttons[key] = b
            lay.addWidget(b)
        lay.addSpacing(8)
        lay.addWidget(line())
        role = "Yönetici" if self.ctx.user.role == "yonetici" else "Kasiyer"
        lay.addLayout(hbox((vbox(label(self.ctx.user.full_name, "strong"), label(role, "small"), spacing=0), 1),
                           button("", "logout", self.logout, "quiet", "Çıkış yap"), margins=(8, 8, 0, 0)))
        side.setLayout(lay)
        return side

    def _topbar(self) -> QWidget:
        top = QFrame()
        top.setObjectName("top")
        self.title, self.sub = label("", "h1"), label("", "muted")
        self.b_search = button("Ürün, müşteri veya ekran ara      Ctrl K", "search", self.open_palette, "searchBox", color="muted", size=16)
        self.b_search.setFixedWidth(300)
        self.b_guide = button("Rehber", "help", self._guide_menu, tip="Programı adım adım tanıtır")
        self.b_bell = button("", "bell", self.show_alerts, "quiet", "Uyarılar", size=20)
        self.bell_count = label("", "pillBad")
        self.bell_count.hide()
        self.b_theme = button("", "moon", self.toggle_theme, "quiet", "Koyu / açık tema (Ctrl+D)", size=20)
        self.ai_status = label("", "small")
        top.setLayout(hbox((vbox(self.title, self.sub, spacing=0), 1), self.ai_status, self.b_search, self.b_guide, self.b_bell, self.bell_count,
                           self.b_theme, spacing=8, margins=(24, 14, 18, 10)))
        return top

    def _update_ai_status(self):
        st = MODELS.state
        busy = [n for k, n in (("vision", "görüntü"), ("voice", "ses")) if st[k] in ("bekliyor", "yükleniyor")]
        bad = [n for k, n in (("vision", "görüntü"), ("voice", "ses")) if st[k] == "hata"]
        self.ai_status.setText(f"{' ve '.join(busy).capitalize()} modeli hazırlanıyor…" if busy else
                               f"{' ve '.join(bad).capitalize()} modeli yüklenemedi" if bad else "")
        page = self.pages.get(self.current_key())
        if page is not None and hasattr(page, "on_models_changed"):
            page.on_models_changed()

    # ---------------------------------------------------------- sayfalar
    def current_key(self):
        w = self.stack.currentWidget()
        return next((k for k, p in self.pages.items() if p is w), None)

    def page(self, key: str) -> QWidget:
        if key not in self.pages:
            spec = self.meta[key]
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                mod = __import__(f"akilli_pos.ui.{spec[4]}", fromlist=[spec[5]])
                page = getattr(mod, spec[5])(self.ctx)
            finally:
                QApplication.restoreOverrideCursor()
            ph = self.placeholders[key]
            self.stack.insertWidget(self.stack.indexOf(ph), page)
            self.stack.removeWidget(ph)
            ph.deleteLater()
            self.pages[key] = page
        return self.pages[key]

    def go(self, key: str):
        if key not in self.nav_buttons:
            return
        page = self.page(key)
        if key in self.dirty and hasattr(page, "refresh"):
            page.refresh()
            self.dirty.discard(key)
        self.stack.setCurrentWidget(page)
        for k, b in self.nav_buttons.items():
            b.setChecked(k == key)
        self.title.setText(self.meta[key][1])
        self.sub.setText(self.meta[key][2])
        page.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        page.setFocus()
        if hasattr(page, "on_show"):
            page.on_show()
        self.refresh_alerts()

    def data_changed(self, source: str | None = None):
        """Veri değişince yalnızca açık sayfayı yeniler, diğerlerini görününce yenilenmek üzere işaretler."""
        cur = self.current_key()
        self.dirty |= {k for k in self.pages if k not in (cur, source)}
        page = self.pages.get(cur)
        if cur != source and page is not None and hasattr(page, "refresh"):
            page.refresh()
        self.refresh_alerts()

    def add_to_cart(self, product, qty, source):
        """Başka bir ekrandan satış sepetine ürün ekler ve kasaya geçer."""
        if self.page("sales").add_product(product, qty, source):
            self.go("sales")

    def _pay(self):
        if self.current_key() == "sales":
            self.pages["sales"].on_complete()

    # ---------------------------------------------------------- uyarılar
    def alerts(self) -> list[dict]:
        db, out = self.ctx.db, []
        for b in expiry.list_batches(db, within=3):
            out.append({"p": db.one("SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id WHERE p.id = ?",
                                    (b["product_id"],)),
                        "text": f"SKT: {days_text(b['days'])}, {qty_str(b['qty'], b['unit'])}", "page": "expiry", "bad": b["days"] < 0})
        for p in db.query("""SELECT p.*, c.name AS category FROM products p LEFT JOIN categories c ON c.id = p.category_id
                             WHERE p.is_active = 1 AND p.stock_qty <= p.min_stock ORDER BY p.stock_qty - p.min_stock"""):
            out.append({"p": p, "text": f"Stok azaldı: {qty_str(p['stock_qty'], p['unit'])}", "page": "forecast", "bad": p["stock_qty"] <= 0})
        return sorted(out, key=lambda a: not a["bad"])

    def refresh_alerts(self):
        n = len(self.alerts())
        self.bell_count.setText(str(n))
        self.bell_count.setVisible(n > 0)

    def show_alerts(self):
        pop = QFrame(self, Qt.WindowType.Popup)
        pop.setObjectName("popup")
        pop.setFixedWidth(340)
        lay = vbox(label("Uyarılar", "h3"), spacing=4, margins=(14, 12, 14, 12))
        items = self.alerts()
        for a in items[:7]:
            lay.addLayout(hbox(thumb(a["p"], 36), (vbox(label(a["p"]["name"], "strong"), label(a["text"], "bad" if a["bad"] else "small"), spacing=0), 1),
                               button("", "right", lambda k=a["page"]: (pop.close(), self.go(k)), "quiet", "Ekrana git", size=16), margins=(0, 4, 0, 4)))
        if not items:
            lay.addWidget(label("Şu an ilgilenmeniz gereken bir şey yok.", "muted", wrap=True))
        elif len(items) > 7:
            lay.addWidget(label(f"ve {len(items) - 7} uyarı daha", "small"))
        pop.setLayout(lay)
        pop.adjustSize()
        pop.move(self.b_bell.mapToGlobal(self.b_bell.rect().bottomRight()) - pop.rect().topRight())
        pop.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        pop.show()

    # ---------------------------------------------------------- yardım, arama, tema
    def toggle_assistant(self):
        self.assistant.toggle()

    def _guide_menu(self):
        m = QMenu(self)
        m.addAction("Programı baştan tanıt", self.guide.start_full)
        m.addAction("Bu ekranı anlat", lambda: self.guide.start_page(self.current_key()))
        m.addSeparator()
        m.addAction("Soru sor (F1)", self.toggle_assistant)
        m.exec(self.b_guide.mapToGlobal(self.b_guide.rect().bottomLeft()))

    def open_palette(self):
        from .palette import Palette
        Palette(self).open_centered()

    def toggle_theme(self):
        T.apply("light" if T.dark else "dark")
        settings.put(self.ctx.db, "theme", T.name)

    def _theme_changed(self):
        T.set_icon(self.b_theme, "sun" if T.dark else "moon", "body", 20)
        for p in self.pages.values():
            if hasattr(p, "on_theme"):
                p.on_theme()

    def logout(self):
        sales = self.pages.get("sales")
        if sales is not None and sales.cart.items:
            from .kit import confirm
            if not confirm(self, "Çıkış yapılsın mı?", "Sepette tamamlanmamış bir satış var. Çıkarsanız sepet silinir.", "Çıkış yap"):
                return
        self.logged_out = True
        self.close()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange and hasattr(self, "guide"):
            self.guide.reposition()
        super().changeEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "guide"):
            self.assistant.reposition()
            self.guide.reposition()

    def closeEvent(self, e):
        v = self.pages.get("vision")
        if v is not None:
            v.stop_camera()
        super().closeEvent(e)
        self.closed.emit()


def run(db_path: str | None = None) -> int:
    from .login import LoginDialog
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(ROOT / "akilli_pos" / "ui" / "pos.ico")))
    db = Database(db_path or DB_PATH)
    T.apply(settings.get(db, "theme"), app)
    if db.scalar("SELECT 1 FROM audit_log WHERE action = 'demo_veri'") and not db.scalar("SELECT 1 FROM batches"):
        expiry.demo_batches(db)   # v1.2'den gelen demo verisinde SKT partisi yoktur
    MODELS.preload()  # giriş ekranı açıkken modeller arka planda yüklenmeye başlar
    while True:
        login = LoginDialog(db)
        if not login.exec():
            return 0
        win = MainWindow(Context(db, login.user))
        win.showMaximized()
        if not settings.get(db, "guide_seen"):
            settings.put(db, "guide_seen", True)
            win.guide.offer()
        loop = QEventLoop()
        win.closed.connect(loop.quit)
        loop.exec()
        again = win.logged_out
        win.deleteLater()
        if not again:
            return 0
