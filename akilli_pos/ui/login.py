"""Giriş ekranı: solda mağaza görseli, sağda form."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QFont, QPainter
from PyQt6.QtWidgets import QDialog, QFrame, QLineEdit, QWidget

from ..services import auth, settings
from . import art, icons
from .kit import button, hbox, label, vbox
from .theme import T

SHELVES = [["Süt 1 L", "Yoğurt", "Beyaz Peynir", "Yumurta"], ["Ekmek", "Makarna", "Domates Salçası", "Siyah Çay"], ["Elma", "Portakal", "Muz", "Havuç"]]


class Shelf(QWidget):
    """Raflara dizilmiş ürün çizimleri."""

    def __init__(self):
        super().__init__()
        self.setFixedWidth(430)

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        g.fillRect(self.rect(), T.q("soft"))
        g.drawPixmap(36, 34, icons.pixmap("tag", T["accent"], 26))
        f = QFont(self.font())
        f.setPointSizeF(15)
        f.setWeight(QFont.Weight.DemiBold)
        g.setFont(f)
        g.setPen(T.q("text"))
        g.drawText(QRectF(70, 30, 300, 34), Qt.AlignmentFlag.AlignVCenter, "Akıllı POS")
        size, top, gap = 78, 104, 132
        for r, row in enumerate(SHELVES):
            y = top + r * gap
            g.setPen(Qt.PenStyle.NoPen)
            g.setBrush(T.q("surface"))
            g.drawRoundedRect(QRectF(28, y + size + 1, self.width() - 56, 9), 4, 4)
            g.setBrush(T.q("shade", 14))
            g.drawRect(QRectF(34, y + size + 10, self.width() - 68, 5))
            for i, n in enumerate(row):
                x = 40 + i * 91
                g.drawPixmap(x, y + 5, art.product_pixmap(n, size=size))
                if (r, i) in ((0, 1), (2, 2)):
                    g.setBrush(T.q("tag"))
                    g.drawRoundedRect(QRectF(x + 44, y, 38, 20), 4, 4)
                    f.setPointSizeF(9)
                    f.setBold(True)
                    g.setFont(f)
                    g.setPen(T.q("tagtext"))
                    g.drawText(QRectF(x + 44, y, 38, 20), Qt.AlignmentFlag.AlignCenter, "%25")
                    g.setPen(Qt.PenStyle.NoPen)


class LoginDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db, self.user = db, None
        self.setWindowTitle("Akıllı POS")
        self.setFixedSize(860, 530)
        self.username, self.password = QLineEdit(), QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.returnPressed.connect(self.try_login)
        self.username.returnPressed.connect(self.password.setFocus)
        self.msg = label("", "bad", wrap=True)
        self.msg.setMinimumHeight(34)
        enter = button("Giriş yap", on=self.try_login, kind="pay")
        form = QFrame()
        form.setObjectName("panel")
        demo = hbox(button("Yönetici", "users", lambda: self.fill("admin", "Admin2026!")),
                    button("Kasiyer", "cart", lambda: self.fill("kasa1", "Kasa2026!")), spacing=8)
        form.setLayout(vbox(None, label(settings.get(db, "store_name"), "h1"), label("Devam etmek için giriş yapın.", "muted"), 14,
                            label("Kullanıcı adı", "strong"), self.username, 4, label("Parola", "strong"), self.password, self.msg, enter, 18,
                            label("Demo hesabıyla dene", "small"), demo, None, spacing=6, margins=(48, 20, 48, 20)))
        self.setLayout(hbox(Shelf(), (form, 1), spacing=0))
        self.username.setFocus()

    def fill(self, user: str, pw: str) -> None:
        self.username.setText(user)
        self.password.setText(pw)
        self.password.setFocus()
        self.msg.setText("")

    def try_login(self):
        try:
            self.user = auth.login(self.db, self.username.text(), self.password.text())
            self.accept()
        except auth.AuthError as e:
            self.msg.setText(str(e))
            self.password.clear()
            self.password.setFocus()
