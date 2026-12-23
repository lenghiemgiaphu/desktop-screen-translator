"""Makes the project root importable when pytest is started from anywhere."""
import pytest
import sys
import os



try:
    from PyQt5.QtWidgets import QApplication
    _GLOBAL_QAPP = QApplication.instance() or QApplication(sys.argv[:1])
except Exception:
    _GLOBAL_QAPP = None


@pytest.fixture(scope="session")
def qapp():
    if _GLOBAL_QAPP is not None:
        return _GLOBAL_QAPP
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication(sys.argv[:1])


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
