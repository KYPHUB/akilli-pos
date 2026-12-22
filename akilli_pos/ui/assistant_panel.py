"""Yardımcı paneli: hazır sorular ve cevaplar (services/assistant.py kurallarıyla)."""
from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
from PyQt6.QtWidgets import QFrame, QLineEdit

from ..services import assistant
from .kit import Segmented, button, card, clear, hbox, holder, label, line, scroll, vbox

WIDTH = 392


class AssistantPanel(QFrame):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.setObjectName("panel")
        self.setFixedWidth(WIDTH)
        self.log = vbox(spacing=10, margins=(18, 6, 14, 12))
        self.area = scroll(holder(vbox(self.log, None)))
        self.input = QLineEdit()
        self.input.setPlaceholderText("Sorunuzu yazın")
        self.input.returnPressed.connect(self.send)
        self.groups = Segmented([(g, g) for g in assistant.groups()], "chip")
        self.groups.changed.connect(self._ready)
        self.ready = vbox(spacing=0)
        ready = scroll(holder(vbox(self.ready, None)))
        ready.setFixedHeight(172)
        self.setLayout(vbox(hbox(vbox(label("Yardımcı", "h2"), label("Hazır soruları mağaza verinizle cevaplar", "small"), spacing=0), None,
                                 button("", "refresh", self.reset, "quiet", "Konuşmayı temizle", size=17), button("", "x", self.close_panel, "quiet", "Kapat", size=17),
                                 spacing=2, margins=(18, 14, 10, 6)), (self.area, 1), line(),
                            vbox(self.groups, ready, hbox((self.input, 1), button("Sor", on=self.send, kind="primary")), spacing=8, margins=(18, 10, 14, 14)), spacing=0))
        self.anim = QPropertyAnimation(self, b"pos", self)
        self.anim.setDuration(190)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hide()
        self._ready(self.groups.value)
        self.reset()

    # ---------------------------------------------------- açma, kapama
    def toggle(self):
        self.close_panel() if self.isVisible() else self.open_panel()

    def open_panel(self):
        self.resize(WIDTH, self.w.height())
        self.move(self.w.width(), 0)
        self.show()
        self.raise_()
        self.anim.stop()
        self.anim.setStartValue(QPoint(self.w.width(), 0))
        self.anim.setEndValue(QPoint(self.w.width() - WIDTH, 0))
        self.anim.start()
        self.input.setFocus()

    def close_panel(self):
        self.anim.stop()
        self.hide()

    def reposition(self):
        self.anim.stop()
        self.resize(WIDTH, self.w.height())
        self.move(self.w.width() - WIDTH, 0)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_panel()
        else:
            super().keyPressEvent(e)

    # ---------------------------------------------------- konuşma
    def reset(self):
        clear(self.log)
        self._say(assistant.Answer("Merhaba. Aşağıdaki hazır sorulardan birine tıklayın ya da kısaca yazın."))

    def _ready(self, group):
        clear(self.ready)
        for q in assistant.suggestions(group):
            self.ready.addWidget(button(q, on=lambda q=q: self.ask(q), kind="link"), 0, Qt.AlignmentFlag.AlignLeft)

    def send(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.ask(text)

    def ask(self, text: str):
        said = label(text)
        said.setWordWrap(said.fontMetrics().horizontalAdvance(text) > 240)
        me = card(said, margins=(13, 8, 13, 9), name="bubbleMe")
        me.setMaximumWidth(290)
        self.log.addLayout(hbox(None, me))
        self._say(assistant.ask(self.w.ctx.db, self.w.ctx.user, text))

    def _say(self, a: assistant.Answer):
        parts = [label(a.text, wrap=True)]
        for left, right in a.rows:
            r = label(right, "strong", wrap=True)
            r.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            parts.append(hbox((label(left, wrap=True), 3), (r, 2), spacing=10))
        for s in a.suggestions:
            parts.append(button(s, on=lambda s=s: self.ask(s), kind="link"))
        if a.action:
            parts.append(button(a.action[0], "right", lambda k=a.action[1]: self._act(k)))
        self.log.addWidget(card(*parts, spacing=7, margins=(13, 10, 13, 11), name="bubble"))
        QTimer.singleShot(40, lambda: self.area.verticalScrollBar().setValue(self.area.verticalScrollBar().maximum()))

    def _act(self, key: str):
        if key == "@guide":
            self.close_panel()
            self.w.guide.start_full()
        else:
            self.w.go(key)
            self.raise_()
