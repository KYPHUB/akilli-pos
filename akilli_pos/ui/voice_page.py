"""Sesli kayıt: konuşma, ses dosyası ya da yazıdan cari hesap kaydı."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QAbstractButton, QComboBox, QFileDialog, QLineEdit, QWidget

from ..config import CUSTOMER_MATCH_THRESHOLD, DATA_DIR, RECORD_SECONDS
from ..services import customers, settings
from ..voice.command_parser import parse_command
from . import icons
from .ai_models import MODELS
from .customers_page import money
from .kit import Segmented, button, card, chosen, customer_box, error, fill_customers, hbox, label, run_async, tl, toast, vbox
from .theme import T

EXAMPLES = ["Ahmet Yılmaz'ın hesabına 250 lira veresiye yaz", "Mehmet Demir 1.500 TL ödeme yaptı", "Ayşe Kaya'ya yüz elli lira borç ekle",
            "Fatma Çelik'ten iki yüz yirmi beş lira tahsilat al"]
AUDIO_FILTER = "Ses dosyaları (*.wav *.mp3 *.m4a *.ogg *.opus *.flac *.aac *.webm);;Tüm dosyalar (*)"


class MicButton(QAbstractButton):
    """Büyük mikrofon düğmesi; kayıt sırasında kalan süreyi çevresindeki halkada gösterir."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(132, 132)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Konuşmaya başla")
        self.progress = None

    def set_progress(self, v):
        self.progress = v
        self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        rec = self.progress is not None
        col = "danger" if rec else "accent2" if self.underMouse() and self.isEnabled() else "accent"
        g.setPen(Qt.PenStyle.NoPen)
        g.setBrush(T.q("dangersoft" if rec else "soft"))
        g.drawEllipse(QRectF(2, 2, 128, 128))
        g.setBrush(T.q(col if self.isEnabled() or rec else "strong"))
        g.drawEllipse(QRectF(18, 18, 96, 96))
        if rec:
            g.setPen(QPen(T.q("danger"), 5, cap=Qt.PenCapStyle.RoundCap))
            g.setBrush(Qt.BrushStyle.NoBrush)
            g.drawArc(QRectF(7, 7, 118, 118), 90 * 16, -int(self.progress * 360 * 16))
        g.drawPixmap(45, 45, icons.pixmap("mic", T["on"], 42))


