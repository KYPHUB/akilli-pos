"""Rehber: ekranı karartıp ilgili bölümü aydınlatarak programı adım adım tanıtır."""
from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QEvent, QPoint, QRect, QRectF, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QScrollArea, QWidget

from .kit import Modal, button, hbox, label, vbox
from .theme import T


def _p(page, attr):
    return lambda w: getattr(w.page(page), attr)


# (sayfa, aydınlatılacak bileşen, başlık, metin)
STEPS = [
    ("home", lambda w: w.page("home").jobs, "Sık yapılan işler burada", "Satış, kameraya gösterme, sesle kayıt ve ödeme almaya tek tıkla geçersiniz."),
    ("home", lambda w: w.page("home").todo, "Bugün neyle ilgilenmelisiniz?", "Son kullanma tarihi yaklaşan ve stoğu azalan ürünler kendiliğinden listelenir."),
    ("sales", _p("sales", "shelf"), "Raftan ürün seçin", "Ürünün resmine tıklayın, sepete eklensin. Sarı etiket, tarihi yaklaştığı için indirimde olduğunu gösterir."),
    ("sales", _p("sales", "scan"), "Barkod ya da ad", "Barkod okuyucu bu kutuya yazar. Elle ürün adı yazarsanız raf süzülür. Okuyucunuz yoksa “Örnek barkod” ile deneyin."),
    ("sales", _p("sales", "panel"), "Sepet ve ödeme", "Adetleri burada değiştirin, ödeme türünü seçin ve “Ödemeyi al”a basın (F9). Nakitte alınan parayı yazarsanız para üstünü hesaplar."),
    ("vision", _p("vision", "view"), "Barkodsuz ürünü kameraya gösterin", "Muz, elma, portakal, brokoli ve havucu tanır, adedini sayar. Ürünleri aralarında boşluk bırakarak koyun. Fotoğrafla da deneyebilirsiniz."),
    ("voice", _p("voice", "mic"), "Konuşarak veresiye yazın", "Mikrofona basıp “Ahmet Yılmaz'ın hesabına 250 lira yaz” deyin. Alanlar dolar, siz onaylamadan kaydedilmez."),
    ("products", lambda w: w.page("products").shelf, "Ürünleriniz", "Bir ürüne tıklayınca fiyatı, stoğu ve son kullanma tarihleri sağda açılır. Kendi ürün fotoğrafınızı da ekleyebilirsiniz."),
    ("products", _p("products", "panel"), "Stok ve tarih girişi", "Mal gelince “Stok girişi” ile miktarı ve son kullanma tarihini yazın. İndirimi program takip eder."),
    ("expiry", _p("expiry", "rules"), "Tarihe göre indirim", "Tarih yaklaştıkça indirim artar ve kasada kendiliğinden uygulanır. Kademeleri Ayarlar'dan değiştirebilirsiniz."),
    ("customers", _p("customers", "table"), "Veresiye defteri", "Müşteriyi seçin; borcu, limiti ve bütün hareketleri sağda görünür. Ödemeyi de buradan alırsınız."),
    ("forecast", _p("forecast", "table"), "Ne kadar sipariş vermeli?", "Program geçmiş satışlardan önümüzdeki 14 günü tahmin eder ve önerilen sipariş miktarını yazar."),
    ("reports", _p("reports", "chart"), "Raporlar", "Ciroyu, en çok satan ürünleri ve gün sonu özetini görün, Excel'e aktarın."),
    ("home", lambda w: w.b_search, "Her şeyi arayın", "Ctrl + K ile ürün, müşteri ya da ekran arayın."),
    ("home", lambda w: w.b_assistant, "Takıldığınızda sorun", "Yardımcı hazır soruları cevaplar: “Bugün ne kadar sattık?”, “Ahmet Yılmaz'ın borcu ne kadar?” gibi. Rehberi de istediğiniz an tekrar başlatabilirsiniz."),
]


