"""Reusable widgets: slider rows, color swatches, collapsible cards."""

from __future__ import annotations
from typing import Callable, Optional, Sequence, Tuple
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QDoubleSpinBox,
                               QPushButton, QToolButton, QFrame, QColorDialog, QComboBox,
                               QCheckBox, QSizePolicy)

from impresionrip.qt_ui import theme
from impresionrip.qt_ui.icons import icon


def themed_icon(name: str):
    t = theme.current()
    return icon(name, t.text, t.muted)


def icon_button(name: str, tooltip: str, on_click: Callable, size: int = 18) -> QToolButton:
    b = QToolButton()
    b.setObjectName("iconBtn")
    b.setIcon(themed_icon(name))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda *_: on_click())
    return b


def small_button(text: str, on_click: Callable, tooltip: str = "", primary: bool = False,
                 checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setProperty("small", True)
    if primary:
        b.setProperty("primary", True)
    b.setCheckable(checkable)
    b.setToolTip(tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda *_: on_click())
    return b


def muted(text: str, wrap: bool = True) -> QLabel:
    l = QLabel(text)
    l.setObjectName("muted")
    l.setWordWrap(wrap)
    return l


def section(text: str) -> QLabel:
    l = QLabel(text.upper())
    l.setObjectName("section")
    return l


class SliderRow(QWidget):
    """Label + slider + number box, kept in sync. Emits valueChanged(float) while dragging."""

    valueChanged = Signal(float)

    def __init__(self, label: str, minimum: float, maximum: float, value: float,
                 decimals: int = 2, suffix: str = "", tooltip: str = "", step: Optional[float] = None):
        super().__init__()
        self._min, self._max = float(minimum), float(maximum)
        self._decimals = decimals
        self._scale = 10 ** decimals
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.label = QLabel(label)
        self.label.setMinimumWidth(118)
        self.label.setMaximumWidth(150)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(round(self._min * self._scale)), int(round(self._max * self._scale)))
        self.slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(self._min, self._max)
        self.spin.setDecimals(decimals)
        self.spin.setSingleStep(step if step else (1.0 if decimals == 0 else 10 ** -decimals * 5))
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(78)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        # Arrows are hidden by the theme stylesheet. Don't use ButtonSymbols.NoButtons:
        # combined with a stylesheet, Qt shrinks the text area to 1 px (numbers vanish).
        self.spin.setKeyboardTracking(False)
        lay.addWidget(self.label)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        if tooltip:
            for w in (self.label, self.slider, self.spin):
                w.setToolTip(tooltip)
        self.setValue(value)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def value(self) -> float:
        return self.spin.value()

    def setValue(self, v: float) -> None:
        v = max(self._min, min(self._max, float(v)))
        for w, val in ((self.slider, int(round(v * self._scale))), (self.spin, v)):
            w.blockSignals(True)
            w.setValue(val)
            w.blockSignals(False)

    def _from_slider(self, i: int) -> None:
        v = i / self._scale
        self.spin.blockSignals(True)
        self.spin.setValue(v)
        self.spin.blockSignals(False)
        self.valueChanged.emit(round(v, self._decimals))

    def _from_spin(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(v * self._scale)))
        self.slider.blockSignals(False)
        self.valueChanged.emit(v)


class ColorButton(QPushButton):
    """Swatch that opens a color picker. Emits colorChanged((r, g, b) 0-1)."""

    colorChanged = Signal(tuple)

    def __init__(self, color: Tuple[float, float, float], tooltip: str = "Click to change color",
                 size: Tuple[int, int] = (34, 24)):
        super().__init__()
        self.setFixedSize(*size)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._color = tuple(color[:3])
        self._apply()
        self.clicked.connect(self._pick)

    def color(self) -> Tuple[float, float, float]:
        return self._color

    def set_color(self, color) -> None:
        self._color = tuple(float(c) for c in color[:3])
        self._apply()

    def _apply(self) -> None:
        c = QColor.fromRgbF(*self._color)
        self.setStyleSheet(f"QPushButton {{ background: {c.name()}; border: 1px solid "
                           f"{theme.current().border}; border-radius: 6px; padding: 0; }}"
                           f"QPushButton:hover {{ border: 2px solid {theme.current().accent}; }}")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor.fromRgbF(*self._color), self, "Choose color")
        if c.isValid():
            self.set_color((c.redF(), c.greenF(), c.blueF()))
            self.colorChanged.emit(self._color)


def combo(items: Sequence[Tuple[str, str]], value: str, on_change: Callable[[str], None],
          tooltip: str = "") -> QComboBox:
    """Combo of (value, label) pairs; calls on_change(value)."""
    c = QComboBox()
    # Don't let the longest option dictate the card width; the popup still shows full text
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(12)
    c.view().setMinimumWidth(260)
    for v, label in items:
        c.addItem(label, v)
    i = c.findData(value)
    c.setCurrentIndex(max(i, 0))
    c.setToolTip(tooltip)
    c.currentIndexChanged.connect(lambda _i: on_change(c.currentData()))
    return c


def labeled(label: str, widget: QWidget, tooltip: str = "") -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    l = QLabel(label)
    l.setMinimumWidth(118)
    l.setMaximumWidth(150)
    if tooltip:
        l.setToolTip(tooltip)
        widget.setToolTip(tooltip)
    lay.addWidget(l)
    fixed = widget.maximumWidth() < 200  # e.g. a color swatch: keep it next to the label
    lay.addWidget(widget, 0 if fixed else 1)
    if fixed:
        lay.addStretch(1)
    return w


def toggle(text: str, checked: bool, on_change: Callable[[bool], None], tooltip: str = "") -> QCheckBox:
    cb = QCheckBox(text)
    cb.setChecked(bool(checked))
    cb.setToolTip(tooltip)
    cb.toggled.connect(lambda v: on_change(bool(v)))
    return cb


class Card(QFrame):
    """Rounded card with a header (chevron, title, extra header widgets) and a body."""

    collapsedChanged = Signal(bool)

    def __init__(self, title: str, subtitle: str = "", collapsed: bool = False):
        super().__init__()
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 12)
        outer.setSpacing(8)
        self.header = QHBoxLayout()
        self.header.setSpacing(6)
        self.chevron = QToolButton()
        self.chevron.setObjectName("iconBtn")
        self.chevron.setIconSize(QSize(16, 16))
        self.chevron.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chevron.clicked.connect(self.toggle_collapsed)
        self.title = QLabel(title)
        self.title.setObjectName("cardTitle")
        self.header.addWidget(self.chevron)
        self.header.addWidget(self.title)
        if subtitle:
            s = muted(subtitle, wrap=False)
            self.header.addWidget(s)
        self.header.addStretch(1)
        outer.addLayout(self.header)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 2, 0, 0)
        self.body_layout.setSpacing(8)
        outer.addWidget(self.body)
        self._collapsed = False
        self.set_collapsed(collapsed)

    def add_header_widget(self, w: QWidget) -> None:
        self.header.addWidget(w)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.body.setVisible(not collapsed)
        self.chevron.setIcon(themed_icon("chevron_right" if collapsed else "chevron_down"))

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)
        self.collapsedChanged.emit(self._collapsed)

    def clear_body(self) -> None:
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                _clear_layout(item.layout())


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().setParent(None)
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


def hrow(*widgets, stretch: bool = True, spacing: int = 6) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for x in widgets:
        lay.addWidget(x)
    if stretch:
        lay.addStretch(1)
    return w
