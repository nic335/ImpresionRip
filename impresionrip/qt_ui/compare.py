"""'Both' view: two image panes side by side, each with its own before/split/after
switch (so either pane can show a draggable divider), zoom/pan optionally synced."""

from __future__ import annotations
from typing import List, Optional, Tuple
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QToolButton, QButtonGroup, QSplitter

from impresionrip.qt_ui.canvas import ImageCanvas, VIEW_MODES
from impresionrip.qt_ui.widgets import toggle

PANE_TITLES = {"before": "ORIGINAL", "split": "ORIGINAL | OUTPUT", "after": "OUTPUT"}


class ComparePane(QWidget):
    """Header (title + mini Before/Split/After switch) above an ImageCanvas."""

    def __init__(self, mode: str, extra_header: Optional[QWidget] = None):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QWidget()
        head.setObjectName("paneHeader")
        head.setFixedHeight(40)  # equal headers -> equal image areas -> exact zoom/pan sync
        h = QHBoxLayout(head)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(0)
        self.title = QLabel()
        self.title.setObjectName("section")
        h.addWidget(self.title)
        h.addStretch(1)
        if extra_header is not None:
            h.addWidget(extra_header)
            h.addSpacing(12)
        self.group = QButtonGroup(self)
        self.buttons = {}
        names = {"before": "segmentFirst", "split": "segment", "after": "segmentLast"}
        for m in VIEW_MODES:
            b = QToolButton()
            b.setText(m.capitalize())
            b.setCheckable(True)
            b.setObjectName(names[m])
            b.setToolTip({"before": "Show the original in this pane",
                          "split": "Show a draggable before | after divider in this pane",
                          "after": "Show the output in this pane"}[m])
            b.clicked.connect(lambda _=False, mm=m: self.set_mode(mm))
            self.group.addButton(b)
            self.buttons[m] = b
            h.addWidget(b)
        v.addWidget(head)
        self.canvas = ImageCanvas()
        v.addWidget(self.canvas, 1)
        self.set_mode(mode)

    def set_mode(self, mode: str) -> None:
        self.canvas.set_mode(mode)
        self.buttons[mode].setChecked(True)
        self.title.setText(PANE_TITLES[mode])

    @property
    def mode(self) -> str:
        return self.canvas.mode


class CompareView(QWidget):
    """Two panes in a splitter. Left defaults to the original, right to the output."""

    def __init__(self):
        super().__init__()
        self.sync = toggle("Sync", True, self._on_sync_toggled,
                           "Sync zoom & pan: keep both panes at the same zoom and position.\n"
                           "Turn off to compare two different spots of the image.")
        self.left = ComparePane("before", extra_header=self.sync)
        self.right = ComparePane("after")
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(6)
        split.addWidget(self.left)
        split.addWidget(self.right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        for pane in (self.left, self.right):
            pane.setMinimumWidth(160)
        self.splitter = split
        self._equalized = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)
        self.left.canvas.viewChanged.connect(lambda: self._follow(self.left.canvas, self.right.canvas))
        self.right.canvas.viewChanged.connect(lambda: self._follow(self.right.canvas, self.left.canvas))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._equalized:  # start 50/50 (headers' size hints would skew it)
            half = max(1, self.width() // 2)
            self.splitter.setSizes([half, half])
            self._equalized = True

    @property
    def canvases(self) -> List[ImageCanvas]:
        return [self.left.canvas, self.right.canvas]

    def _follow(self, src: ImageCanvas, dst: ImageCanvas) -> None:
        if self.sync.isChecked():
            dst.sync_view_from(src)

    def _on_sync_toggled(self, on: bool) -> None:
        if on:
            self.right.canvas.sync_view_from(self.left.canvas)

    def set_images(self, before: Optional[np.ndarray], after: Optional[np.ndarray]) -> None:
        for c in self.canvases:
            c.set_images(before, after)

    def fit(self) -> None:
        for c in self.canvases:
            c.fit()

    def actual_size(self) -> None:
        self.left.canvas.actual_size()
        if not self.sync.isChecked():
            self.right.canvas.actual_size()

    def zoom_by(self, factor: float) -> None:
        self.left.canvas.zoom_by(factor)
        if not self.sync.isChecked():
            self.right.canvas.zoom_by(factor)
