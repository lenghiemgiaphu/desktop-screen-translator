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

**Contextual UI Screen Translator** is a lightweight Windows tray app that combines screen OCR, foreground-app context, and a personal glossary into one fast workflow. It detects the active application (and browser site), adapts OCR for dark/light UIs and monospace code, and checks your glossary and translation memory before calling online or AI engines.

> For full architecture, configuration keys, OCR benchmarks, v3.x–v4.3.0 changes, and evidence status, see [`DESCRIPTION.md`](./DESCRIPTION.md) and [`docs/`](./docs/).

---

## Status and evidence

Read this before quoting any accuracy number from this project (details in [`DESCRIPTION.md`](./DESCRIPTION.md) section 0).

* **Dataset:** `data/uict/` was drafted by an AI assistant (`draft_ai`, no human review yet), so no accuracy result is reportable ([`DATASHEET.md`](./data/uict/DATASHEET.md)).
* **Application context, no gain shown for the hard rule:** on human translations of 17 open-source programs, choosing the word used by programs of the same domain did not match a held-out
  program more often than the most common word (Vietnamese -0.9 points, Chinese -1.6, both within the error).
  A softer weight, tested once on six other languages, gained 0.4 points (also within the error). See [`QUESTIONS.md`](./docs/research/QUESTIONS.md), RQ1b to RQ1d. On about 100 terms with several meanings the hard rule
  showed no gain either (RQ1d). A glossary that you write for your own application was not tested.
* **On-screen guide, finding supported, refusing refuted:** in lists of strings from open-source programs, a small trained model found the named label more often than the best baseline (RQ6, RQ7),
  but it could not tell reliably enough that a label is missing, also not with a second model as a check (RQ8). So neither model is part of the application.
* **Evaluations:** no user study has been run (`study/` holds protocol and scripts only), and real-screenshot OCR has not been annotated yet. Benchmarks in `DESCRIPTION.md` use synthetic images for tuning.
* **Speed:** on the owner's Windows computer with ten OCR languages, synthetic screens and no network, a capture takes 0.4 s (median) instead of 3.9 s ([`PERFORMANCE.md`](./docs/PERFORMANCE.md)). Real screens were not measured.
* **CI & tests:** all required GitHub Actions jobs pass on `main` — unit tests (Windows & Linux, Python 3.12 / 3.14), `ruff`, `mypy`, import smoke, research harness, `bandit`, and Windows Server 2025 offscreen Qt UI + 16 golden-image tests (`PyQt5 5.15.11`; `5.15.12` is excluded due to a Windows `QApplication` crash).
* **Desktop verification:** Windows-only interactions (hotkeys, tray, DWM, WinRT audio, UI Automation, installer) still follow [`docs/MANUAL_QA.md`](./docs/MANUAL_QA.md) until ticked off manually.
* **AI assistance:** disclosed in [`docs/AI_ASSISTANCE.md`](./docs/AI_ASSISTANCE.md).

---

## Screenshots

<div align="center">

| Result Overlay (Context + Readings + TTS) | Spaced-Repetition Study (SM-2) |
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

* **App & Site Context:** Detects the foreground app (`Code.exe`, `chrome.exe`, `figma.exe`, etc.) and browser site rules (GitHub → `IDE`, arXiv → `Academic`) to disambiguate UI terms (*Branch* in IDE vs. Office). **Scope:** context selects among terms your glossary, packs or the bundled database contain, and is passed to the optional AI engine; the default Google engine translates without it.
* **Adaptive OCR:** **Tesseract** (default), **Windows OCR**, and **RapidOCR (ONNX)** with dark-mode inversion, upscaling, monospace code repair, and layout-aware paragraph grouping.
* **Hybrid Translation Chain:** `Glossary → Domain Packs → Local DB → Translation Memory → Cache → Engine Chain` (Google default, MyMemory, LibreTranslate, Offline Argos, DeepL, Azure, Google Cloud with your own key, and context-aware AI/LLM) with fallback and circuit breaker.
* **CJK Readings & Speech (`🔊`):** Chinese Pinyin (optional `pypinyin`), built-in Korean Revised Romanization (zero extra deps), optional Japanese Romaji (`pykakasi`, Kana-gated), and Windows TTS with optional **WinRT OneCore** voices, automatic **SAPI5** fallback, and **`0.75x–1.25x`** speech-rate control.
* **UI & Productivity:** Multi-monitor High-DPI snipping, pinnable cards (`📌`), quick **note & tags** on saved entries, in-place **Lens**, hover-to-translate, **Watch mode** for captions and dialogues, an **on-screen guide** prototype that frames the button a tutorial step names, selected-text capture without OCR, 5 WCAG-checked themes, EN/VI interface, and `Ctrl+K` Command Palette.
* **Glossary & Study:** Digit-safe fuzzy matching, SM-2 flashcards, quiz mode, Anki (`.apkg` / CSV) & Markdown export, plus rolling backups and folder sync.
* **Safety & Research:** HTTPS endpoint policy (`netpolicy`), zip-bomb restore guards, password-manager guard rails, optional `keyring` secret storage, and a reproducible research harness (`python -m experiments.run_all`).

