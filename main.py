"""Contextual UI Screen Translator - application entry point.

    python main.py            start the tray application
    python main.py --check    print an environment diagnosis and exit
    python main.py --demo     run the flow offline on bundled synthetic UI images (glossary + memory only) and exit
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import platform
import shutil
import sys
import threading
import time

import config as cfg_mod
from core import cpp_runtime
from core.context_detector import get_foreground_context
from core.glossary import KIND_DATABASE, KIND_GLOSSARY, Glossary
from core.history import HistoryStore
from core.languages import PREFERRED_OCR_LANGS
from core.ocr_engine import OcrEngine, available_languages
from core.ocr_packs import damaged_packs
from core.session_guard import SessionGuard
from core.telemetry import TelemetryDispatcher, exception_payload
from core.translator import HybridTranslator

log = logging.getLogger("app")


def setup_logging() -> None:
    # A windowed (console=False) PyInstaller build has no stderr: skip the console handler.
    handlers: list = [logging.StreamHandler()] if sys.stderr is not None else []
    try:
        handlers.append(logging.handlers.RotatingFileHandler(
            cfg_mod.data_dir() / "app.log", maxBytes=200_000, backupCount=1, encoding="utf-8"))
    except OSError:
        pass
    if not handlers:
        handlers.append(logging.NullHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=handlers)


def run_check() -> int:
    """Environment diagnosis, handy before the manual QA checklist."""
    config = cfg_mod.Config()
    print(f"Python        : {platform.python_version()} on {platform.system()} {platform.release()}")
    for module in ("PyQt5", "pytesseract", "PIL", "numpy", "deep_translator", "keyboard", "thefuzz", "rapidfuzz",
                   "ctranslate2", "sentencepiece"):
        try:
            __import__(module)
            status = "ok"
        except ImportError:
            status = "MISSING"
        print(f"  {module:<16}{status}")
    tess = cfg_mod.find_tesseract(config.get("tesseract_path"))
    print(f"Tesseract     : {tess or 'NOT FOUND (install it or set the path in Settings)'}")
    if tess:
        OcrEngine.set_tesseract(tess)
        cfg_mod.configure_tessdata(tess)
        import pytesseract
        print(f"  version     : {pytesseract.get_tesseract_version()}")
        languages = available_languages(PREFERRED_OCR_LANGS)
        damaged = damaged_packs(tess, languages.split("+"))
        print(f"  OCR langs   : {languages}{'; DAMAGED, install again: ' + ', '.join(damaged) if damaged else ''}")
    database = Glossary(cfg_mod.data_dir() / "database.json", kind=KIND_DATABASE)
    glossary = Glossary(cfg_mod.data_dir() / "glossary.json", kind=KIND_GLOSSARY)
    print(f"Database      : {len(database)} entries ({database.path})")
    note = "" if glossary.path.exists() else "; file is created by the first Save"
    print(f"Glossary      : {len(glossary)} entries ({glossary.path}{note})")
    # device id and API key are hidden so the output is safe to paste into a bug report
    print(f"Config        : {config.path}\n  values      : {cfg_mod.redacted(config.values)}")
    telemetry = TelemetryDispatcher(config.get("supabase_url"), config.get("supabase_anon_key"),
                                    config.get("device_uuid"), cfg_mod.APP_VERSION,
                                    enabled=config.get("telemetry_enabled"))
    print(f"Telemetry     : {'ENABLED' if telemetry.enabled else 'off (nothing is ever sent)'}")
    print(f"Foreground    : {get_foreground_context()}")
    return 0 if tess else 1


def build_app():
    """Qt-dependent part, kept out of module scope so --check works without PyQt5."""
    from PyQt5.QtCore import QObject, Qt, QThreadPool, QTimer, QUrl, pyqtSignal
    from PyQt5.QtGui import QColor, QCursor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    from PyQt5.QtWidgets import (QAction, QApplication, QFileDialog, QInputDialog, QMenu, QMessageBox,
                                 QSystemTrayIcon)

    from core import exporter
    from core.i18n import tr
    from core.rescan import MODE_LIVE, MODE_NEW_AREA, MODE_SMART
    from ui import capture_bar, zorder
    from ui.glossary_dialog import GlossaryManagerWindow
    from ui.overlay import MultiLineOverlay
    from ui.services import AppServices
    from ui.app_extras import AppExtras, build_ocr
    from ui.history_window import HistoryWindow
    from ui.settings_dialog import SettingsDialog
    from ui.snipper import SnippingWidget, capture_rect, qimage_to_pil
    from ui.styles import palette
    from ui.tts import SpeechEngine

    def make_icon(theme: str = cfg_mod.DEFAULT_THEME) -> QIcon:
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(palette(theme).accent))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(4, 4, 56, 56, 14, 14)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 30, QFont.Bold))
        p.drawText(pm.rect(), Qt.AlignCenter, "T")
        p.end()
        return QIcon(pm)

    FOCUS_RETURN_MS = 200

    class AppController(QObject):
        # Emitted from the keyboard-hook thread; Qt delivers them queued on the GUI thread, so
        # widgets are never touched from the hook thread.
        snip_requested = pyqtSignal()
        retranslate_requested = pyqtSignal()
        clipboard_requested = pyqtSignal()
        lens_requested = pyqtSignal()
        selection_requested = pyqtSignal()
        watch_requested = pyqtSignal()
        error_notice = pyqtSignal()          # an uncaught exception happened (any thread): tell the user once

        def __init__(self, app: QApplication):
            super().__init__()
            self.app = app
            self.config = cfg_mod.Config()
            data = cfg_mod.data_dir()
            database_path = data / "database.json"
            bundled = cfg_mod.BASE_DIR / "database.json"
            if not database_path.exists() and bundled.exists():
                try:
                    shutil.copy(bundled, database_path)
                except OSError as exc:      # read-only data dir: start with an empty database
                    log.warning("could not seed %s: %s", database_path, exc)
            # Database = bundled / seed data. Glossary = only what the user stored with Save; its
            # file is created by the first successful save, never at startup.
            self.database = Glossary(database_path, kind=KIND_DATABASE)
            self.glossary = Glossary(data / "glossary.json", kind=KIND_GLOSSARY)
            self.history = HistoryStore(data / "history.json", cfg_mod.MAX_HISTORY)
            self.ocr = build_ocr(self.config)
            self._apply_ocr_settings()
            self.telemetry = TelemetryDispatcher(
                url=self.config.get("supabase_url"),
                api_key=self.config.get("supabase_anon_key"),
                device_uuid=self.config.get("device_uuid"),
                app_version=cfg_mod.APP_VERSION,
                enabled=self.config.get("telemetry_enabled"),
            )
            self.services = AppServices(self.config, self.glossary,
                                        HybridTranslator([self.glossary, self.database]),
                                        self.ocr, self.history, QThreadPool.globalInstance(),
                                        telemetry=self.telemetry, speech=SpeechEngine(),
                                        database=self.database)
            self.extras = AppExtras(self)                 # theme state, engines, sync, backups, updates, lens ...
            self.extras.rebuild_engines()
            self._session_start = time.monotonic()
            self.session_guard = SessionGuard(data / "session.lock")
            last_clean = self.session_guard.begin()
            self._install_excepthooks()
            self.telemetry.start()
            self._emit_session_start(last_clean)

            self.snipper = SnippingWidget(self.config)
            self.snipper.captured.connect(self.on_captured)
            self.snipper.mode_changed.connect(self._set_snip_mode)
            self.snipper.mode_started.connect(self._start_snip_mode)
            self.snipper.language_picked.connect(self._pick_language)
            self.snipper.command_picked.connect(self._run_bar_command)
            self.overlay = None
            self.hotkey_handles = {}
            self.hotkey_failed = set()
            self.last_capture_rect = None
            self.last_capture_context = None
            self._area_for = None                 # controller (watch mode, guide) that gets the next chosen area
            self._lens_next = False               # the next capture ends with the Lens over the original text
            self._picked_lang = None              # language chosen in the bar: for the next capture it wins over profile and popup
            self._in_place_target = None          # overlay that "Select a new area..." must update in place
            self._error_notified = False
            self.glossary_window = None           # one Glossary Manager, one Database Manager (single instance)
            self.database_window = None
            self.history_window = None
            self._tray_click_timer = QTimer(self)
            self._tray_click_timer.setSingleShot(True)
            self._tray_click_timer.timeout.connect(self._unless_dialog(self.open_glossary_manager))

            self.tray = QSystemTrayIcon(make_icon(self.config.get("theme")))
            self.menu = QMenu()
            self.act_capture = QAction("", self.app)
            self.act_capture.triggered.connect(self._unless_dialog(self.request_snip))
            self.act_retranslate = QAction("", self.app)
            self.act_retranslate.triggered.connect(self._unless_dialog(self.do_retranslate))
            self.act_clipboard = QAction("", self.app)
            self.act_clipboard.triggered.connect(self._unless_dialog(self.do_translate_clipboard))
            self.tray_actions = {}
            for key, slot in (("history", self.open_history), ("glossary", self.open_glossary_manager),
                              ("selection", self.extras.translate_selection), ("packs", self.open_packs),
                              ("study", self.extras.open_study), ("lens", self.extras.toggle_lens),
                              ("watch", self.toggle_watch), ("guide", self.toggle_guide),
                              ("export", self.export_glossary), ("database", self.open_database_manager),
                              ("open_db", self.open_database_file), ("settings", self.open_settings),
                              ("whatsnew", self.extras.whats_new), ("update", lambda: self.extras.startup_update_check(True)),
                              ("exit", self.app.quit)):
                action = QAction("", self.app)
                run = slot if key == "exit" else self._unless_dialog(slot)
                action.triggered.connect(lambda _checked=False, f=run: f())
                self.tray_actions[key] = action
            self._fill_tray_menu()
            self.tray.setContextMenu(self.menu)
            self.tray.activated.connect(self._on_tray_activated)
            self.error_notice.connect(self._show_error_notice)
            self.tray.show()

            self.snip_requested.connect(self._unless_dialog(self.request_snip))
            self.retranslate_requested.connect(self._unless_dialog(self.do_retranslate))
            self.clipboard_requested.connect(self._unless_dialog(self.do_translate_clipboard))
            self.lens_requested.connect(self._unless_dialog(self.extras.toggle_lens))
            self.selection_requested.connect(self._unless_dialog(self.extras.translate_selection))
            self.watch_requested.connect(self._unless_dialog(self.toggle_watch))
            self.hotkey_failed = set()
            self.register_hotkey()
            self.app.aboutToQuit.connect(self.shutdown)
            if not OcrEngine.is_available():
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.no_tesseract"),
                                      QSystemTrayIcon.Warning, 8000)
            elif self.damaged_packs:
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.damaged_packs", names=", ".join(self.damaged_packs)),
                                      QSystemTrayIcon.Warning, 8000)
            if self.telemetry.configured and not self.config.get("telemetry_prompted"):
                QTimer.singleShot(800, self._ask_telemetry_consent)   # once the event loop runs

        @staticmethod
        def _unless_dialog(slot):
            """``slot`` for a hotkey or the tray. While a dialog such as Settings is open, Qt gives no mouse or key event to any
            other window: a region selector over the whole screen could not even be closed. The dialog comes to the front instead."""
            def run(*_args) -> None:
                dialog = QApplication.activeModalWidget()
                if dialog is not None and dialog.windowModality() == Qt.ApplicationModal:
                    dialog.raise_()
                    dialog.activateWindow()
                else:
                    slot()
            return run

        def _fill_tray_menu(self) -> None:
            """What people do often is at the top level; the rest is one level down, nothing was removed."""
            ta = self.tray_actions
            self.more_menu, self.data_menu, self.help_menu = QMenu(self.menu), QMenu(self.menu), QMenu(self.menu)
            for menu, entries in (
                    (self.more_menu, (self.act_clipboard, self.act_retranslate, ta["lens"])),
                    (self.data_menu, (ta["packs"], ta["export"], ta["database"], ta["open_db"])),
                    (self.help_menu, (ta["whatsnew"], ta["update"]))):
                for action in entries:
                    menu.addAction(action)
            for entry in (self.act_capture, ta["selection"], ta["watch"], ta["guide"], self.more_menu, None,
                          ta["glossary"], ta["history"], ta["study"], self.data_menu, None,
                          ta["settings"], self.help_menu, ta["exit"]):
                if entry is None:
                    self.menu.addSeparator()
                elif isinstance(entry, QMenu):
                    self.menu.addMenu(entry)
                else:
                    self.menu.addAction(entry)
            self._retitle_tray()

        # ---------------------------------------------------------------- i18n / theme / notices
        def _retitle_tray(self) -> None:
            for key, text in (("selection", tr("tray.selection")), ("packs", tr("tray.packs")),
                              ("history", tr("tray.history")), ("glossary", tr("tray.glossary")),
                              ("study", tr("tray.study")), ("lens", tr("tray.lens")),
                              ("watch", tr("tray.watch")), ("guide", tr("tray.guide")), ("export", tr("tray.export")),
                              ("database", tr("tray.database")), ("open_db", tr("tray.open_db")),
                              ("settings", tr("tray.settings")), ("whatsnew", tr("tray.whatsnew")),
                              ("update", tr("tray.update")), ("exit", tr("tray.exit"))):
                self.tray_actions[key].setText(text)
            for menu, text in ((self.more_menu, tr("tray.more")), (self.data_menu, tr("tray.data")), (self.help_menu, tr("tray.help"))):
                menu.setTitle(text)

        def notify(self, text: str) -> None:
            """Inline status in the open popup first; a tray balloon only when no popup is visible."""
            overlay = self.overlay
            if overlay is not None and overlay.isVisible():
                overlay.show_status(text)
            else:
                self.tray.showMessage(cfg_mod.APP_NAME, text, QSystemTrayIcon.Information, 4000)

        def refresh_theme(self) -> None:
            theme = self.config.get("theme")
            self.tray.setIcon(make_icon(theme))
            for window in (self.glossary_window, self.database_window, self.history_window, self.extras.study_window):
                if window is not None:
                    window.apply_theme(theme)
            self._retitle_tray()
            self.register_hotkey_labels()

        # ----------------------------------------------------------- telemetry
        def _emit_session_start(self, last_clean) -> None:
            payload = {"event": "start"}
            if last_clean is not None:
                payload["last_session_clean"] = last_clean
            self.telemetry.emit("session_events", payload)

        def _ask_telemetry_consent(self) -> None:
            """One-time, opt-in question. The answer is remembered either way."""
            box = QMessageBox(QMessageBox.Question, cfg_mod.APP_NAME,
                              tr("msg.telemetry"))
            yes = box.addButton(tr("msg.share"), QMessageBox.AcceptRole)
            box.addButton(tr("msg.no_thanks"), QMessageBox.RejectRole)
            box.exec_()
            agreed = box.clickedButton() is yes
            self.config.update(telemetry_enabled=agreed, telemetry_prompted=True)
            self.telemetry.set_enabled(agreed)
            if agreed:
                self._emit_session_start(None)

        # ----------------------------------------------------------- settings
        def _apply_ocr_settings(self) -> None:
            tess = cfg_mod.find_tesseract(self.config.get("tesseract_path"))
            if tess:
                OcrEngine.set_tesseract(tess)
            preferred = self.config.get("ocr_languages") or PREFERRED_OCR_LANGS
            languages = available_languages(preferred).split("+") if tess else ["eng"]
            self.damaged_packs = damaged_packs(tess or "", languages)
            if self.damaged_packs:                              # Tesseract would skip them too, but without telling anybody
                log.warning("damaged OCR language packs: %s", ", ".join(self.damaged_packs))
            self.ocr.lang = "+".join(lang for lang in languages if lang not in self.damaged_packs) or "eng"
            self.ocr.dark_mode_auto_invert = self.config.get("dark_mode_auto_invert")
            self.ocr.auto_group_paragraphs = self.config.get("auto_group_paragraphs")
            if hasattr(self, "extras"):
                self.extras.apply_ocr()

        def _install_excepthooks(self) -> None:
            """Route uncaught exceptions to ``error_events`` (metadata only)."""
            def _hook(exc_type, exc_value, exc_tb):
                # Always leave a trace in the LOCAL app.log: a windowed .exe has no console, so
                # without this an exception inside a button handler would vanish silently.
                try:
                    log.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_tb))
                except Exception:  # noqa: BLE001
                    pass
                try:
                    # class name + file.py:line:function only. str(exc_value) is NEVER sent: it can
                    # contain OCR text or file names, and tracebacks contain the Windows user name.
                    self.telemetry.emit("error_events", exception_payload(exc_type, exc_tb))
                except Exception:  # noqa: BLE001 - telemetry must never mask the real error
                    pass
                try:
                    if not self._error_notified:       # once per session, from any thread
                        self._error_notified = True
                        self.error_notice.emit()
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    sys.__excepthook__(exc_type, exc_value, exc_tb)
            sys.excepthook = _hook
            threading.excepthook = lambda args: _hook(args.exc_type, args.exc_value, args.exc_traceback)

        def open_settings(self) -> None:
            installed: list = []
            try:
                import pytesseract
                installed = list(pytesseract.get_languages(config=""))
            except Exception:  # noqa: BLE001
                pass
            dialog = SettingsDialog(self.config, installed, ocr_availability=self.extras.ocr_availability())
            dialog.rerun_wizard_requested.connect(lambda: dialog.take_over() if self.extras.run_onboarding() else None)
            dialog.check_updates_requested.connect(lambda: self.extras.startup_update_check(True))
            dialog.diagnostics_requested.connect(self.extras.copy_diagnostics)
            dialog.env_check_requested.connect(self.extras.show_environment_check)
            dialog.open_backups_requested.connect(self.extras.open_backup_folder)
            dialog.clear_memory_requested.connect(self.extras.clear_memory)
            dialog.clear_corrections_requested.connect(self.extras.clear_corrections)
            stats = self.extras.tm.stats() if self.extras.tm is not None else {}
            dialog.set_memory_stats(stats.get("answered", 0), stats.get("saved_requests", 0))
            if dialog.exec_():
                self.config.update(**dialog.values(), telemetry_prompted=True)  # an explicit choice was made
                self.telemetry.set_enabled(self.config.get("telemetry_enabled"))
                self._apply_ocr_settings()
                self.extras.on_settings_changed()
                self.register_hotkey()

        # ------------------------------------------------------------- hotkeys
        def _hotkey_actions(self):
            return (("hotkey", self.act_capture, tr("tray.capture"), lambda: self.snip_requested.emit()),
                    ("retranslate_hotkey", self.act_retranslate, tr("tray.retranslate"),
                     lambda: self.retranslate_requested.emit()),
                    ("clipboard_hotkey", self.act_clipboard, tr("tray.clipboard"),
                     lambda: self.clipboard_requested.emit()),
                    ("lens_hotkey", self.tray_actions["lens"], tr("tray.lens"), lambda: self.lens_requested.emit()),
                    ("selection_hotkey", self.tray_actions["selection"], tr("tray.selection"),
                     lambda: self.selection_requested.emit()),
                    ("watch_hotkey", self.tray_actions["watch"], tr("tray.watch"), lambda: self.watch_requested.emit()))

        def register_hotkey_labels(self) -> None:
            for key, action, label, _cb in self._hotkey_actions():
                combo = self.config.get(key)
                if key in self.hotkey_failed:
                    action.setText(tr("tray.failed", label=label))
                elif not combo:
                    action.setText(tr("tray.disabled", label=label) if key not in ("lens_hotkey", "selection_hotkey", "watch_hotkey")
                                   else label)
                else:
                    action.setText(f"{label} ({combo.upper()})")

        def register_hotkey(self) -> bool:
            """(Re)register all hotkeys. Native ``RegisterHotKey`` first (no hook, no admin rights); the old
            keyboard hook is the fallback when it is unavailable or the setting asks for it."""
            self.unregister_hotkey()
            self.hotkey_failed = set()
            native = self.extras.install_native_hotkeys() if self.config.get("hotkey_backend") != "keyboard" else None
            if native is not None:
                native.registry.unregister_all()
            ok = True
            for key, _action, _label, callback in self._hotkey_actions():
                combo = self.config.get(key)
                if not combo:
                    continue
                if native is not None:
                    reason = native.registry.register(key, combo, callback)
                    if reason is None:
                        log.info("hotkey %s registered natively", combo)
                        continue
                    log.warning("native hotkey registration failed for %s: %s", combo, reason)
                    if self.config.get("hotkey_backend") == "native" or "already used" in reason:
                        self.hotkey_failed.add(key)
                        ok = False
                        continue
                try:
                    import keyboard
                    self.hotkey_handles[key] = keyboard.add_hotkey(combo, callback)
                    log.info("hotkey %s registered (keyboard hook)", combo)
                except Exception as exc:  # noqa: BLE001 - invalid combo, missing privileges, missing module
                    log.warning("hotkey registration failed for %s: %s", combo, exc)
                    self.hotkey_failed.add(key)
                    ok = False
            self.register_hotkey_labels()
            self.tray.setToolTip(f"{cfg_mod.APP_NAME} ({self.config.get('hotkey').upper()})")
            if not ok:
                self.tray.showMessage(
                    cfg_mod.APP_NAME,
                    tr("msg.hotkeys_failed"),
                    QSystemTrayIcon.Warning, 8000)
            return ok

        def unregister_hotkey(self) -> None:
            for key, handle in list(self.hotkey_handles.items()):
                try:
                    import keyboard
                    keyboard.remove_hotkey(handle)
                except Exception:  # noqa: BLE001
                    pass
                del self.hotkey_handles[key]
            if getattr(self.extras, "native", None) is not None:
                self.extras.native.registry.unregister_all()

        # ------------------------------------------------------------ actions
        def request_snip(self, in_place=None, mode: str = capture_bar.AREA, with_bar: bool = True) -> None:
            # The foreground window must be sampled *before* the snipping overlay appears.
            # ``in_place`` is the overlay whose "Select a new area..." started this capture; every
            # other caller (hotkey, tray: Qt passes a bool here) leaves it unset.
            self._in_place_target = in_place if isinstance(in_place, MultiLineOverlay) else None
            self._area_for = None
            self._lens_next = False
            if not self.snipper.isVisible():         # the hotkey again: the bar still shows the chosen language
                self._picked_lang = None
            context, pinned = self.extras.detect_context(), self._pinned_overlay()
            self.extras.prepare_capture(context)
            # The bar names the language that the next capture will really get (see on_captured).
            language = pinned.target_lang if pinned is not None else self.extras.profile_for(context).get("target_lang")
            self.snipper.start(context, mode=mode, with_bar=with_bar and self._in_place_target is None, target_lang=language)

        def _pick_language(self, name: str) -> None:
            self._picked_lang = name
            self.config.update(last_target_lang=name)

        def _set_snip_mode(self, mode: str) -> None:
            """The bar of the region selector: what the next area is for."""
            self._area_for = self.extras.watch if mode == capture_bar.WATCH else None
            self._lens_next = mode == capture_bar.LENS

        def _start_snip_mode(self, mode: str) -> None:
            """A mode without an area; the region selector has just closed."""
            if mode == capture_bar.GUIDE:
                self.extras.guide.ask()
            elif mode == capture_bar.SELECTION:
                # Give Windows time to hand the focus back to the application that holds the selected text.
                QTimer.singleShot(FOCUS_RETURN_MS, self.extras.translate_selection)

        def _run_bar_command(self, command: str) -> None:
            # Wait as above: a new grab must not show the closing selector, and the clipboard popup asks for the foreground window.
            QTimer.singleShot(FOCUS_RETURN_MS, {
                "retranslate": self.do_retranslate, "clipboard": self.do_translate_clipboard, "history": self.open_history,
                "settings": self.open_settings}[command])

        def toggle_watch(self) -> None:
            """Tray item and hotkey: stop the running watch, or let the user choose the area to watch."""
            if self.extras.watch.active:
                self.extras.watch.stop()
                return
            self.choose_area(self.extras.watch)

        def choose_area(self, controller) -> None:
            """Let the user choose an area on the screen and start ``controller`` with it."""
            watching = controller is self.extras.watch
            self.request_snip(mode=capture_bar.WATCH if watching else capture_bar.AREA, with_bar=watching)
            self._area_for = controller          # after request_snip, which clears the choice of a cancelled selection

        def toggle_guide(self) -> None:
            """Tray item: stop the running guide, or ask for the instructions to follow."""
            if self.extras.guide.active:
                self.extras.guide.stop()
            else:
                self.extras.guide.ask()

        def _pinned_overlay(self):
            """The open overlay when the user pinned it, else ``None``."""
            overlay = self.overlay
            return overlay if overlay is not None and overlay.pinned and overlay.isVisible() else None

        def _show_overlay(self, overlay) -> None:
            """Wire, show and bring a new popup to the front (temporarily topmost: after a global
            hotkey Windows may refuse foreground rights and a normal window would open BEHIND Chrome)."""
            previous, self.overlay = self.overlay, overlay
            if previous is not None:
                previous.retire()
            self._wire_overlay(overlay)
            overlay.restore_geometry(size_only=True)
            overlay.bring_to_front()

        def on_captured(self, image, rect, context) -> None:
            if self._area_for is not None:
                controller, self._area_for = self._area_for, None
                if self.overlay is not None and self._pinned_overlay() is None:
                    self.overlay.close()
                controller.start(rect)           # it finds out itself which application the area belongs to
                return
            self.extras.hide_lens()                  # it shows the capture before this one
            self.last_capture_rect = rect
            self.last_capture_context = context
            target, self._in_place_target = self._in_place_target, None
            lens_next, self._lens_next = self._lens_next, False
            reuse = target if target is not None and target is self.overlay and target.isVisible() else self._pinned_overlay()
            if reuse is None and self.overlay is not None:
                self.overlay.close()
            # Always, also for a reused popup: the engines / OCR of the previous application must not read this one.
            profile = self.extras.apply_profile(context)
            picked, self._picked_lang = self._picked_lang, None
            if reuse is not None:         # "new area" or pinned: same window, position, size and language
                reuse.update_capture(image, context, rect, profile=profile, target_lang=picked)
            else:
                if picked is not None:
                    profile = {**profile, "target_lang": picked}
                self._show_overlay(MultiLineOverlay(self.services, rect=rect, image=image, context=context, profile=profile))
            if lens_next:
                self._show_lens_when_ready(self.overlay)

        def _show_lens_when_ready(self, overlay) -> None:
            def show() -> None:
                overlay.results_ready.disconnect(show)
                if overlay is self.overlay and overlay.isVisible():         # closed meanwhile: the user no longer wants it
                    self.extras.show_lens()
            overlay.results_ready.connect(show)

        def _wire_overlay(self, overlay) -> None:
            overlay.rescan_requested.connect(self.do_rescan)
            overlay.export_requested.connect(self.export_scan)
            overlay.glossary_requested.connect(self.open_glossary_manager)
            overlay.settings_requested.connect(self.open_settings)
            overlay.command_requested.connect(self.extras.handle_command)
            overlay.lens_requested.connect(self.extras.toggle_lens)
            overlay.closed.connect(self.extras.hide_lens)       # the Lens takes no input itself, so it must not outlive its window

        # ------------------------------------------------------------ re-scan
        def do_retranslate(self) -> None:
            """Tray item and Re-translate hotkey: the same Smart re-scan as the popup's button."""
            overlay = self.overlay
            if overlay is not None and (overlay.isVisible() or overlay.capture_rect is not None):
                overlay.bring_to_front()
                overlay.request_rescan(MODE_SMART)
                return
            if self.last_capture_rect is None:
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.no_capture"),
                                      QSystemTrayIcon.Information, 4000)
                return
            qimg = capture_rect(self.last_capture_rect)          # no popup open: grab live, open a new one
            if qimg is None:
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.recapture_failed"),
                                      QSystemTrayIcon.Warning, 4000)
                return
            profile = self.extras.apply_profile(self.last_capture_context)      # another popup may have changed it since
            self._show_overlay(MultiLineOverlay(self.services, rect=self.last_capture_rect, image=qimage_to_pil(qimg),
                                                context=self.last_capture_context, profile=profile))

        def _wait_until_hidden(self, widget, timeout_ms: int = 400) -> None:
            """Replace the old fixed 120 ms sleep: wait until the window is really hidden, then let
            the compositor present two frames (DwmFlush) so neither the popup nor its shadow is grabbed."""
            deadline = time.monotonic() + timeout_ms / 1000.0
            while widget.isVisible() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            zorder.dwm_flush()
            self.app.processEvents()
            zorder.dwm_flush()

        def do_rescan(self, mode: str = MODE_SMART) -> None:
            """The popup asked for a re-scan; the window is updated IN PLACE (position, size, language,
            domain lock and pin state are kept)."""
            overlay = self.overlay
            if overlay is None or overlay.capture_rect is None:
                return
            if mode == MODE_NEW_AREA:
                self.request_snip(in_place=overlay)
                return
            rect = overlay.capture_rect
            excluded = hidden = False
            if overlay.isVisible():
                # Windows 10 2004+: keep the popup on screen but invisible to the grab (no flicker);
                # otherwise hide it and wait for the compositor.
                excluded = zorder.exclude_from_capture(overlay, True)
                if excluded:
                    zorder.dwm_flush()
                else:
                    overlay.hide()
                    hidden = True
                    self._wait_until_hidden(overlay)
            try:
                qimg = capture_rect(rect)
            finally:
                if excluded:
                    zorder.exclude_from_capture(overlay, False)
                if hidden:
                    overlay.bring_to_front()
            if qimg is None:
                overlay.show_status(tr("msg.recapture_failed"), error=True)
                return
            image = qimage_to_pil(qimg)
            log.debug("re-scan %s: rect=%s grab=%s excluded=%s", mode, rect, image.size, excluded)
            overlay.rescan_live(image, MODE_LIVE if mode == MODE_LIVE else MODE_SMART)

        def do_translate_clipboard(self) -> None:
            """Translate the text currently on the clipboard."""
            text = QApplication.clipboard().text().strip()
            if not text:
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.clipboard_empty"),
                                      QSystemTrayIcon.Information, 4000)
                return
            self.show_text_popup(text, self.extras.detect_context(), QCursor.pos())

        def show_text_popup(self, text: str, context, anchor, origin: str = "") -> None:
            """A popup for already-known text (clipboard / selected text): next to the cursor, with the context that
            was detected BEFORE the hotkey did anything, and the per-application profile applied."""
            texts = [line for line in text.splitlines() if line.strip()]
            if not texts:
                return
            if self.overlay is not None:
                self.overlay.close()
            profile = self.extras.apply_profile(context)
            self._show_overlay(MultiLineOverlay(self.services, texts=texts, context=context, anchor=anchor,
                                                profile=profile, origin=origin))

        def open_packs(self) -> None:
            """Domain packs: import / enable / reorder / remove / export (single instance)."""
            from ui.packs_dialog import PacksDialog
            if getattr(self, "packs_dialog", None) is None or not self.packs_dialog.isVisible():
                self.packs_dialog = PacksDialog(self.extras.pack_store, self.config, self.glossary)
                self.packs_dialog.changed.connect(self.extras.apply_packs)
            self.packs_dialog.show()
            self.packs_dialog.raise_()
            self.packs_dialog.activateWindow()

        # ------------------------------------------------------ manager windows
        def _manager(self, mode: str):
            """The single Glossary / Database window (created on first use, then reused)."""
            attr = "glossary_window" if mode == "glossary" else "database_window"
            window = getattr(self, attr)
            if window is None:
                store = self.glossary if mode == "glossary" else self.database
                window = GlossaryManagerWindow(store, self.config, None, mode=mode,
                                               database=self.database if mode == "glossary" else None,
                                               speech=self.services.speech)
                window.restore_geometry()
                setattr(self, attr, window)
            return window

        def open_glossary_manager(self) -> None:
            """The user's Glossary: only entries stored with Save. Already open: raise and activate it."""
            window = self._manager("glossary")
            window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
            window.bring_to_front()

        def open_database_manager(self) -> None:
            """The bundled Database (database.json) in the same manager UI."""
            window = self._manager("database")
            window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
            window.bring_to_front()

        # ---------------------------------------------------------------- tray
        def _on_tray_activated(self, reason) -> None:
            """Left click -> Glossary Manager; double click -> start a capture."""
            if reason == QSystemTrayIcon.Trigger:
                self._tray_click_timer.start(QApplication.doubleClickInterval() + 30)
            elif reason == QSystemTrayIcon.DoubleClick:
                self._tray_click_timer.stop()
                self._unless_dialog(self.request_snip)()

        def _show_error_notice(self) -> None:
            self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.error"),
                                  QSystemTrayIcon.Warning, 6000)

        # --------------------------------------------------------------- export
        def export_scan(self, payload) -> None:
            """Write what the popup scanned (rows come from the popup, never from a database)."""
            overlay = self.overlay
            kind = payload["kind"]
            filters = {"csv": "Anki / Quizlet CSV (*.csv)", "md": "Markdown (*.md)", "json": "JSON (*.json)"}
            path, _ = QFileDialog.getSaveFileName(overlay, tr("ov.export_what_was_scanned"), payload["file_name"],
                                                  filters[kind])
            if not path:
                return
            try:
                if kind == "csv":
                    exporter.export_anki_csv(payload["rows"], path)
                elif kind == "md":
                    exporter.export_markdown_notes(payload["rows"], path)
                else:
                    exporter.export_scan_json(payload["records"], path)
            except Exception as exc:  # noqa: BLE001
                log.exception("scan export failed")
                if overlay is not None:
                    overlay.show_status(tr("msg.export_failed", reason=exc), error=True)
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.export_failed", reason=exc), QSystemTrayIcon.Warning, 6000)
                return
            message = tr("gl.exported", n=len(payload["rows"]), path=path)
            if overlay is not None:
                overlay.show_status(message, ms=6000)        # primary feedback: inline (balloons can be hidden)
            self.tray.showMessage(cfg_mod.APP_NAME, message, QSystemTrayIcon.Information, 4000)
            self.telemetry.emit("feature_events", {"feature": "glossary_export", "detail": kind})

        def export_glossary(self) -> None:
            """Tray: export the user's GLOSSARY (never the Database): all pairs, or one src -> tgt pair."""
            pairs = exporter.glossary_pairs(self.glossary)
            if not pairs:
                QMessageBox.information(None, cfg_mod.APP_NAME,
                                        tr("msg.glossary_empty"))
                return
            total = len(self.glossary)
            labels = [tr("msg.all_pairs", n=total)]
            labels += [f"{src} \u2192 {tgt}  ({n})" for src, tgt, n in pairs]
            choice, ok = QInputDialog.getItem(None, tr("msg.export_title"), tr("msg.language_pair"), labels, 0, False)
            if not ok:
                return
            index = labels.index(choice)
            pair = None if index == 0 else (pairs[index - 1][0], pairs[index - 1][1])
            default = "glossary_all_pairs.csv" if pair is None else f"glossary_{pair[0]}_{pair[1]}.csv"
            flt = "CSV (*.csv)" if pair is None else "Anki CSV (*.csv);;Markdown (*.md)"
            path, _ = QFileDialog.getSaveFileName(None, tr("msg.export_title"), default, flt)
            if not path:
                return
            try:
                if pair is not None and path.lower().endswith(".md"):
                    exporter.export_markdown_notes(self.glossary, path, source_lang=pair[0], target_lang=pair[1])
                    fmt = "md"
                else:
                    exporter.export_glossary_csv(self.glossary, path, pair)
                    fmt = "csv"
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.glossary_exported", path=path),
                                      QSystemTrayIcon.Information, 4000)
                self.telemetry.emit("feature_events", {"feature": "glossary_export", "detail": fmt})
            except Exception as exc:  # noqa: BLE001
                log.exception("glossary export failed")
                self.tray.showMessage(cfg_mod.APP_NAME, tr("msg.export_failed", reason=exc), QSystemTrayIcon.Warning, 6000)

        def open_history(self) -> None:
            """The history in a window of its own, so that looking something up never replaces the result on the screen."""
            if self.history_window is None:
                self.history_window = HistoryWindow(self.services)
                self.history_window.restore_geometry()
            window = self.history_window
            window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
            window.bring_to_front()
            self.telemetry.emit("feature_events", {"feature": "history_open"})

        def open_database_file(self) -> None:
            if self.database.path and self.database.path.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.database.path)))

        def shutdown(self) -> None:
            def report_stop() -> None:
                duration = int(time.monotonic() - self._session_start)
                self.telemetry.emit("session_events", {"event": "stop", "duration_s": duration})
            steps = (
                self.unregister_hotkey,
                self.services.speech.stop,                          # silence speech first: no lingering child process
                self.extras.shutdown,
                self.tray.hide,                                     # a process that is ended at once leaves a dead icon behind
                self.services.pool.clear,                           # jobs that have not started: nobody will see their result
                lambda: self.services.pool.waitForDone(1000),
                report_stop,
                lambda: self.telemetry.stop(timeout=1.0),           # bounded: offline never delays exit by more than 1 s
                self.session_guard.end,                             # reached only on a clean exit
            )
            for step in steps:                                      # one failing step must not look like a crash next time
                try:
                    step()
                except Exception:  # noqa: BLE001
                    log.exception("a shutdown step failed")

    def replace_existing_instance(app: QApplication):
        """Ask a running instance to quit so that only one tray icon / hotkey exists."""
        socket = QLocalSocket()
        socket.connectToServer(cfg_mod.APP_SERVER_NAME)
        if socket.waitForConnected(250):
            socket.write(b"QUIT")
            socket.flush()
            socket.waitForBytesWritten(250)
            socket.disconnectFromServer()
        QLocalServer.removeServer(cfg_mod.APP_SERVER_NAME)
        server = QLocalServer(app)
        server.listen(cfg_mod.APP_SERVER_NAME)

        def handle_connection():
            client = server.nextPendingConnection()
            if client and client.waitForReadyRead(250) and client.readAll().data() == b"QUIT":
                app.quit()
        server.newConnection.connect(handle_connection)
        return server

    # High-DPI attributes must be set before the QApplication is created.
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):        # Qt >= 5.14: exact 125 % / 150 %
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    server = replace_existing_instance(app)
    controller = AppController(app)
    return app, server, controller


