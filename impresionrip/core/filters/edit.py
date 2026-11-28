"""Edit filter: Photoshop-style manual edits stored as a list of operations.

The filter keeps no pixels of its own. Each operation (lasso + delete, brush stroke,
paint bucket, ...) is stored as plain data and replayed on the image that enters the
filter, in order. That keeps edits undoable, saved in projects, and lets the filter be
switched off or moved in the chain.

Coordinates are image pixels of the full-resolution image. All edges are hard
(no anti-aliasing): the final output can't contain partial transparency anyway.

Selection = {"shapes": [shape, ...], "invert": bool}; shapes combine in order:
    {"type": "rect" | "ellipse", "box": [x0, y0, x1, y1], "mode": "add" | "sub"}
    {"type": "poly", "pts": [[x, y], ...], "mode": ...}          (lasso / polygon lasso)
    {"type": "wand", "x": x, "y": y, "tol": 0-1, "contiguous": bool, "mode": ...}
    {"type": "all", "mode": ...}
Operations:
    {"op": "delete", "sel": S}                     selection -> fully transparent
    {"op": "fill", "sel": S, "color": [r, g, b]}   selection -> solid color
    {"op": "keep", "sel": S}                       everything outside -> transparent
    {"op": "brush", "pts": [[x, y], ...], "size": px, "color": [r, g, b]}
    {"op": "eraser", "pts": [[x, y], ...], "size": px}
    {"op": "bucket", "x": x, "y": y, "tol": 0-1, "color": [r, g, b], "contiguous": bool}
"""

from __future__ import annotations
import json
from typing import Any, Dict, List, Optional
import numpy as np
from PIL import Image, ImageDraw

from .base import Filter, FilterParameter
from .color_transparency import rgb_to_lab

OP_LABELS = {"delete": "Delete selection", "fill": "Fill selection", "keep": "Keep only selection",
             "brush": "Brush stroke", "eraser": "Eraser stroke", "bucket": "Paint bucket"}


# ---------------------------------------------------------------------------- rasterizing
def _draw_mask(w: int, h: int, draw_fn) -> np.ndarray:
    im = Image.new("L", (w, h), 0)
    draw_fn(ImageDraw.Draw(im))
    return np.asarray(im) > 0


def _box(b) -> List[float]:
    x0, y0, x1, y1 = [float(v) for v in b]
    return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]


def stroke_mask(w: int, h: int, pts, size: float) -> np.ndarray:
    """Hard round brush along a polyline."""
    pts = [(float(x), float(y)) for x, y in pts]
    r = max(0.5, float(size) / 2.0)

    def draw(d):
        if len(pts) > 1:
            d.line(pts, fill=255, width=max(1, int(round(size))), joint="curve")
        for x, y in pts:
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    return _draw_mask(w, h, draw)


def wand_mask(image: np.ndarray, x: int, y: int, tol: float, contiguous: bool = True) -> np.ndarray:
    """Pixels similar to the clicked pixel (CIELAB distance; transparency-aware)."""
    from scipy import ndimage
    h, w = image.shape[:2]
    x = int(np.clip(x, 0, w - 1))
    y = int(np.clip(y, 0, h - 1))
    alpha = image[:, :, 3] if image.shape[2] >= 4 else np.ones((h, w), np.float32)
    if alpha[y, x] <= 0.0:
        m = alpha <= 0.0                       # clicked a transparent area: select transparency
    else:
        lab = rgb_to_lab(image[:, :, :3])
        d = np.sqrt(((lab - lab[y, x]) ** 2).sum(axis=2))
        m = (d <= max(0.0, float(tol)) * 100.0) & (alpha > 0.0)
    if contiguous:
        lab_ids, _ = ndimage.label(m)
        seed = lab_ids[y, x]
        m = (lab_ids == seed) if seed else np.zeros_like(m)
    return m


