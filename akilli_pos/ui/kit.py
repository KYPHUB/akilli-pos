"""Arayüzün ortak bileşenleri: düğme, kart, tablo, ürün kutusu, adet seçici, pencere, bildirim."""
from __future__ import annotations

from PyQt6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QComboBox, QCompleter, QDialog, QDoubleSpinBox,
                             QFrame, QHBoxLayout, QHeaderView, QLabel, QLayout, QPushButton, QScrollArea, QSizePolicy, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from . import art
from .theme import T


# ---------------------------------------------------------------- biçimlendirme
def tl(value: float) -> str:
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " ₺"


def qty_str(q: float, unit: str) -> str:
    if unit == "kg":
        return f"{q:.3f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"
    return f"{int(round(q))} adet"


def date_str(value: str, time: bool = True) -> str:
    """2026-12-17 21:33:05 → 17.12.2026 21:33"""
    return f"{value[8:10]}.{value[5:7]}.{value[:4]}" + (f" {value[11:16]}" if time and len(value) > 11 else "")


def days_text(d: int) -> str:
    return "Bugün son gün" if d == 0 else "Yarın" if d == 1 else f"{d} gün" if d > 0 else f"{-d} gün geçti"


# ---------------------------------------------------------------- temel parçalar
def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    if name and name.startswith(("pill", "tag")):
        w.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
    return w


class Button(QPushButton):
    """İkonlu düğmede yazıyı ikondan ayırır (Qt'nin varsayılan boşluğu çok dardır)."""
    has_icon = False

    def setText(self, text: str) -> None:
        super().setText(f" {text}" if self.has_icon and text else text)


def button(text: str = "", icon: str | None = None, on=None, kind: str | None = None, tip: str = "", color: str | None = None,
           size: int = 18) -> QPushButton:
    b = Button()
    b.has_icon = bool(icon)
    b.setText(text)
    if kind:
        b.setObjectName(kind)
    if icon:
        T.set_icon(b, icon, color or ("on" if kind in ("primary", "pay") else "danger" if kind == "danger" else
                                      "accent" if kind == "link" else "body"), size)
    if tip:
        b.setToolTip(tip)
        if not text:
            b.setAccessibleName(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if on:
        b.clicked.connect(lambda _=False: on())
    return b


def icon_label(name: str, color: str = "muted", size: int = 20) -> QLabel:
    w = QLabel()
    T.set_icon(w, name, color, size)
    return w


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    return _fill(QHBoxLayout(), items, spacing, margins)


def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    return _fill(QVBoxLayout(), items, spacing, margins)


def _fill(lay, items, spacing, margins):
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        stretch = 0
        if isinstance(it, tuple):
            it, stretch = it
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it, stretch)
        else:
            lay.addLayout(it, stretch)
    return lay


def holder(layout) -> QWidget:
    w = QWidget()
    w.setLayout(layout)
    return w


def card(*items, spacing: int = 10, margins=(18, 16, 18, 16), name: str = "card") -> QFrame:
    f = QFrame()
    f.setObjectName(name)
    f.setLayout(vbox(*items, spacing=spacing, margins=margins))
    return f


def line() -> QFrame:
    f = QFrame()
    f.setObjectName("line")
    return f


def scroll(widget: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    s.setWidget(widget)
    return s


def clear(layout) -> None:
    while layout.count():
        it = layout.takeAt(0)
        if it.widget():
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout():
            clear(it.layout())


def empty_state(icon: str, title: str, text: str, action: QPushButton | None = None) -> QWidget:
    pic = icon_label(icon, "muted", 34)
    pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    t, s = label(title, "h3"), label(text, "muted", wrap=True)
    for w in (t, s):
        w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    s.setFixedWidth(290)
    s.ensurePolished()
    s.setMinimumHeight(s.heightForWidth(290) + 4)
    lay = vbox(None, pic, t, spacing=8)
    lay.addWidget(s, 0, Qt.AlignmentFlag.AlignHCenter)
    if action:
        lay.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)
    lay.addStretch(1)
    return holder(lay)


def thumb(product, size: int = 44) -> QLabel:
    w = QLabel()
    w.setFixedSize(size, size)
    w.setPixmap(pix(product, size))
    return w


def pix(product, size: int):
    keys = product.keys()
    return art.product_pixmap(product["name"], product["category"] if "category" in keys else None,
                              product["image_path"] if "image_path" in keys else None, size)


