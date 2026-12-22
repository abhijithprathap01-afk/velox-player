"""Application entry point for VeloxPlayer."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from velox_player.ui.main_window import MainWindow
from velox_player.ui.theme import DARK_STYLESHEET


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("VeloxPlayer")
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
