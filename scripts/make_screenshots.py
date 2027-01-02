#!/usr/bin/env python3
"""Render REAL offscreen pictures of the app's own widgets into assets/generated/ (no mock-ups, no image editing).

    python scripts/make_screenshots.py            # all shots
    python scripts/make_screenshots.py --list
    python scripts/make_screenshots.py --only overlay-academic_light glossary-manager

Two kinds of picture:

* ``window``: ``QWidget.grab()`` of one real window, built with the same services as the application.
* ``scene``: real windows of the application on top of an INVENTED desktop (``scripts/demo_desktop.py``). The capture bar, the
  selection, Watch mode and the guide run their own code: they grab the drawn screen, Tesseract reads it, and the
  shipped glossaries translate it. ``capture-flow`` is an animation of one such capture; its pauses are chosen for reading and
  say nothing about speed.

What is synthetic is the INPUT: the drawn desktop, the lines and the history. No online engine is called. One line of
``watch-mode`` is answered by the translation memory, which is seeded with one example (``assets/demo/demo.json``).
The labels must not be those of the user study (``study/task_cards.md``): a participant may see these pictures before the session.
``MANIFEST.json`` records the Qt version, the platform and the date, so nobody can mistake the pictures for Windows captures.
Offscreen Qt has no desktop compositor: no title bars, no DWM shadow, and only the fonts that this computer has.

A shot that cannot be rendered is reported and the exit code is 1; no partial or placeholder image is ever written.
Needs PyQt5; the scenes also need Tesseract with ``eng`` and ``vie``.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
OUT = ROOT / "assets" / "generated"
THEMES = ("academic_light", "studio_dark", "midnight_glass", "sepia_paper")
OVERLAY_LINES = ["Clear Browsing Data", "Cookies and Site Data", "Site Settings", "On Startup"]
SCENES = ["mode-bar", "context-editor", "context-spreadsheet", "watch-mode", "guide"]
FLOW = "capture-flow"                                       # the one animation
SHOTS = [FLOW, *SCENES, *(f"overlay-{t}" for t in THEMES), "first-run", "settings-appearance", "settings-engines",
         "settings-vietnamese", "history", "glossary-manager", "domain-packs", "study-mode"]
DESKTOP = (940, 620)
SMALL_DESKTOP = (620, 400)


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

    def __init__(self, theme: str = "academic_light", target: str = "Vietnamese", ocr=None):
        from config import Config
        from core import demo
        from core.glossary import KIND_DATABASE, KIND_GLOSSARY, Glossary
        from core.history import HistoryStore
        from ui.services import AppServices
        self.tmp = tempfile.TemporaryDirectory(prefix="shots-")
        d = Path(self.tmp.name)
        self.config = Config(d / "config.json")
        self.config.update(theme=theme, last_target_lang=target, effects="off")       # no half-finished fade in a picture
        shutil.copyfile(ROOT / "database.json", d / "database.json")
        self.database = Glossary(d / "database.json", kind=KIND_DATABASE)
        self.glossary = Glossary(d / "glossary.json", kind=KIND_GLOSSARY)
        # The shipped database and starter packs, and a memory with the one example of the demo. The online backend refuses.
        translator = demo.build_translator(memory_seed=demo.load_scenes()[1]["memory_seed"])
        translator.glossaries.insert(0, self.glossary)
        self.services = AppServices(self.config, self.glossary, translator, ocr or _NoOcr(), HistoryStore(d / "history.json", 100),
                                    _SyncPool(), telemetry=None, speech=None, database=self.database)
        self.data_dir = d

    def close(self):
        self.tmp.cleanup()


@dataclass
class Shot:
    """A finished picture. ``frames`` (picture, milliseconds) is only used by the animation."""
    workspace: Workspace
    widgets: List[object]
    image: object
    kind: str = "window"
    frames: List[Tuple[object, int]] = field(default_factory=list)

    def close(self) -> None:
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.workspace.close()


# ------------------------------------------------------------------------------------------------ single windows
def window(app, ws: Workspace, widget, width: int = 0, height: int = 0) -> Shot:
    if width:
        widget.resize(width, height)
    widget.show()
    _settle(app)
    return Shot(ws, [widget], widget.grab())


def _settle(app) -> None:
    for _ in range(3):
        app.processEvents()
    if app.focusWidget() is not None:
        app.focusWidget().clearFocus()                           # no text cursor in the picture


def context_of(process: str, title: str):
    from core import web_context
    return web_context.resolve(process, title, "").context


def shoot_overlay(app, theme: str) -> Shot:
    from ui.overlay import MultiLineOverlay
    ws = Workspace(theme)
    return window(app, ws, MultiLineOverlay(ws.services, texts=list(OVERLAY_LINES), context=context_of("chrome.exe", "Settings")))


def shoot_first_run(app) -> Shot:
    from ui.onboarding import OnboardingWizard
    ws = Workspace()
    wizard = OnboardingWizard(ws.config, None, "", [])
    wizard._show_step(1)
    return window(app, ws, wizard, 720, 480)


def shoot_settings(app, page: int, language: str = "en", theme: str = "academic_light") -> Shot:
    from core import i18n
    from ui.settings_dialog import SettingsDialog
    ws = Workspace(theme)
    i18n.set_language(language)                                  # main() sets it back to English before the next shot
    dialog = SettingsDialog(ws.config, ["eng", "vie", "chi_sim"])
    dialog.nav.setCurrentRow(page)
    return window(app, ws, dialog, 900, 600)


def shoot_history(app) -> Shot:
    """Four captures of one invented morning; the translations come from the shipped glossaries."""
    from ui.history_window import HistoryWindow
    ws = Workspace()
    now = datetime.now().replace(hour=9, minute=5)
    captures = [("EXCEL.EXE", "Book1 - Excel", ["Page Break", "Pivot Table", "Merge Cells"]),
                ("Code.exe", "main.py - Visual Studio Code", ["Branch", "Merge Conflict", "Pull Request"]),
                ("chrome.exe", "Settings", ["Privacy and Security", "Reading List"]), ("chrome.exe", "Settings", OVERLAY_LINES)]
    for i, (process, title, lines) in enumerate(captures):
        context = context_of(process, title)
        items = [r.to_history_item() for r in ws.services.translator.translate_texts(lines, "Vietnamese", context)]
        ws.services.history.add("Vietnamese", items, context.label, now + timedelta(minutes=11 * i))
    return window(app, ws, HistoryWindow(ws.services), 900, 560)


def shoot_glossary(app) -> Shot:
    from ui.glossary_dialog import GlossaryManagerWindow
    ws = Workspace()
    return window(app, ws, GlossaryManagerWindow(ws.database, ws.config, None, mode="database", database=ws.database, speech=None,
                                                 bundled_path=ws.data_dir / "database.json"), 980, 600)


def shoot_packs(app) -> Shot:
    from config import APP_VERSION
    from core.packs import PackStore
    from ui.packs_dialog import PacksDialog
    ws = Workspace()
    store = PackStore(ws.data_dir / "packs", APP_VERSION)
    ids = [store.commit(f.read_bytes()).manifest.id for f in sorted((ROOT / "starter_packs").glob("*.cutpack.json"))]
    ws.config.update(pack_order=ids)
    dialog = PacksDialog(store, ws.config, ws.glossary)
    dialog.list.setCurrentRow(0)
    return window(app, ws, dialog, 640, 420)


def shoot_study(app) -> Shot:
    """A Chinese card with its Pinyin at its third review, answer shown. One entry, because the window shuffles its cards."""
    from core.glossary import KIND_DATABASE, Glossary
    from ui.study_window import StudyWindow
    ws = Workspace(target="Chinese (Simplified)")
    card = next(e for e in json.loads((ROOT / "database.json").read_text(encoding="utf-8")).values() if e.get("en") == "Bookmarks and lists")
    card = {**card, "due": date.today().isoformat(), "interval": 6, "ease": 2.5, "reps": 2}          # two earlier reviews, invented
    win = StudyWindow(Glossary(data={"UI_001": card}, kind=KIND_DATABASE), ws.config, speech=SimpleNamespace(available=True), data_dir=ws.data_dir)
    win.reveal()
    return window(app, ws, win, 640, 520)


# ------------------------------------------------------------------------------------------------ scenes
def browser(rows: Sequence[str] = tuple(OVERLAY_LINES), heading: str = "Privacy and security"):
    from demo_desktop import Program
    return Program("Browser settings", heading, rows, ("Accounts", heading, "Appearance", "Downloads"), current=1)


class Stage:
    """A drawn desktop, a workspace that reads it with Tesseract, and what the controllers of the application ask of their owner."""

    def __init__(self, program, process: str, title: str, size: Tuple[int, int] = DESKTOP, theme: str = "academic_light"):
        import config
        from core.ocr_engine import OcrEngine
        from demo_desktop import DemoScreen
        from PyQt5.QtGui import QGuiApplication
        tesseract = config.find_tesseract()
        if not tesseract:
            raise RuntimeError("Tesseract is not installed: a scene shows what it reads")
        self.program, self.context = program, context_of(process, title)
        self.screen = DemoScreen(program, *size, QGuiApplication.primaryScreen().devicePixelRatio())
        self.ocr = OcrEngine(lang="eng+vie", tesseract_cmd=tesseract)
        self.ws = Workspace(theme, ocr=self.ocr)
        self.area = program.labels_area()
        self.controller_owner = SimpleNamespace(
            config=self.ws.config, pool=_SyncPool(), ocr_for=lambda _c: self.ocr, profile_for=lambda _c: {},
            detect_context=lambda _h=0: self.context, ctl=SimpleNamespace(services=self.ws.services, overlay=None, notify=print))

    def __enter__(self) -> "Stage":
        """The capture code sees the drawn screen instead of the monitors of this computer."""
        self._patches = [mock.patch(f"ui.{name}.QGuiApplication", self.screen) for name in ("snipper", "overlay", "watch", "guide")]
        self._patches += [mock.patch(f"ui.{name}.windows_in", lambda _area, _detect: [self.context]) for name in ("watch", "guide")]
        for patch in self._patches:
            patch.start()
        return self

    def __exit__(self, *_exc) -> None:
        for patch in self._patches:
            patch.stop()

    def snipper(self):
        from ui.snipper import SnippingWidget
        snipper = SnippingWidget(self.ws.config)
        snipper.start(self.context)
        return snipper

    def popup(self):
        from ui.overlay import MultiLineOverlay
        from ui.snipper import capture_rect, qimage_to_pil
        popup = MultiLineOverlay(self.ws.services, rect=self.area, image=qimage_to_pil(capture_rect(self.area)), context=self.context)
        popup.show()
        return popup

    def shot(self, app, widgets: Sequence, hidden: Sequence = ()) -> Shot:
        _settle(app)
        return Shot(self.ws, [*widgets, *hidden], self.screen.with_windows(widgets), "scene")


def _wait(app, ready: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 30
    while not ready():
        if time.monotonic() > deadline:
            raise RuntimeError(f"{what} did not finish")
        app.processEvents()
        time.sleep(0.01)


def shoot_bar(app) -> Shot:
    with Stage(browser(), "chrome.exe", "Settings") as stage:
        return stage.shot(app, [stage.snipper()])


def shoot_context(app, process: str, title: str, heading: str, rows: Sequence[str], dark: bool) -> Shot:
    from demo_desktop import Program
    from PyQt5.QtCore import QRect
    program = Program(title, heading, rows, dark=dark, window=QRect(24, 24, 330, 352))
    with Stage(program, process, title, SMALL_DESKTOP) as stage:
        return stage.shot(app, [stage.popup()])


def shoot_watch(app) -> Shot:
    from demo_desktop import Program
    from ui.watch import WatchController
    program = Program("Code editor", "Source control", ("Pull Request", "9 files changed"), ("Explorer", "Source Control", "Extensions"),
                      current=1, dark=True)
    with Stage(program, "Code.exe", "main.py - Visual Studio Code", theme="studio_dark") as stage:
        watch = WatchController(stage.controller_owner)
        watch.start(stage.area)
        watch._context = stage.context                           # what the application learns from the windows in the area, on Windows only
        _wait(app, lambda: bool(watch.card.text.text()), "watch mode")
        watch._timer.stop()
        return stage.shot(app, [watch.corners, watch.card])


def shoot_guide(app) -> Shot:
    """An English instruction, a program in Vietnamese: the guide translates the label and frames it on the screen."""
    from core import guide as rules
    from ui.guide import GuideController
    program = browser(("Xóa dữ liệu duyệt web", "Cài đặt trang web", "Khi khởi động", "Trình duyệt mặc định"), "Quyền riêng tư")
    program.title, program.sidebar = "Cài đặt trình duyệt", ("Tài khoản", "Quyền riêng tư", "Hiển thị", "Tải xuống")
    with Stage(program, "chrome.exe", "Settings") as stage:
        guide = GuideController(stage.controller_owner)
        guide._chosen = rules.parse_steps("1. Open the settings\n2. Click \"Site Settings\"\n3. Click \"On Startup\""), "Vietnamese"
        guide.start(program.window)
        guide.go(1)
        _wait(app, lambda: guide.frames.isVisible(), "the guide")
        return stage.shot(app, [guide.frames, guide.card])


def shoot_flow(app) -> Shot:
    """One capture from the hotkey to the result: the real selector gets real mouse events."""
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    with Stage(browser(), "chrome.exe", "Settings") as stage:
        frames = [(stage.screen.with_windows([]), 900)]
        snipper = stage.snipper()
        frames.append((stage.screen.with_windows([snipper]), 1800))
        start, end = stage.area.topLeft(), stage.area.bottomRight()
        QTest.mousePress(snipper, Qt.LeftButton, pos=start)
        for step in range(1, 9):
            snipper._end = start + QPoint((end.x() - start.x()) * step // 8, (end.y() - start.y()) * step // 8)
            frames.append((stage.screen.with_windows([snipper]), 700 if step == 8 else 90))
        captured = []
        snipper.captured.connect(lambda _image, rect, _context: captured.append(rect))
        QTest.mouseRelease(snipper, Qt.LeftButton, pos=end)
        if not captured:
            raise RuntimeError("the selection was not captured")
        stage.area = captured[0]
        shot = stage.shot(app, [stage.popup()], hidden=[snipper])
        shot.frames = [*frames, (shot.image, 4500)]
        return shot


def save_animation(shot: Shot, target: Path) -> Tuple[int, int]:
    from PIL import Image
    from ui.snipper import qimage_to_pil
    pictures = []
    for pixmap, _ms in shot.frames:
        picture = qimage_to_pil(pixmap.toImage())
        pictures.append(picture.resize(DESKTOP, Image.LANCZOS))
    pictures[0].save(target, save_all=True, append_images=pictures[1:], duration=[ms for _pixmap, ms in shot.frames], loop=0)
    return pictures[0].size


# ------------------------------------------------------------------------------------------------ command line
def builders() -> Dict[str, Callable[..., Shot]]:
    out: Dict[str, Callable[..., Shot]] = {f"overlay-{t}": (lambda app, t=t: shoot_overlay(app, t)) for t in THEMES}
    out.update({
        FLOW: shoot_flow, "mode-bar": shoot_bar, "watch-mode": shoot_watch,
        "guide": shoot_guide,
        "context-editor": lambda app: shoot_context(app, "Code.exe", "Code editor", "Source control", ("Branch", "Merge", "Pull Request"), True),
        "context-spreadsheet": lambda app: shoot_context(app, "EXCEL.EXE", "Spreadsheet", "Sheet tools", ("Branch", "Merge", "Pivot Table"), False),
        "first-run": shoot_first_run, "history": shoot_history, "glossary-manager": shoot_glossary,
        "domain-packs": shoot_packs, "study-mode": shoot_study,
        "settings-appearance": lambda app: shoot_settings(app, 0), "settings-engines": lambda app: shoot_settings(app, 3),
        "settings-vietnamese": lambda app: shoot_settings(app, 0, "vi", "studio_dark")})
    return out


def file_name(shot_name: str) -> str:
    return shot_name + (".gif" if shot_name == FLOW else ".png")


def render(app, name: str, out: Path) -> Dict[str, object]:
    """Render one shot and write its file; returns its entry of the manifest."""
    from core import i18n
    i18n.set_language("en")
    shot = builders()[name](app)
    try:
        image, target = shot.image, out / file_name(name)
        if image.isNull() or image.width() < 100 or image.height() < 100:
            raise RuntimeError(f"rendered an empty image ({image.width()}x{image.height()})")
        width, height = image.width(), image.height()
        if shot.frames:
            width, height = save_animation(shot, target)
        elif not image.save(str(target), "PNG"):
            raise RuntimeError("QPixmap.save failed")
        return {"file": target.name, "kind": shot.kind, "widget": type(shot.widgets[0]).__name__, "width": width, "height": height}
    finally:
        shot.close()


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
    from PyQt5.QtCore import QT_VERSION_STR, Qt
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)    # as in main.py; without it every icon is drawn at half the size and stretched
    app = QApplication.instance() or QApplication([])
    usual_font = app.font()
    app.setFont(QFont("Segoe UI", 9))                            # the default of Windows; offscreen Qt starts with a larger one
    args.out.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, object]] = []
    failed = 0
    for name in (args.only or SHOTS):
        try:
            entry = render(app, name, args.out)
            manifest.append(entry)
            print(f"ok   {name}  {entry['width']}x{entry['height']}")
        except Exception as exc:  # noqa: BLE001 - report, never write a placeholder
            failed += 1
            print(f"FAIL {name}: {exc.__class__.__name__}: {exc}", file=sys.stderr)
    app.setFont(usual_font)
    if manifest:
        (args.out / "MANIFEST.json").write_text(json.dumps({
            "rendered_by": "scripts/make_screenshots.py", "date": date.today().isoformat(), "qt": QT_VERSION_STR,
            "qpa_platform": os.environ.get("QT_QPA_PLATFORM"), "os": platform.platform(), "python": platform.python_version(),
            "note": "offscreen renders of the real widgets with demo input; NOT Windows desktop captures",
            "kinds": {"window": "one real window of the application",
                      "scene": "real windows of the application on a drawn, invented desktop"},
            "shots": manifest}, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 1 if failed else 0


if __name__ == "__main__":
    os.environ.setdefault("QT_SCALE_FACTOR", "2")          # sharp on High-DPI displays; not on import, or every Qt test would be scaled
    sys.exit(main())