class Flow(QLayout):
    """Sığmayan öğeleri alt satıra geçiren yerleşim."""

    def __init__(self, gap: int = 6):
        super().__init__()
        self.gap, self._items = gap, []
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, it):
        self._items.append(it)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._run(QRect(0, 0, w, 0), False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        return QSize(max((i.sizeHint().width() for i in self._items), default=0), max((i.sizeHint().height() for i in self._items), default=0))

    def setGeometry(self, r):
        super().setGeometry(r)
        self._run(r, True)

    def _run(self, r, place: bool) -> int:
        x, y, h = r.x(), r.y(), 0
        for it in self._items:
            s = it.sizeHint()
            if x > r.x() and x + s.width() > r.right() + 1:
                x, y, h = r.x(), y + h + self.gap, 0
            if place:
                it.setGeometry(QRect(QPoint(x, y), s))
            x, h = x + s.width() + self.gap, max(h, s.height())
        return y + h - r.y()


class Segmented(QWidget):
    """Yan yana seçenekler; biri seçilidir."""
    changed = pyqtSignal(object)

    def __init__(self, options: list[tuple], kind: str = "seg", spacing: int = 6):
        super().__init__()
        self.buttons = {}
        lay = Flow(spacing) if kind == "chip" else hbox(spacing=spacing)
        self.setLayout(lay)
        if kind == "chip":
            p = self.sizePolicy()
            p.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
            p.setVerticalPolicy(QSizePolicy.Policy.Minimum)
            p.setHeightForWidth(True)
            self.setSizePolicy(p)
        for key, text, *icon in options:
            b = button(text, icon[0] if icon else None, kind=kind)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.set(k))
            self.buttons[key] = b
            lay.addWidget(b) if kind == "chip" else lay.addWidget(b, 1)
        self.value = None
        self.set(options[0][0], emit=False)

    def set(self, key, emit: bool = True) -> None:
        self.value = key
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        if emit:
            self.changed.emit(key)


class Stepper(QWidget):
    """− [değer] + biçiminde miktar seçici. Adet için tam sayı, kg için 100 g adım."""
    changed = pyqtSignal(float)

    def __init__(self, value: float = 1, unit: str = "adet", minimum: float | None = None, wide: bool = False):
        super().__init__()
        self.spin = QDoubleSpinBox()
        self.spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin.setKeyboardTracking(False)
        if not wide:
            self.spin.setObjectName("mini")
        self.spin.setFixedWidth(92 if wide else 66 if unit == "kg" else 46)
        self.minus = button("", "minus", lambda: self.spin.stepDown(), "mini", "Azalt", size=14)
        self.plus = button("", "plus", lambda: self.spin.stepUp(), "mini", "Artır", size=14)
        self.setLayout(hbox(self.minus, self.spin, self.plus, spacing=5))
        self.minimum = minimum
        self.configure(value, unit)
        self.spin.valueChanged.connect(self.changed)

    def configure(self, value: float, unit: str) -> None:
        self.spin.blockSignals(True)
        kg = unit == "kg"
        self.spin.setDecimals(3 if kg else 0)
        self.spin.setSingleStep(0.1 if kg else 1)
        self.spin.setRange(self.minimum if self.minimum is not None else (0.01 if kg else 1), 100000)
        self.spin.setSuffix(" kg" if kg else "")
        self.spin.setValue(value)
        self.spin.blockSignals(False)

    def value(self) -> float:
        return round(self.spin.value(), 3)

    def setValue(self, v: float) -> None:
        self.spin.setValue(v)


