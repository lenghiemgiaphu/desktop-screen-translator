"""v3.0 application services wired into :class:`AppController` (kept out of main.py so it stays readable):
engine chain, OCR backends, system theme / accent, native hotkeys, sync + backups, update check, Study window,
Lens, hover translate, onboarding, diagnostics.

Everything that touches files or the network runs on the thread pool; widgets are only touched on the GUI thread
(results come back through Qt signals).
"""
from __future__ import annotations

import contextlib
import io
import logging
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QObject, QRect, QThreadPool, QTimer, QUrl
from PyQt5.QtGui import QCursor, QDesktopServices
from PyQt5.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

import config as cfg_mod
from core import context_detector, diagnostics, i18n, integration, sync, updates, web_context, winsys
from core.engines.llm import UsageMeter
from core.web_host import HostReader
from core.corrections import Corrections
from core.packs import PackStore
from core.selection import grab_selection
from core.sensitive import match_sensitive, resolve_profile, sanitize_app_profiles
from core.tm import TranslationMemory
from core.engines.registry import build_chain, is_default_chain
from core.glossary_tools import Snapshot  # noqa: F401  (documented type)
from core.hover import HoverBudget, cursor_in_image, hover_line, restrict
from core.lens_layout import Throttle
from core.ocr.onnx_ocr import OnnxBackend
from core.ocr.selector import AutoOcr
from core.ocr.tesseract import TesseractBackend
from core.ocr.windows_ocr import WindowsOcrBackend
from core.ocr_engine import OcrEngine
from ui import styles
from ui.jobs import FuncJob as _FuncJob
from ui.jobs import JobSignals as _Signals
from ui.guide import GuideController
from ui.watch import WatchController

log = logging.getLogger(__name__)
MAINTENANCE_MS = 30_000
THEME_POLL_MS = 4_000
HOVER_POLL_MS = 120
UPDATE_POLL_MS = 60 * 60_000        # asks at most once a day, and again after an hour when it was offline


def build_ocr(config) -> AutoOcr:
    backends = {"tesseract": TesseractBackend(OcrEngine()), "onnx": OnnxBackend(), "windows": WindowsOcrBackend()}
    return AutoOcr(backends, config.get("ocr_engine"), config.get("ocr_languages") or [])


