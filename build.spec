# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Contextual UI Screen Translator (one-file .exe).

Build with:  python scripts/build_exe.py
(or)         pyinstaller build.spec --clean --noconfirm

Notes
-----
* ``database.json`` is the *seed* glossary. When frozen, ``config.BASE_DIR`` is the
  ``_MEIPASS`` extraction dir, so the file is bundled at the root (``"."``) and
  ``main.py`` copies it into the user-data folder on first run.
* User data (``config.json``, ``history.json``, ``database.json``, ``app.log``,
  ``session.lock``) lives in ``%APPDATA%\\ContextualUITranslator`` (see
  ``config.data_dir``): always writable, survives updates, never bundled.
* Tesseract: by default it is NOT bundled; the app auto-discovers an installed copy
  (``config.find_tesseract``) or uses the path set in Settings. To ship a fully
  standalone build, copy a complete Tesseract install (``tesseract.exe``, its DLLs and
  the ``tessdata`` folder with the language packs) into ``vendor/tesseract/`` before
  building; it is then bundled to ``_MEIPASS/tesseract`` and found automatically
  (``TESSDATA_PREFIX`` is set by ``config.configure_tessdata``). Mind Tesseract's
  Apache-2.0 licence when redistributing it.
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH)

# pypinyin keeps its dictionaries in pure-Python submodules (pinyin_dict, phrases_dict, ...) that
# are imported lazily; collect them all so Pinyin works offline in the frozen .exe.
pypinyin_modules = collect_submodules("pypinyin")
pypinyin_data = collect_data_files("pypinyin")

# Optional extras that PyInstaller cannot see on its own. Each call returns [] when the package is not installed.
# winrt-* is loaded through importlib (Windows OCR, OneCore speech).
winrt_modules = collect_submodules("winrt")
winrt_binaries = collect_dynamic_libs("winrt")
# Offline translation. The DLLs are opened by path from the folder of the package, so they must stay in that folder.
ct2_binaries = collect_dynamic_libs("ctranslate2")
# pykakasi dictionaries (Japanese readings). pykakasi is GPL-3.0: install it here only if the release may ship it.
pykakasi_data = collect_data_files("pykakasi")

datas = [
    # Seed glossary -> _MEIPASS/database.json (resolved via config.BASE_DIR).
    (str(ROOT / "database.json"), "."),
    # v3.1 starter domain packs (imported by hand from the Domain Packs window).
    (str(ROOT / "starter_packs"), "starter_packs"),
    # The tick of the check boxes (ui/styles.py).
    (str(ROOT / "ui" / "pictures"), "ui/pictures"),
    # Tray > "What's new" shows the section of the running version.
    (str(ROOT / "CHANGELOG.md"), "."),
] + pypinyin_data + pykakasi_data
vendored_tesseract = ROOT / "vendor" / "tesseract"
if vendored_tesseract.is_dir():
    datas.append((str(vendored_tesseract), "tesseract"))

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=winrt_binaries + ct2_binaries,
    datas=datas,
    hiddenimports=[
        # PyQt5 (Qt plugins are auto-detected; list the modules we import).
        "PyQt5",
        "PyQt5.QtCore",
        "PyQt5.QtGui",
        "PyQt5.QtWidgets",
        "PyQt5.QtNetwork",
        "PyQt5.QtSvg",                     # vector icons (ui/icons.py)
        # Translation / OCR / fuzzy matching.
        "deep_translator",
        "deep_translator.google",
        "pytesseract",
        "thefuzz",
        "rapidfuzz",
        "rapidfuzz.fuzz",
        "keyboard",
        "pypinyin",
        "ctranslate2",                     # imported by name in core/engines/local_model.py
        "sentencepiece",
        # Optional extras: bundled only when installed in the build environment (see requirements-extras.txt).
        "keyring.backends.Windows",
        # Local modules (some are imported lazily inside functions).
        "config",
        "core",
        "core.command_palette",
        "core.corrections",
        "core.cpp_runtime",
        "core.packs",
        "core.placeholders",
        "core.selection",
        "core.sensitive",
        "core.tm",
        "core.web_context",
        "core.web_host",
        "ui.context_settings",
        "ui.packs_dialog",
        "ui.selection_grab",
        "sqlite3",
        "core.context_detector",
        "core.diagnostics",
        "core.engines",
        "core.engines.azure",
        "core.engines.base",
        "core.engines.chain",
        "core.engines.codes",
        "core.engines.deepl",
        "core.engines.google",
        "core.engines.google_cloud",
        "core.engines.http",
        "core.engines.libretranslate",
        "core.engines.local_model",
        "core.engines.llm",
        "core.engines.mymemory",
        "core.engines.offline",
        "core.engines.ratelimit",
        "core.engines.registry",
        "core.exporter_extra",
        "core.glossary_tools",
        "core.i18n",
        "core.integration",
        "core.lens_layout",
        "core.ocr",
        "core.offline_models",
        "core.ocr.base",
        "core.ocr.onnx_ocr",
        "core.ocr.selector",
        "core.ocr.tesseract",
        "core.ocr.uia",
        "core.ocr.windows_ocr",
        "core.secrets",
        "core.srs",
        "core.study",
        "core.sync",
        "core.updates",
        "core.winhotkey",
        "core.winsys",
        "core.exporter",
        "core.glossary",
        "core.history",
        "core.languages",
        "core.ocr_engine",
        "core.pipeline_events",
        "core.pronunciation",
        "core.session_guard",
        "core.telemetry",
        "core.text_utils",
        "core.translator",
        "ui",
        "ui.app_extras",
        "ui.detail_panel",
        "ui.dwm",
        "ui.effects",
        "ui.glossary_dialog",
        "ui.hotkeys_native",
        "ui.icon_data",
        "ui.icons",
        "ui.illustrations",
        "ui.key_capture",
        "ui.lens",
        "ui.offline_models_panel",
        "ui.onboarding",
        "ui.palette_dialog",
        "ui.result_card",
        "ui.pinnable",
        "ui.skeleton",
        "ui.study_window",
        "ui.toast",
        "ui.tools_dialogs",
        "ui.zorder",
        "ui.overlay",
        "ui.services",
        "ui.settings_dialog",
        "ui.snipper",
        "ui.styles",
        "ui.tts",
        "ui.workers",
    ] + pypinyin_modules + winrt_modules,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Heavy optional extras are excluded from the default one-file build to keep it small; install them in the
    # build environment and remove them from this list to bundle them (measure with scripts/dependency_sizes.py).
    excludes=["tkinter", "pytest", "IPython", "matplotlib", "argostranslate", "onnxruntime", "rapidocr_onnxruntime",
              "genanki", "openpyxl", "uiautomation",
              # Only the model converters of ctranslate2 use these.
              "torch", "transformers", "tensorflow"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="ContextualUITranslator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # GUI tray app: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
