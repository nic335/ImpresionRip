"""History dock: every undo step, with a readable description; click to jump."""

from __future__ import annotations
from typing import Any, Dict, List
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import QListWidget, QListWidgetItem

from impresionrip.core.filters import FILTER_REGISTRY
from impresionrip.qt_ui import theme

PARAM_NAMES = {"targets_json": "colors", "layers_json": "screens", "curves_json": "curves",
               "limits_json": "ink limits"}


def _name(f: Dict[str, Any]) -> str:
    cls = FILTER_REGISTRY.get(f.get("type", ""))
    return cls.DISPLAY_NAME if cls else f.get("type", "Filter")


def describe(prev: List[Dict[str, Any]], cur: List[Dict[str, Any]]) -> str:
    """Human description of what changed between two serialized filter chains."""
    if prev is None:
        return "Start"
    if len(cur) > len(prev):
        added = [f for f in cur if f not in prev] or cur[-1:]
        return f"Add {_name(added[0])}"
    if len(cur) < len(prev):
        removed = [f for f in prev if f not in cur] or prev[-1:]
        return f"Remove {_name(removed[0])}"
    if [f.get("type") for f in cur] != [f.get("type") for f in prev]:
        return "Reorder filters"
    for a, b in zip(prev, cur):
        if a == b:
            continue
        if a.get("enabled") != b.get("enabled"):
            return f"{_name(b)} {'on' if b.get('enabled') else 'off'}"
        pa, pb = a.get("params", {}), b.get("params", {})
        if b.get("type") == "edit" and pa.get("ops_json") != pb.get("ops_json"):
            import json
            from impresionrip.core.filters.edit import OP_LABELS
            try:
                oa, ob = json.loads(pa.get("ops_json", "[]")), json.loads(pb.get("ops_json", "[]"))
            except ValueError:
                oa, ob = [], []
            if len(ob) > len(oa):
                return OP_LABELS.get(ob[-1].get("op"), "Edit")
            return "Clear edits" if not ob else "Undo edit"
        changed = [k for k in pb if pa.get(k) != pb.get(k)]
        if changed:
            nice = [PARAM_NAMES.get(k, k.replace("_", " ")) for k in changed[:2]]
            return f"{_name(b)}: {', '.join(nice)}"
        return f"Edit {_name(b)}"
    return "Edit"


class HistoryList(QListWidget):
    """Shows FilterChain history; emits jumpTo(index) when an entry is clicked."""

    jumpTo = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setUniformItemSizes(True)
        self.itemClicked.connect(lambda item: self.jumpTo.emit(item.data(Qt.ItemDataRole.UserRole)))
        self.setToolTip("Click a step to go back to it. Making a change after going back\n"
                        "replaces the steps after it (like Undo).")

    def refresh(self, history: List[List[Dict[str, Any]]], current: int) -> None:
        self.blockSignals(True)
        self.clear()
        muted = QBrush(QColor(theme.current().muted))
        prev = None
        for i, state in enumerate(history):
            label = describe(prev, state)
            prev = state
            item = QListWidgetItem(f"{i + 1:>2}.  {label}")
            item.setData(Qt.ItemDataRole.UserRole, i)
            if i > current:
                item.setForeground(muted)  # undone steps (redo-able)
            self.addItem(item)
        if 0 <= current < self.count():
            self.setCurrentRow(current)
            self.scrollToItem(self.item(current))
        self.blockSignals(False)
