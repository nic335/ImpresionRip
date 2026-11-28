"""Printer setup wizard (Qt)."""

from __future__ import annotations
from PySide6.QtWidgets import (QWizard, QWizardPage, QVBoxLayout, QRadioButton, QButtonGroup, QLabel,
                               QComboBox, QFrame)

from impresionrip.core import get_builtin_profiles, VF13_PRO_PANDA
from impresionrip.core.filters import WhiteInkFilter
from impresionrip.qt_ui.widgets import SliderRow, labeled, muted


class PrinterWizard(QWizard):
    """Pick printer, white ink and resolution; Finish adds a White Ink filter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Printer Setup")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setMinimumSize(620, 480)
        self.profiles = list(get_builtin_profiles().values())
        self.profile = VF13_PRO_PANDA
        self.resolution = self.profile.resolutions[0]
        self.white = {}
        self._load_white()

        # 1. printer
        p1 = QWizardPage()
        p1.setTitle("Printer")
        p1.setSubTitle("Which printer are you preparing files for?")
        v = QVBoxLayout(p1)
        self._printer_group = QButtonGroup(self)
        for i, prof in enumerate(self.profiles):
            rb = QRadioButton(f"{prof.name}  —  {prof.print_width_mm:.0f} mm wide")
            rb.setChecked(prof.name == self.profile.name)
            self._printer_group.addButton(rb, i)
            v.addWidget(rb)
        self._printer_group.idClicked.connect(self._on_printer)
        self._notes = muted(self.profile.notes)
        v.addWidget(self._notes)
        v.addStretch(1)
        self.addPage(p1)

        # 2. white ink
        self.p2 = QWizardPage()
        self.p2.setTitle("White ink underbase")
        self.p2.setSubTitle("Choke pulls white inside the edge, spread pushes it outside.")
        self._white_layout = QVBoxLayout(self.p2)
        self.addPage(self.p2)

        # 3. resolution
        self.p3 = QWizardPage()
        self.p3.setTitle("Resolution")
        self.p3.setSubTitle("Quality vs speed.")
        self._res_layout = QVBoxLayout(self.p3)
        self.addPage(self.p3)

        # 4. review
        self.p4 = QWizardPage()
        self.p4.setTitle("Review")
        self.p4.setSubTitle("Finish adds a White Ink filter with these settings.")
        self._review = QLabel()
        self._review.setWordWrap(True)
        QVBoxLayout(self.p4).addWidget(self._review)
        self.addPage(self.p4)

        self.currentIdChanged.connect(self._on_page)

    def _load_white(self) -> None:
        d = self.profile.white_ink_defaults
        self.white = {"w1_mode": d.get("w1_mode", "invaginate"), "w1_choke_mm": float(d.get("w1_choke_mm", 0.2)),
                      "w1_spread_mm": float(d.get("w1_spread_mm", 0.0)), "w2_mode": d.get("w2_mode", "extend"),
                      "w2_choke_mm": float(d.get("w2_choke_mm", 0.0)), "w2_spread_mm": float(d.get("w2_spread_mm", 0.2))}

    def _on_printer(self, i: int) -> None:
        self.profile = self.profiles[i]
        self.resolution = self.profile.resolutions[0] if self.profile.resolutions else self.resolution
        self._load_white()
        self._notes.setText(self.profile.notes)

    @staticmethod
    def _clear(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _on_page(self, page_id: int) -> None:
        page = self.page(page_id)
        if page is self.p2:
            self._clear(self._white_layout)
            for ch, title in (("w1", "W1 (first white channel)"), ("w2", "W2 (second white channel)")):
                box = QFrame(); box.setObjectName("subcard")
                v = QVBoxLayout(box)
                t = QLabel(title); t.setStyleSheet("font-weight:600;")
                v.addWidget(t)
                mode = QComboBox()
                for m in ("invaginate", "extend", "normal"):
                    mode.addItem(m.capitalize(), m)
                mode.setCurrentIndex(max(0, mode.findData(self.white[f"{ch}_mode"])))
                mode.currentIndexChanged.connect(lambda _i, c=ch, w=mode: self.white.__setitem__(f"{c}_mode", w.currentData()))
                v.addWidget(labeled("Mode", mode))
                for key, label in (("choke_mm", "Choke"), ("spread_mm", "Spread")):
                    r = SliderRow(label, 0, 5, self.white[f"{ch}_{key}"], decimals=2, suffix=" mm")
                    r.valueChanged.connect(lambda val, k=f"{ch}_{key}": self.white.__setitem__(k, val))
                    v.addWidget(r)
                self._white_layout.addWidget(box)
            self._white_layout.addStretch(1)
        elif page is self.p3:
            self._clear(self._res_layout)
            group = QButtonGroup(page)
            for i, r in enumerate(self.profile.resolutions):
                rb = QRadioButton(f"{r['name']}  —  {r['dpi_x']}×{r['dpi_y']} DPI, {r['passes']}-pass")
                rb.setChecked(r == self.resolution)
                rb.toggled.connect(lambda on, res=r: on and setattr(self, "resolution", res))
                group.addButton(rb, i)
                self._res_layout.addWidget(rb)
            self._res_layout.addStretch(1)
        elif page is self.p4:
            w, r = self.white, self.resolution
            self._review.setText(
                f"<b>Printer:</b> {self.profile.name}<br>"
                f"<b>Resolution:</b> {r['name']} ({r['dpi_x']}×{r['dpi_y']})<br><br>"
                f"<b>W1:</b> {w['w1_mode']} · choke {w['w1_choke_mm']:.2f} mm · spread {w['w1_spread_mm']:.2f} mm<br>"
                f"<b>W2:</b> {w['w2_mode']} · choke {w['w2_choke_mm']:.2f} mm · spread {w['w2_spread_mm']:.2f} mm")

    def make_filter(self) -> WhiteInkFilter:
        w = self.white
        return WhiteInkFilter(w1_enabled=True, w1_mode=w["w1_mode"], w1_choke_mm=w["w1_choke_mm"],
                              w1_spread_mm=w["w1_spread_mm"], w2_enabled=True, w2_mode=w["w2_mode"],
                              w2_choke_mm=w["w2_choke_mm"], w2_spread_mm=w["w2_spread_mm"])