def selection_mask(sel: Optional[Dict[str, Any]], image: np.ndarray) -> np.ndarray:
    """Rasterize a selection on `image` (wand shapes sample this image)."""
    h, w = image.shape[:2]
    mask = np.zeros((h, w), dtype=bool)
    if not sel:
        return mask
    for sh in sel.get("shapes", []):
        t = sh.get("type")
        if t == "rect":
            b = _box(sh["box"])
            m = _draw_mask(w, h, lambda d: d.rectangle(b, fill=255))
        elif t == "ellipse":
            b = _box(sh["box"])
            m = _draw_mask(w, h, lambda d: d.ellipse(b, fill=255))
        elif t == "poly":
            pts = [(float(px), float(py)) for px, py in sh.get("pts", [])]
            if len(pts) < 3:
                continue
            m = _draw_mask(w, h, lambda d: d.polygon(pts, fill=255))
        elif t == "wand":
            m = wand_mask(image, sh["x"], sh["y"], sh.get("tol", 0.15), sh.get("contiguous", True))
        elif t == "all":
            m = np.ones((h, w), dtype=bool)
        else:
            continue
        if sh.get("mode", "add") == "sub":
            mask &= ~m
        else:
            mask |= m
    if sel.get("invert"):
        mask = ~mask
    return mask


def apply_op(image: np.ndarray, op: Dict[str, Any]) -> None:
    """Apply one operation in place (image: float RGBA + optional extra channels)."""
    h, w = image.shape[:2]
    kind = op.get("op")
    if kind in ("delete", "fill", "keep"):
        m = selection_mask(op.get("sel"), image)
        if kind == "delete":
            image[m] = 0.0
        elif kind == "keep":
            image[~m] = 0.0
        else:
            image[m, :3] = np.asarray(op.get("color", (0, 0, 0)), np.float32)[:3]
            image[m, 3] = 1.0
    elif kind in ("brush", "eraser"):
        m = stroke_mask(w, h, op.get("pts", []), op.get("size", 10))
        if kind == "eraser":
            image[m] = 0.0
        else:
            image[m, :3] = np.asarray(op.get("color", (0, 0, 0)), np.float32)[:3]
            image[m, 3] = 1.0
    elif kind == "bucket":
        m = wand_mask(image, op["x"], op["y"], op.get("tol", 0.15), op.get("contiguous", True))
        image[m, :3] = np.asarray(op.get("color", (0, 0, 0)), np.float32)[:3]
        image[m, 3] = 1.0


class EditFilter(Filter):
    """Manual edits: selections (rect, ellipse, lasso, polygon, magic wand) with
    delete / fill / keep, plus brush, eraser and paint bucket."""

    FILTER_TYPE = "edit"
    DISPLAY_NAME = "Edit (select & paint)"
    DESCRIPTION = ("Photoshop-style manual edits: lasso / rectangle / ellipse / magic wand "
                   "selections, delete, fill, keep only, brush, eraser, paint bucket.")
    PARAMETERS = [
        FilterParameter(name="ops_json", label="Edits", param_type="json", default="[]",
                        description="Recorded edit operations (internal)"),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        try:
            self._ops: List[Dict[str, Any]] = list(json.loads(self._params.get("ops_json", "[]")))
        except Exception:
            self._ops = []

    # ---- operations -----------------------------------------------------------
    def get_ops(self) -> List[Dict[str, Any]]:
        return list(self._ops)

    def add_op(self, op: Dict[str, Any]) -> None:
        self._ops.append(json.loads(json.dumps(op)))  # plain data only
        self._sync()

    def remove_last(self) -> bool:
        if self._ops:
            self._ops.pop()
            self._sync()
            return True
        return False

    def clear_ops(self) -> None:
        self._ops = []
        self._sync()

    def _sync(self) -> None:
        self._params["ops_json"] = json.dumps(self._ops)

    # ---- processing -----------------------------------------------------------
    def process(self, image: np.ndarray) -> np.ndarray:
        if not self.enabled or not self._ops:
            return image
        out = image.astype(np.float32, copy=True)
        if out.shape[2] == 3:
            out = np.concatenate([out, np.ones(out.shape[:2] + (1,), np.float32)], axis=2)
        for op in self._ops:
            try:
                apply_op(out, op)
            except Exception as e:  # a bad op must never break the whole chain
                print(f"Edit filter: skipped operation {op.get('op')}: {e}")
        return out

    def serialize(self) -> dict:
        data = super().serialize()
        data["ops"] = self.get_ops()
        return data

    @classmethod
    def deserialize(cls, data: dict) -> "EditFilter":
        f = cls(**data.get("params", {}))
        f.enabled = data.get("enabled", True)
        if "ops" in data:
            f._ops = json.loads(json.dumps(data["ops"]))
            f._sync()
        return f
