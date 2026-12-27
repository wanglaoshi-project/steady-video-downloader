"""Scalable, local artwork for Steady. No font or network dependencies."""

from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient id="m" x2="0.9" y2="1">
<stop stop-color="#1a9680"/><stop offset="1" stop-color="#075348"/>
</linearGradient></defs>
<rect width="64" height="64" rx="17" fill="url(#m)"/>
<path d="M16 44v2q0 6 6 6h20q6 0 6-6v-2" fill="none" stroke="#85f3c5" stroke-width="5.5" stroke-linecap="round"/>
<path d="M24 13q0-2 2-2h12q2 0 2 2v14h7q3 0 1 2.5L34 43q-2 2-4 0L16 29.5q-2-2.5 1-2.5h7z" fill="#fff"/>
<path d="M29 19.7q0-1.3 1.2-.6l7 4.1q1.1.7 0 1.4l-7 4.1q-1.2.7-1.2-.6z" fill="#0c7565"/>
</svg>"""

EMPTY = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 182 106">
<ellipse cx="91" cy="94" rx="62" ry="6" fill="#e9f3f0"/>
<path d="M23 41h12M29 35v12M145 22h8M149 18v8M155 64h12M161 58v12" stroke="#85c8b9" stroke-width="2.5" stroke-linecap="round"/>
<circle cx="132" cy="10" r="3" fill="#b6ded6"/>
<circle cx="22" cy="70" r="2.5" fill="#b6ded6"/>
<g transform="rotate(-10,92,52)">
<rect x="46" y="16" rx="8" width="84" height="60" fill="#cceae2" stroke="#88c7b8" stroke-width="1.4"/>
<path d="M54 27h33" stroke="#89c6b9" stroke-width="3" stroke-linecap="round"/>
</g>
<rect x="51" y="26" rx="9" width="86" height="58" fill="#fff" stroke="#609e92" stroke-width="1.5"/>
<rect x="57" y="32" rx="5" width="74" height="37" fill="#e3f5ef"/>
<path d="M90 43q-2-1-2 1v14q0 2 2 1l13-7q2-1 0-2z" fill="#4fa994"/>
<path d="M60 76h62" stroke="#d9e5e3" stroke-width="3" stroke-linecap="round"/>
<path d="M60 76h24" stroke="#64b69e" stroke-width="3" stroke-linecap="round"/>
<circle cx="84" cy="76" r="3" fill="#319d83"/>
<circle cx="125" cy="74" r="21" fill="#12816d" stroke="#fff" stroke-width="3"/>
<path d="M125 64v16m-7-7 7 7 7-7m-15 11h16" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

PATHS = {
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3",
    "folder": "M3 17V6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v1M3 19h16l3-8H6z",
    "play": "M7 4.8q0-1.3 1.2-.6l11.3 7q1.2.8 0 1.6l-11.3 7Q7 20.5 7 19z",
    "pause": "M8 5v14m8-14v14",
    "close": "M6 6l12 12M6 18 18 6",
    "retry": "M3 12a9 9 0 1 1 3 6.7M3 5v7h7",
    "clear": "M3 6h18m-12 0V3h6v3M5 6l1 13a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-13m-9 4v7m4-7v7",
    "clip": "M9 5H6q-2 0-2 2v12q0 2 2 2h12q2 0 2-2V7q0-2-2-2h-3M9 3h6v4H9zM8 12h8m-8 4h5",
    "link": "M9 15l6-6M11 6l1.8-1.8a5 5 0 0 1 7 7L17 14m-10-4-2.8 2.8a5 5 0 0 0 7 7L14 17",
    "tune": "M3 7h3m4 0h11M8 4a3 3 0 1 0 .01 0M3 17h10m6 0h2m-5-3a3 3 0 1 0 .01 0",
    "check": "M4.5 12.5l5 5L20 6.5",
    "alert": "M12 3a9 9 0 1 1-.01 0M12 8v5m0 3v.25",
    "film": "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M10 9l5 3-5 3z",
    "clock": "M12 3a9 9 0 1 1-.01 0M12 7v5l3 2",
    "arrow": "M9 6l6 6-6 6",
}


def art(svg: str, width: int, height: int, density: int = 2) -> QPixmap:
    pix = QPixmap(width * density, height * density)
    pix.fill(Qt.transparent)
    renderer = QSvgRenderer(svg.encode())
    with QPainter(pix) as painter:
        renderer.render(painter)
    pix.setDevicePixelRatio(density)
    return pix


@lru_cache(maxsize=128)
def icon(name, color="#4c615e", size=18):
    weight = 3.0 if name == "pause" else 1.9
    svg = (
        LOGO
        if name == "logo"
        else f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="{weight}" '
        f'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    result = QIcon()
    for scale in (1, 2, 3):
        result.addPixmap(art(svg, size, size, scale))
    return result