*Languages: English, Vietnamese, Chinese (Simplified/Traditional), Japanese, Korean, French, German, Spanish, Russian, Thai.*

---

## Installation

### 1. Install Tesseract OCR

Download the Windows installer from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) and select the OCR packs you need (e.g., `eng`, `vie`, `chi_sim`, `jpn`, `kor`). `tesseract.exe` is auto-detected.

### 2. Run from Source

```bash
git clone https://github.com/lenghiemgiaphu/desktop-screen-translator.git
cd desktop-screen-translator
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

* `requirements.txt` pins `PyQt5>=5.15.9,<5.15.12` to avoid a Windows `QApplication` crash (`0xC0000005`) in `5.15.12`.
* Optional extras (`keyring`, `winrt-Windows.Media.SpeechSynthesis`, `pypinyin`, `pykakasi`, Argos, RapidOCR, etc.) are documented with licences in [`requirements-extras.txt`](./requirements-extras.txt).
* Quick checks: `python main.py --demo` (offline synthetic flow), `python main.py --check` (environment diagnostics), `python -m pytest -q` (tests).

### 3. Build Standalone `.exe`

```bash
pip install -r requirements-dev.txt
python scripts/build_exe.py
```

Outputs `dist/ContextualUITranslator.exe` and `dist/SHA256SUMS.txt`. `build.spec` bundles `winrt` and `pykakasi` automatically **only when installed in the build environment** (default CI releases install `requirements-dev.txt` only). User data is stored in `%APPDATA%\ContextualUITranslator` (or `./data/` in portable mode).

---

## Hotkeys

| Hotkey | Action |
| :--- | :--- |
| `F8` | Capture screen region to translate. `Tab` changes the mode of the bar: area, Watch, Guide, Lens, selected text |
| `Ctrl+Shift+F8` | Re-translate last captured region |
| `Ctrl+Shift+F9` | Translate clipboard text |
| `Ctrl+Shift+F10` | Translate currently selected text (no OCR) |
| `Ctrl+Shift+F11` | Watch an area: translate it again whenever its text changes; press again to stop |
| `Ctrl+Shift+L` | Toggle in-place Lens overlay |
| `Ctrl+K` | Open Command Palette (in popup / manager) |

*All hotkeys are configurable in Settings. Left-click the tray icon for the Glossary Manager; double-click to capture.*

---

## Privacy

* **Screenshots** are processed in memory and never written to disk.
* **Google Translate** is the only online engine enabled by default (unofficial endpoint, no key); the official *Google Cloud (API key)* engine is separate ([setup](docs/ENGINES.md#google-cloud-translation-with-your-own-key)). All other online/AI engines are opt-in. API keys use **Windows Credential Manager** when `keyring` is installed (otherwise memory-only) and are never written to `config.json`.
* **Telemetry & update checks** are opt-in (off by default) and never send text, paths, or screenshots. See [`docs/PRIVACY_AND_TELEMETRY.md`](./docs/PRIVACY_AND_TELEMETRY.md).

---

## License

Source code is licensed under **MIT** — see [`LICENSE`](./LICENSE). Packaged binaries bundle PyQt5 and are distributed under **GPL-3.0-or-later** terms (optional `pykakasi` is also GPL-3.0 if installed/bundled); see [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md).