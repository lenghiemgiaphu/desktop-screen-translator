<div align="center">

# Contextual UI Screen Translator

**Press a hotkey, drag over any text on screen, and get a translation that knows *which application* you are looking at.**

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PyQt5-41CD52?style=flat-square&logo=qt&logoColor=white)](https://pypi.org/project/PyQt5/)
[![OCR](https://img.shields.io/badge/OCR-Tesseract-4B8BBE?style=flat-square)](https://github.com/UB-Mannheim/tesseract/wiki)
[![Target](https://img.shields.io/badge/Target-Windows%2010%2F11-0078D6?style=flat-square&logo=windows&logoColor=white)](#installation)
[![License](https://img.shields.io/badge/License-MIT-16A34A?style=flat-square)](./LICENSE)

[Screenshots](#screenshots) · [Features](#key-features) · [Quick Start](#installation) · [Hotkeys](#hotkeys) · [Privacy](#privacy) · [Full Documentation](./DESCRIPTION.md)

</div>

---

## Overview

**Contextual UI Screen Translator** is a lightweight Windows tray application that turns screen OCR + translation into a context-aware workflow. Instead of blindly translating isolated strings, it detects the active application (and browser site), adapts OCR to dark/light UIs and monospace code, and prioritizes your personal glossary before calling translation engines.

> For full architecture, OCR benchmarks, configuration keys, v3.x/v4.0 technical details, and honest evidence status, see [`DESCRIPTION.md`](./DESCRIPTION.md) and [`docs/`](./docs/).

---

## Status and evidence

Read this before quoting any number from this project (same honesty as [`DESCRIPTION.md`](./DESCRIPTION.md) section 0).

* **Dataset:** the UICT evaluation set (`data/uict/`) was drafted by an AI assistant. Every item is `draft_ai` and none has been reviewed by a human, so no accuracy result is reportable yet (counts: [`DATASHEET.md`](./data/uict/DATASHEET.md)).
* **No user study** has been run: only the protocol and analysis scripts exist (`study/`). **Real-screenshot OCR has not been evaluated**; the benchmark in `DESCRIPTION.md` is synthetic and was used for tuning.
* **Tests:** on the owner's Windows run of v4.0.0 `pytest` gave 1088 passed, 6 failed, 3 skipped and `mypy core/` 30 errors ([`CHANGELOG.md`](./CHANGELOG.md), "Verification on Windows"). For 4.0.1 the assistant's sandbox ran the stdlib `unittest` runner only (1124 OK, 6 skipped); `pytest`, the Qt tests, `ruff` and `mypy` have not been re-run on Windows.
* **Windows-only behaviour** (hotkeys, tray, DWM, TTS, UI Automation, installer) is unverified: no box in [`docs/MANUAL_QA.md`](./docs/MANUAL_QA.md) is ticked yet.
* **AI assistance** is disclosed in [`docs/AI_ASSISTANCE.md`](./docs/AI_ASSISTANCE.md). The project claims to test a narrow question (does application context help pick ambiguous UI terms?), not to beat general translation engines.

---

## Screenshots

<div align="center">

| Result Overlay (Context + Pinyin + TTS) | Spaced-Repetition Study (SM-2) |
| :---: | :---: |
| <img src="assets/result-overlay.png" alt="Result Overlay" width="420"/> | <img src="assets/study-mode.png" alt="Study Mode" width="420"/> |

| Translation History | Glossary Manager |
| :---: | :---: |
| <img src="assets/history.png" alt="Translation History" width="420"/> | <img src="assets/glossary-manager.png" alt="Glossary Manager" width="420"/> |

| Domain Packs | Settings (Academic Light) |
| :---: | :---: |
| <img src="assets/domain-packs.png" alt="Domain Packs" width="420"/> | <img src="assets/settings-light.png" alt="Settings Academic Light" width="420"/> |

</div>

<details>
<summary><b>View More Themes & System Tray Menu (Studio Dark · Midnight Glass · Sepia Paper)</b></summary>
<br/>
<div align="center">

| Studio Dark | Midnight Glass |
| :---: | :---: |
| <img src="assets/theme-studio-dark.png" alt="Studio Dark Theme" width="420"/> | <img src="assets/theme-midnight-glass.png" alt="Midnight Glass Theme" width="420"/> |

| Sepia Paper | System Tray Menu |
| :---: | :---: |
| <img src="assets/theme-sepia-paper.png" alt="Sepia Paper Theme" width="420"/> | <img src="assets/tray-menu.png" alt="System Tray Menu" width="280"/> |

</div>
</details>

---

## Key Features

* **App & Site Context-Awareness:** Detects the foreground app (`Code.exe`, `chrome.exe`, `figma.exe`, etc.) and browser site rules (e.g., GitHub → `IDE`, arXiv → `Academic`) to disambiguate UI terms (*Branch* in IDE vs. Office).
* **Adaptive Multi-Backend OCR:** Supports **Tesseract** (default), **Windows OCR**, and **RapidOCR (ONNX)**. Automatically handles dark-mode inversion, upscaling, monospace code repair, and paragraph grouping.
* **Hybrid Translation Chain:** Lookup order: `Glossary → Domain Packs → Local DB → Translation Memory → Cache → Engine Chain` (Google, MyMemory, LibreTranslate, Offline Argos, DeepL, Azure, and context-aware AI/LLM) with fallback & circuit breaker.
* **Interactive UI & Overlays:** Multi-monitor High-DPI snipping, pinnable result cards (`📌`), in-place **Lens** overlay, hover-to-translate, selected-text capture without OCR, Pinyin & Windows TTS (`🔊`), 5 WCAG-checked themes, and `Ctrl+K` Command Palette.
* **Personal Glossary & Study:** One-click `+ Save`, digit-safe fuzzy matching, SM-2 spaced repetition flashcards, quiz mode, and Anki (`.apkg` / CSV) / Markdown export.
* **Privacy, Safety & Research (v4.0):** Local-first processing, HTTPS endpoint policy (`netpolicy`), zip-bomb protection on restore, Credential Manager for API keys (optional `keyring`), password-manager guard rails, and a reproducible research harness (`python -m experiments.run_all`).

*Supported languages: English, Vietnamese, Chinese (Simplified/Traditional), Japanese, Korean, French, German, Spanish, Russian, Thai.*

---

## Installation

### 1. Install Tesseract OCR

Download the Windows build from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) and select the language packs you need (e.g., `eng`, `vie`, `chi_sim`, `jpn`). The app auto-detects `tesseract.exe`.

### 2. Run from Source

```bash
git clone https://github.com/lenghiemgiaphu/desktop-screen-translator.git
cd desktop-screen-translator
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

*(Optional: run `python main.py --demo` to try the flow offline on synthetic images, `python main.py --check` for environment diagnostics, or `python -m pytest -q` to run the test suite; see "Status and evidence" for the last measured result.)*

### 3. Build Standalone `.exe`

```bash
pip install -r requirements-dev.txt
python scripts/build_exe.py
```

Output: `dist/ContextualUITranslator.exe` + `dist/SHA256SUMS.txt`. User data is stored in `%APPDATA%\ContextualUITranslator` (or `./data/` in portable mode).

---

## Hotkeys

| Hotkey | Action |
| :--- | :--- |
| `F8` | Capture screen region to translate |
| `Ctrl+Shift+F8` | Re-translate last captured region |
| `Ctrl+Shift+F9` | Translate clipboard text |
| `Ctrl+Shift+F10` | Translate currently selected text (no OCR) |
| `Ctrl+Shift+L` | Toggle in-place Lens overlay |
| `Ctrl+K` | Open Command Palette (in popup / manager) |

*All hotkeys are configurable in Settings. Left-click the tray icon to open the Glossary Manager; double-click to capture.*

---

## Privacy

* **Screenshots** are processed in memory and never written to disk.
* **Only Google Translate** is enabled by default for unresolved lines (unofficial endpoint); all other online/AI engines are opt-in. API keys go to the **Windows Credential Manager** only if the optional `keyring` package is installed (`pip install keyring`); otherwise they stay in memory for the session. They are never written to `config.json`.
* **Telemetry & update checks** are strictly opt-in (off by default) and never collect text, paths, or screenshots. See [`docs/PRIVACY_AND_TELEMETRY.md`](./docs/PRIVACY_AND_TELEMETRY.md).

---

## License

Source code is licensed under **MIT** — see [`LICENSE`](./LICENSE). Packaged binary releases bundle PyQt5 and are distributed under **GPL-3.0-or-later** terms (see [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)).