class Guide(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.steps, self.i = [], 0
        self.hole = QRectF()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.count, self.title, self.text = label("", "small"), label("", "h2", wrap=True), label("", wrap=True)
        self.b_back = button("Geri", on=self.back)
        self.b_next = button("İleri", on=self.next, kind="primary")
        self.box = QFrame(self)
        self.box.setObjectName("popup")
        self.box.setFixedWidth(350)
        self.box.setLayout(vbox(hbox(self.count, None, button("", "x", self.stop, "quiet", "Rehberi kapat", size=16)), self.title, self.text, 6,
                                hbox(button("Kapat", on=self.stop, kind="quiet"), None, self.b_back, self.b_next), spacing=6, margins=(20, 12, 14, 16)))
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(260)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._move_hole)
        self.hide()

    # ---------------------------------------------------- başlatma
    def offer(self):
        """İlk açılışta rehberi önerir."""
        def ask():
            m = Modal(self.w, "Akıllı POS'a hoş geldiniz", ok="Rehberi başlat", cancel="Kendim bakarım", width=430)
            m.add(label("Kısa bir tur bütün ekranları sırayla gösterir. İki dakikadan az sürer; üst çubuktaki “Rehber” düğmesinden "
                        "istediğiniz zaman tekrar açabilirsiniz.", wrap=True))
            if m.exec():
                self.start_full()
        QTimer.singleShot(500, ask)

    def start_full(self):
        self._start([s for s in STEPS if s[0] in self.w.nav_buttons])

    def start_page(self, key: str):
        own = [s for s in STEPS if s[0] == key and s[1](self.w) not in (self.w.b_search, self.w.b_assistant)]
        if own:
            self._start(own)
        else:
            from .kit import toast
            toast(self.w, "Bu ekranın ayrı bir anlatımı yok. Rehberi baştan başlatabilirsiniz.")

    def _start(self, steps):
        self.steps, self.i = steps, 0
        self.w.assistant.hide()
        self.setGeometry(self.w.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._go(first=True)

    def stop(self):
        self.anim.stop()
        self.hide()
        self.steps = []

    def next(self):
        if self.i + 1 >= len(self.steps):
            self.stop()
            return
        self.i += 1
        self._go()

    def back(self):
        if self.i:
            self.i -= 1
            self._go()

    # ---------------------------------------------------- adım
    def target_rect(self) -> QRectF:
        t = self.steps[self.i][1](self.w)
        p = t.parentWidget()
        while p is not None and p is not self.w:
            if isinstance(p, QScrollArea):
                p.ensureWidgetVisible(t)
                break
            p = p.parentWidget()
        r = QRect(t.mapTo(self.w, QPoint(0, 0)), t.size())
        return QRectF(r.intersected(self.rect())).adjusted(-7, -7, 7, 7)

    def _go(self, first: bool = False):
        page, _t, title, text = self.steps[self.i]
        self.w.go(page)
        self.w.stack.currentWidget().layout().activate()
        self.count.setText(f"{self.i + 1} / {len(self.steps)}")
        self.title.setText(title)
        self.text.setText(text)
        self.b_back.setEnabled(self.i > 0)
        self.b_next.setText("Bitir" if self.i + 1 == len(self.steps) else "İleri")
        QTimer.singleShot(0, lambda: self._animate(first))

    def _animate(self, first: bool):
        if not self.steps:
            return
        end = self.target_rect()
        self.anim.stop()
        self.anim.setStartValue(end if first else self.hole)
        self.anim.setEndValue(end)
        self.anim.start()
        self._place_box(end)
        self.setFocus()

    def _move_hole(self, r):
        self.hole = QRectF(r)
        self.update()

    def _place_box(self, r: QRectF):
        """Kutuyu aydınlatılan bölümün yanına, sığdığı ilk yere koyar."""
        self.box.adjustSize()
        bw, bh, g = self.box.width(), self.box.height(), 16
        cy = min(max(r.center().y() - bh / 2, g), self.height() - bh - g)
        cx = min(max(r.center().x() - bw / 2, g), self.width() - bw - g)
        spots = [(r.right() + g, cy, r.right() + g + bw <= self.width() - 4), (r.left() - g - bw, cy, r.left() - g - bw >= 4),
                 (cx, r.bottom() + g, r.bottom() + g + bh <= self.height() - 4), (cx, r.top() - g - bh, r.top() - g - bh >= 4),
                 (r.right() - bw - 2 * g, r.bottom() - bh - 2 * g, True)]
        x, y, _ = next(s for s in spots if s[2])
        self.box.move(int(x), int(y))
        self.box.show()

    def reposition(self):
        if self.isVisible() and self.steps:
            self.setGeometry(self.w.rect())
            QTimer.singleShot(0, lambda: self._animate(True))

    # ---------------------------------------------------- çizim ve tuşlar
    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addRoundedRect(self.hole, 14, 14)
        g.fillPath(path.subtracted(hole), QColor(8, 14, 11, 178))
        g.setPen(QPen(T.q("tag"), 2.5))
        g.drawPath(hole)

    def mousePressEvent(self, e):
        e.accept()

    def event(self, e):
        # tuşlar alttaki ekrana (ör. F9 ile ödeme) geçmesin
        if e.type() == QEvent.Type.ShortcutOverride:
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.next()
        elif k == Qt.Key.Key_Left:
            self.back()
        elif k == Qt.Key.Key_Escape:
            self.stop()
        e.accept()
