"""Main window of the modern Qt interface."""

from __future__ import annotations
import os
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from PySide6.QtCore import Qt, QTimer, QSettings, QSize
from PySide6.QtGui import QAction, QKeySequence, QActionGroup, QShortcut
from PySide6.QtWidgets import (QMainWindow, QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QStackedWidget, QDockWidget, QScrollArea, QToolBar,
                               QToolButton, QMenu, QFileDialog, QMessageBox, QProgressBar, QSizePolicy,
                               QFrame)

from impresionrip.core import ImageModel, Project, export_png, export_separations, get_builtin_profiles, PrinterProfile
from impresionrip.core.filters import (ColorTransparencyFilter, HalftoneFilter, WhiteInkFilter, SharpeningFilter,
                                       NoiseReductionFilter, InkLimitingFilter, LinearizationFilter,
                                       EditFilter)
from impresionrip.core.filters.color_transparency import detect_background_color, sample_color
from impresionrip.core.output import OutputSettings
from impresionrip.qt_ui import theme as theme_mod
from impresionrip.qt_ui.theme import THEMES, apply_theme
from impresionrip.qt_ui.icons import icon
from impresionrip.qt_ui.canvas import ImageCanvas
from impresionrip.qt_ui.compare import CompareView
from impresionrip.qt_ui.tools import ToolController
from impresionrip.qt_ui.filter_cards import create_card, OutputCard, TransparencyCard, FilterCard
from impresionrip.qt_ui.history import HistoryList
from impresionrip.qt_ui.wizard import PrinterWizard
from impresionrip.qt_ui.widgets import muted

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp)"
PROJECT_FILTER = "ImpresionRip project (*.irip)"
ADDABLE = [("Edit (select & paint)", EditFilter), ("Color to Transparency", ColorTransparencyFilter), ("Halftone / Screening", HalftoneFilter),
           ("White Ink Underbase", WhiteInkFilter), ("Sharpening", SharpeningFilter),
           ("Noise Reduction", NoiseReductionFilter), ("Ink Limiting", InkLimitingFilter),
           ("Linearization", LinearizationFilter)]