# ---------------------------------------------------------------- ürün kutusu
class ProductTile(QAbstractButton):
    """Raf görünümündeki ürün: görsel, ad, fiyat, SKT indirimi, stok uyarısı ve sepetteki miktar."""
    W, H = 148, 190

    def __init__(self, product, offer=None):
        super().__init__()
        self.in_cart = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(self.W, self.H)
        self.update_product(product, offer)

    def update_product(self, product, offer=None):
        self.p, self.offer = product, offer
        self.setAccessibleName(product["name"])
        self.setToolTip(f"{product['name']}\nStok: {qty_str(product['stock_qty'], product['unit'])}")
        self.update()

    def set_in_cart(self, q: float):
        if q != self.in_cart:
            self.in_cart = q
            self.update()

    def sizeHint(self):
        return QSize(self.W, self.H)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        hot, on = self.underMouse() or self.hasFocus(), self.in_cart > 0
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g.setPen(QPen(T.q("accent" if hot or on else "line"), 1.6 if hot or on else 1))
        g.setBrush(T.q("surface"))
        g.drawRoundedRect(r, 12, 12)
        shelf = QRectF(r.x() + 7, r.y() + 7, r.width() - 14, 108)
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(T.q("soft") if on else T.q("tile"))
        g.drawRoundedRect(shelf, 8, 8)
        size = 96 if not (hot and not self.isDown()) else 100
        g.drawPixmap(int(shelf.center().x() - size / 2), int(shelf.center().y() - size / 2), pix(self.p, size))
        out = self.p["stock_qty"] <= 0
        if out:
            g.setBrush(T.q("tile", 170))
            g.drawRoundedRect(shelf, 8, 8)
            self._tag(g, shelf.x() + 6, shelf.y() + 6, "Tükendi", "danger", "surface")
        elif self.offer:
            self._tag(g, shelf.x() + 6, shelf.y() + 6, f"%{self.offer[0]:.0f}", "tag", "tagtext")
        elif self.p["stock_qty"] <= self.p["min_stock"]:
            self._tag(g, shelf.x() + 6, shelf.y() + 6, "Az kaldı", "warnsoft", "warn")
        if on:
            txt = f"{self.in_cart:g}".replace(".", ",")
            f = QFont(self.font())
            f.setPointSizeF(9)
            f.setBold(True)
            g.setFont(f)
            w = max(24, QFontMetrics(f).horizontalAdvance(txt) + 12)
            b = QRectF(shelf.right() - w - 5, shelf.y() + 5, w, 24)
            g.setBrush(T.q("accent"))
            g.drawRoundedRect(b, 12, 12)
            g.setPen(T.q("on"))
            g.drawText(b, Qt.AlignmentFlag.AlignCenter, txt)
        f = QFont(self.font())
        f.setPointSizeF(9.5)
        g.setFont(f)
        g.setPen(T.q("text"))
        box = QRectF(r.x() + 11, shelf.bottom() + 6, r.width() - 20, 34)
        name = self.p["name"]
        fm = QFontMetrics(f)
        if fm.horizontalAdvance(name) > box.width() * 1.8:
            name = fm.elidedText(name, Qt.TextElideMode.ElideRight, int(box.width() * 1.8))
        g.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, name)
        y = r.bottom() - 13
        price = self.p["sale_price"]
        f.setPointSizeF(12)
        f.setWeight(QFont.Weight.DemiBold)
        g.setFont(f)
        if self.offer:
            new = tl(price * (1 - self.offer[0] / 100))
            g.setPen(T.q("text"))
            g.drawText(int(r.x() + 11), int(y), new)
            x = r.x() + 11 + QFontMetrics(f).horizontalAdvance(new) + 7
            f.setPointSizeF(8.5)
            f.setWeight(QFont.Weight.Normal)
            f.setStrikeOut(True)
            g.setFont(f)
            g.setPen(T.q("muted"))
            old = f"{price:.2f}".replace(".", ",")
            g.drawText(int(x), int(y), old)
            if self.p["unit"] == "kg":
                x += QFontMetrics(f).horizontalAdvance(old) + 3
                f.setStrikeOut(False)
                g.setFont(f)
                g.drawText(int(x), int(y), "/kg")
        else:
            txt = tl(price)
            g.setPen(T.q("text"))
            g.drawText(int(r.x() + 11), int(y), txt)
            if self.p["unit"] == "kg":
                x = r.x() + 11 + QFontMetrics(f).horizontalAdvance(txt)
                f.setPointSizeF(8.5)
                f.setWeight(QFont.Weight.Normal)
                g.setFont(f)
                g.setPen(T.q("muted"))
                g.drawText(int(x + 2), int(y), "/kg")
        g.end()

    def _tag(self, g, x, y, text, bg, fg):
        f = QFont(self.font())
        f.setPointSizeF(9)
        f.setBold(True)
        g.setFont(f)
        w = QFontMetrics(f).horizontalAdvance(text) + 12
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(T.q(bg))
        b = QRectF(x, y, w, 21)
        g.drawRoundedRect(b, 5, 5)
        g.setPen(T.q(fg))
        g.drawText(b, Qt.AlignmentFlag.AlignCenter, text)


