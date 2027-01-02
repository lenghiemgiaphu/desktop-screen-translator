<div align="center">

# Contextual UI Screen Translator

**Press a hotkey, drag over any text on screen, and get a translation that knows *which application* you are looking at.**

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PyQt5-41CD52?style=flat-square&logo=qt&logoColor=white)](https://pypi.org/project/PyQt5/)
[![OCR](https://img.shields.io/badge/OCR-Tesseract-4B8BBE?style=flat-square)](https://github.com/UB-Mannheim/tesseract/wiki)
[![Target](https://img.shields.io/badge/Target-Windows%2010%2F11-0078D6?style=flat-square&logo=windows&logoColor=white)](#installation)
[![License](https://img.shields.io/badge/License-MIT-16A34A?style=flat-square)](./LICENSE)

[Try the button finder in your browser](https://lenghiemgiaphu.github.io/desktop-screen-translator/finder.html) · [What it does](#what-it-does) · [Research](#research-what-the-evidence-says) · [How it works](#how-it-works) · [Install](#installation) · [Hotkeys](#hotkeys) · [Privacy](#privacy) · [Full documentation](./DESCRIPTION.md)

<img src="assets/generated/capture-flow.gif" alt="Animation: the capture bar appears, an area of four English menu labels is selected, and a window with their Vietnamese translations opens next to it" width="780"/>

<sub>The real windows of version 4.3.0 on a drawn demo screen, rendered on Linux. The pauses are chosen for reading, not measured. <a href="#about-the-pictures">About the pictures</a></sub>

</div>

---

## Why this project

Text on a screen is short and has no sentence around it. *Branch* is a line of development in a code editor and an office of a company in a spreadsheet; a translator that sees only the word has to guess.
This Windows tray app reads the screen, looks at **which program** the text comes from, and asks your own glossary before any online engine:

| *Branch* and *Merge* in a code editor | *Branch* and *Merge* in a spreadsheet |
| :---: | :---: |
| <img src="assets/generated/context-editor.png" alt="In a code editor, Branch is translated as a branch of source code and Merge as merging branches" width="420"/> | <img src="assets/generated/context-spreadsheet.png" alt="In a spreadsheet, Branch is translated as a company branch and Merge as merging cells" width="420"/> |

The project has two halves, and both are in this repository:

* **A desktop application** in Python and PyQt5: capture on several High-DPI monitors, three text-recognition backends, eleven languages, a chain of translation engines, and tests on Windows and Linux.
* **A series of experiments** with hypotheses and limits written down before each run. **Several of them failed**, and the results below say so: the picture above shows a mechanism, not a proven advantage.

---

## What it does

### One key, five modes

`F8` freezes the screen and shows a small bar. Dragging translates an area; `Tab` changes the mode.

<div align="center">
<img src="assets/generated/mode-bar.png" alt="The capture bar with the modes Area, Watch, Guide, Lens and Selected text over a dimmed screen" width="700"/>
</div>

| Watch: follows text that changes | Guide: frames the button that a tutorial names |
| :---: | :---: |
| <img src="assets/generated/watch-mode.png" alt="Watch mode marks an area of a code editor and shows its translation on a card below it" width="420"/> | <img src="assets/generated/guide.png" alt="The instruction Click Site Settings, and a frame around the Vietnamese label on the screen" width="420"/> |
| *"9 files changed" is answered by the translation memory, which has seen "3 files changed" once. No engine is asked.* | *The tutorial is English, the program is Vietnamese. This is a prototype: it compares strings and frames nothing when no label is close enough.* |

The other two modes are **Lens**, which puts the translation over the original text, and **Selected text**, which needs no text recognition.

### Results you can keep

| History, by day | Glossary and database |
| :---: | :---: |
| <img src="assets/generated/history.png" alt="The history window with four captures and the lines of the selected one" width="420"/> | <img src="assets/generated/glossary-manager.png" alt="The database window with English terms, Vietnamese translations, Pinyin and domains" width="420"/> |

| Domain packs | Spaced repetition with Pinyin |
| :---: | :---: |
| <img src="assets/generated/domain-packs.png" alt="Three installed starter packs, each marked as not reviewed" width="420"/> | <img src="assets/generated/study-mode.png" alt="A study card: Bookmarks and lists, its Chinese translation and Pinyin, and four grades with the days until the next review" width="420"/> |

### Settings that explain themselves

| Appearance | Translation engines |
| :---: | :---: |
| <img src="assets/generated/settings-appearance.png" alt="Settings, page Appearance, with pictures of the themes" width="420"/> | <img src="assets/generated/settings-engines.png" alt="Settings, page Translation engines, with only Google switched on and a note that it sends text off the computer" width="420"/> |

| The same page in Vietnamese, dark theme | First-run guide |
| :---: | :---: |
| <img src="assets/generated/settings-vietnamese.png" alt="Settings in Vietnamese with the theme Studio Dark" width="420"/> | <img src="assets/generated/first-run.png" alt="First-run guide, step 2: the capture key and the bar that it opens" width="420"/> |

<details>
<summary><b>The result window in four themes</b></summary>
<br/>

| Academic Light | Studio Dark |
| :---: | :---: |
| <img src="assets/generated/overlay-academic_light.png" alt="Result window, Academic Light" width="380"/> | <img src="assets/generated/overlay-studio_dark.png" alt="Result window, Studio Dark" width="380"/> |

| Midnight Glass | Sepia Paper |
| :---: | :---: |
| <img src="assets/generated/overlay-midnight_glass.png" alt="Result window, Midnight Glass" width="380"/> | <img src="assets/generated/overlay-sepia_paper.png" alt="Result window, Sepia Paper" width="380"/> |

</details>

<details>
<summary><b>All features</b></summary>

* **Context:** the foreground program (`Code.exe`, `chrome.exe`, `figma.exe`, ...) and rules for websites (GitHub is `IDE`, arXiv is `Academic`). It selects among the terms that your glossary, the packs or the bundled database contain,
  and is passed to the optional AI engine; the default Google engine translates without it.
* **Text recognition:** Tesseract (default), Windows OCR and RapidOCR (ONNX), with dark-mode inversion, upscaling, repair of monospace code, and grouping of lines into paragraphs.
* **Engines:** Google (default), MyMemory, LibreTranslate, offline OPUS-MT models (downloaded from Settings), DeepL, Azure, Google Cloud with your own key, and AI models, with fallback when one fails.
* **Chinese, Korean and Japanese:** Pinyin (optional `pypinyin`), Korean romanization (built in), Romaji (optional `pykakasi`), and speech through Windows voices at 0.75x to 1.25x.
* **Daily use:** pinnable result windows, notes and tags, hover to translate, five theme choices with checked contrast, an interface in English and Vietnamese, and a command palette (`Ctrl+K`).
* **Learning:** fuzzy glossary search that never confuses numbers, SM-2 flashcards, a quiz, export to Anki and Markdown, backups and folder sync.
* **Safety:** a policy that asks for HTTPS endpoints, limits against zip bombs, no history and no online engine for password managers, API keys in Windows Credential Manager.

*Languages: English, Vietnamese, Chinese (Simplified and Traditional), Japanese, Korean, French, German, Spanish, Russian, Thai.*

</details>

---

## Research: what the evidence says

Every hypothesis, limit and correction is in [`QUESTIONS.md`](./docs/research/QUESTIONS.md), every number in [`results/`](./results/README.md). The charts and the dots below are drawn from those files by `scripts/make_readme_charts.py` and `scripts/make_diagrams.py`.
The [paper](./docs/research/paper/technical-report.tex) (LaTeX, five pages) tells it in one piece. The data are translations that people wrote for open-source programs. The experiments have not been peer reviewed.

<div align="center">
<img src="assets/diagrams/research-map.svg" alt="Study A: no useful gain in five tests. Study B: finding a button is supported in all languages, reliable refusing in none. Study C with users and the test on real screens have not been run" width="780"/>
</div>

<details>
<summary><b>How a question is tested</b></summary>
<br/>
<div align="center">
<img src="assets/diagrams/research-process.svg" alt="Five steps: write down the hypothesis and what would refute it, tune on development data, freeze, run the test, report. A result may raise a new question" width="780"/>
</div>
</details>

### 1. Does knowing the program's domain help to choose the word?

**No gain was shown, in any of three experiments.** To guess a program's human translation from the other programs, following only those of the *same domain* did not match more often than taking the word that *most programs* use.

<div align="center">
<img src="assets/charts/rq1-context.svg" alt="Six differences between a rule that knows the domain and the most common translation, from -2.6 to +0.4 points; no interval lies above zero" width="780"/>
</div>

A fourth experiment asked a small local language model. Telling it the program's name showed no gain (+1.5 points, 95 % interval -0.1 to 3.2). Nor did a term saved earlier, when it came up inside a longer label: it helped where the program's translators had used the same word and did as much harm where they had not.

The application keeps its rule, but nothing here claims that it makes translations better. Names and terms with one meaning were not tested.

### 2. Can a small model find the button that an English tutorial names?

**Finding works better than the baselines.** A multilingual encoder, trained on nine programs and tested on four others, found the named label more often than the best baseline: as its first choice in Vietnamese and Chinese, and among its first three in six other languages.

<div align="center">
<img src="assets/charts/rq6-rq7-finding.svg" alt="In eight languages the trained encoder finds the right label more often than the best baseline, by 3.9 to 9.5 points" width="780"/>
</div>

**Knowing when to stay silent does not work well enough.** If the button is not on the screen, the model tends to point at a close relative. A second model that checks the answer was tested on six new programs and still missed the limits in every language.

**Marking up to three candidates is the better fallback, but not in Vietnamese.** On six more new programs this met the limits fixed in advance in seven of eight languages. Among the screens without the button, 35 to 54 % still got a mark there, and no person has tried choosing yet. [Try it in your browser](https://lenghiemgiaphu.github.io/desktop-screen-translator/finder.html), on any system and without an installation.

<div align="center">
<img src="assets/charts/rq8-refusing.svg" alt="With the checking model, no language reaches both limits: at least 60 percent right answers and at most 5 percent wrong ones" width="780"/>
</div>

A guide that points at the wrong button is worse than none, so **neither model is part of the application**.

### 3. What has not been shown

| Question | State |
| :-- | :-- |
| Do the learned memory (RQ2) and Watch mode (RQ4) save work? | Only checked on **synthetic** streams, as a test of the mechanism. In Watch mode, text over moving video was almost never read correctly; the new *Film subtitles* (RQ9) reads it in synthetic streams, not yet tested on a real film. |
| Is the tuned text recognition better on real screens (RQ3)? | **Not run.** No real screenshot has been annotated. |
| Does the app help people (RQ5)? | **Not run.** [`study/`](./study) holds the protocol and scripts only. |
| How good are the offline translations? | **Not measured.** About 50 lines were looked at: English to Vietnamese is usable, short Chinese labels are poor ([`ENGINES.md`](./docs/ENGINES.md#offline-translation)). |
| Are the bundled terms right? | The dataset [`data/uict/`](./data/uict/DATASHEET.md) is a draft that **no person has reviewed**, so no accuracy number is taken from it. The starter packs are not reviewed either. |
| How fast is a capture? | On the owner's Windows computer with ten OCR languages, **synthetic screens and no network**: 0.4 s (median) instead of 3.9 s before 4.3.0 ([`PERFORMANCE.md`](./docs/PERFORMANCE.md)). Real screens were not measured. |
| Does every Windows feature work on a real desktop? | Hotkeys, tray, voices, installer and the windows redrawn in 4.3.0 need a check by hand: [`MANUAL_QA.md`](./docs/MANUAL_QA.md). |

---

## How it works

<div align="center">
<img src="assets/diagrams/how-it-works.svg" alt="The program and the recognised text go to your terms, then to the memory, the cache and the engines. Each line stops at the first step that knows it; only the engines can use the internet" width="780"/>
</div>

* **`core/` never imports Qt.** Recognition, lookup, memory and engines can be tested without a screen; a test enforces the rule.
* **Slow work stays off the interface thread.** Recognition and network calls run on a thread pool; hotkey callbacks only emit signals.
* **Sensitive programs stay local.** For password managers there is no history, no stored memory and no online engine.
* **Checked on every push:** unit tests on Windows and Linux (Python 3.12 and 3.14), `ruff`, `mypy`, `bandit`, the research harness, and interface tests with golden images on Windows.

More in [`ARCHITECTURE.md`](./docs/ARCHITECTURE.md), [`DECISIONS.md`](./docs/DECISIONS.md) and [`CODE_TOUR.md`](./docs/CODE_TOUR.md).

---

## Installation

### 1. Install Tesseract OCR

Download the Windows installer from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) and select the OCR packs you need (e.g., `eng`, `vie`, `chi_sim`, `jpn`, `kor`). `tesseract.exe` is auto-detected.

### 2. Get the application

**Download:** `ContextualUITranslator.exe` from the [latest release](https://github.com/lenghiemgiaphu/desktop-screen-translator/releases/latest), with its checksum in `SHA256SUMS.txt`. The file is not signed, so Windows may warn about it or block it.
Version 4.3.2 does not contain offline translation and *Film subtitles* yet; for these, run from source.

**Or run from source:**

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

### 3. Build the `.exe` yourself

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
| `Ctrl+Shift+F11` | Watch an area: translate it again whenever its text changes; press again to stop. *Film subtitles* on its card reads subtitles over a moving picture |
| `Ctrl+Shift+L` | Toggle in-place Lens overlay |
| `Ctrl+K` | Open Command Palette (in popup / manager) |

*All hotkeys are configurable in Settings. Left-click the tray icon for the Glossary Manager; double-click to capture.*

---

## Privacy

* **Screenshots** are processed in memory and never written to disk.
* **Google Translate** is the only online engine enabled by default (unofficial endpoint, no key); the official *Google Cloud (API key)* engine is separate ([setup](docs/ENGINES.md#google-cloud-translation-with-your-own-key)). All other online/AI engines are opt-in; MyMemory needs no account and can answer when Google refuses requests. The *Offline* engine sends no text: only its download button contacts huggingface.co. API keys use **Windows Credential Manager** when `keyring` is installed (otherwise memory-only) and are never written to `config.json`.
* **Telemetry & update checks** are opt-in (off by default) and never send text, paths, or screenshots. See [`docs/PRIVACY_AND_TELEMETRY.md`](./docs/PRIVACY_AND_TELEMETRY.md).

---

## About the pictures

No picture in this README is a photo of a real desktop. [`scripts/make_screenshots.py`](./scripts/make_screenshots.py) builds the application's **real windows** without a display (Linux, Qt's `offscreen` platform) and saves
what they paint; [`MANIFEST.json`](./assets/generated/MANIFEST.json) records how. Windows adds its own title bars, shadows and the Segoe UI font.

* The programs behind the windows are **drawings** with the caption "Synthetic demo screen". Tesseract really reads them, and the bundled glossaries and memory really translate them; no online engine is used.
* The history shows four invented captures. The study window holds one card.

---

## License

Most of the code was written with Claude (Anthropic); the [paper](./docs/research/paper/technical-report.tex) states who did what.

Source code is licensed under **MIT** — see [`LICENSE`](./LICENSE). Packaged binaries bundle PyQt5 and are distributed under **GPL-3.0-or-later** terms (optional `pykakasi` is also GPL-3.0 if installed/bundled); see [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md).
