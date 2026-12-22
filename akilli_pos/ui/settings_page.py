"""Ayarlar: tema, mağaza adı, indirim kademeleri, parola, yedek ve demo verisi."""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from PyQt6.QtWidgets import QCheckBox, QDoubleSpinBox, QFileDialog, QLineEdit, QSpinBox, QWidget

from .. import __version__
from ..services import auth, expiry, settings
from .kit import Modal, Segmented, button, card, clear, confirm, hbox, holder, label, scroll, toast, vbox
from .theme import T


def backup(db, path: str) -> None:
    """Açık veritabanının tutarlı bir kopyasını alır (SQLite çevrimiçi yedekleme)."""
    if Path(path).resolve() == Path(db.path).resolve():
        raise ValueError("Yedek, kullanılan veritabanının üzerine yazılamaz.")
    dst = sqlite3.connect(path)
    try:
        with dst:
            db.conn.backup(dst)
    finally:
        dst.close()


class SettingsPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        db, admin = ctx.db, ctx.user.can("fiyat_degistir")
        self.theme = Segmented([("light", "Açık", "sun"), ("dark", "Koyu", "moon")])
        self.theme.setFixedWidth(260)
        self.theme.set(T.name, emit=False)
        self.theme.changed.connect(self._theme)
        look = card(label("Görünüm", "h2"), hbox(vbox(label("Tema", "strong"), label("Koyu tema loş ortamda gözü daha az yorar.", "small"), spacing=0), None, self.theme))

        self.store = QLineEdit(settings.get(db, "store_name"))
        self.store.setFixedWidth(260)
        store = card(label("Mağaza", "h2"), hbox(vbox(label("Mağaza adı", "strong"), label("Giriş ekranında ve fişte görünür.", "small"), spacing=0), None, self.store,
                                                 button("Kaydet", on=self._store)))

        self.on = QCheckBox("Otomatik indirim açık")
        self.on.setChecked(settings.get(db, "expiry_enabled"))
        self.on.toggled.connect(self._toggle)
        self.rows, self.rule_rows = vbox(spacing=8), []
        self.rule_err = label("", "bad", wrap=True)
        rules = card(hbox(label("Son kullanma tarihi indirimi", "h2"), None, self.on), label("Tarihe daha az kaldıkça indirim artmalıdır.", "small"), self.rows, self.rule_err,
                     hbox(button("Kademe ekle", "plus", lambda: self._row(14, 5)), None, button("Kademeleri kaydet", on=self._save_rules, kind="primary")))
        self._load_rules()

        data = card(label("Veriler", "h2"),
                    hbox(vbox(label("Yedek al", "strong"), label("Bütün kayıtların bir kopyasını seçtiğiniz yere kaydeder.", "small"), spacing=0), None, button("Yedek al", "save", self._backup)),
                    hbox(vbox(label("Demo son kullanma tarihleri", "strong"), label("Örnek ürünlerin tarihlerini bugüne göre yeniler.", "small"), spacing=0), None,
                         button("Yenile", "refresh", self._demo)))
        me = card(label("Hesabım", "h2"), hbox(vbox(label(ctx.user.full_name, "strong"), label(f"Kullanıcı adı: {ctx.user.username}", "small"), spacing=0), None,
                                               button("Parolayı değiştir", "edit", self._password)))
        body = [look, me] + ([store, rules, data] if admin else [])
        inner = holder(vbox(*body, label(f"Akıllı POS {__version__}", "small"), None, spacing=14))
        inner.setMaximumWidth(820)
        self.setLayout(vbox(scroll(holder(hbox((inner, 1), None, margins=(24, 4, 20, 20))))))
        T.changed.connect(lambda: self.theme.set(T.name, emit=False))

    def _theme(self, name):
        if name != T.name:
            self.ctx.window.toggle_theme()

    def _store(self):
        name = " ".join(self.store.text().split())
        if not name:
            toast(self, "Mağaza adı boş olamaz.", "err")
            return
        settings.put(self.ctx.db, "store_name", name)
        toast(self, "Mağaza adı kaydedildi.", "ok")

    # ---------------------------------------------------- indirim kademeleri
    def _toggle(self, on: bool):
        settings.put(self.ctx.db, "expiry_enabled", on)
        self.ctx.window.data_changed("settings")

    def _load_rules(self):
        clear(self.rows)
        self.rule_rows = []
        for d, r in reversed(expiry.rules(self.ctx.db)):
            self._row(d, r)

    def _row(self, days, rate):
        d, r = QSpinBox(), QDoubleSpinBox()
        d.setRange(0, 365)
        d.setValue(days)
        d.setSuffix(" gün ve daha az kala")
        d.setFixedWidth(220)
        r.setRange(0, 90)
        r.setDecimals(0)
        r.setValue(rate)
        r.setPrefix("%")
        r.setSuffix(" indirim")
        r.setFixedWidth(140)
        w = holder(hbox(d, r, button("", "trash", lambda: self._drop(w), "quiet", "Kademeyi sil", size=16), None))
        self.rule_rows.append((w, d, r))
        self.rows.addWidget(w)

    def _drop(self, w):
        self.rule_rows = [x for x in self.rule_rows if x[0] is not w]
        w.hide()
        w.deleteLater()

    def _save_rules(self):
        try:
            expiry.set_rules(self.ctx.db, self.ctx.user, [(d.value(), r.value()) for _, d, r in self.rule_rows])
        except Exception as e:  # noqa: BLE001
            self.rule_err.setText(str(e))
            return
        self.rule_err.setText("")
        self._load_rules()
        self.ctx.window.data_changed("settings")
        toast(self, "İndirim kademeleri kaydedildi.", "ok")

    # ---------------------------------------------------- veri ve hesap
    def _backup(self):
        path, _ = QFileDialog.getSaveFileName(self, "Yedeği kaydet", str(Path.home() / f"akilli_pos_yedek_{date.today():%Y%m%d}.db"), "Veritabanı (*.db)")
        if path:
            try:
                backup(self.ctx.db, path)
            except Exception as e:  # noqa: BLE001
                toast(self, f"Yedek alınamadı: {e}", "err")
                return
            toast(self, "Yedek alındı.", "ok")

    def _demo(self):
        if confirm(self, "Tarihler yenilensin mi?", "Örnek ürünlerin son kullanma tarihi kayıtları silinip bugüne göre yeniden yazılır. Satışlar ve stok değişmez.", "Yenile"):
            n = expiry.demo_batches(self.ctx.db)
            self.ctx.window.data_changed("settings")
            toast(self, f"{n} parti yenilendi.", "ok")

    def _password(self):
        m = Modal(self, "Parolayı değiştir", ok="Değiştir", width=380)
        old, new, again = QLineEdit(), QLineEdit(), QLineEdit()
        for text, w in (("Şimdiki parola", old), ("Yeni parola", new), ("Yeni parola (tekrar)", again)):
            w.setEchoMode(QLineEdit.EchoMode.Password)
            m.field(text, w)

        def go():
            if new.text() != again.text():
                raise ValueError("Yeni parolalar aynı değil.")
            auth.change_password(self.ctx.db, self.ctx.user, old.text(), new.text())
        m.on_submit = go
        if m.exec():
            toast(self, "Parola değiştirildi.", "ok")
