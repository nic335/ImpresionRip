"""Edit tools for the canvas: selections (rect, ellipse, lasso, polygon, magic wand)
and painting (brush, eraser, bucket, eyedropper).

One ToolController is shared by every canvas (single view and both panes). It holds the
current tool, its options, the current selection and any shape being drawn; finished
edits are handed to the host as plain operations (see core/filters/edit.py).

Host interface:
    host.edit_input_image() -> np.ndarray | None   image entering the Edit filter
    host.commit_edit_op(op)                       record an operation
    host.all_canvases()
    host.tool_status(message)
"""

from __future__ import annotations
import copy
from typing import Any, Dict, List, Optional
import numpy as np
from PySide6.QtCore import Qt, QObject, Signal, QPointF, QRectF
from PySide6.QtGui import QPainter, QPen, QColor, QPainterPath, QImage, QBrush

from impresionrip.core.filters.edit import selection_mask
from impresionrip.qt_ui import theme

SELECT_TOOLS = ("rect", "ellipse", "lasso", "polygon", "wand")
PAINT_TOOLS = ("brush", "eraser", "bucket", "eyedropper")
TOOL_NAMES = {"hand": "Pan", "rect": "Rectangle select", "ellipse": "Ellipse select", "lasso": "Lasso",
              "polygon": "Polygon lasso", "wand": "Magic wand", "brush": "Brush", "eraser": "Eraser",
              "bucket": "Paint bucket", "eyedropper": "Eyedropper"}
TOOL_HINTS = {
    "rect": "Drag to select a rectangle. Shift = add, Alt = subtract.",
    "ellipse": "Drag to select an ellipse. Shift = add, Alt = subtract.",
    "lasso": "Drag a freehand outline. Shift = add, Alt = subtract.",
    "polygon": "Click points; double-click / Enter / click the first point to close. Backspace = undo point.",
    "wand": "Click a color to select similar pixels. Shift = add, Alt = subtract.",
    "brush": "Drag to paint with the brush color.  [ ] = size",
    "eraser": "Drag to erase (make transparent).  [ ] = size",
    "bucket": "Click to fill similar pixels with the brush color.",
    "eyedropper": "Click the image to take its color as the brush color.",
    "hand": "Drag to pan. Pick a tool to edit.",
}


def _mode(mods) -> str:
    if mods & Qt.KeyboardModifier.AltModifier:
        return "sub"
    if mods & Qt.KeyboardModifier.ShiftModifier:
        return "add"
    return "replace"


