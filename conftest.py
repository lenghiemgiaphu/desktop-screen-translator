"""Makes the project root importable when pytest is started from anywhere."""
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Mặc định chạy Qt headless khi test; vẫn cho phép override bằng QT_QPA_PLATFORM=windows.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_GLOBAL_QAPP = None

@pytest.fixture(scope="session")
def qapp():
    global _GLOBAL_QAPP
    if _GLOBAL_QAPP is None:
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QApplication

        if QApplication.instance() is None and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
            QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
            if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
                QApplication.setHighDpiScaleFactorRoundingPolicy(
                    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
                )
        _GLOBAL_QAPP = QApplication.instance() or QApplication(sys.argv[:1])
    return _GLOBAL_QAPP