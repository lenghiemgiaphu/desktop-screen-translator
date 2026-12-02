"""Offscreen Qt test layer (pytest + pytest-qt).

* ``QT_QPA_PLATFORM=offscreen`` is set before Qt is imported, so no display is needed.
* When PyQt5 or pytest-qt is not importable every ``test_*.py`` in this folder is skipped at
  collection time, so the Qt-free CI job (and ``python -m unittest``) keeps working.
* Nothing here touches the real user data: every store, config and history lives in ``tmp_path``.
"""
import os
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

collect_ignore_glob = []
try:  # pragma: no cover - depends on the environment
    import PyQt5.QtWidgets  # noqa: F401
    import pytestqt  # noqa: F401
except ImportError:  # pragma: no cover
    collect_ignore_glob = ["test_*.py"]

SEED_DATABASE = {
    "UI_001": {"en": "Settings", "zh": "设置", "pinyin": "shè zhì", "vi": "Cài đặt", "context": "global"},
    "UI_010": {"en": "Extensions", "zh": "扩展程序", "vi": "Tiện ích mở rộng", "context": ["browser", "ide"]},
    "UI_015": {"en": "Branch", "vi": "Nhánh mã nguồn", "context": "ide"},
    "UI_031": {"en": "Open", "vi": "Mở"},                      # legacy entry: no context at all
}


class FakeBackend:
    """Google stand-in: ``VI:<text>`` and a call log."""

    def __init__(self):
        self.calls = []

    def __call__(self, text, source, target):
        self.calls.append((text, source, target))
        return "\n".join("VI:" + line for line in text.split("\n"))


class FakeOcr:
    """OCR stand-in returning fixed lines (``recognize(image)`` -> object with ``texts``)."""

    def __init__(self, texts=("hello world",)):
        self.texts = list(texts)

    def recognize(self, _image):
        return SimpleNamespace(texts=list(self.texts), mean_conf=95.0)


class SyncPool:
    """``QThreadPool`` stand-in that runs the job immediately on the calling (GUI) thread."""

    def start(self, job):
        job.run()


@pytest.fixture
def config(tmp_path):
    from config import Config
    return Config(tmp_path / "config.json")


@pytest.fixture
def database(tmp_path):
    import json
    from core.glossary import KIND_DATABASE, Glossary
    path = tmp_path / "database.json"
    path.write_text(json.dumps(SEED_DATABASE, ensure_ascii=False, indent=2), encoding="utf-8")
    return Glossary(path, kind=KIND_DATABASE)


@pytest.fixture
def glossary(tmp_path):
    from core.glossary import KIND_GLOSSARY, Glossary
    return Glossary(tmp_path / "glossary.json", kind=KIND_GLOSSARY)


@pytest.fixture
def backend():
    return FakeBackend()


@pytest.fixture
def services(config, database, glossary, backend, tmp_path):
    from core.history import HistoryStore
    from core.translator import HybridTranslator
    from ui.services import AppServices
    config.update(last_target_lang="Vietnamese")
    return AppServices(config, glossary, HybridTranslator([glossary, database], backend=backend),
                       FakeOcr(), HistoryStore(tmp_path / "history.json", 100), SyncPool(),
                       telemetry=None, speech=None, database=database)


class FakeZorder:
    """Stands in for ``ui.zorder`` so z-order decisions can be asserted without a real desktop."""
    IS_WINDOWS = False

    def __init__(self):
        self.calls = []
        self.foreground = 1

    def set_topmost(self, widget, on):
        self.calls.append(("topmost", bool(on)))
        return True

    def send_behind_foreground(self, widget):
        self.calls.append(("behind",))
        return "behind"

    def foreground_hwnd(self):
        return self.foreground

    def dwm_flush(self):
        self.calls.append(("dwm_flush",))

    def exclude_from_capture(self, widget, on=True):
        return False


@pytest.fixture
def fake_zorder(monkeypatch):
    import ui.pinnable as pinnable
    fake = FakeZorder()
    monkeypatch.setattr(pinnable, "zorder", fake)
    return fake


class RecordingTelemetry:
    def __init__(self):
        self.events = []

    def emit(self, table, row):
        self.events.append((table, row))


@pytest.fixture
def recording_telemetry(services):
    services.telemetry = RecordingTelemetry()
    return services.telemetry
