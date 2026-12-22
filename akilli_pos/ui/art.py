"""Ürün görselleri: kullanıcının eklediği fotoğraf varsa o, yoksa ürüne uygun çizim.

Çizimler bu program için hazırlanmış basit vektörlerdir; marka ambalajı ya da başkasına ait fotoğraf içermez.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from ..voice.command_parser import fold


def _mix(a: str, b: str, t: float) -> str:
    x, y = QColor(a), QColor(b)
    return QColor(*(round(getattr(x, f)() * (1 - t) + getattr(y, f)() * t) for f in ("red", "green", "blue"))).name()


def d(c, t=.18):
    return _mix(c, "#000000", t)


def l(c, t=.35):  # noqa: E741
    return _mix(c, "#ffffff", t)


SH = '<ellipse cx="60" cy="108" rx="{r}" ry="4.500" fill="#000" opacity=".10"/>'


def carton(c, mark):
    return SH.format(r=26) + f'''<path d="M36 40h48v64a4 4 0 01-4 4H40a4 4 0 01-4-4z" fill="#fff"/><path d="M36 40l8-20h32l8 20z" fill="{l(c, .55)}"/>
    <path d="M44 20h32v-7a2 2 0 00-2-2H46a2 2 0 00-2 2z" fill="{c}"/><path d="M36 62h48v32H36z" fill="{c}"/><path d="M70 40h14v64a4 4 0 01-4 4H70z" fill="#000" opacity=".07"/>
    <path d="M36 40h48" stroke="{d(c)}" stroke-width="1" opacity=".4"/>{mark}'''


def tub(c, mark=""):
    return SH.format(r=30) + f'''<path d="M30 44h60l-6 58a6 6 0 01-6 5H42a6 6 0 01-6-5z" fill="#fff"/><path d="M31.500 60h57l-3 30H34.500z" fill="{c}"/>
    <path d="M74 44h16l-6 58a6 6 0 01-6 5h-7z" fill="#000" opacity=".06"/><rect x="26" y="34" width="68" height="12" rx="4" fill="{d(c, .05)}"/>{mark}'''


def bag(c, mark="", top=None):
    top = top or d(c, .12)
    return SH.format(r=27) + f'''<path d="M34 24h52l3 78a6 6 0 01-6 6H37a6 6 0 01-6-6z" fill="{c}"/><path d="M34 24h52l.5 11h-53z" fill="{top}"/>
    <path d="M74 35h12.400l2.600 67a6 6 0 01-6 6h-8z" fill="#000" opacity=".08"/><rect x="42" y="52" width="36" height="34" rx="5" fill="#fff" opacity=".92"/>{mark}'''


def bottle(c, body, cap, mark="", wide=False):
    a, b = (30, 90) if wide else (39, 81)
    return SH.format(r=30 if wide else 22) + f'''<rect x="52" y="10" width="16" height="10" rx="2.500" fill="{cap}"/>
    <path d="M53 20h14v8c0 7 {b - 67} 9 {b - 67} 20v54a6 6 0 01-6 6H{a + 6}a6 6 0 01-6-6V48c0-11 {53 - a}-13 {53 - a}-20z" fill="{body}"/>
    <path d="M{a} 58h{b - a}v30H{a}z" fill="{c}"/><path d="M{a + 5} 50v46" stroke="#fff" stroke-width="3.500" stroke-linecap="round" opacity=".45"/>{mark}'''


def box(c, mark="", w=60, h=70):
    x, y = 60 - w / 2, 106 - h
    return SH.format(r=w / 2) + f'''<path d="M{x} {y}l7-9h{w - 14}l7 9z" fill="{l(c, .25)}"/><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" fill="{c}"/>
    <rect x="{x + w - 12}" y="{y}" width="12" height="{h}" rx="2" fill="#000" opacity=".09"/>{mark}'''


LEAF = '<path d="M60 88c-12-3-14-16-3-24 9 4 12 14 3 24z" fill="{0}"/><path d="M60 88c1-9 0-15-3-21" stroke="{1}" stroke-width="1.800" fill="none"/>'
DROP = '<path d="M60 63c6 8 9 12 9 17a9 9 0 01-18 0c0-5 3-9 9-17z" fill="{0}"/>'


def grains(color, shape="r"):
    pts = [(50, 62), (59, 59), (68, 63), (53, 70), (63, 69), (70, 73), (49, 78), (58, 78), (66, 80)]
    if shape == "r":
        return "".join(f'<ellipse cx="{x}" cy="{y}" rx="3.600" ry="2" transform="rotate({i * 37} {x} {y})" fill="{color}"/>' for i, (x, y) in enumerate(pts))
    return "".join(f'<circle cx="{x}" cy="{y}" r="2.900" fill="{color}"/>' for x, y in pts)


ART = {
    "ekmek": lambda: SH.format(r=40) + '''<path d="M16 74c0-22 20-32 44-32s44 10 44 32c0 12-3 26-9 30-6 3-64 3-70 0-6-4-9-18-9-30z" fill="#D9964A"/>
        <path d="M22 72c2-16 18-24 38-24s36 8 38 24c-12-10-64-10-76 0z" fill="#EDB56C"/><path d="M40 55l10 14M57 51l8 16M74 54l5 13" stroke="#FBE3BB" stroke-width="5" stroke-linecap="round"/>''',
    "sut": lambda: carton("#3D8FD6", DROP.format("#fff")),
    "yogurt": lambda: tub("#4FA6DB", '<path d="M44 76c5-8 12-8 16 0s11 8 16 0" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round"/>'),
    "peynir": lambda: SH.format(r=38) + '''<path d="M20 66l52-26 28 20v36a5 5 0 01-5 5H25a5 5 0 01-5-5z" fill="#FFF7E2"/><path d="M20 66l52-26 28 20-80 8z" fill="#FFFDF5"/>
        <path d="M20 67l80-6v35a5 5 0 01-5 5H25a5 5 0 01-5-5z" fill="#F6E7BF"/><circle cx="42" cy="84" r="5" fill="#E3CF97"/><circle cx="66" cy="78" r="3.500" fill="#E3CF97"/><circle cx="80" cy="90" r="5" fill="#E3CF97"/>''',
    "yumurta": lambda: SH.format(r=42) + "".join(f'<ellipse cx="{x}" cy="{y}" rx="11" ry="14" fill="{c}"/><ellipse cx="{x - 3}" cy="{y - 5}" rx="3" ry="4.500" fill="#fff" opacity=".45"/>'
        for x, y, c in ((36, 60, "#EBC49B"), (60, 56, "#F3D3AF"), (84, 60, "#EBC49B"))) + '<path d="M16 66h88l-7 34a6 6 0 01-6 5H29a6 6 0 01-6-5z" fill="#8C9A94"/><path d="M16 66h88l-2 9H18z" fill="#A5B1AC"/><path d="M42 75v28M60 75v28M78 75v28" stroke="#78857F" stroke-width="2.500"/>',
    "cay": lambda: box("#B23A2E", '<rect x="40" y="54" width="38" height="36" rx="4" fill="#FFF3DF"/>' + LEAF.format("#3F8F4C", "#26622F")),
    "kahve": lambda: bag("#5B3A29", '<ellipse cx="60" cy="69" rx="10" ry="13" transform="rotate(28 60 69)" fill="#6F4630"/><path d="M55 58c6 6 3 15 10 22" stroke="#3B2417" stroke-width="2.400" fill="none"/>'),
    "seker": lambda: bag("#5C86C4", '<rect x="47" y="65" width="13" height="13" rx="2" fill="#E9EEF6"/><rect x="60" y="68" width="12" height="12" rx="2" fill="#D5DFEE"/><rect x="54" y="56" width="11" height="11" rx="2" fill="#F5F8FC" stroke="#CCD7E8"/>'),
    "un": lambda: bag("#E2C48D", '<path d="M60 82V60" stroke="#B98A34" stroke-width="2.400"/>' + "".join(f'<ellipse cx="{60 + s * 5}" cy="{y}" rx="3" ry="5" transform="rotate({s * 35} {60 + s * 5} {y})" fill="#D9A441"/>' for y in (62, 69, 76) for s in (-1, 1)), "#C9A565"),
    "makarna": lambda: bag("#D9483B", "".join(f'<path d="M{48 + i * 6} 58c5 5-5 8 0 13s-5 6 0 11" stroke="#E9B949" stroke-width="3.400" fill="none" stroke-linecap="round"/>' for i in range(5))),
    "pirinc": lambda: bag("#4E9E8A", grains("#E8E2D0") + '<path d="M44 84h32" stroke="#CFC7B0" stroke-width="2"/>'),
    "mercimek": lambda: bag("#C8643C", grains("#E8743B", "c")),
    "aycicek": lambda: bottle("#F3C022", "#F7D65E", "#C7921A", "".join(f'<ellipse cx="60" cy="64" rx="3.200" ry="6" transform="rotate({a} 60 73)" fill="#fff"/>' for a in range(0, 360, 45)) + '<circle cx="60" cy="73" r="5.500" fill="#6B4A17"/>'),
    "zeytinyagi": lambda: bottle("#F3EFD9", "#7E8F35", "#3F4A1C", '<ellipse cx="55" cy="75" rx="5.500" ry="7.500" transform="rotate(-20 55 75)" fill="#5E7327"/><ellipse cx="66" cy="72" rx="5" ry="7" transform="rotate(18 66 72)" fill="#7D9636"/><path d="M57 67c2-4 5-6 9-6" stroke="#5E7327" stroke-width="2" fill="none"/>'),
    "salca": lambda: SH.format(r=28) + '''<path d="M33 36h54v64c0 5-54 5-54 0z" fill="#D7392B"/><path d="M33 36h54v9H33zM33 94h54v6c0 5-54 5-54 0z" fill="#C9CFCC"/><ellipse cx="60" cy="36" rx="27" ry="5.500" fill="#E4E8E6"/>
        <circle cx="60" cy="71" r="13" fill="#F2584A"/><path d="M60 60l3 4 5-1-3 4 2 4-7-3-7 3 2-4-3-4 5 1z" fill="#3E8E41"/><path d="M76 45h11v55c0 1-5 3-11 3z" fill="#000" opacity=".09"/>''',
    "kola": lambda: bottle("#D2312B", "#4A2318", "#D2312B", '<path d="M42 78c12-14 22 6 36-8" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round"/>'),
    "ayran": lambda: SH.format(r=22) + '''<path d="M40 30h40l-4 72a6 6 0 01-6 5H50a6 6 0 01-6-5z" fill="#fff"/><path d="M41.300 52h37.400l-2 34H43.300z" fill="#3FA7C4"/><rect x="37" y="22" width="46" height="9" rx="3" fill="#2E86A0"/>
        <path d="M70 31h10l-4 71a6 6 0 01-6 5h-3z" fill="#000" opacity=".06"/><circle cx="53" cy="68" r="4" fill="#fff" opacity=".9"/><circle cx="64" cy="74" r="5.500" fill="#fff" opacity=".9"/><circle cx="65" cy="61" r="3" fill="#fff" opacity=".9"/>''',
    "meyve suyu": lambda: carton("#F08A24", '<circle cx="60" cy="78" r="12" fill="#FFB650"/><path d="M60 66v24M48 78h24M51.500 69.500l17 17M68.500 69.500l-17 17" stroke="#fff" stroke-width="1.800"/>'),
    "dondurma": lambda: SH.format(r=16) + '''<path d="M42 58h36l-16 47a2.500 2.500 0 01-4 0z" fill="#E0A458"/><path d="M47 66l22 20M43 60l9 26M73 66L52 86M77 60l-9 26" stroke="#B97C35" stroke-width="1.800"/>
        <circle cx="47" cy="47" r="14" fill="#F7B6C6"/><circle cx="73" cy="47" r="14" fill="#FFF1D2"/><circle cx="60" cy="31" r="15" fill="#8A5A3C"/><rect x="38" y="54" width="44" height="7" rx="3.500" fill="#CE8F42"/>''',
    "cips": lambda: SH.format(r=28) + '''<path d="M32 18l6 5 6-5 6 5 6-5 6 5 6-5 6 5 6-5 8 5-2 80 4 6-7-3-6 3-6-3-6 3-6-3-6 3-6-3-6 3-7-3 4-6z" fill="#F2B51D"/><circle cx="60" cy="62" r="22" fill="#D7392B"/>
        <ellipse cx="54" cy="60" rx="12" ry="8" transform="rotate(-20 54 60)" fill="#FFDE7A"/><ellipse cx="67" cy="67" rx="12" ry="8" transform="rotate(15 67 67)" fill="#F8CB4E"/>''',
    "biskuvi": lambda: SH.format(r=40) + "".join(f'<circle cx="{x}" cy="{y}" r="22" fill="{c}"/><circle cx="{x}" cy="{y}" r="17.500" fill="none" stroke="#A86F2C" stroke-width="1.600" stroke-dasharray="2.500 3.500"/>' + "".join(f'<circle cx="{x + a}" cy="{y + b}" r="1.700" fill="#A86F2C"/>' for a, b in ((-7, -5), (0, -8), (7, -5), (-7, 5), (0, 8), (7, 5), (0, 0)))
        for x, y, c in ((44, 56, "#DDA65C"), (78, 64, "#E7B670"), (55, 84, "#EFC384"))),
    "cikolata": lambda: SH.format(r=30) + '''<g transform="rotate(-10 60 60)"><rect x="36" y="18" width="48" height="84" rx="5" fill="#6A3E28"/>''' + "".join(f'<rect x="{40 + (i % 2) * 21}" y="{22 + (i // 2) * 15}" width="19" height="13" rx="2" fill="#80503A"/>' for i in range(6)) + '''<path d="M33 60l9 5 9-5 9 5 9-5 9 5 9-5v40a5 5 0 01-5 5H38a5 5 0 01-5-5z" fill="#6C4BB0"/><path d="M46 84h28" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".85"/></g>''',
    "salep": lambda: box("#C98BA6", '<rect x="40" y="54" width="38" height="36" rx="4" fill="#FFF7F2"/><path d="M48 68h20v9a8 8 0 01-8 8h-4a8 8 0 01-8-8z" fill="#C98BA6"/><path d="M68 70h3a4 4 0 010 8h-3" stroke="#C98BA6" stroke-width="2.600" fill="none"/><path d="M54 64c-2-3 2-4 0-7M61 64c-2-3 2-4 0-7" stroke="#B98" stroke-width="2" fill="none"/>'),
    "camasir": lambda: SH.format(r=32) + '''<path d="M28 34h64v66a7 7 0 01-7 7H35a7 7 0 01-7-7z" fill="#2F6FC2"/><path d="M28 34h64v12H28z" fill="#24589C"/><path d="M46 34v-9a5 5 0 015-5h18a5 5 0 015 5v9" stroke="#24589C" stroke-width="5" fill="none"/>
        <circle cx="60" cy="74" r="20" fill="#fff"/><circle cx="60" cy="74" r="13" fill="#9FD0F2"/><path d="M48 76c5-5 9 4 13 0s7-3 11-1c-1 6-6 11-12 11s-11-4-12-10z" fill="#4E9BDA"/>''',
    "bulasik": lambda: bottle("#fff", "#59B86B", "#2E7E43", '<circle cx="54" cy="76" r="5" fill="none" stroke="#59B86B" stroke-width="2.200"/><circle cx="66" cy="70" r="6.500" fill="none" stroke="#59B86B" stroke-width="2.200"/><circle cx="65" cy="82" r="3" fill="#59B86B"/>'),
    "tuvalet kagidi": lambda: SH.format(r=38) + "".join(f'<rect x="{x}" y="{y}" width="34" height="32" rx="3" fill="{c}"/><ellipse cx="{x + 17}" cy="{y}" rx="17" ry="6.500" fill="#fff"/><ellipse cx="{x + 17}" cy="{y}" rx="6" ry="2.400" fill="#C9B9A2"/>' for x, y, c in ((43, 36, "#EEF2F4"), (24, 72, "#E3E9EC"), (62, 72, "#E9EEF1"))),
    "pecete": lambda: box("#F2F4F5", '<path d="M30 74h60v32H30z" fill="#58B7B0"/><path d="M44 56c6-14 14-20 18-8 5-9 12-4 14 8z" fill="#fff" stroke="#D3DBDD" stroke-width="1.400"/><circle cx="60" cy="90" r="7" fill="#fff" opacity=".9"/>', 60, 50),
    "dis macunu": lambda: SH.format(r=24) + '''<g transform="rotate(18 60 60)"><path d="M40 22h40l-5 66H45z" fill="#fff"/><path d="M41.800 44h36.400l-2.500 32H44.300z" fill="#2AA7C9"/><path d="M39 17h42v7H39z" fill="#D7E4E8"/><rect x="50" y="88" width="20" height="15" rx="3" fill="#D8403A"/>
        <path d="M48 60h24" stroke="#fff" stroke-width="6" stroke-linecap="round"/></g>''',
    "sampuan": lambda: SH.format(r=22) + '''<rect x="54" y="14" width="12" height="12" fill="#5D3C87"/><path d="M50 10h26a3 3 0 013 3v4H50z" fill="#5D3C87"/><rect x="40" y="26" width="40" height="82" rx="9" fill="#9B6FCB"/>
        <rect x="46" y="48" width="28" height="40" rx="4" fill="#fff" opacity=".93"/><path d="M53 78c0-14 14-10 14-22M60 80c0-10 8-10 8-18" stroke="#9B6FCB" stroke-width="2.600" fill="none" stroke-linecap="round"/><path d="M72 28a8 8 0 018 7v64a9 9 0 01-8 8z" fill="#000" opacity=".08"/>''',
    "muz": lambda: SH.format(r=34) + '''<path d="M86 18c10 34-6 78-58 78-7 0-12-3-12-7 34 0 52-26 58-68z" fill="#F6CB2E"/><path d="M86 18c10 34-6 78-58 78-3 0-6-.6-8-1.600C66 92 84 58 80 20z" fill="#E3B01E"/>
        <path d="M98 26c6 34-12 68-50 73 34-10 48-42 42-76z" fill="#F9D854"/><path d="M73 21l3-10 14 1 9 14-6 3-7-9-6 2z" fill="#7A5A1E"/>''',
    "elma": lambda: SH.format(r=26) + '''<path d="M60 40c-8-8-34-8-34 24 0 24 16 42 26 42 4 0 5-2 8-2s4 2 8 2c10 0 26-18 26-42 0-32-26-32-34-24z" fill="#D93A35"/><path d="M80 34c12 6 14 18 14 30 0 24-16 42-26 42 18-14 24-46 12-72z" fill="#B92A2A"/>
        <path d="M60 40c0-10 2-17 7-22" stroke="#6B4423" stroke-width="4" fill="none" stroke-linecap="round"/><path d="M64 28c4-10 14-13 22-11-2 9-12 15-22 11z" fill="#5BA545"/><ellipse cx="40" cy="58" rx="5" ry="9" transform="rotate(20 40 58)" fill="#fff" opacity=".4"/>''',
    "portakal": lambda: SH.format(r=28) + '''<circle cx="60" cy="68" r="38" fill="#F6901E"/><path d="M84 38a38 38 0 01-30 67.500C80 100 94 70 84 38z" fill="#DE7710"/><path d="M58 32c2-6 6-9 10-10" stroke="#6B4423" stroke-width="4" stroke-linecap="round" fill="none"/>
        <path d="M62 30c6-10 18-12 28-7-5 10-18 14-28 7z" fill="#4F9A3E"/><ellipse cx="42" cy="54" rx="6" ry="9" transform="rotate(35 42 54)" fill="#fff" opacity=".35"/>''' + "".join(f'<circle cx="{x}" cy="{y}" r="1.300" fill="#C9650A" opacity=".55"/>' for x, y in ((50, 80), (62, 88), (70, 72), (56, 66), (44, 74), (74, 86))),
    "brokoli": lambda: SH.format(r=24) + '''<path d="M50 64h20l4 36c0 5-5 7-14 7s-14-2-14-7z" fill="#9CC36B"/><path d="M52 74L36 60M68 74l16-14" stroke="#9CC36B" stroke-width="11" stroke-linecap="round"/>''' + "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>' for x, y, r, c in (
        (34, 52, 17, "#3F8B3C"), (86, 52, 17, "#37803A"), (48, 34, 18, "#4A9A45"), (73, 34, 18, "#418F40"), (60, 50, 20, "#57A84F"), (42, 44, 6, "#6BB85F"), (62, 40, 6, "#74C168"), (78, 44, 5, "#5FAF56"))),
    "havuc": lambda: SH.format(r=26) + '''<g transform="rotate(38 60 60)"><path d="M60 40c-6-16-16-20-20-18 4 4 8 12 12 18-8-6-14-6-16-4 8 2 14 6 24 8z" fill="#4F9A3E"/><path d="M60 40c4-18 14-24 20-22-6 6-10 14-12 20 8-4 14-4 16 0-8 0-14 4-24 6z" fill="#64B04C"/>
        <path d="M44 44c6-7 26-7 32 0 3 18-10 58-16 66-6-8-19-48-16-66z" fill="#F07F22"/><path d="M68 40c4 1 6 2 8 4 3 18-10 58-16 66 6-20 12-46 8-70z" fill="#D9680F"/><path d="M46 58h9M48 72h7M74 66h-8M70 80h-6" stroke="#C45B0A" stroke-width="2.400" stroke-linecap="round"/></g>''',
}
WATER = '<path d="M46 78c5-6 9 3 14 0s9-4 14 0" stroke="#fff" stroke-width="3.600" fill="none" stroke-linecap="round"/>'
ART["su 5"] = lambda: bottle("#2B8FD0", "#BFE3F6", "#1F6FA5", WATER, wide=True)
ART["su 0"] = lambda: bottle("#2B8FD0", "#BFE3F6", "#1F6FA5", WATER)
ART["su"] = ART["su 0"]
CATEGORY = {
    "manav": "#6DAA45", "firin": "#D9964A", "icecek": "#2B8FD0", "sut urunleri": "#4FA6DB", "temizlik": "#59B86B", "kisisel bakim": "#9B6FCB",
    "atistirmalik": "#F2B51D", "temel gida": "#C8643C", "kahvaltilik": "#B23A2E", "dondurma": "#F29BB4",
}
ALIAS = {"sutlu cikolata": "cikolata", "kagit pecete": "pecete", "patates cipsi": "cips", "bugday unu": "un", "turk kahvesi": "kahve",
         "tuvalet": "tuvalet kagidi", "beyaz peynir": "peynir", "kasar": "peynir", "domates salcasi": "salca", "zeytinyagi": "zeytinyagi", "gazoz": "kola"}


def key_for(name: str, category: str | None) -> str:
    """Ürün adından çizim anahtarı; bulunamazsa kategori kutusu."""
    n = fold(name)
    for a, k in ALIAS.items():
        if a in n:
            return k
    for k in sorted(ART, key=len, reverse=True):
        if n.startswith(k) or f" {k}" in n:
            return k
    return "@" + fold(category or "")


def _svg(key: str) -> str:
    if key.startswith("@"):
        c = CATEGORY.get(key[1:], "#7C8C85")
        body = box(c, f'<rect x="38" y="52" width="38" height="26" rx="4" fill="#fff" opacity=".9"/><path d="M44 61h26M44 69h16" stroke="{c}" stroke-width="3.400" stroke-linecap="round"/>')
    else:
        body = ART[key]()
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">{body}</svg>'


@lru_cache(maxsize=800)
def _art_pixmap(key: str, size: int, ratio: float) -> QPixmap:
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(_svg(key).encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


@lru_cache(maxsize=300)
def _photo_pixmap(path: str, mtime: float, size: int, ratio: float) -> QPixmap | None:
    src = QPixmap(path)
    if src.isNull():
        return None
    n = int(size * ratio)
    src = src.scaled(n, n, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    pm = QPixmap(n, n)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, n, n), n * .09, n * .09)
    p.setClipPath(clip)
    p.drawPixmap((n - src.width()) // 2, (n - src.height()) // 2, src)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def product_pixmap(name: str, category: str | None = None, image_path: str | None = None, size: int = 96, ratio: float = 2.0) -> QPixmap:
    if image_path and Path(image_path).is_file():
        pm = _photo_pixmap(image_path, Path(image_path).stat().st_mtime, size, ratio)
        if pm is not None:
            return pm
    return _art_pixmap(key_for(name, category), size, ratio)