class AppExtras(QObject):
    _hover_busy = False

    def __init__(self, controller):
        super().__init__()
        self.ctl = controller
        self.config = controller.config
        self.signals = _Signals()
        self.signals.done.connect(self._job_done)
        self.pool = QThreadPool.globalInstance()
        self.meter = UsageMeter(**self.config.get("llm_usage"))
        self.study_window = None
        self.lens = None
        self.hover_card = None
        self.native = None
        self._system_dark: Optional[bool] = None
        self.sync_watcher = sync.SyncWatcher()
        self._sync_busy = False
        self._sync_problem = ""                              # already reported; a retry must not repeat it every 30 seconds
        self._backup_busy = False
        self.throttle = Throttle()
        self.hover_budget = HoverBudget(self.config.get("hover_allow_llm"), self.config.get("hover_llm_per_minute"))
        self.host_reader = HostReader()
        data = cfg_mod.data_dir()
        self.corrections = Corrections(data / "corrections.json")
        self.ctl.services.corrections = self.corrections
        self.pack_store = PackStore(data / "packs", cfg_mod.APP_VERSION)
        self.tm: Optional[TranslationMemory] = None
        self._tm_persist: Optional[bool] = None
        self._selection_busy = False
        self.watch = WatchController(self)
        self.guide = GuideController(self)
        self.apply_memory()
        self.apply_packs()
        self.apply_language()
        self.apply_domains()
        self.apply_theme_state()
        self._theme_timer = QTimer(self)
        self._theme_timer.timeout.connect(self._poll_theme)
        self._theme_timer.start(THEME_POLL_MS)
        self._maintenance = QTimer(self)
        self._maintenance.timeout.connect(self.maintenance)
        self._maintenance.start(MAINTENANCE_MS)
        self._hover_timer = QTimer(self)
        self._hover_timer.timeout.connect(self._hover_tick)
        self.apply_hover()
        QTimer.singleShot(1500, self.keep_ocr_ready)
        QTimer.singleShot(2500, self.maintenance)
        QTimer.singleShot(4000, self.startup_update_check)
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(lambda: self.startup_update_check())
        self._update_timer.start(UPDATE_POLL_MS)
        if not self.config.get("onboarding_done"):
            QTimer.singleShot(1200, self.run_onboarding)

    # ------------------------------------------------------------------ settings applied live
    def apply_language(self) -> None:
        i18n.set_language(i18n.resolve_language(self.config.get("ui_language")))

    def apply_domains(self) -> None:
        context_detector.set_custom_domains(self.config.get("custom_domains"))

    def detect_context(self, hwnd: int = 0):
        """The context of the foreground window, or of ``hwnd`` (hover): the ONE entry point for every feature.

        Precedence (core.web_context.resolve): user web rules > user app rules > built-in web rules >
        process list > title hints. The manual domain lock of the popup is applied later by the overlay.
        Optionally the browser's host is read through UI Automation (``web_context_uia``, off by default,
        150 ms hard timeout, reduced to a hostname at once).
        """
        fg = context_detector.get_window_context(hwnd) if hwnd else context_detector.get_foreground_context()
        host = ""
        if self.config.get("web_context_uia") and fg.process_name in web_context.BROWSER_PROCESSES:
            host = self.host_reader.read_host(fg.process_name, hwnd or context_detector.get_foreground_hwnd())
        app_rules = context_detector.sanitize_app_rules(self.config.get("app_rules"))
        for proc, prof in sanitize_app_profiles(self.config.get("app_profiles"), self._valid_domains()).items():
            if "domain" in prof:
                app_rules[proc] = prof["domain"]                  # a profile's domain is an application rule
        ctx = web_context.resolve(
            fg.process_name, fg.window_title, host,
            user_rules=web_context.rules_from_config(self.config.get("web_rules")), app_rules=app_rules).context
        if self.config.get("sensitive_guard") and match_sensitive(
                ctx.process_name, ctx.window_title, self.config.get("sensitive_processes"),
                self.config.get("sensitive_titles")):
            ctx = replace(ctx, sensitive=True)                   # no history, no memory persistence, no online engine
        return ctx

    def apply_theme_state(self) -> None:
        light = winsys.apps_use_light_theme()
        self._system_dark = (light is False)
        styles.set_system_dark(bool(self._system_dark))
        styles.set_accent_override(winsys.accent_hex() if self.config.get("use_accent_colour") else None)

    def _poll_theme(self) -> None:
        if self.config.get("theme") != cfg_mod.THEME_SYSTEM:
            return
        light = winsys.apps_use_light_theme()
        dark = (light is False)
        if dark != self._system_dark:
            self.apply_theme_state()
            self.ctl.refresh_theme()

    def rebuild_engines(self) -> None:
        """The built-in Google chain of the translator while only Google is enabled; the user's engines otherwise."""
        order = self.config.get("translation_engines")
        translator = self.ctl.services.translator
        if is_default_chain(order):
            translator.chain = None
            return
        translator.chain = build_chain(order, self.config.get("engine_settings"), self.meter)

    def apply_ocr(self) -> None:
        ocr = self.ctl.ocr
        if isinstance(ocr, AutoOcr):
            ocr.configure(self.config.get("ocr_engine"), self.config.get("ocr_languages") or [])
            self.keep_ocr_ready()

    def keep_ocr_ready(self) -> None:
        """After the start and after a change of the settings: load the OCR models before the first capture asks for them."""
        ocr = self.ctl.ocr
        if isinstance(ocr, AutoOcr):
            ocr.keep_ready = bool(self.config.get("ocr_keep_ready"))
            if ocr.keep_ready:
                self.pool.start(_FuncJob("prepare", ocr.warm_up, self.signals))

    def ocr_availability(self) -> Dict[str, bool]:
        ocr = self.ctl.ocr
        return {i: b.is_available() for i, b in ocr.backends.items()} if isinstance(ocr, AutoOcr) else {}

    def apply_autostart(self) -> None:
        want = self.config.get("autostart")
        if want != integration.is_autostart_enabled():
            if not integration.set_autostart(want):
                log.warning("could not change the autostart registry entry")

    # ------------------------------------------------------------ translation memory / packs / privacy flags
    def apply_memory(self) -> None:
        """(Re)open the translation memory: on disk only when ``tm_persist`` says so (auto = follows save_history)."""
        mode = self.config.get("tm_persist")
        persist = mode == "on" or (mode == "auto" and bool(self.config.get("save_history")))
        translator = self.ctl.services.translator
        translator.share_site_with_ai = bool(self.config.get("share_site_with_ai"))
        if self.tm is not None and persist == self._tm_persist:
            return
        old = self.tm
        try:
            self.tm = TranslationMemory(cfg_mod.data_dir() / "tm.sqlite" if persist else None)
        except Exception:  # noqa: BLE001 - a broken memory must never stop the app: fall back to memory only
            log.warning("translation memory unavailable", exc_info=True)
            self.tm = TranslationMemory(None)
            persist = False
        self._tm_persist = persist
        translator.tm = self.tm
        if old is not None:
            old.close()

    def apply_packs(self) -> None:
        """Lookup stores: Glossary -> enabled packs (user order) -> Database."""
        stores = [self.ctl.glossary, self.ctl.database] + self.pack_store.stores(self.config.get("pack_order"))
        self.ctl.services.translator.set_stores(stores)

    def clear_memory(self) -> None:
        if self.tm is not None:
            self.tm.clear()

    def clear_corrections(self) -> None:
        self.corrections.clear()

    def profile_for(self, context) -> dict:
        """The profile of the application in ``context`` (``{}`` = none)."""
        return resolve_profile(getattr(context, "process_name", ""),
                               sanitize_app_profiles(self.config.get("app_profiles"), self._valid_domains()))

    def apply_profile(self, context) -> dict:
        """Per-application profile for the capture that is starting: the OCR engine is applied here; engines, target
        language and compact mode go to the popup, whose jobs carry them. Returns the profile (``{}`` = none)."""
        profile = self.profile_for(context)
        ocr = self.ctl.ocr
        if isinstance(ocr, AutoOcr):
            ocr.configure(profile.get("ocr_engine") or self.config.get("ocr_engine"),
                          self.config.get("ocr_languages") or [])
        return profile

    def ocr_for(self, context):
        """An OCR service with the settings of this application's profile, separate from the one popups share: watch mode reads in
        the background and must not change the engine of a popup that belongs to another application."""
        ocr = self.ctl.services.ocr
        if not isinstance(ocr, AutoOcr):
            return ocr
        return AutoOcr(ocr.backends, self.profile_for(context).get("ocr_engine") or self.config.get("ocr_engine"),
                       self.config.get("ocr_languages") or [])

    def prepare_capture(self, context) -> None:
        """The user is about to select an area: load the OCR models meanwhile. The result does not depend on it."""
        ocr, translator = self.ocr_for(context), self.ctl.services.translator

        def work() -> None:
            if isinstance(ocr, AutoOcr):
                ocr.warm_up()
            translator.warm_up()
        self.pool.start(_FuncJob("prepare", work, self.signals))

    def _valid_domains(self):
        return set(context_detector.BUILTIN_DOMAIN_NAMES) | set(context_detector.CUSTOM_DOMAINS)

    # --------------------------------------------------------------------- selected text (no OCR)
    def translate_selection(self) -> None:
        """Hotkey / tray: translate the text selected in the foreground application.

        The context is detected BEFORE any key is sent (like the snipper), the grab runs off the GUI thread."""
        if self._selection_busy:
            return
        context = self.detect_context()
        anchor = QCursor.pos()
        processes = list(self.config.get("sensitive_processes"))
        titles = list(self.config.get("sensitive_titles"))
        guard = bool(self.config.get("sensitive_guard"))
        allow_copy = not self.config.get("selection_uia_only")
        mods = tuple(p for p in str(self.config.get("selection_hotkey") or "").lower().split("+")
                     if p in ("ctrl", "shift", "alt", "win")) or ("ctrl", "shift")

        def work():
            from ui.selection_grab import WindowsPlatform
            result = grab_selection(
                WindowsPlatform(), hotkey_modifiers=mods, allow_copy=allow_copy,
                is_sensitive=lambda fg: bool(guard and match_sensitive(fg.process, fg.title, processes, titles)))
            return result, context, anchor
        self._selection_busy = True
        self.pool.start(_FuncJob("selection", work, self.signals))

    def on_settings_changed(self) -> None:
        self.apply_memory()
        self.apply_packs()
        self.apply_language()
        self.apply_domains()
        self.apply_theme_state()
        self.rebuild_engines()
        self.apply_ocr()
        self.apply_autostart()
        self.apply_hover()
        self.ctl.refresh_theme()
        self.maintenance()

    # ----------------------------------------------------------------------------- native hotkeys
    def install_native_hotkeys(self):
        if self.native is None and self.config.get("hotkey_backend") in ("auto", "native"):
            try:
                from ui.hotkeys_native import install_native_hotkeys
                self.native = install_native_hotkeys(self.ctl.app, self.ctl.app.quit)
            except Exception:  # noqa: BLE001 - fall back to the keyboard hook
                log.warning("native hotkeys unavailable", exc_info=True)
                self.native = None
        return self.native

    # ------------------------------------------------------------------------------------ study
    def open_study(self) -> None:
        if self.study_window is None or not self.study_window.isVisible():
            from ui.study_window import StudyWindow
            self.study_window = StudyWindow(self.ctl.glossary, self.config, speech=self.ctl.services.speech,
                                            data_dir=cfg_mod.data_dir())
            self.study_window.restore_geometry()
        self.study_window.show()
        self.study_window.bring_to_front()

    # ------------------------------------------------------------------------------------- lens
    def toggle_lens(self) -> None:
        if self.lens is not None and self.lens.isVisible():
            self.lens.dismiss()
            return
        self.show_lens()

    def hide_lens(self) -> None:
        if self.lens is not None and self.lens.isVisible():
            self.lens.dismiss()

    def show_lens(self) -> None:
        """Put the translations of the last capture over the original text."""
        from ui.lens import LensOverlay
        overlay = self.ctl.overlay
        payload = overlay.lens_payload() if overlay is not None else None
        if payload is None or overlay.capture_rect is None:
            self.ctl.notify(i18n.tr("ui.lens_nothing"))
            return
        image, blocks = payload
        rect = overlay.capture_rect
        qrect = rect if isinstance(rect, QRect) else QRect(*rect)
        if self.lens is None:
            self.lens = LensOverlay()
        self.lens.show_items(blocks, image, qrect)

    # --------------------------------------------------------------------------- hover translate
    def apply_hover(self) -> None:
        self.hover_budget.configure(self.config.get("hover_allow_llm"), self.config.get("hover_llm_per_minute"))
        if self.config.get("hover_translate"):
            self._hover_timer.start(HOVER_POLL_MS)
        else:
            self._hover_timer.stop()
            if self.hover_card is not None:
                self.hover_card.hide()

    def _hover_tick(self) -> None:
        from ui.lens import hover_capture_rect, modifier_down
        if self._hover_busy or not modifier_down(self.config.get("hover_modifier")):
            return                                          # one at a time: without a network each request takes seconds
        pos = QCursor.pos()
        self.throttle.moved((pos.x(), pos.y()))
        if not self.throttle.ready():
            return
        self.throttle.consumed()
        from ui.snipper import capture_rect, qimage_to_pil
        if self.hover_card is not None:
            self.hover_card.hide()                          # never grab our own card
        hwnd = context_detector.get_window_at_cursor()      # the hovered window need not be the foreground one
        ctx = self.detect_context(hwnd)
        if hwnd and not ctx.process_name:
            return                                          # our own window, or an app whose limits cannot be known
        allowed = self.profile_for(ctx).get("engines")
        region = hover_capture_rect(pos)
        qimg = capture_rect(region)
        if qimg is None:
            return
        image = qimage_to_pil(qimg)
        target = self.config.get("last_target_lang")
        services = self.ctl.services
        dpr = image.width / max(1, region.width())                  # grabbed pixels per logical pixel
        point = cursor_in_image((pos.x(), pos.y()), (region.x(), region.y()), dpr)
        budget = self.hover_budget

        def work():
            result = services.ocr.recognize(image)
            line = hover_line(result, point, 12.0 * dpr)             # the block under the cursor, never "the longest line"
            if not line:
                return None
            tr = services.translator.translate_texts([line], target, ctx, engines=restrict(budget.engines(), allowed))[0]
            return (pos, f"{line}\n→ {tr.translated}") if tr.ok else None
        self._hover_busy = True
        self.pool.start(_FuncJob("hover", work, self.signals))

    # --------------------------------------------------------------------- sync, backups, updates
    def maintenance(self) -> None:
        self._maybe_backup()
        self._maybe_sync()

    def _backup_dir(self) -> Path:
        return cfg_mod.data_dir() / "backups"

    def _maybe_backup(self) -> None:
        hours = self.config.get("backup_interval_hours")
        folder = self._backup_dir()
        if self._backup_busy or not sync.backup_due(sync.last_backup_time(folder), hours, datetime.now()):
            return
        data = cfg_mod.data_dir()
        files = [self.ctl.glossary.path, self.ctl.database.path, data / "study_log.json", data / "history.json"]
        keep = self.config.get("backup_keep")
        self._backup_busy = True
        self.pool.start(_FuncJob("backup", lambda: sync.make_backup([f for f in files if f], folder, keep), self.signals))

    def _maybe_sync(self) -> None:
        folder = self.config.get("sync_folder")
        if not folder or self._sync_busy:
            return
        self._sync_busy = True
        data = cfg_mod.data_dir()
        self.pool.start(_FuncJob("sync", lambda: self.sync_watcher.run(self.ctl.glossary, folder, data), self.signals))

    def startup_update_check(self, force: bool = False) -> None:
        today = date.today().isoformat()
        if not force and (not self.config.get("update_check") or self.config.get("last_update_check") == today):
            return
        repo = self.config.get("update_repo")
        self.pool.start(_FuncJob("update_force" if force else "update",
                                 lambda: updates.check_for_update(cfg_mod.APP_VERSION, repo), self.signals))

    def _job_done(self, name: str, result) -> None:
        if name == "backup":
            self._backup_busy = False
            if isinstance(result, Exception):
                log.warning("backup failed: %s", type(result).__name__)
        elif name == "sync":
            self._sync_busy = False
            problem = (str(result) if isinstance(result, sync.SyncError) else type(result).__name__) if isinstance(result, Exception) else ""
            if problem and problem != self._sync_problem:
                log.warning("sync failed: %s", type(result).__name__)
                if isinstance(result, sync.SyncError):
                    self.ctl.notify(i18n.tr("sync.failed", reason=problem))
            self._sync_problem = problem
            if isinstance(result, sync.SyncReport) and result.conflicts:
                self.ctl.notify(i18n.tr("sync.conflicts", n=result.conflicts, file=result.conflict_file))
        elif name in ("update", "update_force"):
            if name == "update" and not isinstance(result, Exception):
                self.config.update(last_update_check=date.today().isoformat())
            if isinstance(result, updates.ReleaseInfo):
                self._announce_update(result)
            elif name == "update_force" and isinstance(result, Exception):
                self.ctl.notify(i18n.tr("update.failed"))
            elif name == "update_force":
                self.ctl.notify(i18n.tr("update.latest"))
        elif name == "selection":
            self._selection_busy = False
            if isinstance(result, Exception):
                log.warning("selection capture failed: %s", type(result).__name__)
                self.ctl.notify(i18n.tr("sel.unavailable"))
            else:
                grabbed, context, anchor = result
                if grabbed.ok:
                    self.ctl.show_text_popup(grabbed.text, context, anchor, origin="selection")
                else:
                    self.ctl.notify(i18n.tr(f"sel.{grabbed.status.value}"))
        elif name == "hover":
            self._hover_busy = False
            if isinstance(result, Exception):
                log.warning("hover translate failed: %s", type(result).__name__)
            if not isinstance(result, tuple):
                return
            from ui.lens import HoverCard
            if self.hover_card is None:
                self.hover_card = HoverCard()
            self.hover_card.show_near(result[0], result[1])

    def _announce_update(self, info) -> None:
        box = QMessageBox(QMessageBox.Information, cfg_mod.APP_NAME, i18n.tr("update.available", version=info.version))
        box.setDetailedText(info.notes)
        open_btn = box.addButton(i18n.tr("update.open"), QMessageBox.AcceptRole)
        box.addButton(i18n.tr("close"), QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl(info.url))          # the user downloads it themselves: nothing is silent

    def open_backup_folder(self) -> None:
        folder = self._backup_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ---------------------------------------------------------------- diagnostics / onboarding
    def diagnostics_text(self, traceback_text: str = "") -> str:
        log_file = cfg_mod.data_dir() / "app.log"
        tail = []
        try:
            tail = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
        except OSError:
            pass
        return diagnostics.build_report(
            self.config.values, app_version=cfg_mod.APP_VERSION, versions=diagnostics.package_versions(),
            counts={"database entries": len(self.ctl.database), "glossary entries": len(self.ctl.glossary)},
            traceback_text=traceback_text, log_tail=tail,
            extra={"OCR backends": ", ".join(i for i, ok in self.ocr_availability().items() if ok) or "none"})

    def copy_diagnostics(self, traceback_text: str = "") -> None:
        QApplication.clipboard().setText(self.diagnostics_text(traceback_text))
        self.ctl.notify(i18n.tr("copied"))

    def show_environment_check(self) -> None:
        import main as main_module
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                main_module.run_check()
            except Exception as exc:  # noqa: BLE001
                buf.write(f"check failed: {type(exc).__name__}\n")
        box = QMessageBox(QMessageBox.Information, cfg_mod.APP_NAME, "")
        box.setDetailedText(diagnostics.redact_paths(buf.getvalue()))
        box.setText(diagnostics.redact_paths(buf.getvalue()).splitlines()[0] if buf.getvalue() else "")
        box.exec_()

    @staticmethod
    def probe_tesseract(configured: str = "") -> Tuple[Optional[str], str, List[str]]:
        """(path, version, languages) of the Tesseract that would be used; the path is None when there is none that runs."""
        path = cfg_mod.find_tesseract(configured)
        if path is None:
            return None, "", []
        try:
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = path
            return path, str(pytesseract.get_tesseract_version()), list(pytesseract.get_languages(config=""))
        except Exception:  # noqa: BLE001 - a file that is not Tesseract, or a broken installation
            return None, "", []

    def run_onboarding(self) -> bool:
        """True when the user went through to the end, so the settings may have changed."""
        from ui.onboarding import OnboardingWizard
        wizard = OnboardingWizard(self.config, *self.probe_tesseract(self.config.get("tesseract_path")),
                                  probe=self.probe_tesseract)
        finished = bool(wizard.exec_())
        if finished:
            self.config.update(**wizard.values(), telemetry_prompted=True)
        self.ctl._apply_ocr_settings()                        # Tesseract may have been installed, or a wrong file tried
        if finished:
            self.ctl.telemetry.set_enabled(self.config.get("telemetry_enabled"))
            self.on_settings_changed()
            self.ctl.register_hotkey()
        else:
            self.config.update(onboarding_done=True)          # skipped: do not nag again; Settings can re-run it
        self._maybe_show_engine_hint()
        return finished

    def _maybe_show_engine_hint(self) -> None:
        """P0.6: say plainly, once, that the default engine is unofficial and offer alternatives."""
        from core.engine_hint import should_show_engine_hint
        tr = i18n.tr
        if not should_show_engine_hint(self.config.values, self.config.get("translation_engines") or []):
            return
        self.config.update(engine_hint_shown=True)
        try:
            self.ctl.tray.showMessage(tr("hint.engine_title"), tr("hint.engine_body"), QSystemTrayIcon.Information, 12000)
        except Exception:  # noqa: BLE001 - a hint must never break start-up
            pass

    def whats_new(self) -> None:
        try:
            changelog = (cfg_mod.BASE_DIR / "CHANGELOG.md").read_text(encoding="utf-8")     # bundled by build.spec
        except OSError:
            changelog = ""
        text = updates.notes_for_version(changelog, cfg_mod.APP_VERSION) or i18n.tr("whatsnew.missing")
        box = QMessageBox(QMessageBox.Information, cfg_mod.APP_NAME, i18n.tr("whatsnew.title", version=cfg_mod.APP_VERSION))
        box.setDetailedText(text)
        box.setText(i18n.tr("whatsnew.title", version=cfg_mod.APP_VERSION))
        box.exec_()

    # --------------------------------------------------------------------------- palette commands
    def handle_command(self, command_id: str) -> None:
        if command_id == "study":
            self.open_study()
        elif command_id == "database":
            self.ctl.open_database_manager()
        elif command_id == "theme":
            order = list(cfg_mod.THEME_NAMES)
            current = self.config.get("theme")
            self.config.update(theme=order[(order.index(current) + 1) % len(order)] if current in order else order[0])
            self.apply_theme_state()
            self.ctl.refresh_theme()
        elif command_id == "clear_history":
            self.ctl.history.clear()
            self.ctl.notify(i18n.tr("ok"))
        elif command_id == "lens":
            self.toggle_lens()
        elif command_id == "watch":
            self.ctl.toggle_watch()
        elif command_id == "guide":
            self.ctl.toggle_guide()
        elif command_id == "packs":
            self.ctl.open_packs()

    def shutdown(self) -> None:
        self._theme_timer.stop()
        self._maintenance.stop()
        self._update_timer.stop()
        self._hover_timer.stop()
        self.watch.stop()
        self.guide.stop()
        if isinstance(self.ctl.ocr, AutoOcr):
            self.ctl.ocr.cool_down()
        if self.tm is not None:
            self.tm.close()
        try:
            self.config.update(llm_usage=self.meter.as_dict())
        except Exception:  # noqa: BLE001
            pass
        if self.native is not None:
            self.native.registry.unregister_all()
