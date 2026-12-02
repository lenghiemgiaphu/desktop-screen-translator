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

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

# pypinyin keeps its dictionaries in pure-Python submodules (pinyin_dict, phrases_dict, ...) that
# are imported lazily; collect them all so Pinyin works offline in the frozen .exe.
pypinyin_modules = collect_submodules("pypinyin")
pypinyin_data = collect_data_files("pypinyin")

datas = [
    # Seed glossary -> _MEIPASS/database.json (resolved via config.BASE_DIR).
    (str(ROOT / "database.json"), "."),
] + pypinyin_data
vendored_tesseract = ROOT / "vendor" / "tesseract"
if vendored_tesseract.is_dir():
    datas.append((str(vendored_tesseract), "tesseract"))

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # PyQt5 (Qt plugins are auto-detected; list the modules we import).
        "PyQt5",
        "PyQt5.QtCore",
        "PyQt5.QtGui",
        "PyQt5.QtWidgets",
        "PyQt5.QtNetwork",
        # Translation / OCR / fuzzy matching.
        "deep_translator",
        "deep_translator.google",
        "pytesseract",
        "thefuzz",
        "rapidfuzz",
        "rapidfuzz.fuzz",
        "keyboard",
        "pypinyin",
        # Local modules (some are imported lazily inside functions).
        "config",
        "core",
        "core.context_detector",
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
        "ui.glossary_dialog",
        "ui.overlay",
        "ui.services",
        "ui.settings_dialog",
        "ui.snipper",
        "ui.styles",
        "ui.tts",
        "ui.workers",
    ] + pypinyin_modules,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "IPython", "matplotlib"],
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
