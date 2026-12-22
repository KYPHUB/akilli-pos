"""Satış sonrası bilgi fişi: ekranda gösterme, yazdırma ve PDF kaydetme."""
from __future__ import annotations

from html import escape
from pathlib import Path

from PyQt6.QtCore import QMarginsF, QSizeF
from PyQt6.QtGui import QPageLayout, QPageSize, QTextDocument
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter
from PyQt6.QtWidgets import QFileDialog, QTextBrowser

from ..services import sales, settings
from .kit import Modal, button, date_str, hbox, qty_str, tl, toast

PAY = {"nakit": "Nakit", "kart": "Kart", "veresiye": "Veresiye"}


def html(db, sale_id: int, cash: float = 0) -> str:
    head, items = sales.sale_detail(db, sale_id)
    units = {r["id"]: r["unit"] for r in db.query("SELECT id, unit FROM products")}
    rows = ""
    for i in items:
        rows += (f"<tr><td>{escape(i['name'])}<br><small>{qty_str(i['qty'], units[i['product_id']])} × {tl(i['unit_price'])}</small></td>"
                 f"<td align='right' valign='top'>{tl(i['unit_price'] * i['qty'])}</td></tr>")
        if i["discount"]:
            rows += f"<tr><td><small>SKT indirimi</small></td><td align='right'><small>-{tl(i['discount'])}</small></td></tr>"
    off = sum(i["discount"] for i in items)
    extra = f"<tr><td>Toplam indirim</td><td align='right'>{tl(off)}</td></tr>" if off else ""
    who = db.scalar("SELECT name FROM customers WHERE id = ?", (head["customer_id"],)) if head["customer_id"] else None
    pay = PAY[head["payment_type"]] + (f" ({escape(who)})" if who else "")
    if cash > head["total"]:
        extra += (f"<tr><td>Alınan</td><td align='right'>{tl(cash)}</td></tr><tr><td>Para üstü</td><td align='right'>{tl(cash - head['total'])}</td></tr>")
    return f"""<div style="font-family:'Segoe UI'; font-size:9pt; color:#1b1b1b">
      <p align="center" style="margin:0"><b style="font-size:12pt">{escape(settings.get(db, 'store_name'))}</b><br>{date_str(head['created_at'])}<br>Fiş no: {sale_id}</p><hr>
      <table width="100%" cellpadding="2">{rows}</table><hr>
      <table width="100%" cellpadding="2"><tr><td><b style="font-size:12pt">Toplam</b></td><td align="right"><b style="font-size:12pt">{tl(head['total'])}</b></td></tr>
      {extra}<tr><td>Ödeme</td><td align="right">{pay}</td></tr></table>
      <p align="center"><small>Bilgi fişidir, mali değeri yoktur.<br>Teşekkür ederiz.</small></p></div>"""


def _printer() -> QPrinter:
    p = QPrinter(QPrinter.PrinterMode.HighResolution)
    p.setPageSize(QPageSize(QSizeF(80, 200), QPageSize.Unit.Millimeter, "Fiş 80 mm"))
    p.setPageMargins(QMarginsF(4, 4, 4, 4), QPageLayout.Unit.Millimeter)
    return p


def _print(content: str, printer: QPrinter) -> None:
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setHtml(content)
    doc.setPageSize(QSizeF(printer.pageRect(QPrinter.Unit.Point).size()))
    doc.print(printer)


def save_pdf(db, sale_id: int, path: str, cash: float = 0) -> None:
    p = _printer()
    p.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    p.setOutputFileName(path)
    _print(html(db, sale_id, cash), p)


class ReceiptDialog(Modal):
    def __init__(self, parent, db, sale_id: int, cash: float = 0):
        super().__init__(parent, "Satış tamamlandı", ok="Yeni satış", cancel=None, width=380)
        self.db, self.sale_id, self.cash = db, sale_id, cash
        view = QTextBrowser()
        view.setHtml(html(db, sale_id, cash))
        view.setMinimumHeight(360)
        self.add(view, hbox(button("Yazdır", "print", self.print_), button("PDF kaydet", "save", self.pdf), None))

    def print_(self):
        p = _printer()
        if QPrintDialog(p, self).exec():
            _print(html(self.db, self.sale_id, self.cash), p)

    def pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Fişi kaydet", str(Path.home() / f"fis_{self.sale_id}.pdf"), "PDF (*.pdf)")
        if path:
            save_pdf(self.db, self.sale_id, path, self.cash)
            toast(self, "Fiş kaydedildi.", "ok")