DEBOUNCE_MS = 150
VIEW_MODES = ("before", "split", "after", "both")  # "both" = two panes side by side
PAGE_WELCOME, PAGE_SINGLE, PAGE_BOTH = 0, 1, 2


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("ImpresionRip", "ImpresionRip-Qt")
        self.model = ImageModel()
        self.current_file: Optional[str] = None
        self.project_path: Optional[str] = None
        self.printer_profile: Optional[PrinterProfile] = None
        self.pick_index = -1
        self.edit_index = -1                 # Edit filter currently in edit mode
        self.tools = ToolController(self)
        self._edit_input_cache = (None, None)
        self.cards: List[FilterCard] = []
        self._collapsed: Dict[int, bool] = {}
        self._snapshot_pending = False
        self._cards_pending = False
        self._has_shown_image = False

        self.setWindowTitle("ImpresionRip")
        self.resize(1500, 920)
        self.setDockOptions(QMainWindow.DockOption.AnimatedDocks | QMainWindow.DockOption.AllowTabbedDocks)

        self._process_timer = QTimer(self)
        self._process_timer.setSingleShot(True)
        self._process_timer.setInterval(DEBOUNCE_MS)
        self._process_timer.timeout.connect(self._process)

        self._build_central()
        self._build_docks()
        self._build_actions()
        self._build_toolbar()
        self._build_menus()
        self._build_statusbar()
        self._apply_icons()
        self.model.register_callback(self._on_model_event)
        self._rebuild_cards()
        self._refresh_history()
        self._restore_settings()

    # ================================================================== building
    def _build_central(self) -> None:
        self.stack = QStackedWidget()
        # welcome page
        welcome = QWidget()
        wl = QVBoxLayout(welcome)
        wl.addStretch(1)
        title = QLabel("ImpresionRip")
        title.setObjectName("welcomeTitle")
        sub = QLabel("Prepare artwork for DTF / UV-DTF printing")
        sub.setObjectName("welcomeSub")
        self.btn_open_big = QPushButton("  Open image")
        self.btn_open_big.setProperty("primary", True)
        self.btn_open_big.setMinimumHeight(40)
        self.btn_open_big.clicked.connect(self.open_image)
        btn_proj = QPushButton("  Open project")
        btn_proj.setMinimumHeight(40)
        btn_proj.clicked.connect(self.open_project)
        self.btn_open_proj = btn_proj
        for w in (title, sub):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wl.addWidget(w)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.btn_open_big)
        row.addWidget(btn_proj)
        row.addStretch(1)
        wl.addSpacing(18)
        wl.addLayout(row)
        hint = muted("Ctrl+O open image  ·  Ctrl+Shift+O open project", wrap=False)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wl.addSpacing(10)
        wl.addWidget(hint)
        wl.addStretch(2)
        self.stack.addWidget(welcome)

        self.canvas = ImageCanvas()
        self.stack.addWidget(self.canvas)
        self.compare = CompareView()
        self.stack.addWidget(self.compare)
        self.view_mode = "split"
        for c in self.all_canvases():
            c.pixelHovered.connect(self._on_hover)
            c.pixelClicked.connect(self._on_canvas_click)
            c.pickCancelled.connect(self.stop_picking)
            c.zoomChanged.connect(lambda z: self.lbl_zoom.setText(f"{z * 100:.0f}%"))
        self.setCentralWidget(self.stack)
        # Edit-tool shortcuts: only while the image area has focus (not when typing in a box)
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for keys, fn in ((("Delete", "Backspace"), lambda: self.tools.delete_selection()),
                         (("Ctrl+A",), lambda: self.tools.select_all()),
                         (("Ctrl+D",), lambda: self.tools.deselect()),
                         (("Ctrl+Shift+I",), lambda: self.tools.invert())):
            for k in keys:
                QShortcut(QKeySequence(k), self.stack, activated=lambda f=fn: f() if self.tools.active else None,
                          context=ctx)

    def _build_docks(self) -> None:
        # Filters dock
        self.filters_dock = QDockWidget("FILTERS", self)
        self.filters_dock.setObjectName("filtersDock")
        self.filters_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable |
                                      QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        outer = QWidget()
        ol = QVBoxLayout(outer)
        ol.setContentsMargins(10, 0, 6, 10)
        ol.setSpacing(8)
        head = QHBoxLayout()
        self.btn_add = QPushButton("  Add filter")
        self.btn_add.setProperty("primary", True)
        self.add_menu = QMenu(self)
        for label, cls in ADDABLE:
            self.add_menu.addAction(label, lambda c=cls: self.add_filter(c))
        self.btn_add.setMenu(self.add_menu)
        head.addWidget(self.btn_add)
        head.addStretch(1)
        self.btn_collapse = QToolButton()
        self.btn_collapse.setObjectName("iconBtn")
        self.btn_collapse.setText("Collapse all")
        self.btn_collapse.clicked.connect(lambda: self._set_all_collapsed(True))
        self.btn_expand = QToolButton()
        self.btn_expand.setObjectName("iconBtn")
        self.btn_expand.setText("Expand all")
        self.btn_expand.clicked.connect(lambda: self._set_all_collapsed(False))
        head.addWidget(self.btn_collapse)
        head.addWidget(self.btn_expand)
        ol.addLayout(head)
        ol.addWidget(muted("Filters run top to bottom. Hover any control for help."))

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_host = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 12, 0)  # room for the scrollbar
        self.cards_layout.setSpacing(10)
        self.output_card = OutputCard(self.model.output, self._on_output_change)
        self.cards_layout.addWidget(self.output_card)
        self.cards_layout.addStretch(1)
        self.scroll.setWidget(self.cards_host)
        ol.addWidget(self.scroll, 1)
        self.filters_dock.setWidget(outer)
        self.filters_dock.setMinimumWidth(460)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.filters_dock)

        # History dock
        self.history_dock = QDockWidget("HISTORY", self)
        self.history_dock.setObjectName("historyDock")
        self.history = HistoryList()
        self.history.jumpTo.connect(self.jump_to_history)
        self.history_dock.setWidget(self.history)
        self.history_dock.setMinimumWidth(200)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.history_dock)
        self.resizeDocks([self.history_dock, self.filters_dock], [220, 450], Qt.Orientation.Horizontal)

    def _act(self, text: str, slot, shortcut=None, tip: str = "", checkable=False, icon_name=None) -> QAction:
        a = QAction(text, self)
        a.triggered.connect(lambda *_: slot())
        if shortcut:
            a.setShortcuts(shortcut if isinstance(shortcut, list) else [QKeySequence(shortcut)])
        a.setToolTip(f"{tip or text}" + (f"  ({QKeySequence(shortcut).toString()})"
                                          if shortcut and not isinstance(shortcut, list) else ""))
        a.setCheckable(checkable)
        a._icon_name = icon_name
        self.addAction(a)
        return a

    def _build_actions(self) -> None:
        K = QKeySequence.StandardKey
        self.a_open = self._act("Open image…", self.open_image, K.Open, icon_name="open")
        self.a_open_proj = self._act("Open project…", self.open_project, "Ctrl+Shift+O")
        self.a_save = self._act("Save project", self.save_project, K.Save, icon_name="save")
        self.a_save_as = self._act("Save project as…", self.save_project_as, "Ctrl+Shift+S")
        self.a_export = self._act("Export PNG…", self.export_png, "Ctrl+E", icon_name="export")
        self.a_export_sep = self._act("Export separations…", self.export_separations)
        self.a_new = self._act("New", self.new_image, K.New)
        self.a_quit = self._act("Exit", self.close, K.Quit)
        self.a_undo = self._act("Undo", self.undo, [QKeySequence(K.Undo)], "Undo (Ctrl+Z)", icon_name="undo")
        self.a_redo = self._act("Redo", self.redo, [QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")],
                                "Redo (Ctrl+Y)", icon_name="redo")
        self.a_fit = self._act("Fit to window", lambda: self._view().fit(), "Ctrl+0", icon_name="fit")
        self.a_actual = self._act("Actual pixels (100%)", lambda: self._view().actual_size(), "Ctrl+1",
                                  icon_name="actual")
        self.a_zoom_in = self._act("Zoom in", lambda: self._view().zoom_by(1.25),
                                   [QKeySequence("Ctrl+="), QKeySequence("Ctrl++")], "Zoom in (Ctrl +)",
                                   icon_name="zoom_in")
        self.a_zoom_out = self._act("Zoom out", lambda: self._view().zoom_by(0.8), "Ctrl+-", icon_name="zoom_out")
        self.a_garment = self._act("Preview on garment color", self._toggle_garment_bg, "G",
                                   "Show transparent areas as the garment color instead of a checkerboard",
                                   checkable=True, icon_name="shirt")
        self.a_theme = self._act("Toggle dark / light", self.toggle_theme, "Ctrl+Shift+T", icon_name="theme")
        self.a_cycle_view = self._act("Cycle view (before / split / after / both)", self._cycle_view, "V")
        self.view_actions: Dict[str, QAction] = {}
        group = QActionGroup(self)
        tips = {"before": "Show the original", "after": "Show the result",
                "split": "Before | after with a draggable divider",
                "both": "Original and output side by side; each pane can also show its own divider"}
        for mode, key in zip(VIEW_MODES, ("B", "S", "A", "D")):
            a = self._act(mode.capitalize(), lambda m=mode: self.set_view_mode(m), key, tips[mode],
                          checkable=True)
            group.addAction(a)
            self.view_actions[mode] = a
        self.view_actions["split"].setChecked(True)
        QShortcut(QKeySequence("Escape"), self, activated=self._escape)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main")
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(tb)
        for a in (self.a_open, self.a_save, self.a_export):
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.a_undo)
        tb.addAction(self.a_redo)
        tb.addSeparator()
        for a in (self.a_fit, self.a_actual, self.a_zoom_out, self.a_zoom_in):
            tb.addAction(a)
        self.lbl_zoom_tb = QLabel("")
        tb.addSeparator()
        # segmented view control
        names = {"before": "segmentFirst", "split": "segment", "after": "segment", "both": "segmentLast"}
        for mode in VIEW_MODES:
            b = QToolButton()
            b.setDefaultAction(self.view_actions[mode])
            b.setObjectName(names[mode])
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            tb.addWidget(b)
        tb.addSeparator()
        tb.addAction(self.a_garment)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        tb.addAction(self.a_theme)
        self.toolbar = tb

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_new, self.a_open, None, self.a_open_proj, self.a_save, self.a_save_as, None,
                  self.a_export, self.a_export_sep, None, self.a_quit):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Edit")
        m.addAction(self.a_undo)
        m.addAction(self.a_redo)
        m = mb.addMenu("&View")
        for a in self.view_actions.values():
            m.addAction(a)
        m.addAction(self.a_cycle_view)
        m.addSeparator()
        for a in (self.a_fit, self.a_actual, self.a_zoom_in, self.a_zoom_out, None, self.a_garment,
                  self.a_theme):
            m.addSeparator() if a is None else m.addAction(a)
        m.addSeparator()
        m.addAction(self.filters_dock.toggleViewAction())
        m.addAction(self.history_dock.toggleViewAction())
        m = mb.addMenu("Fi&lters")
        for label, cls in ADDABLE:
            m.addAction(f"Add {label}", lambda c=cls: self.add_filter(c))
        m = mb.addMenu("&Printer")
        m.addAction("Printer setup wizard…", self.printer_wizard)
        m.addAction("Load printer profile…", self.load_printer_profile)
        m.addSeparator()
        for prof in get_builtin_profiles().values():
            m.addAction(prof.name, lambda p=prof: self.apply_printer_profile(p))
        m = mb.addMenu("&Help")
        m.addAction("Keyboard shortcuts", self.show_shortcuts)
        m.addAction("About", self.show_about)

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        self.lbl_msg = QLabel("Open an image to start")
        sb.addWidget(self.lbl_msg, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(120)
        self.progress.setVisible(False)
        self.lbl_pixel = QLabel("")
        self.lbl_size = QLabel("")
        self.lbl_zoom = QLabel("")
        self.lbl_time = QLabel("")
        for w in (self.progress, self.lbl_pixel, self.lbl_size, self.lbl_zoom, self.lbl_time):
            sb.addPermanentWidget(w)

    def _apply_icons(self) -> None:
        t = theme_mod.current()
        for a in self.findChildren(QAction):
            name = getattr(a, "_icon_name", None)
            if name:
                a.setIcon(icon(name, t.text, t.muted))
        self.btn_add.setIcon(icon("plus", t.accent_text))
        self.btn_open_big.setIcon(icon("image", t.accent_text))
        self.btn_open_proj.setIcon(icon("open", t.text))
        for c in self.all_canvases():
            c.set_canvas_color(t.canvas)

    # ================================================================== settings
    def _restore_settings(self) -> None:
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        state = self.settings.value("windowState")
        if state is not None:
            self.restoreState(state)
        self.a_garment.setChecked(self.settings.value("garmentBackground", False, type=bool))
        self._toggle_garment_bg(save=False)

    def closeEvent(self, event) -> None:
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        super().closeEvent(event)

    def toggle_theme(self) -> None:
        name = "light" if theme_mod.current().name == "dark" else "dark"
        apply_theme(QApplication.instance(), THEMES[name])
        self.settings.setValue("theme", name)
        self._apply_icons()
        old = self.output_card
        self.output_card = OutputCard(self.model.output, self._on_output_change, collapsed=old.is_collapsed())
        self.cards_layout.replaceWidget(old, self.output_card)
        old.deleteLater()
        self._rebuild_cards()
        self._refresh_history()
        if self.tools.active:
            self.tools.refresh_overlay()

    # ================================================================== model / processing
    def _on_model_event(self, event: str) -> None:
        if event in ("processed_changed", "preview_changed"):
            return
        if event in ("filter_added", "filter_removed", "filter_moved", "cleared", "image_changed",
                     "filter_changed"):
            self._schedule_cards()
        self._process_timer.start()

    def _schedule_cards(self) -> None:
        if not self._cards_pending:
            self._cards_pending = True
            QTimer.singleShot(0, self._rebuild_cards)

    def _mark_dirty(self) -> None:
        self.model._dirty = True
        self._process_timer.start()

    def _process(self) -> None:
        if not self.model.has_image:
            for c in self.all_canvases():
                c.clear()
            self.stack.setCurrentIndex(PAGE_WELCOME)
            self._commit_snapshot()
            return
        self.progress.setVisible(True)
        self.lbl_msg.setText("Processing…")
        QApplication.processEvents()
        t0 = time.perf_counter()
        try:
            self.model._dirty = True
            self.model._reprocess()
        except Exception as e:
            traceback.print_exc()
            self.lbl_msg.setText(f"Filter error: {e}")
            self.progress.setVisible(False)
            return
        dt = time.perf_counter() - t0
        first = self.stack.currentIndex() == PAGE_WELCOME
        self._push_images()
        if first:
            self._show_view_page()
            QTimer.singleShot(0, lambda: self._view().fit())
        self.progress.setVisible(False)
        self.lbl_time.setText(f"{dt * 1000:.0f} ms")
        self._commit_snapshot()
        if self.tools.active and self.tools.selection:
            self.tools.refresh_overlay()
        self._update_status()

    def _commit_snapshot(self) -> None:
        if self._snapshot_pending:
            self._snapshot_pending = False
            self.model.filter_chain._save_state()  # one undo step per burst of edits
        self._refresh_history()

    def _refresh_history(self) -> None:
        chain = self.model.filter_chain
        self.history.refresh(chain._history, chain._history_index)
        self.a_undo.setEnabled(chain.can_undo())
        self.a_redo.setEnabled(chain.can_redo())

    def _update_status(self, message: str = "") -> None:
        if message:
            self.lbl_msg.setText(message)
        elif self.model.has_image:
            name = Path(self.current_file).name if self.current_file else "image"
            n = len(self.model.filter_chain.get_all_filters())
            self.lbl_msg.setText(f"{name}  ·  {n} filter{'s' if n != 1 else ''}")
        if self.model.original is not None:
            h, w = self.model.original.shape[:2]
            self.lbl_size.setText(f"{w} × {h}")
        title = "ImpresionRip"
        if self.current_file:
            title = f"{Path(self.current_file).name} — {title}"
        if self.printer_profile:
            title += f"  [{self.printer_profile.name}]"
        self.setWindowTitle(title)

    # ================================================================== cards
    def _rebuild_cards(self) -> None:
        self._cards_pending = False
        for c in self.cards:
            self._collapsed[id(c.filter)] = c.is_collapsed()
            self.cards_layout.removeWidget(c)
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        filters = self.model.filter_chain.get_all_filters()
        insert_at = 1  # after the output card
        for i, f in enumerate(filters):
            card = create_card(f, i, self, collapsed=self._collapsed.get(id(f), False))
            self.cards_layout.insertWidget(insert_at + i, card)
            self.cards.append(card)
        if not filters:
            if not hasattr(self, "_empty_hint") or self._empty_hint is None:
                self._empty_hint = muted("No filters yet — click “Add filter”.")
                self.cards_layout.insertWidget(1, self._empty_hint)
        elif getattr(self, "_empty_hint", None) is not None:
            self._empty_hint.setParent(None)
            self._empty_hint.deleteLater()
            self._empty_hint = None
        self._update_status()

    def _set_all_collapsed(self, collapsed: bool) -> None:
        for c in self.cards + [self.output_card]:
            c.set_collapsed(collapsed)

    def _card(self, index: int) -> Optional[FilterCard]:
        return self.cards[index] if 0 <= index < len(self.cards) else None

    # ---- host interface used by the cards --------------------------------------
    def filter_count(self) -> int:
        return len(self.model.filter_chain.get_all_filters())

    def on_param_change(self, index: int, name: Optional[str], value: Any) -> None:
        if name is None:
            self._mark_dirty()
        else:
            self.model.update_filter_param(index, name, value)
        self._snapshot_pending = True

    def on_enable_change(self, index: int, enabled: bool) -> None:
        self.model.set_filter_enabled(index, enabled)
        self._snapshot_pending = True

    def on_remove(self, index: int) -> None:
        self.stop_picking()
        self.exit_edit()
        f = self.model.filter_chain.get_filter(index)
        self.model.remove_filter(index)
        self._update_status(f"Removed {f.DISPLAY_NAME if f else 'filter'} — Ctrl+Z to undo")

    def on_move(self, index: int, delta: int) -> None:
        target = index + delta
        if 0 <= target < self.filter_count():
            self.stop_picking()
            self.exit_edit()
            self.model.move_filter(index, target)

    def view_actual_size(self) -> None:
        self._view().actual_size()

    # ---- views ------------------------------------------------------------------
    def all_canvases(self) -> List[ImageCanvas]:
        return [self.canvas] + self.compare.canvases

    def _view(self):
        """The visible view (single canvas or the two-pane compare view)."""
        return self.compare if self.view_mode == "both" else self.canvas

    def _push_images(self) -> None:
        if self.model.original is None:
            return
        processed = self.model.processed if not self.model._dirty else None
        self._view().set_images(self.model.original, processed if processed is not None
                                else self.model.original)

    def _show_view_page(self) -> None:
        if self.model.has_image:
            self.stack.setCurrentIndex(PAGE_BOTH if self.view_mode == "both" else PAGE_SINGLE)

    def _on_output_change(self, field: str, value: Any) -> None:
        setattr(self.model.output, field, value)
        if field == "garment_color" and self.a_garment.isChecked():
            for c in self.all_canvases():
                c.set_background(self.model.output.garment_color)
        self._mark_dirty()

    # ---- edit tools (Edit filter) -----------------------------------------------
    def set_edit_tool(self, index: int, tool: Optional[str]) -> None:
        f = self.model.filter_chain.get_filter(index)
        if not isinstance(f, EditFilter) or not self.model.has_image:
            self._update_status("Open an image first.")
            return
        self.stop_picking()
        old = self.edit_index
        if old != index:
            self.tools.deselect()
        self.edit_index = index
        self.tools.set_tool(tool or "hand")
        for i in {old, index}:
            if self._card(i):
                self._card(i).rebuild_later()
        self._view_focus()

    def exit_edit(self) -> None:
        if self.edit_index < 0 and not self.tools.active:
            return
        idx = self.edit_index
        self.edit_index = -1
        self.tools.set_tool(None)
        self.tools.deselect()
        if self._card(idx):
            self._card(idx).rebuild_later()

    def _view_focus(self) -> None:
        (self.compare.right.canvas if self.view_mode == "both" else self.canvas).setFocus()

    def edit_input_image(self):
        """The image as it enters the active Edit filter (after the filters above it)."""
        if self.model.original is None or self.edit_index < 0:
            return self.model.original
        import json as _json
        before = self.model.filter_chain.get_all_filters()[:self.edit_index]
        key = (id(self.model.original), _json.dumps([f.serialize() for f in before], sort_keys=True,
                                                     default=str))
        if self._edit_input_cache[0] != key:
            img = self.model.original.copy()
            for f in before:
                if f.enabled:
                    img = f.process(img)
            self._edit_input_cache = (key, img)
        return self._edit_input_cache[1]

    def commit_edit_op(self, op) -> None:
        f = self.model.filter_chain.get_filter(self.edit_index)
        if not isinstance(f, EditFilter):
            return
        f.add_op(op)
        if self._card(self.edit_index):
            self._card(self.edit_index).rebuild_later()
        self.on_param_change(self.edit_index, None, None)
        from impresionrip.core.filters.edit import OP_LABELS
        self._update_status(f"{OP_LABELS.get(op.get('op'), 'Edit')} — Ctrl+Z to undo")

    def tool_status(self, message: str) -> None:
        self._update_status(message)

    def _escape(self) -> None:
        if self.pick_index >= 0:
            self.stop_picking()
        elif self.tools.active and self.tools.has_selection():
            self.tools.deselect()
        elif self.tools.active and self.tools.tool != "hand":
            self.set_edit_tool(self.edit_index, "hand")

    # ---- color picking ---------------------------------------------------------
    def is_picking(self, index: int) -> bool:
        return self.pick_index == index

    def toggle_picking(self, index: int) -> None:
        if self.pick_index == index:
            self.stop_picking()
            return
        if not self.model.has_image:
            self._update_status("Open an image first, then pick colors.")
            card = self._card(index)
            if card:
                card.rebuild_later()
            return
        self.exit_edit()
        old = self.pick_index
        self.pick_index = index
        for c in self.all_canvases():
            c.picking = True
        (self.compare.right.canvas if self.view_mode == "both" else self.canvas).setFocus()
        for i in (old, index):
            if self._card(i):
                self._card(i).rebuild_later()
        self._update_status("Picking — click colors on the image (right-click / Esc to stop)")

    def stop_picking(self) -> None:
        if self.pick_index < 0:
            return
        idx = self.pick_index
        self.pick_index = -1
        for c in self.all_canvases():
            c.picking = False
        if self._card(idx):
            self._card(idx).rebuild_later()
        self._update_status("Stopped picking")

    def _on_canvas_click(self, x: int, y: int) -> None:
        card = self._card(self.pick_index)
        if not isinstance(card, TransparencyCard) or self.model.original is None:
            self.stop_picking()
            return
        orig = self.model.original
        h, w = orig.shape[:2]
        color = sample_color(orig, x, y, radius=max(1, w // 1500))
        card.add_color(color, seed=((x + 0.5) / w, (y + 0.5) / h))
        r, g, b = color
        self._update_status(f"Removing #{int(r*255):02X}{int(g*255):02X}{int(b*255):02X} — "
                            f"click more colors, right-click / Esc to stop")

    def auto_background(self, index: int) -> None:
        card = self._card(index)
        if not isinstance(card, TransparencyCard) or self.model.original is None:
            self._update_status("Open an image first.")
            return
        color = detect_background_color(self.model.original)
        card.filter.set_param("contiguous", True)
        card.filter.add_target(color, 0.12, 0.0)
        card.rebuild_later()
        self.on_param_change(index, None, None)

    def _on_hover(self, x: int, y: int, rgba) -> None:
        r, g, b, a = rgba
        self.lbl_pixel.setText(f"x {x}  y {y}   #{int(r*255):02X}{int(g*255):02X}{int(b*255):02X}  α {a:.2f}")

    # ================================================================== view
    def set_view_mode(self, mode: str) -> None:
        if mode not in VIEW_MODES:
            return
        was_both = self.view_mode == "both"
        zoom = (self.compare.left.canvas if was_both else self.canvas).zoom
        self.view_mode = mode
        if mode != "both":
            self.canvas.set_mode(mode)
        if self.model.has_image:
            self._push_images()
            self._show_view_page()
            # carry zoom/position over between the single and two-pane views
            target = self.compare.left.canvas if mode == "both" else self.canvas
            source = self.canvas if mode == "both" else self.compare.left.canvas
            if was_both != (mode == "both") and source.has_image:
                target.sync_view_from(source)
        self.view_actions[mode].setChecked(True)

    def _cycle_view(self) -> None:
        i = VIEW_MODES.index(self.view_mode)
        self.set_view_mode(VIEW_MODES[(i + 1) % len(VIEW_MODES)])

    def _toggle_garment_bg(self, save: bool = True) -> None:
        on = self.a_garment.isChecked()
        for c in self.all_canvases():
            c.set_background(self.model.output.garment_color if on else None)
        if save:
            self.settings.setValue("garmentBackground", on)

    # ================================================================== filters
    def add_filter(self, cls) -> None:
        self.stop_picking()
        self.model.add_filter(cls())
        self._update_status(f"Added {cls.DISPLAY_NAME}")
        QTimer.singleShot(50, lambda: self.scroll.ensureWidgetVisible(self.cards[-1]) if self.cards else None)

    def undo(self) -> None:
        self.stop_picking()
        self.exit_edit()
        self._snapshot_pending = False
        if self.model.filter_chain.undo():
            self._after_history_jump("Undo")

    def redo(self) -> None:
        self.stop_picking()
        self.exit_edit()
        self._snapshot_pending = False
        if self.model.filter_chain.redo():
            self._after_history_jump("Redo")

    def jump_to_history(self, index: int) -> None:
        chain = self.model.filter_chain
        if not 0 <= index < len(chain._history) or index == chain._history_index:
            return
        self.stop_picking()
        self._snapshot_pending = False
        chain._history_index = index
        self.exit_edit()
        chain._filters = [chain._deserialize_filter(d) for d in chain._history[index]]
        self._after_history_jump(f"Went back to step {index + 1}")

    def _after_history_jump(self, msg: str) -> None:
        self._schedule_cards()
        self._mark_dirty()
        self._refresh_history()
        self._update_status(msg)

    # ================================================================== files
    def _dir(self) -> str:
        return self.settings.value("lastDir", os.path.expanduser("~"))

    def _remember_dir(self, path: str) -> None:
        self.settings.setValue("lastDir", str(Path(path).parent))

    def new_image(self) -> None:
        self.stop_picking()
        self.exit_edit()
        self.model.clear()
        self.current_file = None
        self.project_path = None
        self._schedule_cards()
        self._mark_dirty()
        self._update_status("New — open an image to start")

    def load_image(self, path: str) -> bool:
        self.stop_picking()
        self.exit_edit()
        if self.model.load_from_file(path):
            self.current_file = path
            self._show_view_page()
            self._update_status(f"Loaded {Path(path).name}")
            return True
        QMessageBox.warning(self, "Open image", f"Could not open:\n{path}")
        return False

    def open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open image", self._dir(), IMAGE_FILTER)
        if path:
            self._remember_dir(path)
            self.load_image(path)

    def open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open project", self._dir(), PROJECT_FILTER)
        if not path:
            return
        self._remember_dir(path)
        project = Project.load(path)
        self.exit_edit()
        if project and project.apply_to_model(self.model):
            self.project_path = path
            self.current_file = project.image_name or path
            self.output_card.sync(self.model.output)
            self._schedule_cards()
            self._mark_dirty()
            self._update_status(f"Opened project {Path(path).name}")
        else:
            QMessageBox.warning(self, "Open project", f"Could not open project:\n{path}")

    def _write_project(self, path: str) -> None:
        if not path.lower().endswith(".irip"):
            path += ".irip"
        name = Path(self.current_file).name if self.current_file else Path(path).stem
        if Project.from_model(self.model, name).save(path):
            self.project_path = path
            self._update_status(f"Saved {Path(path).name}")
        else:
            QMessageBox.warning(self, "Save project", "Saving failed.")

    def save_project(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to save — open an image first")
        elif self.project_path:
            self._write_project(self.project_path)
        else:
            self.save_project_as()

    def save_project_as(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to save — open an image first")
            return
        default = str(Path(self._dir()) / ((Path(self.current_file).stem if self.current_file else "project") + ".irip"))
        path, _ = QFileDialog.getSaveFileName(self, "Save project", default, PROJECT_FILTER)
        if path:
            self._remember_dir(path)
            self._write_project(path)

    def export_png(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to export — open an image first")
            return
        stem = Path(self.current_file).stem if self.current_file else "output"
        default = str(Path(self._dir()) / f"{stem}_print.png")
        path, _ = QFileDialog.getSaveFileName(self, "Export PNG", default, "PNG image (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        self._remember_dir(path)
        if export_png(self.model.get_processed_for_export(), path):
            self._update_status(f"Exported {Path(path).name}")
        else:
            QMessageBox.warning(self, "Export PNG", "Export failed.")

    def export_separations(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to export — open an image first")
            return
        folder = QFileDialog.getExistingDirectory(self, "Folder for separations", self._dir())
        if not folder:
            return
        stem = Path(self.current_file).stem if self.current_file else "output"
        ok = export_separations(self.model.get_processed_for_export(), str(Path(folder) / stem),
                                ["C", "M", "Y", "K", "W1", "W2", "V"])
        self._update_status(f"Separations saved to {folder}" if ok else "Separation export failed")

    # ================================================================== printer
    def printer_wizard(self) -> None:
        wiz = PrinterWizard(self)
        if wiz.exec():
            self.model.add_filter(wiz.make_filter())
            self.apply_printer_profile(wiz.profile)

    def load_printer_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load printer profile", self._dir(), "Printer profile (*.json)")
        if path:
            prof = PrinterProfile.load(path)
            if prof:
                self.apply_printer_profile(prof)
            else:
                QMessageBox.warning(self, "Printer profile", f"Could not read:\n{path}")

    def apply_printer_profile(self, profile) -> None:
        self.printer_profile = profile
        self._update_status(f"Printer: {profile.name}")

    # ================================================================== help
    def show_shortcuts(self) -> None:
        rows = [("Ctrl+O", "Open image"), ("Ctrl+Shift+O", "Open project"), ("Ctrl+S", "Save project"),
                ("Ctrl+E", "Export PNG"), ("Ctrl+Z / Ctrl+Y", "Undo / Redo"), ("Ctrl+0 / Ctrl+1", "Fit / 100%"),
                ("Ctrl + / Ctrl −", "Zoom in / out"), ("Mouse wheel", "Zoom at cursor"),
                ("Drag (left/middle)", "Pan"), ("Drag the divider", "Move before | after split"),
                ("B / S / A", "Before / Split / After"), ("V", "Cycle view"), ("G", "Preview on garment color"),
                ("Esc / right-click", "Stop picking colors"), ("Ctrl+Shift+T", "Dark / light theme")]
        html = "<table cellpadding=4>" + "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in rows) + "</table>"
        QMessageBox.information(self, "Keyboard shortcuts", html)

    def show_about(self) -> None:
        QMessageBox.about(self, "About ImpresionRip",
                          "<h3>ImpresionRip</h3><p>Fabric printing image processor for DTF / UV-DTF.</p>"
                          "<p>Experimental modern interface (Qt).</p>")
