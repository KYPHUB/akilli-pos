"""Ürün tanıma ekranı: fotoğraf veya kameradan ürünü tanır, adedini sayar ve sepete ekler."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QFileDialog, QLabel, QLineEdit, QWidget

from ..config import DATA_DIR
from ..services import products, settings
from ..vision.camera import Camera, phone_url
from ..vision.detector import CountSmoother, count, weight_warning
from .ai_models import MODELS
from .kit import (Modal, Stepper, button, card, empty_state, fill_table, hbox, holder, label, make_table, pix, row_data, run_async, tl, toast, vbox)
from .theme import T

SAMPLES = DATA_DIR / "ornek_gorseller"
IMG_FILTER = "Görüntüler (*.jpg *.jpeg *.png *.bmp *.webp)"


def to_pixmap(frame: np.ndarray, w: int, h: int) -> QPixmap:
    """Görüntüyü alana oranını bozmadan sığdırır, köşelerini yuvarlatır."""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    hh, ww, _ = rgb.shape
    img = QImage(rgb.data, ww, hh, 3 * ww, QImage.Format.Format_RGB888).copy()
    src = QPixmap.fromImage(img).scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(src.size())
    out.fill(Qt.GlobalColor.transparent)
    g = QPainter(out)
    g.setRenderHint(QPainter.RenderHint.Antialiasing)
    p = QPainterPath()
    p.addRoundedRect(QRectF(out.rect()), 10, 10)
    g.setClipPath(p)
    g.drawPixmap(0, 0, src)
    g.end()
    return out


def read_image(path: str):
    """Türkçe karakterli yollarda da çalışan görüntü okuma (cv2.imread Windows'ta bunu desteklemez)."""
    data = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


class DropLabel(QLabel):
    def __init__(self, on_file):
        super().__init__()
        self.on_file = on_file
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.on_file(urls[0].toLocalFile())


class VisionPage(QWidget):
    counts: dict = {}
    _counted = None
    last_dets = None

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.cap = None
        self.busy = False
        self.frame = None
        self.smooth = CountSmoother()

        self.b_cam = button("Kamerayı aç", "camera", self.toggle_camera, "primary")
        self.b_phone = button("Telefon kamerası", "camera", self.connect_phone, tip="Aynı ağdaki telefonu kamera olarak kullanır")
        self.b_file = button("Fotoğraf seç", "image", self.open_file)
        self.b_sample = button("Örnek fotoğraf", "file", self.open_sample, tip="Kamera olmadan denemek için")
        self.view = DropLabel(self.process_file)
        self.view.setObjectName("stage")
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setMinimumSize(520, 380)
        self.view.setText("Kamerayı açın ya da bir fotoğrafı buraya sürükleyin.\n\nÜrünleri aralarında boşluk bırakarak yakından gösterin.")
        self.status = label("", "muted")
        left = card(hbox(self.b_cam, self.b_phone, self.b_file, self.b_sample, None), (self.view, 1), self.status, spacing=12)

        self.table = make_table(["Ürün", "Adet", "Güven"], row_h=58)
        self.table.itemSelectionChanged.connect(self._product_changed)
        self.none = empty_state("camera", "Henüz ürün yok", "Muz, elma, portakal, brokoli ve havucu tanır. Diğer ürünleri satış ekranından seçin.")
        self.qty = Stepper(1, "adet", wide=True)
        self.weight = Stepper(1.0, "kg", wide=True)
        self.price = label("", "figure")
        self.unit_note = label("", "small", wrap=True)
        self.weight_row = holder(hbox(label("Terazideki ağırlık", "strong"), None, self.weight))
        self.form = holder(vbox(hbox(label("Sayılan adet", "strong"), None, self.qty), self.weight_row, self.unit_note, hbox(label("Tutar", "muted"), None, self.price), spacing=10))
        self.qty.changed.connect(lambda *_: self._update_price())
        self.weight.changed.connect(lambda *_: self._update_price())
        self.b_add = button("Sepete ekle", None, self.add_selected, "pay")
        right = card(label("Bulunan ürünler", "h2"), (self.table, 1), (self.none, 1), self.form, self.b_add, spacing=12)
        right.setFixedWidth(400)
        self.setLayout(hbox((left, 1), right, spacing=14, margins=(24, 4, 20, 20)))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.on_models_changed()
        self._fill({}, {})

    # ---------------------------------------------------- durum
    def on_models_changed(self):
        st = MODELS.state["vision"]
        self.status.setText("" if st == "hazır" else f"Görüntü modeli yüklenemedi: {MODELS.vision_error}" if st == "hata" else
                            "Görüntü modeli hazırlanıyor. Seçtiğiniz fotoğraf hazır olunca işlenir.")

    def hideEvent(self, e):
        self.stop_camera()
        super().hideEvent(e)

    # ---------------------------------------------------- girişler
    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Fotoğraf seç", str(Path.home() / "Pictures"), IMG_FILTER)
        if path:
            self.process_file(path)

    def open_sample(self):
        path, _ = QFileDialog.getOpenFileName(self, "Örnek fotoğraf seç", str(SAMPLES), IMG_FILTER)
        if path:
            self.process_file(path)

    def process_file(self, path: str):
        self.stop_camera()
        img = read_image(path)
        if img is None:
            toast(self, "Bu dosya bir görüntü olarak açılamadı.", "err")
            return
        self.frame, self._counted, self.last_dets = img, None, None
        self._show(img)
        self._detect(img, from_camera=False)

    def toggle_camera(self):
        if self.cap is not None:
            self.stop_camera()
            return
        self.start_camera()

    def connect_phone(self):
        m = Modal(self, "Telefon kamerası", ok="Bağlan", width=460)
        m.add(label("Telefon ve bilgisayar aynı Wi-Fi ağında olmalı. Telefonda DroidCam uygulamasını açın, ekranda yazan Wi-Fi IP adresini girin.", wrap=True))
        ip = QLineEdit(settings.get(self.ctx.db, "camera_url"))
        ip.setPlaceholderText("192.168.1.20")
        m.field("Telefondaki adres", ip)

        def go():
            m.url = phone_url(ip.text())
        m.on_submit = go
        if m.exec():
            settings.put(self.ctx.db, "camera_url", ip.text().strip())
            self.stop_camera()
            self.start_camera(m.url)

    def start_camera(self, url: str | None = None):
        self.cap = Camera(url)
        self.frame = self.last_dets = None
        self.status.setText("Kamera açılıyor…")
        self.smooth.reset()
        self._counted = None
        self.b_cam.setText("Kamerayı kapat")
        self.timer.start(60)

    def _camera_failed(self, msg):
        phone = self.cap.url
        self.stop_camera()
        self.status.setText("")
        toast(self, f"{msg} " + ("Adresi ve iki cihazın aynı ağda olduğunu kontrol edin." if phone else "Telefon kamerasını ya da fotoğraf seçmeyi deneyin."), "err")

    def stop_camera(self):
        self.timer.stop()
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.b_cam.setText("Kamerayı aç")

    def _tick(self):
        if self.cap is None:
            return
        if self.cap.error:
            self._camera_failed(self.cap.error)
            return
        frame = self.cap.frame
        if frame is None or frame is self.frame:
            return
        if frame[::16, ::16].std(axis=(0, 1)).max() < 2:   # tek renk kare: sürücü açık ama telefon bağlı değil
            self.status.setText("Kamera açık ama görüntü gelmiyor. DroidCam kullanıyorsanız telefonu bağlayın.")
            self.frame = frame
            self._show(frame)
            return
        self.frame = frame
        if not self.busy:
            self._detect(frame, from_camera=True)
        elif self.last_dets is not None:
            self._show(frame, self.last_dets)

    # ---------------------------------------------------- tanıma
    def _detect(self, frame, from_camera: bool):
        if self.busy:
            return
        self.busy = True
        if not from_camera:
            self.status.setText("Tanınıyor…")

        def work():
            det = MODELS.get_detector()
            return det.detect(frame), det.last_ms

        run_async(work, on_done=lambda r: self._on_result(frame, *r), on_error=self._on_error)

    def _on_error(self, msg):
        self.busy = False
        self.status.setText(f"Tanıma yapılamadı: {msg}")

    def _on_result(self, frame, dets, ms):
        self.busy = False
        self.last_dets = dets
        self._show(self.frame if self.cap and self.frame is not None else frame, dets)
        counts = self.smooth.add(count(dets)) if self.cap else count(dets)
        self._fill(counts, MODELS.get_detector().summarize(dets), ms)

    def _fill(self, counts, conf, ms=None):
        cur = row_data(self.table)
        found = []
        for lab, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            p = products.get_by_vision_label(self.ctx.db, lab)
            if p is not None:
                found.append((p, n, f"%{conf[lab] * 100:.0f}" if lab in conf else ""))
        ids = [p["id"] for p, *_ in found]
        self.counts = {p["id"]: n for p, n, _ in found}
        self.table.blockSignals(True)
        fill_table(self.table, [[f"{p['name']}\n{tl(p['sale_price'])} / {p['unit']}", n, c] for p, n, c in found], {1, 2}, ids, [pix(p, 48) for p, *_ in found])
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        if ids:
            self.table.selectRow(ids.index(cur) if cur in ids else 0)
        self.table.blockSignals(False)
        for w, on in ((self.table, bool(ids)), (self.form, bool(ids)), (self.none, not ids)):
            w.setVisible(on)
        self._product_changed()
        if ms is not None:
            self.status.setText(("Bulunan: " + ", ".join(f"{n} {p['name'].lower()}" for p, n, _ in found) + f"   ({ms:.0f} ms)") if ids else
                                "Tanıdığı bir ürün göremedi. Ürünü yaklaştırın ve üst üste gelmeyecek biçimde koyun.")

    def _show(self, frame, dets=None):
        img = frame
        if dets:
            from ..vision.detector import draw
            img = draw(frame, dets)
        self.view.setPixmap(to_pixmap(img, self.view.width() - 24, self.view.height() - 24))

    # ---------------------------------------------------- seçim ve sepet
    def _product(self):
        pid = row_data(self.table)
        return products.get(self.ctx.db, pid) if pid is not None else None

    def _product_changed(self):
        """Adet kutusuna sayılan değeri yazar; kg ile satılan üründe tutar ağırlıktan hesaplanır."""
        p = self._product()
        self.b_add.setEnabled(p is not None)
        counted = (p["id"], self.counts.get(p["id"], 1)) if p is not None else None
        if counted and counted != self._counted:  # sayım değişmedikçe elle yapılan düzeltme korunur
            self.qty.setValue(counted[1])
        self._counted = counted
        if p is not None:
            self.weight_row.setVisible(p["unit"] == "kg")
        self._update_price()

    def amount(self, p) -> float:
        """Sepete yazılacak miktar: adetle satılan üründe sayılan adet, kg ile satılanda ağırlık."""
        return self.weight.value() if p["unit"] == "kg" else self.qty.value()

    def _update_price(self):
        p = self._product()
        self.price.setText(tl(p["sale_price"] * self.amount(p)) if p is not None else "")
        if p is None:
            return
        kg = p["unit"] == "kg"
        warn = weight_warning(p["vision_label"], self.qty.value(), self.weight.value()) if kg else ""
        self.unit_note.setText(warn or ("Bu ürün kiloyla satılıyor; tutar ağırlıktan hesaplanır." if kg else "Sayım yanlışsa adedi düzeltin."))
        self.unit_note.setStyleSheet(f"color: {T['danger']}; font-weight: 600;" if warn else "")

    def add_selected(self):
        p = self._product()
        if p is None:
            return
        self.stop_camera()
        self.ctx.window.add_to_cart(p, self.amount(p), "kamera")