class TileGrid(QWidget):
    """Genişliğe göre sütun sayısı değişen kutu ızgarası."""

    def __init__(self, gap: int = 12, min_w: int = ProductTile.W, h: int = ProductTile.H):
        super().__init__()
        self.gap, self.min_w, self.h = gap, min_w, h
        self.items: list[QWidget] = []

    def set_items(self, widgets: list[QWidget]) -> None:
        for w in self.items:
            if w not in widgets:
                w.hide()
        self.items = widgets
        for w in widgets:
            w.setParent(self)
            w.show()
        self._place()

    def _place(self):
        cols = max(1, (self.width() + self.gap) // (self.min_w + self.gap))
        w = (self.width() - self.gap * (cols - 1)) / cols
        for i, it in enumerate(self.items):
            r, c = divmod(i, cols)
            it.setGeometry(int(c * (w + self.gap)), r * (self.h + self.gap), int(w), self.h)
        rows = (len(self.items) + cols - 1) // cols
        self.setMinimumHeight(max(0, rows * (self.h + self.gap) - self.gap))

    def resizeEvent(self, e):
        self._place()


# ---------------------------------------------------------------- tablolar
def make_table(headers: list[str], stretch_col: int | None = 0, row_h: int = 44) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(row_h)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    t.setIconSize(QSize(row_h - 10, row_h - 10))
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if stretch_col is not None:
        h.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    return t


def fill_table(t: QTableWidget, rows: list[list], align_right=(), data: list | None = None, pixmaps: list | None = None,
               colors: dict | None = None) -> None:
    """colors: (satır, sütun) -> tema renk anahtarı"""
    t.setUpdatesEnabled(False)
    t.setRowCount(len(rows))
    for c in range(t.columnCount()):
        h = t.horizontalHeaderItem(c)
        if h:
            h.setTextAlignment((Qt.AlignmentFlag.AlignRight if c in align_right else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter)
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            it = QTableWidgetItem("" if val is None else str(val))
            if c in align_right:
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if colors and (r, c) in colors:
                it.setForeground(T.q(colors[r, c]))
            if c == 0:
                if data is not None:
                    it.setData(Qt.ItemDataRole.UserRole, data[r])
                if pixmaps is not None and pixmaps[r] is not None:
                    ic = QIcon(pixmaps[r])
                    ic.addPixmap(pixmaps[r], QIcon.Mode.Selected)   # seçili satırda görsel boyanmasın
                    it.setIcon(ic)
            t.setItem(r, c, it)
    t.setUpdatesEnabled(True)


def row_data(t: QTableWidget):
    r = t.currentRow()
    return None if r < 0 or t.item(r, 0) is None else t.item(r, 0).data(Qt.ItemDataRole.UserRole)


# ---------------------------------------------------------------- müşteri seçimi
def customer_box(on_change) -> QComboBox:
    """Adın bir kısmı yazılınca eşleşen müşterileri listeleyen seçim kutusu."""
    box = QComboBox()
    box.setEditable(True)
    box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    box.lineEdit().setPlaceholderText("Müşteri adı yazın veya seçin")
    box.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    box.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    box.currentIndexChanged.connect(on_change)
    box.lineEdit().textEdited.connect(on_change)
    return box


def fill_customers(box: QComboBox, names: list[tuple[int, str]]) -> None:
    cur = chosen(box)
    box.blockSignals(True)
    box.clear()
    for cid, name in names:
        box.addItem(name, cid)
    box.setCurrentIndex(box.findData(cur) if cur is not None else -1)
    if cur is None:
        box.setEditText("")
    box.blockSignals(False)


def chosen(box: QComboBox):
    """Kutuda adı tam olarak görünen kaydın kimliği. Yazı hiçbir kayda uymuyorsa None (yarım yazılmış ad geçerli değildir)."""
    text = box.currentText().strip()
    i = box.currentIndex()
    if i < 0 or box.itemText(i) != text:
        i = box.findText(text, Qt.MatchFlag.MatchFixedString) if text else -1
    return box.itemData(i) if i >= 0 else None


# ---------------------------------------------------------------- pencereler
class Modal(QDialog):
    """Başlık, içerik ve alt düğmelerden oluşan standart pencere."""

    def __init__(self, parent, title: str, ok: str | None = "Kaydet", cancel: str | None = "Vazgeç", width: int = 440, ok_kind: str = "primary"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        self.err = label("", "bad", wrap=True)
        self.err.hide()
        foot = hbox(None)
        if cancel:
            foot.addWidget(button(cancel, on=self.reject))
        self.ok = button(ok, on=self.submit, kind=ok_kind) if ok else None
        if self.ok:
            self.ok.setDefault(True)
            foot.addWidget(self.ok)
        self.setLayout(vbox(label(title, "h2"), self.body, self.err, 4, foot, spacing=12, margins=(22, 18, 22, 18)))
        self.on_submit = None

    def add(self, *items) -> None:
        for it in items:
            self.body.addWidget(it) if isinstance(it, QWidget) else self.body.addLayout(it)

    def field(self, text: str, widget: QWidget, hint: str = "") -> QWidget:
        self.body.addLayout(vbox(label(text, "strong"), hbox(widget, None) if isinstance(widget, Stepper) else widget, *([label(hint, "small", wrap=True)] if hint else []), spacing=4))
        return widget

    def submit(self) -> None:
        """on_submit hata verirse pencere kapanmaz, neden kapanmadığı içinde yazar."""
        try:
            if self.on_submit:
                self.on_submit()
        except Exception as e:  # noqa: BLE001 - iş kuralı hatası kullanıcıya gösterilir
            self.err.setText(str(e))
            self.err.show()
            return
        self.accept()


def confirm(parent, title: str, text: str, ok: str, danger: bool = False) -> bool:
    m = Modal(parent, title, ok=ok, width=400)
    m.add(label(text, wrap=True))
    return bool(m.exec())


def error(parent, msg: str) -> None:
    m = Modal(parent, "İşlem tamamlanamadı", ok="Tamam", cancel=None, width=400)
    m.add(label(msg, wrap=True))
    m.exec()


# ---------------------------------------------------------------- bildirim (toast)
class Toast(QLabel):
    """Pencerenin sağ altında birkaç saniye görünen, işi bölmeyen bildirim. Birden çoksa alt alta dizilir."""

    _live: list = []

    def __init__(self, parent: QWidget, text: str, kind: str = "", msec: int = 3200):
        super().__init__(text, parent)
        self.setObjectName({"ok": "toastOk", "err": "toastErr"}.get(kind, "toast"))
        self.setWordWrap(True)
        self.setFixedWidth(360)
        self.adjustSize()
        Toast._live = [t for t in Toast._live if t.parent() is parent and t.isVisible()]
        Toast._live.append(self)
        self._restack(parent)
        self.raise_()
        self.show()
        QTimer.singleShot(msec, self._close)

    @staticmethod
    def _restack(parent):
        y = parent.height() - 24
        for t in reversed(Toast._live):
            y -= t.height()
            t.move(parent.width() - t.width() - 24, y)
            y -= 8

    def _close(self):
        parent = self.parent()
        if self in Toast._live:
            Toast._live.remove(self)
        self.deleteLater()
        if parent is not None:
            Toast._restack(parent)


def toast(widget: QWidget, text: str, kind: str = "") -> None:
    win = widget.window()
    Toast(win, text, kind)


# ---------------------------------------------------------------- arka plan işleri
class _Worker(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            self.done.emit(self.fn(*self.args, **self.kwargs))
        except Exception as e:  # noqa: BLE001 - kullanıcıya gösterilir
            self.failed.emit(f"{type(e).__name__}: {e}")


_RUNNING: set = set()


def run_async(fn, *args, on_done=None, on_error=None, **kwargs) -> QThread:
    """fn(*args) çağrısını ayrı bir iş parçacığında çalıştırır, sonucu arayüz iş parçacığına döndürür."""
    th = QThread()
    wk = _Worker(fn, args, kwargs)
    wk.moveToThread(th)
    th.started.connect(wk.run)
    if on_done:
        wk.done.connect(on_done)
    if on_error:
        wk.failed.connect(on_error)
    wk.done.connect(th.quit)
    wk.failed.connect(th.quit)
    pair = (th, wk)
    _RUNNING.add(pair)
    th.finished.connect(lambda: _RUNNING.discard(pair))
    th.start()
    return th
