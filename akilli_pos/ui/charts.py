"""Temaya uyan, fareyle üzerine gelince değeri gösteren çubuk ve çizgi grafikler."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from .theme import T


def nice_max(v: float) -> float:
    """Dört eşit aralığa bölününce yuvarlak sayılar veren üst sınır."""
    if v <= 0:
        return 4.0
    step = v / 4
    p = 10.0 ** math.floor(math.log10(step))
    return 4 * p * next(m for m in (1, 2, 3, 4, 5, 6, 8, 10) if step <= m * p + 1e-9)


class _Chart(QWidget):
    LEFT, TOP, BOTTOM = 46, 14, 26

    def __init__(self, fmt=lambda v: f"{v:g}", axis=None, height: int = 200):
        super().__init__()
        self.fmt, self.axis = fmt, axis or fmt
        self.labels: list[str] = []
        self.hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        T.changed.connect(self.update)

    def area(self) -> QRectF:
        return QRectF(self.LEFT, self.TOP, self.width() - self.LEFT - 18, self.height() - self.TOP - self.BOTTOM)

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def _font(self, g, size=8.5, bold=False):
        f = QFont(self.font())
        f.setPointSizeF(size)
        f.setBold(bold)
        g.setFont(f)
        return QFontMetrics(f)

    def _grid(self, g, top: float):
        a = self.area()
        self._font(g)
        for i in range(5):
            y = a.bottom() - a.height() * i / 4
            g.setPen(QPen(T.q("line"), 1))
            g.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            g.setPen(T.q("muted"))
            g.drawText(QRectF(0, y - 9, self.LEFT - 7, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.axis(top * i / 4))

    def _x_labels(self, g, xs: list[float]):
        if not xs:
            return
        fm = self._font(g)
        g.setPen(T.q("muted"))
        need = max(fm.horizontalAdvance(t) for t in self.labels) + 14
        step = max(1, int(need / max(1.0, (xs[-1] - xs[0]) / max(1, len(xs) - 1))) + 1) if len(xs) > 1 else 1
        for i in range(len(xs) - 1, -1, -step):
            g.drawText(QRectF(xs[i] - 40, self.height() - self.BOTTOM + 5, 80, 18), Qt.AlignmentFlag.AlignCenter, self.labels[i])

    def _tip(self, g, x: float, y: float, title: str, value: str):
        fm = self._font(g, 9, True)
        w = max(fm.horizontalAdvance(title), fm.horizontalAdvance(value)) + 20
        r = QRectF(min(max(4, x - w / 2), self.width() - w - 4), max(2, y - 50), w, 42)
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(T.q("text"))
        g.drawRoundedRect(r, 7, 7)
        g.setPen(T.q("surface"))
        g.drawText(r.adjusted(0, 4, 0, -20), Qt.AlignmentFlag.AlignCenter, value)
        self._font(g, 8.5)
        g.drawText(r.adjusted(0, 21, 0, -3), Qt.AlignmentFlag.AlignCenter, title)


class BarChart(_Chart):
    def set_data(self, labels: list[str], values: list[float], strong: int | None = None):
        """strong: vurgulanacak çubuğun sırası (yoksa en yüksek değer)."""
        self.labels, self.values = labels, values
        self.strong = strong if strong is not None else (values.index(max(values)) if values else -1)
        self.hover = -1
        self.update()

    values: list = []
    strong = -1

    def _slot(self):
        return self.area().width() / max(1, len(self.values))

    def mouseMoveEvent(self, e):
        i = int((e.position().x() - self.LEFT) // self._slot()) if self.values else -1
        i = i if 0 <= i < len(self.values) else -1
        if i != self.hover:
            self.hover = i
            self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.values:
            g.setPen(T.q("muted"))
            g.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Bu dönemde veri yok")
            return
        a, top, slot = self.area(), nice_max(max(self.values)), self._slot()
        self._grid(g, top)
        bw = min(34.0, slot * .66)
        xs = []
        for i, v in enumerate(self.values):
            x = a.left() + slot * (i + .5)
            xs.append(x)
            h = a.height() * v / top
            g.setPen(Qt.PenStyle.NoPen)
            g.setBrush(T.q("accent", 255 if i in (self.strong, self.hover) else 105))
            path = QPainterPath()
            r = min(4.0, bw / 2, max(h, 0))
            path.addRoundedRect(QRectF(x - bw / 2, a.bottom() - h, bw, h + r), r, r)
            g.setClipRect(a)
            g.drawPath(path)
            g.setClipping(False)
        self._x_labels(g, xs)
        if self.hover >= 0:
            v = self.values[self.hover]
            self._tip(g, xs[self.hover], a.bottom() - a.height() * v / top, self.labels[self.hover], self.fmt(v))


class ForecastChart(_Chart):
    """Geçmiş satış (gri), ardından tahmin (yeşil, dolgulu)."""
    past: list = []
    future: list = []

    def set_data(self, labels: list[str], past: list[float], future: list[float]):
        self.labels, self.past, self.future = labels, past, future
        self.hover = -1
        self.update()

    def _xs(self):
        a, n = self.area(), len(self.past) + len(self.future)
        return [a.left() + a.width() * i / max(1, n - 1) for i in range(n)]

    def mouseMoveEvent(self, e):
        xs = self._xs()
        if xs:
            i = min(range(len(xs)), key=lambda k: abs(xs[k] - e.position().x()))
            if i != self.hover:
                self.hover = i
                self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        vals = self.past + self.future
        if not vals:
            g.setPen(T.q("muted"))
            g.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Grafik için bir ürün seçin")
            return
        a, top, xs, n = self.area(), nice_max(max(vals)), self._xs(), len(self.past)
        self._grid(g, top)
        pts = [QPointF(x, a.bottom() - a.height() * v / top) for x, v in zip(xs, vals)]
        if self.future:
            fut = pts[max(0, n - 1):]
            area = QPainterPath(QPointF(fut[0].x(), a.bottom()))
            for p in fut:
                area.lineTo(p)
            area.lineTo(fut[-1].x(), a.bottom())
            g.fillPath(area, T.q("accent", 34))
        g.setPen(QPen(T.q("muted"), 1.6))
        g.drawPolyline(pts[:n])
        if self.future:
            g.setPen(QPen(T.q("accent"), 2.6))
            g.drawPolyline(pts[max(0, n - 1):])
            g.setPen(QPen(T.q("strong"), 1, Qt.PenStyle.DashLine))
            g.drawLine(QPointF(xs[n - 1], a.top()), QPointF(xs[n - 1], a.bottom()))
        self._x_labels(g, xs)
        if self.hover >= 0:
            p = pts[self.hover]
            g.setPen(QPen(T.q("surface"), 2))
            g.setBrush(T.q("accent" if self.hover >= n else "muted"))
            g.drawEllipse(p, 5, 5)
            self._tip(g, p.x(), p.y(), self.labels[self.hover] + (" (tahmin)" if self.hover >= n else ""), self.fmt(vals[self.hover]))


class ShareBar(QWidget):
    """Payları tek yatay çubukta gösterir."""

    def __init__(self):
        super().__init__()
        self.parts: list[tuple[str, float, str]] = []      # (ad, değer, renk anahtarı)
        self.setFixedHeight(14)
        T.changed.connect(self.update)

    def set_parts(self, parts):
        self.parts = [p for p in parts if p[1] > 0]
        self.setToolTip("\n".join(p[0] for p in self.parts))
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        total = sum(p[1] for p in self.parts)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 7, 7)
        g.setClipPath(clip)
        g.fillRect(self.rect(), T.q("line"))
        x = 0.0
        for _name, v, col in self.parts:
            w = self.width() * v / total
            g.fillRect(QRectF(x, 0, w - 2, self.height()), T.q(col))
            x += w
