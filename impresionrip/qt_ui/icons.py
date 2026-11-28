"""Line icons drawn from small SVG paths, tinted with the current theme color."""

from __future__ import annotations
from functools import lru_cache
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

# 24x24 viewBox, stroke-based (stroke color filled in at render time)
_PATHS = {
    "open": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "save": '<path d="M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/>'
            '<path d="M7 3v5h8V3M7 21v-7h10v7"/>',
    "export": '<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 14v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9a5 5 0 0 0 0 10h3"/>',
    "fit": '<path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4'
           'M9 20H5a1 1 0 0 1-1-1v-4"/>',
    "actual": '<path d="M6 8l2-2v12M14 8l2-2v12"/><circle cx="11.5" cy="10" r=".6"/>'
              '<circle cx="11.5" cy="15" r=".6"/>',
    "zoom_in": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M11 8v6M8 11h6"/>',
    "zoom_out": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M8 11h6"/>',
    "theme": '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "chevron_right": '<path d="M9 6l6 6-6 6"/>',
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "reset": '<path d="M4 12a8 8 0 1 0 2.3-5.6L4 8.7"/><path d="M4 4v4.7h4.7"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
    "pick": '<path d="M14.5 4.5l5 5M17 7l-9.5 9.5L4 20l3.5-3.5"/><path d="M12 9.5l2.5 2.5"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/>'
             '<path d="M21 17l-5-5-9 8"/>',
    "checker": '<rect x="4" y="4" width="16" height="16" rx="2"/>'
               '<path d="M4 12h16M12 4v16" />'
               '<rect x="4" y="4" width="8" height="8" fill="currentColor" stroke="none"/>'
               '<rect x="12" y="12" width="8" height="8" fill="currentColor" stroke="none"/>',
    "shirt": '<path d="M8 4l-5 3 2 4 2-1v10h10V10l2 1 2-4-5-3a4 4 0 0 1-8 0z"/>',
    "history": '<path d="M4 12a8 8 0 1 0 2.3-5.6L4 8.7"/><path d="M4 4v4.7h4.7M12 8v4l3 2"/>',
    "sliders": '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/>'
               '<circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    "wand": '<path d="M5 19L17 7M15 5l1-2 1 2 2 1-2 1-1 2-1-2-2-1z"/>',
    "split": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 2v20"/>',
    # ---- edit tools
    "hand": '<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V12M11 11V4.5a1.5 1.5 0 0 1 3 0V12M14 11.5V6a1.5 1.5 0 0 1 3 0v8'
            'M8 12.5l-1.6-1.7a1.5 1.5 0 0 0-2.2 2l3.3 4.2A6 6 0 0 0 12.2 19H13a5 5 0 0 0 4-2"/>',
    "sel_rect": '<rect x="4" y="5" width="16" height="14" rx="1" stroke-dasharray="3 2.5"/>',
    "sel_ellipse": '<ellipse cx="12" cy="12" rx="8.5" ry="6.5" stroke-dasharray="3 2.5"/>',
    "lasso": '<path d="M7 17c-2.5-1.3-4-3.2-4-5.3C3 7.4 7 4 12 4s9 3.4 9 7.7-4 7.3-9 7.3c-.9 0-1.8-.1-2.6-.3"/>'
             '<path d="M9.4 18.7c0 1.4-1 2.3-2.3 2.3S5 20 5 18.8 6 16.6 7.3 16.6s2.1.9 2.1 2.1zM7 21l-.5 2"/>',
    "polygon": '<path d="M5 18l2-12 11 3-3 9z" stroke-dasharray="3 2.5"/><circle cx="5" cy="18" r="1.3"/>'
               '<circle cx="7" cy="6" r="1.3"/><circle cx="18" cy="9" r="1.3"/><circle cx="15" cy="18" r="1.3"/>',
    "brush": '<path d="M18.4 3.6a2 2 0 0 1 2.8 2.8L11 16.6 8.2 13.8z"/>'
             '<path d="M8.2 13.8c-2 0-3.7 1.5-3.7 3.5 0 1.6-.8 2.5-1.5 2.7 4.5 1 8-1.2 8-3.4"/>',
    "eraser": '<path d="M7 21h12M16.5 3.5l4 4a1.4 1.4 0 0 1 0 2L11 19H7l-3.5-3.5a1.4 1.4 0 0 1 0-2l11-10a1.4 1.4 0 0 1 2 0z"/>'
              '<path d="M9.5 8.5l6 6"/>',
    "bucket": '<path d="M5 12l7-7 7 7-7 7z"/><path d="M5 12h14"/>'
              '<path d="M20.5 15.5s1.5 2 1.5 3a1.5 1.5 0 0 1-3 0c0-1 1.5-3 1.5-3z"/>',
    "eyedropper": '<path d="M14.5 4.5l5 5M17 7l-9.5 9.5L4 20l3.5-3.5"/><path d="M12 9.5l2.5 2.5"/>',
    "select_all": '<rect x="4" y="4" width="16" height="16" rx="1" stroke-dasharray="3 2.5"/>'
                  '<rect x="8" y="8" width="8" height="8" fill="currentColor" stroke="none"/>',
    "deselect": '<rect x="4" y="4" width="16" height="16" rx="1" stroke-dasharray="3 2.5"/><path d="M9 9l6 6M15 9l-6 6"/>',
    "invert_sel": '<rect x="4" y="4" width="16" height="16" rx="1" stroke-dasharray="3 2.5"/>'
                  '<path d="M4 20L20 4" /><path d="M4 4h16v16z" fill="currentColor" stroke="none" opacity=".45"/>',
}


@lru_cache(maxsize=256)
def _render(name: str, color: str, size: int) -> QPixmap:
    body = _PATHS[name].replace("currentColor", color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
           f'{body}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def icon(name: str, color: str, disabled_color: str | None = None) -> QIcon:
    ic = QIcon()
    for size in (16, 20, 24, 32, 48):
        ic.addPixmap(_render(name, color, size), QIcon.Mode.Normal)
        if disabled_color:
            ic.addPixmap(_render(name, disabled_color, size), QIcon.Mode.Disabled)
    return ic
