"""Image canvas: zoom/pan, before/after split view, color picking."""

from __future__ import annotations
from typing import Optional, Tuple
import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QPoint
from PySide6.QtGui import (QPainter, QColor, QBrush, QPen, QPixmap, QImage, QFont,
                           QPainterPath, QCursor)
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
                               QGraphicsRectItem, QGraphicsItem)

from impresionrip.qt_ui.convert import to_qpixmap

VIEW_MODES = ("before", "split", "after")


def _checker_pixmap(size: int = 12, a="#d6d6d6", b="#a8a8a8") -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(QColor(a))
    p = QPainter(pm)
    p.fillRect(0, 0, size, size, QColor(b))
    p.fillRect(size, size, size, size, QColor(b))
    p.end()
    return pm


class ImageCanvas(QGraphicsView):
    """Shows the processed image ("after") with the original ("before") on the left of
    a draggable divider. Emits image-pixel coordinates for hover and clicks."""

    pixelHovered = Signal(int, int, object)   # x, y, (r, g, b, a) of the visible image
    pixelClicked = Signal(int, int)           # image coords (only while picking)
    pickCancelled = Signal()
    zoomChanged = Signal(float)
    viewChanged = Signal()                    # zoom or pan changed (for syncing two views)

    SPLIT_GRAB_PX = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._syncing = False
        self.horizontalScrollBar().valueChanged.connect(self._emit_view_changed)
        self.verticalScrollBar().valueChanged.connect(self._emit_view_changed)

        self._after_item = QGraphicsPixmapItem()
        self._after_item.setTransformationMode(Qt.TransformationMode.FastTransformation)
        self._clip = QGraphicsRectItem()
        self._clip.setPen(QPen(Qt.PenStyle.NoPen))
        self._clip.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape, True)
        self._before_item = QGraphicsPixmapItem(self._clip)
        self._before_item.setTransformationMode(Qt.TransformationMode.FastTransformation)
        self.scene().addItem(self._after_item)
        self.scene().addItem(self._clip)
        self._clip.setZValue(1)
        # selection overlay (Edit filter) sits above both images
        self._overlay_item = QGraphicsPixmapItem()
        self._overlay_item.setZValue(5)
        self._overlay_item.setTransformationMode(Qt.TransformationMode.FastTransformation)
        self.scene().addItem(self._overlay_item)
        self.tool_controller = None   # set while an Edit tool is active
        self._tool_drag = False

        self._before: Optional[np.ndarray] = None
        self._after: Optional[np.ndarray] = None
        self._w = self._h = 0
        self._mode = "split"
        self._split = 0.5           # fraction of image width
        self._dragging_split = False
        self._panning = False
        self._pan_last = QPoint()
        self._space = False
        self.picking = False
        self._bg_color: Optional[QColor] = None   # None = checkerboard
        self._canvas_color = QColor("#101114")
        self._checker = QBrush(_checker_pixmap())
        self._label_font = QFont(self.font())
        self._label_font.setPointSizeF(8.5)
        self._label_font.setBold(True)

    # ------------------------------------------------------------------ content
    @property
    def has_image(self) -> bool:
        return self._w > 0

    def set_images(self, before: Optional[np.ndarray], after: Optional[np.ndarray]) -> None:
        """Update both images; keeps zoom/pan unless the image size changed."""
        if before is None and after is None:
            self.clear()
            return
        after = after if after is not None else before
        before = before if before is not None else after
        h, w = after.shape[:2]
        size_changed = (w, h) != (self._w, self._h)
        self._before, self._after = before, after
        self._w, self._h = w, h
        self._after_item.setPixmap(to_qpixmap(after))
        self._before_item.setPixmap(to_qpixmap(before))
        self.scene().setSceneRect(QRectF(0, 0, w, h))
        self._update_clip()
        if size_changed:
            self.fit()
        self.viewport().update()

    def set_overlay(self, image: Optional[QImage]) -> None:
        """Selection overlay (same size as the image) or None."""
        self._overlay_item.setPixmap(QPixmap.fromImage(image) if image is not None else QPixmap())
        self.viewport().update()

    def set_after(self, after: np.ndarray) -> None:
        if self._before is None:
            self.set_images(after, after)
            return
        self._after = after
        self._after_item.setPixmap(to_qpixmap(after))
        self.viewport().update()

    def clear(self) -> None:
        self._before = self._after = None
        self._w = self._h = 0
        self._after_item.setPixmap(QPixmap())
        self._before_item.setPixmap(QPixmap())
        self.scene().setSceneRect(QRectF(0, 0, 1, 1))
        self.viewport().update()

    # ------------------------------------------------------------------ view mode
    def set_mode(self, mode: str) -> None:
        if mode in VIEW_MODES:
            self._mode = mode
            self._update_clip()
            self.viewport().update()

    @property
    def mode(self) -> str:
        return self._mode

    def set_split(self, fraction: float) -> None:
        self._split = float(np.clip(fraction, 0.0, 1.0))
        self._update_clip()
        self.viewport().update()

    def _update_clip(self) -> None:
        if self._mode == "before":
            self._clip.setRect(0, 0, self._w, self._h)
            self._after_item.setVisible(False)
        elif self._mode == "after":
            self._clip.setRect(0, 0, 0, 0)
            self._after_item.setVisible(True)
        else:
            self._clip.setRect(0, 0, self._w * self._split, self._h)
            self._after_item.setVisible(True)

    def set_background(self, color: Optional[Tuple[float, float, float]]) -> None:
        """None = transparency checkerboard; (r, g, b) 0-1 = show on that garment color."""
        self._bg_color = None if color is None else QColor.fromRgbF(*color[:3])
        self.viewport().update()

    def set_canvas_color(self, color: str) -> None:
        self._canvas_color = QColor(color)
        self.viewport().update()

    # ------------------------------------------------------------------ zoom
    @property
    def zoom(self) -> float:
        return self.transform().m11()

    def fit(self) -> None:
        if not self.has_image:
            return
        margin = 24
        r = self.viewport().rect().adjusted(margin, margin, -margin, -margin)
        if r.width() <= 0 or r.height() <= 0:
            return
        z = min(r.width() / self._w, r.height() / self._h)
        self._set_zoom(z)
        self.centerOn(self._w / 2, self._h / 2)

    def actual_size(self) -> None:
        center = self.mapToScene(self.viewport().rect().center())
        self._set_zoom(1.0)
        self.centerOn(center)

    def zoom_by(self, factor: float) -> None:
        """Zoom around the view center (toolbar / keyboard zoom)."""
        if not self.has_image:
            return
        center = self.mapToScene(self.viewport().rect().center())
        self._set_zoom(float(np.clip(self.zoom * factor, 0.02, 64.0)))
        self.centerOn(center)

    def _set_zoom(self, z: float) -> None:
        self.resetTransform()
        self.scale(z, z)
        self._set_zoom_hints()
        self.zoomChanged.emit(z)
        self._emit_view_changed()

    def _emit_view_changed(self, *_) -> None:
        if not self._syncing:
            self.viewChanged.emit()

    def view_center(self) -> QPointF:
        """Scene point at the center of the view."""
        return self.mapToScene(self.viewport().rect().center())

    def sync_view_from(self, other: "ImageCanvas") -> None:
        """Copy zoom and visible area from another canvas (without echoing back)."""
        if not (self.has_image and other.has_image):
            return
        self._syncing = True
        try:
            if abs(self.zoom - other.zoom) > 1e-9:
                self.resetTransform()
                self.scale(other.zoom, other.zoom)
                self._set_zoom_hints()
                self.zoomChanged.emit(self.zoom)
            self.centerOn(other.view_center())
        finally:
            self._syncing = False

    def wheelEvent(self, event) -> None:
        if not self.has_image:
            return
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        z = float(np.clip(self.zoom * factor, 0.02, 64.0))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.scale(z / self.zoom, z / self.zoom)
        self._set_zoom_hints()
        self.zoomChanged.emit(self.zoom)
        self._emit_view_changed()

    def _set_zoom_hints(self) -> None:
        smooth = self.zoom < 1.0
        mode = Qt.TransformationMode.SmoothTransformation if smooth else Qt.TransformationMode.FastTransformation
        self._after_item.setTransformationMode(mode)
        self._before_item.setTransformationMode(mode)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)

    # ------------------------------------------------------------------ painting
    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.save()
        painter.resetTransform()
        vr = self.viewport().rect()
        painter.fillRect(vr, self._canvas_color)
        if self.has_image:
            img_rect = self.mapFromScene(QRectF(0, 0, self._w, self._h)).boundingRect()
            # soft shadow
            painter.setPen(Qt.PenStyle.NoPen)
            for i, alpha in enumerate((40, 25, 12)):
                painter.setBrush(QColor(0, 0, 0, alpha))
                painter.drawRoundedRect(img_rect.adjusted(-2 - 2 * i, -1 - 2 * i, 2 + 2 * i, 4 + 2 * i), 6, 6)
            if self._bg_color is None:
                painter.setBrushOrigin(img_rect.topLeft())
                painter.fillRect(img_rect, self._checker)
            else:
                painter.fillRect(img_rect, self._bg_color)
        painter.restore()

    def _split_x_view(self) -> float:
        return self.mapFromScene(QPointF(self._w * self._split, 0)).x()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        if not self.has_image:
            return
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        img_rect = self.mapFromScene(QRectF(0, 0, self._w, self._h)).boundingRect()
        vr = self.viewport().rect()
        top = max(img_rect.top(), vr.top())
        bottom = min(img_rect.bottom(), vr.bottom())
        painter.setFont(self._label_font)

        def chip(text: str, x: float, align_right: bool) -> None:
            fm = painter.fontMetrics()
            w = fm.horizontalAdvance(text) + 16
            h = fm.height() + 8
            cx = x - w - 10 if align_right else x + 10
            r = QRectF(cx, top + 10, w, h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 150))
            painter.drawRoundedRect(r, h / 2, h / 2)
            painter.setPen(QColor("white"))
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

        if self._mode == "split":
            x = self._split_x_view()
            if img_rect.left() - 1 <= x <= img_rect.right() + 1:
                painter.setPen(QPen(QColor(255, 255, 255, 230), 2))
                painter.drawLine(QPointF(x, top), QPointF(x, bottom))
                painter.setPen(QPen(QColor(0, 0, 0, 90), 1))
                painter.drawLine(QPointF(x + 1.5, top), QPointF(x + 1.5, bottom))
                cy = (top + bottom) / 2
                painter.setPen(QPen(QColor(0, 0, 0, 60), 1))
                painter.setBrush(QColor("white"))
                painter.drawEllipse(QPointF(x, cy), 15, 15)
                path = QPainterPath()
                path.moveTo(x - 4, cy - 5); path.lineTo(x - 9, cy); path.lineTo(x - 4, cy + 5)
                path.moveTo(x + 4, cy - 5); path.lineTo(x + 9, cy); path.lineTo(x + 4, cy + 5)
                painter.setPen(QPen(QColor("#222"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(path)
                chip("BEFORE", x, True)
                chip("AFTER", x, False)
        elif self._mode == "before":
            chip("BEFORE", img_rect.left(), False)
        else:
            chip("AFTER", img_rect.left(), False)
        if self.tool_controller is not None:
            self.tool_controller.paint(self, painter)
        painter.restore()

    # ------------------------------------------------------------------ mouse
    def _near_split(self, pos: QPoint) -> bool:
        return (self._mode == "split" and self.has_image
                and abs(pos.x() - self._split_x_view()) <= self.SPLIT_GRAB_PX)

    def _image_xy(self, pos: QPoint) -> Optional[Tuple[int, int]]:
        p = self.mapToScene(pos)
        x, y = int(np.floor(p.x())), int(np.floor(p.y()))
        if 0 <= x < self._w and 0 <= y < self._h:
            return x, y
        return None

    def _tool_active(self) -> bool:
        tc = self.tool_controller
        return tc is not None and tc.tool not in (None, "hand") and not self._space

    def mousePressEvent(self, event) -> None:
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.RightButton:
            if self.picking:
                self.pickCancelled.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._near_split(pos):
            self._dragging_split = True
            return
        if event.button() == Qt.MouseButton.LeftButton and self._tool_active() and self.has_image:
            self.setFocus()
            self._tool_drag = True
            self.tool_controller.press(self, self.mapToScene(pos), event.modifiers())
            return
        if event.button() == Qt.MouseButton.LeftButton and self.picking and not self._space:
            xy = self._image_xy(pos)
            if xy:
                self.pixelClicked.emit(*xy)
            return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._panning = True
            self._pan_last = pos
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()
        if self._dragging_split:
            x_scene = self.mapToScene(pos).x()
            self.set_split(x_scene / max(self._w, 1))
            return
        if self._tool_drag and self.tool_controller is not None:
            self.tool_controller.move(self, self.mapToScene(pos))
            return
        if self._panning:
            d = pos - self._pan_last
            self._pan_last = pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        # cursor feedback
        if self._near_split(pos):
            self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)
        elif self.picking:
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        elif self._tool_active():
            self.viewport().setCursor(self.tool_controller.cursor() or Qt.CursorShape.CrossCursor)
            self.tool_controller.hover(self, self.mapToScene(pos))
        else:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor if self.has_image
                                      else Qt.CursorShape.ArrowCursor)
        xy = self._image_xy(pos)
        if xy and self._after is not None:
            x, y = xy
            showing_before = self._mode == "before" or (
                self._mode == "split" and x < self._w * self._split)
            src = self._before if showing_before else self._after
            px = src[y, x]
            rgba = tuple(float(v) for v in (px[:4] if px.shape[0] >= 4 else list(px[:3]) + [1.0]))
            if src.dtype == np.uint8:
                rgba = tuple(v / 255.0 for v in rgba)
            self.pixelHovered.emit(x, y, rgba)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._tool_drag and event.button() == Qt.MouseButton.LeftButton:
            self._tool_drag = False
            if self.tool_controller is not None:
                self.tool_controller.release(self, self.mapToScene(event.position().toPoint()))
            return
        self._dragging_split = False
        if self._panning:
            self._panning = False
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self._tool_active() and event.button() == Qt.MouseButton.LeftButton:
            self.tool_controller.double_click(self, self.mapToScene(event.position().toPoint()))
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:
        if self.tool_controller is not None and self.tool_controller.key(event):
            return
        if event.key() == Qt.Key.Key_Escape and self.picking:
            self.pickCancelled.emit()
            return
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = True
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = False
        super().keyReleaseEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.viewport().update()
