"""Entry point for the Qt interface:  python -m impresionrip.qt_ui [image]"""

from __future__ import annotations
import sys
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from impresionrip.qt_ui.theme import THEMES, apply_theme


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("ImpresionRip")
    app.setOrganizationName("ImpresionRip")
    name = QSettings("ImpresionRip", "ImpresionRip-Qt").value("theme", "dark")
    apply_theme(app, THEMES.get(name, THEMES["dark"]))

    from impresionrip.qt_ui.main_window import MainWindow
    win = MainWindow()
    win.show()
    if len(argv) > 1:
        win.load_image(argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
