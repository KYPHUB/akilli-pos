"""24×24 çizgi ikonlar (SVG). Renk ve boyut çizim anında verilir."""
from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

PATHS = {
    "home": "M3 11l9-7 9 7M5 9.5V20h14V9.5M10 20v-6h4v6",
    "cart": "M3 4h2.2l2.3 11h10.2l2.3-8H6.4M9 20h.01M17 20h.01",
    "scan": "M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3M8 9v6M11 9v6M13.5 9v6M16 9v6",
    "camera": "M4 8h3l1.6-2.5h6.8L17 8h3a1 1 0 011 1v9a1 1 0 01-1 1H4a1 1 0 01-1-1V9a1 1 0 011-1zM12 16.5a3.5 3.5 0 100-7 3.5 3.5 0 000 7z",
    "mic": "M12 3.5a2.8 2.8 0 00-2.8 2.8v5a2.8 2.8 0 005.6 0v-5A2.8 2.8 0 0012 3.5zM5.8 11a6.2 6.2 0 0012.4 0M12 17.2V21M9 21h6",
    "box": "M12 3l8 4.3v9.4L12 21l-8-4.3V7.3zM4.2 7.4L12 11.6l7.8-4.2M12 11.6V21",
    "calendar": "M5 5.5h14a1 1 0 011 1V19a1 1 0 01-1 1H5a1 1 0 01-1-1V6.500a1 1 0 011-1zM4 10h16M8.500 3.500v4M15.500 3.500v4",
    "users": "M9 11.500a3.500 3.500 0 100-7 3.500 3.500 0 000 7zM2.800 19.500c.4-3.300 2.900-5 6.200-5s5.800 1.700 6.200 5M16 4.900a3.300 3.300 0 010 6.300M17.500 14.800c2.100.6 3.400 2.200 3.700 4.700",
    "trend": "M3.500 17l5.500-6 4 3.500L20.500 7M15.500 7h5v5",
    "chart": "M4 20h16M7 16.500v-5M12 16.500V6M17 16.500v-8",
    "help": "M12 21a9 9 0 100-18 9 9 0 000 18zM9.600 9.500a2.500 2.500 0 114.200 1.900c-.9.800-1.800 1.300-1.800 2.500M12 17h.01",
    "chat": "M4 5h16a1 1 0 011 1v10a1 1 0 01-1 1h-8.500L7 20.500V17H4a1 1 0 01-1-1V6a1 1 0 011-1zM8 9.500h8M8 12.700h5",
    "settings": "M4 7h9M17 7h3M4 17h3M11 17h9M15 9.300a2.300 2.300 0 100-4.600 2.300 2.300 0 000 4.600zM9 19.300a2.300 2.300 0 100-4.600 2.300 2.300 0 000 4.600z",
    "moon": "M19.500 14.200A8 8 0 019.800 4.500a8 8 0 109.700 9.700z",
    "sun": "M12 16a4 4 0 100-8 4 4 0 000 8zM12 3v1.800M12 19.200V21M3 12h1.800M19.200 12H21M5.600 5.600l1.300 1.300M17.100 17.100l1.300 1.300M18.400 5.600l-1.300 1.300M6.900 17.100l-1.300 1.300",
    "bell": "M6.500 10a5.500 5.500 0 0111 0c0 5 2 6 2 6.500h-15c0-.5 2-1.500 2-6.500zM10 19.500a2.200 2.200 0 004 0",
    "search": "M10.800 17.300a6.500 6.500 0 100-13 6.500 6.500 0 000 13zM15.600 15.600L20.500 20.500",
    "plus": "M12 5v14M5 12h14", "minus": "M5 12h14", "x": "M6 6l12 12M18 6L6 18", "check": "M4.500 12.500l5 5 10-11",
    "trash": "M4.500 7h15M9.500 7V4.500h5V7M6.500 7l.9 13h9.200l.9-13M10.300 10.500v6M13.700 10.500v6",
    "edit": "M4.500 19.500l.9-4L16 5l3 3L8.500 18.600zM14 7l3 3",
    "cash": "M3 7h18v10H3zM12 14.500a2.500 2.500 0 100-5 2.500 2.500 0 000 5zM6 10v.01M18 14v.01",
    "card": "M4 6h16a1 1 0 011 1v10a1 1 0 01-1 1H4a1 1 0 01-1-1V7a1 1 0 011-1zM3 10h18M7 14.500h4",
    "book": "M5 5a1.500 1.500 0 011.500-1.500H19v14H6.500A1.500 1.500 0 005 19zM5 19a1.500 1.500 0 001.500 1.500H19v-3M9 8h6",
    "pause": "M9 6v12M15 6v12", "image": "M4 5h16v14H4zM4 16l4.500-4.500 4 4 2.500-2.500L20 17.500M15.500 9.500h.01",
    "print": "M7 9V4h10v5M7 17H4.500V9.500h15V17H17M7 14h10v6H7z", "save": "M12 4v11M7.500 11l4.500 4.500L16.500 11M4.500 19.500h15",
    "play": "M8 5.500l10 6.500-10 6.500z", "right": "M9.500 6l6 6-6 6", "left": "M14.500 6l-6 6 6 6", "down": "M6 9.500l6 6 6-6",
    "logout": "M10 4.500H5v15h5M14.500 8l4 4-4 4M18.500 12H9.500", "file": "M6 3.500h8L18.500 8v12.500H6zM14 3.500V8h4.500",
    "tag": "M4 4.500h7.500l8.500 8.500-7 7L4.500 11.500zM8.300 8.300h.01", "alert": "M12 4L21 19.500H3zM12 10v4.500M12 17h.01",
    "wallet": "M4 7.500h15a1 1 0 011 1V18a1 1 0 01-1 1H5a1 1 0 01-1-1zM4 7.500l11.500-3.500v3.500M16 13.200h.01",
    "truck": "M3 6.500h11v10H3zM14 10h4l3 3.300v3.200h-7M7 19a1.700 1.700 0 100-3.400A1.700 1.700 0 007 19zM17.300 19a1.700 1.700 0 100-3.400 1.700 1.700 0 000 3.400z",
    "count": "M5 4.500h14v16H5zM9 4.500V3h6v1.500M8.500 10l1.300 1.300L12 9M8.500 15l1.300 1.300L12 14M14.500 10.500H16M14.500 15.500H16",
    "refresh": "M19.500 11a7.500 7.500 0 00-13.700-3.500L4 9.500M4 5v4.500h4.500M4.500 13a7.500 7.500 0 0013.700 3.500l1.800-2M20 19v-4.500h-4.500",
}


@lru_cache(maxsize=600)
def pixmap(name: str, color: str, size: int = 20, width: float = 1.7, ratio: float = 2.0) -> QPixmap:
    fill = color if name == "play" else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[name]}" fill="{fill}" stroke="{color}" '
           f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def padded(name: str, color: str, size: int, box: int) -> QPixmap:
    """Tablo satırındaki ürün görselleriyle aynı hizada dursun diye kenarında boşluk olan ikon."""
    pm = QPixmap(box * 2, box * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.drawPixmap((box - size) // 2, (box - size) // 2, pixmap(name, color, size))
    p.end()
    return pm


def icon(name: str, color: str, size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))