def main() -> int:
    cpp_runtime.prefer_current()                             # before anything imports PyQt5
    parser = argparse.ArgumentParser(description="Contextual UI Screen Translator")
    parser.add_argument("--check", action="store_true", help="print an environment diagnosis and exit")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--demo", action="store_true",
                        help="offline demo on bundled synthetic UI images (glossary and memory only: no keys, no network)")
    parser.add_argument("--demo-lang", default="Vietnamese", help="target language of --demo (default: Vietnamese)")
    parser.add_argument("--autostart", action="store_true", help=argparse.SUPPRESS)   # set by the Windows Run key
    args = parser.parse_args()
    if args.version:
        import config as _config
        print(f"Contextual UI Screen Translator {_config.APP_VERSION}")
        return 0
    if args.demo:
        from core.demo import run_demo
        sys.stdout.write(run_demo(args.demo_lang))
        return 0
    setup_logging()
    if args.check:
        return run_check()
    app, _server, controller = build_app()
    # Ctrl+C in a console: quit cleanly. The timer hands control back to Python every 200 ms so the handler runs.
    from PyQt5.QtCore import QTimer
    from core.shutdown import install_sigint_handler
    install_sigint_handler(app.quit)
    _sigint_timer = QTimer()
    _sigint_timer.start(200)
    _sigint_timer.timeout.connect(lambda: None)
    log.info("running; OCR languages: %s; hotkey: %s", controller.ocr.lang, controller.config.get("hotkey"))
    code = app.exec_()
    from core.shutdown import leave
    leave(code, busy=controller.services.pool.activeThreadCount() > 0)
    return code


if __name__ == "__main__":
    sys.exit(main())
