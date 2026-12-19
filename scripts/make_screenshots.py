#!/usr/bin/env python3
"""Render REAL offscreen screenshots of the app's own widgets into assets/generated/ (no mock-ups, no image editing).

    python scripts/make_screenshots.py            # all shots
    python scripts/make_screenshots.py --list
    python scripts/make_screenshots.py --only overlay-academic_light glossary-manager

Every picture is ``QWidget.grab()`` of the real class (``MultiLineOverlay``, ``GlossaryManagerWindow``, ``StudyWindow``) built
with the same services as the application, on Qt's ``offscreen`` platform, with the shipped glossaries and starter packs.
The glossary manager and the study window show the shipped database (a temporary copy). What is
synthetic is the INPUT, never the widget: the overlay shows lines taken from the shipped glossaries (nothing is OCR'd, no online
engine is called) and the study window reads the shipped database, not a real user's study history. The files in ``assets/`` that the README shows are
the owner's captures on Windows and are NOT overwritten: generated pictures go to ``assets/generated/`` together with a
``MANIFEST.json`` (Qt version, platform, date) so nobody can mistake them for Windows captures. Offscreen Qt draws without the
desktop compositor: no DWM shadow, rounded-window effects or system fonts beyond those Qt finds.

A shot that cannot be rendered is reported and the exit code is 1; no partial or placeholder image is ever written.
Needs PyQt5. UNVERIFIED where it was written: it could not be run there (no Qt); run it on the Windows machine.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional, Sequence

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "assets" / "generated"
THEMES = ("academic_light", "studio_dark", "midnight_glass", "sepia_paper")
OVERLAY_LINES = ["Clear Browsing Data", "Cookies and Site Data", "Site Settings", "On Startup"]
SHOTS = [f"overlay-{t}" for t in THEMES] + ["glossary-manager", "study-mode"]


def qt_available() -> bool:
    try:
        import PyQt5.QtWidgets  # noqa: F401
        return True
    except ImportError:
        return False


def provide_windows_fonts() -> None:
    """Qt's offscreen plugin ignores the OS font engine: on Windows hand it the UI fonts (same as tests/ui/conftest.py)."""
    if os.environ.get("QT_QPA_FONTDIR") or sys.platform != "win32":
        return
    import atexit
    target = tempfile.mkdtemp(prefix="qt-offscreen-fonts-")
    atexit.register(shutil.rmtree, target, True)
    os.environ["QT_QPA_FONTDIR"] = target
    source = os.path.join(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows", "Fonts")
    for name in ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "seguisb.ttf", "SegUIVar.ttf", "seguisym.ttf", "msyh.ttc",
                 "msyhbd.ttc", "malgun.ttf", "YuGothR.ttc", "meiryo.ttc", "arial.ttf", "arialbd.ttf", "consola.ttf"):
        try:
            shutil.copy2(os.path.join(source, name), target)
        except OSError:
            pass


class _SyncPool:
    def start(self, job):
        job.run()


class _NoOcr:
    def recognize(self, _image):
        return SimpleNamespace(texts=[], mean_conf=0.0)


class Workspace:
    """The application's own objects, backed by a temporary folder (the real user data is never touched)."""

    def __init__(self, theme: str):
        from config import Config
        from core import demo
        from core.glossary import KIND_DATABASE, KIND_GLOSSARY, Glossary
        from core.history import HistoryStore
        from ui.services import AppServices
        self.tmp = tempfile.TemporaryDirectory(prefix="shots-")
        d = Path(self.tmp.name)
        self.config = Config(d / "config.json")
        self.config.update(theme=theme, last_target_lang="Vietnamese")
        shutil.copyfile(ROOT / "database.json", d / "database.json")
        self.database = Glossary(d / "database.json", kind=KIND_DATABASE)
        self.glossary = Glossary(d / "glossary.json", kind=KIND_GLOSSARY)
        translator = demo.build_translator()                         # shipped database + starter packs, online backend refuses
        translator.glossaries.insert(0, self.glossary)
        self.services = AppServices(self.config, self.glossary, translator, _NoOcr(), HistoryStore(d / "history.json", 100),
                                    _SyncPool(), telemetry=None, speech=None, database=self.database)
        self.data_dir = d

    def close(self):
        self.tmp.cleanup()


def _settle(app, widget, width: int, height: int) -> None:
    widget.resize(width, height)
    widget.show()
    for _ in range(3):
        app.processEvents()


def shoot_overlay(app, theme: str):
    from core.context_detector import AppContext
    from ui.overlay import MultiLineOverlay
    ws = Workspace(theme)
    ctx = AppContext("chrome.exe", "Settings - Google Chrome", "browser", "Chrome (Browser)")
    overlay = MultiLineOverlay(ws.services, texts=list(OVERLAY_LINES), context=ctx)
    _settle(app, overlay, 460, 560)
    return ws, overlay


def shoot_glossary(app):
    from ui.glossary_dialog import GlossaryManagerWindow
    ws = Workspace("academic_light")
    win = GlossaryManagerWindow(ws.database, ws.config, None, mode="database", database=ws.database, speech=None,
                                bundled_path=ws.data_dir / "database.json")
    _settle(app, win, 900, 600)
    return ws, win


def shoot_study(app):
    from ui.study_window import StudyWindow
    ws = Workspace("academic_light")
    win = StudyWindow(ws.database, ws.config, speech=None, data_dir=ws.data_dir)
    _settle(app, win, 520, 520)
    return ws, win


def builders() -> Dict[str, Callable]:
    out: Dict[str, Callable] = {f"overlay-{t}": (lambda app, t=t: shoot_overlay(app, t)) for t in THEMES}
    out["glossary-manager"] = shoot_glossary
    out["study-mode"] = shoot_study
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", nargs="+", choices=SHOTS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.list:
        print("\n".join(SHOTS))
        return 0
    if not qt_available():
        print("PyQt5 is not installed: no screenshot was rendered (install it with: pip install PyQt5)", file=sys.stderr)
        return 2
    provide_windows_fonts()
    from PyQt5.QtCore import QT_VERSION_STR
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    args.out.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, object]] = []
    failed = 0
    table = builders()
    for name in (args.only or SHOTS):
        ws = widget = None
        try:
            ws, widget = table[name](app)
            image = widget.grab()
            if image.isNull() or image.width() < 100 or image.height() < 100:
                raise RuntimeError(f"rendered an empty image ({image.width()}x{image.height()})")
            target = args.out / f"{name}.png"
            if not image.save(str(target), "PNG"):
                raise RuntimeError("QPixmap.save failed")
            manifest.append({"file": target.name, "widget": type(widget).__name__, "width": image.width(), "height": image.height()})
            print(f"ok   {name}  {image.width()}x{image.height()}")
        except Exception as exc:  # noqa: BLE001 - report, never write a placeholder
            failed += 1
            print(f"FAIL {name}: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        finally:
            if widget is not None:
                widget.close()
                widget.deleteLater()
            if ws is not None:
                ws.close()
    if manifest:
        (args.out / "MANIFEST.json").write_text(json.dumps({
            "rendered_by": "scripts/make_screenshots.py", "date": date.today().isoformat(), "qt": QT_VERSION_STR,
            "qpa_platform": os.environ.get("QT_QPA_PLATFORM"), "os": platform.platform(), "python": platform.python_version(),
            "note": "offscreen renders of the real widgets with demo input; NOT Windows desktop captures",
            "shots": manifest}, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
