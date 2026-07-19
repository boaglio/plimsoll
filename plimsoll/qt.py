"""Qt binding shim.

Prefers PySide6 (Qt6 — matches Plasma 6 theming) and falls back to PyQt5, which
ships by default on most KDE installs. Every name used by the app is verified to
exist with identical spelling in both bindings, including the scoped enums.
"""

BINDING: str

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QPalette
    from PySide6.QtWidgets import (
        QApplication,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QMainWindow,
        QProgressBar,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    BINDING = "PySide6"
except ImportError:  # pragma: no cover - depends on the host's Qt packages
    try:
        from PyQt5.QtCore import Qt
        from PyQt5.QtGui import QColor, QFont, QPalette
        from PyQt5.QtWidgets import (
            QApplication,
            QFrame,
            QGridLayout,
            QHBoxLayout,
            QHeaderView,
            QLabel,
            QMainWindow,
            QProgressBar,
            QPushButton,
            QTableWidget,
            QTableWidgetItem,
            QVBoxLayout,
            QWidget,
        )

        BINDING = "PyQt5"
    except ImportError as exc:
        raise ImportError(
            "No usable Qt binding found. Install one of:\n"
            "  sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtgui\n"
            "  sudo apt install python3-pyqt5"
        ) from exc

__all__ = [
    "BINDING",
    "QApplication",
    "QColor",
    "QFont",
    "QPalette",
    "QFrame",
    "QGridLayout",
    "QHBoxLayout",
    "QHeaderView",
    "QLabel",
    "QMainWindow",
    "QProgressBar",
    "QPushButton",
    "QTableWidget",
    "QTableWidgetItem",
    "QVBoxLayout",
    "QWidget",
    "Qt",
]