class ToolController(QObject):
    selectionChanged = Signal(bool)   # has selection
    colorChanged = Signal(tuple)
    sizeChanged = Signal(float)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.tool: Optional[str] = None       # None = edit mode off
        self.size = 20.0
        self.tol = 0.15
        self.contiguous = True
        self.color = (0.0, 0.0, 0.0)
        self.selection: Optional[Dict[str, Any]] = None
        self._mask: Optional[np.ndarray] = None
        self._live: Optional[Dict[str, Any]] = None   # shape / stroke being drawn
        self._hover: Optional[QPointF] = None

    # ------------------------------------------------------------------ state
    @property
    def active(self) -> bool:
        return self.tool is not None

    def set_tool(self, name: Optional[str]) -> None:
        self._live = None
        self.tool = name
        for c in self.host.all_canvases():
            c.tool_controller = self if name else None
            c.viewport().update()
        if name:
            self.host.tool_status(f"{TOOL_NAMES.get(name, name)} — {TOOL_HINTS.get(name, '')}")

    def set_size(self, size: float) -> None:
        self.size = float(np.clip(size, 1, 500))
        self.sizeChanged.emit(self.size)
        self._update_views()

    def set_color(self, color) -> None:
        self.color = tuple(float(c) for c in color[:3])
        self.colorChanged.emit(self.color)

    def has_selection(self) -> bool:
        return self._mask is not None and bool(self._mask.any())

    # ------------------------------------------------------------------ selection
    def _set_selection(self, sel: Optional[Dict[str, Any]]) -> None:
        self.selection = sel if sel and sel.get("shapes") else None
        self.refresh_overlay()

    def add_shape(self, shape: Dict[str, Any], mode: str) -> None:
        if mode == "replace" or self.selection is None:
            if mode == "sub":
                return
            shape = dict(shape, mode="add")
            self._set_selection({"shapes": [shape], "invert": False})
            return
        sel = copy.deepcopy(self.selection)
        if sel.get("invert"):
            # keep it simple: bake the inversion into the shape list order
            sel = {"shapes": [{"type": "all", "mode": "add"}] +
                   [dict(s, mode="sub" if s.get("mode", "add") == "add" else "add") for s in sel["shapes"]],
                   "invert": False}
        sel["shapes"].append(dict(shape, mode=mode))
        self._set_selection(sel)

    def select_all(self) -> None:
        self._set_selection({"shapes": [{"type": "all", "mode": "add"}], "invert": False})

    def deselect(self) -> None:
        self._set_selection(None)

    def invert(self) -> None:
        if self.selection is None:
            self.select_all()
            return
        sel = copy.deepcopy(self.selection)
        sel["invert"] = not sel.get("invert", False)
        self._set_selection(sel)

    def refresh_overlay(self) -> None:
        """Recompute the selection mask and show it on every canvas."""
        img = self.host.edit_input_image()
        self._mask = selection_mask(self.selection, img) if (self.selection and img is not None) else None
        qimg = self._overlay_image(self._mask) if self.has_selection() else None
        for c in self.host.all_canvases():
            c.set_overlay(qimg)
        self.selectionChanged.emit(self.has_selection())

    @staticmethod
    def _overlay_image(mask: np.ndarray) -> QImage:
        from scipy import ndimage
        h, w = mask.shape
        edge = mask & ~ndimage.binary_erosion(mask, border_value=0)
        out_edge = ndimage.binary_dilation(mask) & ~mask
        acc = QColor(theme.current().accent)
        rgba = np.zeros((h, w, 4), np.uint8)
        rgba[mask] = (acc.red(), acc.green(), acc.blue(), 70)
        rgba[edge] = (255, 255, 255, 255)
        rgba[out_edge] = (0, 0, 0, 220)
        rgba = np.ascontiguousarray(rgba)
        return QImage(rgba.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()

    # ------------------------------------------------------------------ actions
    def _commit_selection_op(self, op: str, **extra) -> None:
        if not self.has_selection():
            self.host.tool_status("Nothing selected — draw a selection first.")
            return
        self.host.commit_edit_op(dict({"op": op, "sel": copy.deepcopy(self.selection)}, **extra))

    def delete_selection(self) -> None:
        self._commit_selection_op("delete")

    def fill_selection(self) -> None:
        self._commit_selection_op("fill", color=list(self.color))

    def keep_selection(self) -> None:
        self._commit_selection_op("keep")

    # ------------------------------------------------------------------ mouse
    def press(self, canvas, p: QPointF, mods) -> None:
        t = self.tool
        if t in ("rect", "ellipse"):
            self._live = {"kind": t, "a": p, "b": p, "mode": _mode(mods)}
        elif t == "lasso":
            self._live = {"kind": "lasso", "pts": [p], "mode": _mode(mods)}
        elif t == "polygon":
            if self._live is None or self._live.get("kind") != "polygon":
                self._live = {"kind": "polygon", "pts": [p], "mode": _mode(mods), "cursor": p}
            else:
                first = self._live["pts"][0]
                if len(self._live["pts"]) >= 3 and self._near(canvas, p, first):
                    self._finish_polygon()
                    return
                self._live["pts"].append(p)
        elif t == "wand":
            self.add_shape({"type": "wand", "x": int(p.x()), "y": int(p.y()), "tol": self.tol,
                            "contiguous": self.contiguous}, _mode(mods))
        elif t in ("brush", "eraser"):
            self._live = {"kind": t, "pts": [p]}
        elif t == "bucket":
            self.host.commit_edit_op({"op": "bucket", "x": int(p.x()), "y": int(p.y()), "tol": self.tol,
                                      "color": list(self.color), "contiguous": self.contiguous})
        elif t == "eyedropper":
            img = self.host.edit_input_image()
            if img is not None:
                h, w = img.shape[:2]
                x, y = int(np.clip(p.x(), 0, w - 1)), int(np.clip(p.y(), 0, h - 1))
                self.set_color(tuple(float(v) for v in img[y, x, :3]))
                self.host.tool_status("Brush color: #" + "".join(f"{int(v * 255):02X}" for v in self.color))
        self._update_views()

    def move(self, canvas, p: QPointF) -> None:
        if self._live is None:
            return
        k = self._live["kind"]
        if k in ("rect", "ellipse"):
            self._live["b"] = p
        elif k in ("lasso", "brush", "eraser"):
            last = self._live["pts"][-1]
            if (p - last).manhattanLength() >= 0.75:
                self._live["pts"].append(p)
        self._update_views()

    def release(self, canvas, p: QPointF) -> None:
        if self._live is None:
            return
        k = self._live["kind"]
        if k in ("rect", "ellipse"):
            a, b = self._live["a"], p
            if abs(a.x() - b.x()) >= 1 and abs(a.y() - b.y()) >= 1:
                self.add_shape({"type": k, "box": [a.x(), a.y(), b.x(), b.y()]}, self._live["mode"])
            elif self._live["mode"] == "replace":
                self.deselect()                       # plain click = deselect (like Photoshop)
            self._live = None
        elif k == "lasso":
            pts = self._live["pts"]
            if len(pts) >= 3:
                self.add_shape({"type": "poly", "pts": [[q.x(), q.y()] for q in pts]}, self._live["mode"])
            self._live = None
        elif k in ("brush", "eraser"):
            pts = self._live["pts"]
            op = {"op": k, "pts": [[round(q.x(), 2), round(q.y(), 2)] for q in pts], "size": self.size}
            if k == "brush":
                op["color"] = list(self.color)
            self._live = None
            self.host.commit_edit_op(op)
        self._update_views()

    def hover(self, canvas, p: QPointF) -> None:
        self._hover = p
        if self._live and self._live.get("kind") == "polygon":
            self._live["cursor"] = p
        if self.tool in ("brush", "eraser") or (self._live and self._live.get("kind") == "polygon"):
            self._update_views()

    def double_click(self, canvas, p: QPointF) -> None:
        if self._live and self._live.get("kind") == "polygon":
            self._finish_polygon()

    def key(self, event) -> bool:
        k = event.key()
        live = self._live
        if live and live.get("kind") == "polygon":
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._finish_polygon()
                return True
            if k == Qt.Key.Key_Backspace:
                live["pts"].pop()
                if not live["pts"]:
                    self._live = None
                self._update_views()
                return True
            if k == Qt.Key.Key_Escape:
                self._live = None
                self._update_views()
                return True
        if k == Qt.Key.Key_BracketLeft:
            self.set_size(self.size / 1.25)
            return True
        if k == Qt.Key.Key_BracketRight:
            self.set_size(self.size * 1.25)
            return True
        return False

    def _finish_polygon(self) -> None:
        live = self._live
        self._live = None
        if live and len(live["pts"]) >= 3:
            self.add_shape({"type": "poly", "pts": [[q.x(), q.y()] for q in live["pts"]]}, live["mode"])
        self._update_views()

    @staticmethod
    def _near(canvas, a: QPointF, b: QPointF, px: float = 8.0) -> bool:
        return (canvas.mapFromScene(a) - canvas.mapFromScene(b)).manhattanLength() <= px

    def cursor(self):
        if self.tool in (None, "hand"):
            return None
        return Qt.CursorShape.CrossCursor

    def _update_views(self) -> None:
        for c in self.host.all_canvases():
            c.viewport().update()

    # ------------------------------------------------------------------ painting (view coords)
    def paint(self, canvas, painter: QPainter) -> None:
        live = self._live
        white = QPen(QColor(255, 255, 255, 235), 1.5, Qt.PenStyle.SolidLine)
        dash = QPen(QColor(0, 0, 0, 230), 1.5, Qt.PenStyle.DashLine)
        m = canvas.mapFromScene

        def outline(draw):
            for pen in (white, dash):
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                draw()

        if live:
            k = live["kind"]
            if k in ("rect", "ellipse"):
                r = QRectF(QPointF(m(live["a"])), QPointF(m(live["b"]))).normalized()
                outline(lambda: painter.drawRect(r) if k == "rect" else painter.drawEllipse(r))
            elif k in ("lasso", "polygon"):
                pts = [QPointF(m(q)) for q in live["pts"]]
                if k == "polygon" and live.get("cursor") is not None:
                    pts = pts + [QPointF(m(live["cursor"]))]
                path = QPainterPath(pts[0])
                for q in pts[1:]:
                    path.lineTo(q)
                if k == "lasso":
                    path.lineTo(pts[0])
                outline(lambda: painter.drawPath(path))
                if k == "polygon":
                    painter.setPen(QPen(QColor("white"), 1))
                    painter.setBrush(QColor(0, 0, 0, 200))
                    for q in pts[:-1]:
                        painter.drawEllipse(q, 3, 3)
            elif k in ("brush", "eraser"):
                pts = [QPointF(m(q)) for q in live["pts"]]
                width = max(1.0, self.size * canvas.zoom)
                col = QColor.fromRgbF(*self.color) if k == "brush" else QColor(255, 255, 255, 160)
                pen = QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                path = QPainterPath(pts[0])
                for q in pts[1:]:
                    path.lineTo(q)
                if len(pts) == 1:
                    path.lineTo(pts[0] + QPointF(0.01, 0))
                painter.drawPath(path)
        if self.tool in ("brush", "eraser") and self._hover is not None:
            c = QPointF(m(self._hover))
            r = max(1.0, self.size * canvas.zoom / 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(0, 0, 0, 200), 1.5))
            painter.drawEllipse(c, r + 0.75, r + 0.75)
            painter.setPen(QPen(QColor(255, 255, 255, 230), 1))
            painter.drawEllipse(c, r, r)