class VoicePage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.parsed = ctx, None
        self.names = customers.all_names(ctx.db)
        self.mic = MicButton()
        self.mic.clicked.connect(self.start_record)
        self.rec_title, self.rec_status = label("Mikrofona basıp konuşun", "h2"), label("", "muted", wrap=True)
        for w in (self.rec_title, self.rec_status):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.b_file = button("Ses dosyası seç", "file", self.open_audio, tip="WAV, MP3, M4A veya WhatsApp sesli mesajı (OGG)")
        self.device = QComboBox()
        self.device.setMinimumWidth(320)
        self.device.setToolTip("Dinlenecek mikrofon")
        self.device.activated.connect(lambda *_: settings.put(ctx.db, "microphone", self.device.currentText()))
        self.heard = 0.0
        self.text = QLineEdit()
        self.text.setPlaceholderText("Ya da komutu buraya yazıp Enter'a basın")
        self.text.returnPressed.connect(self.parse)
        ex = vbox(label("Örnek komutlar", "small"), spacing=3)
        for t in EXAMPLES:
            ex.addWidget(button(t, on=lambda t=t: (self.text.setText(t), self.parse()), kind="link"), 0, Qt.AlignmentFlag.AlignLeft)
        left = card(spacing=12, margins=(26, 22, 26, 20))
        lay = left.layout()
        lay.addStretch(1)
        lay.addWidget(self.mic, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.rec_title)
        lay.addWidget(self.rec_status)
        lay.addWidget(self.device, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.b_file, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        lay.addLayout(hbox((self.text, 1), button("Anla", on=self.parse)))
        lay.addLayout(ex)

        self.customer = customer_box(self._show_balance)
        self.intent = Segmented([("borc", "Borç yaz", "book"), ("tahsilat", "Ödeme al", "wallet")])
        self.intent.set(None)
        self.amount = money()
        self.conf = label("Komut verince bu alanlar kendiliğinden dolar.", "muted", wrap=True)
        self.balance = label("", "muted")
        self.b_ok = button("Onayla ve kaydet", None, self.commit, "pay")
        right = card(label("Kontrol edin", "h2"), label("Siz onaylamadan hiçbir şey kaydedilmez.", "muted"), 6, label("Müşteri", "strong"), self.customer, self.balance, 4,
                     label("İşlem", "strong"), self.intent, 4, label("Tutar", "strong"), self.amount, 8, self.conf, None, self.b_ok, spacing=7, margins=(24, 20, 24, 20))
        right.setFixedWidth(410)
        self.setLayout(hbox((left, 1), right, spacing=14, margins=(24, 4, 20, 20)))
        self.count = QTimer(self)
        self.count.setInterval(50)
        self.count.timeout.connect(self._tick)
        self.refresh()
        self.load_devices()
        self.on_models_changed()

    # ---------------------------------------------------- durum
    def refresh(self):
        self.names = customers.all_names(self.ctx.db)
        fill_customers(self.customer, self.names)
        self._show_balance()

    def load_devices(self):
        """Mikrofon listesini doldurur; önceki seçim yoksa ilk gerçek mikrofon seçilir."""
        from ..voice import asr
        try:
            found = asr.input_devices()
        except Exception:  # noqa: BLE001  (ses sürücüsü yoksa yazıyla devam edilir)
            found = []
        self.device.clear()
        for i, name in found:
            self.device.addItem(name, i)
        self.device.setCurrentIndex(max(0, self.device.findText(settings.get(self.ctx.db, "microphone"))) if found else -1)
        self.device.setVisible(bool(found))

    def showEvent(self, e):
        super().showEvent(e)
        if self.mic.isEnabled():
            self.load_devices()

    def on_models_changed(self):
        if self.count.isActive():
            return
        st = MODELS.state["voice"]
        self.rec_status.setText(f"{RECORD_SECONDS} saniye dinler, sonra yazıya çevirir." if st == "hazır" else
                                "Ses modeli yüklenemedi. Komutu aşağıya yazabilirsiniz." if st == "hata" else
                                "Ses modeli hazırlanıyor. Bu sırada komutu aşağıya yazabilirsiniz.")

    def _show_balance(self, *_):
        cid = chosen(self.customer)
        self.balance.setText(f"Güncel borcu {tl(customers.balance(self.ctx.db, cid))}" if cid is not None else
                             "Listeden bir müşteri seçin." if self.customer.currentText().strip() else "")

    def _busy(self, on: bool, title: str = "", msg: str = ""):
        self.mic.setEnabled(not on)
        self.device.setEnabled(not on)
        self.b_file.setEnabled(not on)
        self.rec_title.setText(title or "Mikrofona basıp konuşun")
        if msg:
            self.rec_status.setText(msg)
        if not on:
            self.count.stop()
            self.mic.set_progress(None)

    # ---------------------------------------------------- ses
    def start_record(self):
        from ..voice import asr
        self._busy(True, "Dinliyorum…", "Örneğin: “Ahmet Yılmaz'ın hesabına 250 lira yaz”")
        self.left, self.heard = RECORD_SECONDS, 0.0
        dev = self.device.currentData()
        self.count.start()
        names = [n for _, n in self.names]

        def work():
            return asr.transcribe(asr.record(RECORD_SECONDS, device=dev), names)

        run_async(work, on_done=self._on_asr, on_error=self._on_asr_error)

    def _tick(self):
        from ..voice import asr
        self.left -= 0.05
        self.heard = max(self.heard, asr.level)
        if self.left < RECORD_SECONDS - 1:
            self.rec_status.setText("Sesiniz geliyor, konuşmaya devam edin." if self.heard >= asr.SILENCE_PEAK * 3 else "Henüz ses gelmiyor. Biraz daha yüksek sesle konuşun.")
        if self.left > 0:
            self.mic.set_progress(self.left / RECORD_SECONDS)
        else:
            self.count.stop()
            self.mic.set_progress(None)
            self.rec_title.setText("Yazıya çevriliyor…")
            self.rec_status.setText("")

    def open_audio(self):
        start = DATA_DIR / "ornek_sesler"
        path, _ = QFileDialog.getOpenFileName(self, "Ses dosyası seç", str(start if start.exists() else Path.home()), AUDIO_FILTER)
        if path:
            self.process_audio(path)

    def process_audio(self, path: str):
        from ..voice import asr
        self._busy(True, "Yazıya çevriliyor…", Path(path).name)
        run_async(asr.transcribe, path, [n for _, n in self.names], on_done=self._on_asr, on_error=self._on_asr_error)

    def _on_asr(self, res):
        self._busy(False)
        self.on_models_changed()
        if not res["text"]:
            toast(self, "Seste konuşma algılanamadı. Mikrofona yaklaşıp tekrar deneyin.", "err")
            return
        self.text.setText(res["text"])
        self.parse()

    def _on_asr_error(self, msg):
        self._busy(False)
        self.on_models_changed()
        if msg.startswith("Mikrofondan ses gelmedi"):
            error(self, msg)
            return
        error(self, f"Ses alınamadı ya da yazıya çevrilemedi. Komutu yazarak devam edebilirsiniz.\n\nAyrıntı: {msg}")

    # ---------------------------------------------------- ayrıştırma ve kayıt
    def parse(self):
        txt = self.text.text().strip()
        if not txt:
            return
        p = self.parsed = parse_command(txt, self.names, CUSTOMER_MATCH_THRESHOLD)
        i = self.customer.findData(p.customer_id) if p.customer_id is not None else -1
        self.customer.setCurrentIndex(i)
        if i < 0:
            self.customer.setEditText("")
        self.intent.set(p.intent)
        self.amount.setValue(p.amount or 0)
        if p.missing:
            text, kind = "Anlaşılamayan alan: " + ", ".join(p.missing) + ". Elle doldurun.", "bad"
        elif p.warnings:
            text, kind = " ".join(p.warnings) + (" Olası: " + ", ".join(n for _, n, _s in p.candidates) if p.candidates else ""), "bad"
        else:
            text, kind = "Bütün alanlar bulundu. Kontrol edip onaylayın.", "ok"
        self.conf.setText(text)
        self.conf.setObjectName(kind)
        self.conf.style().polish(self.conf)
        self._show_balance()

    def commit(self):
        cid, intent, amount = chosen(self.customer), self.intent.value, self.amount.value()
        if cid is None or intent is None or amount <= 0:
            toast(self, "Müşteri, işlem ve tutarın üçü de dolu olmalı.", "err")
            return
        txt = self.text.text().strip()
        try:
            customers.add_movement(self.ctx.db, self.ctx.user, cid, intent, amount, description=(f"Sesli komut: {txt}" if txt else "Sesli kayıt")[:200], source="sesli")
        except Exception as e:  # noqa: BLE001
            error(self, str(e))
            return
        log = self.parsed.as_dict() if self.parsed else {}
        log["onaylanan"] = {"customer_id": cid, "intent": intent, "amount": amount}
        self.ctx.db.execute("INSERT INTO voice_logs(transcript, parsed_json, confirmed) VALUES (?, ?, 1)", (txt, json.dumps(log, ensure_ascii=False)))
        toast(self, f"{self.customer.currentText()}: {tl(amount)} {'borç yazıldı' if intent == 'borc' else 'ödeme alındı'}. "
                    f"Yeni borcu {tl(customers.balance(self.ctx.db, cid))}.", "ok")
        self.text.clear()
        self.parsed = None
        self.customer.setCurrentIndex(-1)
        self.customer.setEditText("")
        self.intent.set(None)
        self.amount.setValue(0)
        self.conf.setText("Kaydedildi. Yeni bir komut verebilirsiniz.")
        self.ctx.window.data_changed("voice")
