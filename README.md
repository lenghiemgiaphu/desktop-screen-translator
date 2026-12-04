<div align="center">

# Contextual UI Screen Translator

**Press a hotkey, drag over any text on screen, and get a translation that knows *which application* you are looking at.**
Adaptive computer-vision OCR · context-weighted glossary · non-blocking hybrid translation · academic light / dark UI

*(Enhanced version of the original submission)*

Python · PyQt5 · Tesseract OCR · Win32 API (ctypes)

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PyQt5-41CD52?style=flat-square&logo=qt&logoColor=white)](https://pypi.org/project/PyQt5/)
[![OCR](https://img.shields.io/badge/OCR-Tesseract-4B8BBE?style=flat-square)](https://github.com/UB-Mannheim/tesseract/wiki)
[![Target](https://img.shields.io/badge/Target-Windows%2010%2F11-0078D6?style=flat-square&logo=windows&logoColor=white)](#8-installation)
[![Tests](https://img.shields.io/badge/unit%20tests-350%2B-16A34A?style=flat-square)](#7-testing)
[![License](https://img.shields.io/badge/License-MIT-16A34A?style=flat-square)](./LICENSE)

[Overview](#1-overview) · [Architecture](#3-architecture) · [Technical highlights](#4-technical-highlights) · [Evaluation](#6-experimental-evaluation) · [Install](#8-installation) · [Limitations](#11-limitations)

</div>

---

## 1. Overview

Screen Translator is a tray application (**left-click** the tray icon opens the Glossary Manager, **double-click** starts a capture; the right-click menu also has *Database Manager...*). Press **F8**, drag a rectangle over text anywhere (an IDE, a browser menu, a game, a PDF) and a floating window shows every recognised block with its translation.

It started as a single-file prototype (`snipping_tool.py`). This version is a modular rewrite that turns "OCR + translate" into a system with three ideas behind it:

1. **Context.** The app reads which program is in the foreground (`Code.exe`, `chrome.exe`, `figma.exe` ...) and uses it to disambiguate terminology. *Branch* is a Git branch in an IDE and a company branch in an office document, so the glossary returns a different translation for each.
2. **Adaptive vision.** Dark-mode UIs are detected from luminance and inverted, small captures are upscaled, passes are chosen from an estimated line count and the winner is picked by confidence-weighted coverage, not by "first non-empty output".
3. **Structure-aware text.** Word bounding boxes are rebuilt into lines, menu items keep their shortcuts, and wrapped sentences are merged into paragraphs so Google Translate sees a complete sentence.

### What changed from the prototype

| Area | Prototype | This version |
| :-- | :-- | :-- |
| Context | per-line `fuzz.ratio` only | foreground process detection, +10 / -10 context scoring, paragraph merging |
| Architecture | one 600+ line file | `core/` (Qt-free engine), `ui/`, `tests/`, `scripts/` |
| OCR | PSM 6 -> 7 -> 11, first non-empty wins | dark-mode inversion, adaptive scale, line-count-driven passes, confidence-weighted selection |
| Concurrency | OCR + HTTP on the GUI thread | `QThreadPool` / `QRunnable`, batched requests, LRU cache, timeout |
| Offline | silently returned the source text | explicit `Offline / Error` badge; glossary still works |
| UX | hard-coded Tesseract path, primary monitor, language reset on every scan | auto-discovery, settings dialog, multi-monitor + High-DPI, persistent `config.json`, `+ Save` to your glossary |
| Telemetry | none | **opt-in**, validated allow-list of numbers / enums only (no text, paths or screenshots), insert-only RLS + CHECK constraints on Supabase |
| Packaging | run from source | one-file PyInstaller `.exe` (`build.spec` + `scripts/build_exe.py`), data in `%APPDATA%`, SHA-256 checksums |
| Evidence | none | 350+ unit tests (incl. regression tests for every audited bug), CI on Windows + Linux, a reproducible CER / WER / latency benchmark |

---

## 2. Features

| Feature | Description |
| :-- | :-- |
| **Global hotkeys** | `F8` capture, `Ctrl+Shift+F8` re-translate the last region, `Ctrl+Shift+F9` translate clipboard **text** (all configurable; empty = disabled). Callbacks only emit Qt signals, so widgets are never touched from the keyboard-hook thread. Registration errors are reported in a tray balloon instead of crashing. |
| **Application context** | Foreground executable + window title via `ctypes`, mapped to `browser / ide / design / office / gaming / general`. |
| **Two stores** | The bundled **Database** (`database.json`, seed data) and your **Glossary** (`glossary.json`, only what you stored with *Save*). Lookup asks the Glossary first; on an equal score the Glossary wins. Badges read `Glossary • 100%` or `Local DB • 100%`. |
| **Context-weighted lookup** | Entries may carry `"context"`. Matching domain +10, conflicting domain -10. 100 % backward compatible. Saving matches on text **and** context, so *Branch* (IDE) and *Branch* (Office) stay two entries. |
| **Dark-mode handling** | Mean luminance < 110 -> automatic inversion so Tesseract always sees dark text on light paper. |
| **Confidence-scored multi-pass OCR** | `image_to_data` per pass; best pass chosen by confidence-weighted character mass. |
| **Layout grouping** | Wrapped lines become one paragraph; menu items, code lines and `item ... Ctrl+T` rows stay separate. |
| **Non-blocking pipeline** | OCR and translation run in worker threads; the window shows a loading state immediately. |
| **Hybrid translation** | Glossary -> LRU cache -> one batched Google request (per-line fallback, circuit breaker, timeout). |
| **Source badges** | `Local DB • 96% • IDE`, `Google`, `Cached`, `Offline / Error` plus `Context: Chrome (Browser)`. |
| **`+ Save`** | One click stores a result in your Glossary (`glossary.json`, tagged with the current app domain). The text is stored clean (no `…`, no `(Ctrl+X)`); saving twice stores nothing twice and the card says *Already saved*. The bundled `database.json` is never written by Save. |
| **Multi-monitor + High-DPI** | Captures every monitor; the crop is taken from the physical-resolution grab of the monitor holding the selection. |
| **Persistent settings** | `config.json` (auto-created) and a Settings dialog: hotkeys, Tesseract path, OCR packs, grouping, dark-mode inversion, local history on/off, telemetry opt-in. |
| **Academic Light / Studio Dark themes** | Token-driven theme engine (`ui/styles.py`). The default *Academic Light* palette is paper-inspired and every text/background pair is checked against WCAG AA (>= 4.5:1) by the unit tests. Switch in Settings -> Appearance. |
| **Three-band result cards** | Metadata pills (source, context, `+ Save`) / source row / divider + translation, with a dedicated Pinyin sub-line under whichever text is Chinese. |
| **Pin (`📌`)** | A pinned overlay stays where it is, ignores `Esc`, and is updated in place by new captures. |
| **Context domain lock** | A compact dropdown next to the context pill (`Auto, Academic, IDE, Office, Browser, Design, Gaming, General`) overrides the detected domain and re-translates immediately, e.g. to read a paper inside Chrome as `Academic`. |
| **History** | Last 100 translations, searchable, with source and context. Local only; can be switched off in Settings → Privacy. |
| **Pinyin** | Shown under whichever side is Chinese. A curated `pinyin` field of a glossary entry is kept; otherwise it is generated automatically with the optional `pypinyin` package (Google results, cache hits and glossary entries without Pinyin). `+ Save` stores it in your glossary. Without `pypinyin` the app simply shows no generated Pinyin. |
| **Read aloud (`🔊`)** | A speaker button on the source row and on the translation row reads the text with the Windows voices (no extra package). The text is sent to a PowerShell child process through stdin, never inside a command line; a new click or closing the window stops the previous speech. Needs Windows PowerShell and an installed voice for the language; otherwise the buttons are hidden or the default voice is used. |

Target languages: English · Vietnamese · Chinese (Simplified / Traditional) · Japanese · Korean · French · German · Spanish · Russian · Thai.

---

## 3. Architecture

```mermaid
flowchart LR
    A["Hotkey (F8)"] --> B["context_detector<br/>foreground exe + title"]
    B --> C["ui/snipper<br/>multi-monitor, High-DPI crop"]
    C --> D{{"QThreadPool worker<br/>(QRunnable)"}}
    D --> E["core/ocr_engine<br/>preprocess, passes, layout"]
    E --> F["core/translator<br/>glossary, LRU cache, batch Google"]
    F --> G["ui/overlay<br/>cards, badges, + Save"]
    G -. "+ Save" .-> H[("glossary.json")]
    F -. reads .-> H
    F -. reads .-> B[("database.json")]
    D -. "metadata only" .-> T["core/telemetry<br/>sanitize + queue"]
    T -. "HTTPS (opt-in)" .-> S[("Supabase<br/>RLS insert-only")]
```

```text
contextual-ui-translator/
├── main.py                     # entry point: single instance, tray, hotkeys, --check diagnosis
├── config.py                   # config.json manager, %APPDATA% data dir, Tesseract auto-discovery
├── core/                       # Qt-free engine (unit-tested and benchmarked headlessly)
│   ├── context_detector.py     # foreground process/title (ctypes) -> domain
│   ├── ocr_engine.py           # preprocessing, multi-pass OCR, bounding-box layout
│   ├── glossary.py             # context-weighted fuzzy matching + thread-safe persistence
│   ├── translator.py           # glossary -> LRU cache -> batched Google, offline handling
│   ├── exporter.py             # Anki CSV (UTF-8 BOM, formula-safe) and Markdown notes
│   ├── save_service.py         # Save scan results into the Glossary (clean text, language rules, one write)
│   ├── langguess.py            # offline source-language guess for Save (script, Latin heuristic, "und")
│   ├── glossary_view.py        # rows of the manager table: language pair per row, search, filters (Qt-free)
│   ├── undo.py                 # snapshot undo / redo stack (manager window)
│   ├── rescan.py               # Re-scan planning: snapshot vs live grab, thumbnail hash, blank detection
│   ├── telemetry.py            # validated allow-list, scrubbed error payloads, opt-in dispatcher
│   ├── pipeline_events.py      # builds the numbers-only translation_events row
│   ├── pronunciation.py        # automatic Pinyin (optional pypinyin) + voice-language guess for TTS
│   ├── session_guard.py        # crash detection via a lock file (no crash reporter)
│   ├── text_utils.py           # CJK spacing, shortcut repair, STEM symbol/spacing helpers, language guess
│   ├── metrics.py              # CER / WER
│   ├── history.py              # last-100 history store
│   └── languages.py            # supported languages + typed-name resolution
├── ui/
│   ├── snipper.py              # multi-monitor, High-DPI region selector
│   ├── overlay.py              # result cards, toolbar (Re-scan / Export / Glossary / Save), pin, domain lock, history view
│   ├── pinnable.py             # PinnableWindow mixin: pin, send-behind-on-deactivation, geometry; frameless edge resize
│   ├── zorder.py               # Windows z-order helpers (SetWindowPos, DwmFlush, capture exclusion); no-ops elsewhere
│   ├── workers.py              # QRunnable pipeline job + signals
│   ├── settings_dialog.py      # settings GUI (incl. Privacy section)
│   ├── glossary_dialog.py      # glossary manager (search, edit, import / export)
│   ├── tts.py                  # non-blocking, injection-safe text-to-speech (PowerShell, text via stdin)
│   ├── services.py
│   └── styles.py               # Qt-free token-driven themes (academic_light / studio_dark) + WCAG helper
├── tests/                      # unittest/pytest-compatible tests, incl. privacy + schema-contract regressions
│   └── ui/                     # offscreen Qt tests (pytest-qt); skipped when PyQt5 / pytest-qt are missing
├── scripts/
│   ├── benchmark.py            # CER / WER / latency benchmark
│   ├── build_exe.py            # PyInstaller wrapper -> dist/ContextualUITranslator.exe + SHA256SUMS.txt
│   └── make_release_zip.py     # clean source zip (forward-slash paths, no user data)
├── build.spec                  # PyInstaller one-file spec
├── .github/workflows/ci.yml    # tests on Windows + Linux (3.9, 3.12), ruff, offscreen Qt tests on Windows
├── supabase/schema.sql         # telemetry tables, RLS, CHECK constraints, analytics views (p50/p95, D7, crash-free)
├── docs/                       # privacy & telemetry, audit report, benchmark results, manual QA, changelog
├── database.json               # bundled Database (31 curated entries, optional "context" field); glossary.json is created in the data folder by the first Save
├── requirements.txt            # runtime (bounded versions)
├── requirements-dev.txt        # + pytest, pytest-qt, ruff, PyInstaller
├── pyproject.toml              # ruff configuration (narrow: real bugs only)
└── LICENSE
```

**Design principles**

- **Separation of concerns.** `core/` imports nothing from Qt, so the whole decision logic runs in CI-style tests and in the benchmark without a display. `ui/` is a thin layer on top.
- **Dependency injection.** `HybridTranslator` takes its network backend as a callable; tests use a fake backend to simulate batching, mismatches, timeouts and outages deterministically.
- **Fail visibly.** Network errors, a missing Tesseract and an unregisterable hotkey each produce a specific message; none is hidden behind a plausible-looking result.

---

## 4. Technical highlights

### 4.1 Context-awareness

`core/context_detector.py` calls `GetForegroundWindow`, `GetWindowThreadProcessId` and `QueryFullProcessImageNameW` through `ctypes` (no extra dependency) **before** the snipping overlay appears, then maps the executable to a domain. Window-title hints cover host processes such as `ApplicationFrameHost.exe`.

`core/glossary.py` scores matches with fuzzy similarity and adjusts by context:

| Situation | Adjustment |
| :-- | :-- |
| entry `context` contains the active domain | **+10** (capped at 100) |
| entry targets other domains only | **-10** |
| entry is `global` / has no `context` / active domain is `general` | 0 |

A boost can only *re-rank* candidates: an entry must reach the similarity threshold (80) on text alone, so context never invents a match; a penalty can reject a borderline one.

```json
{
  "UI_015": { "en": "Branch", "vi": "Nhánh mã nguồn", "context": "ide" },
  "UI_016": { "en": "Branch", "vi": "Chi nhánh",       "context": "office" },
  "UI_010": { "en": "Extensions", "vi": "Tiện ích mở rộng", "context": ["browser", "ide"] }
}
```

### 4.2 Adaptive computer vision (`core/ocr_engine.py`)

1. **Dark-mode inversion.** Mean luminance of the grayscale capture < 110 -> invert.
2. **Adaptive upscaling.** 3x for strips shorter than 48 px, 2x for small captures, 1x for large ones.
3. **Contrast normalisation + Otsu.** If the 0.2-99.8 percentile spread is below 90, autocontrast and an Otsu threshold (pure NumPy) are applied. (Percentiles are deliberately robust to sparse text.)
4. **Projection-profile line counting.** The number of text rows decides which Tesseract modes run: single line -> PSM 7 + 6, several lines -> PSM 6 + 11.
5. **Fast path.** A first pass with mean confidence >= 88 is accepted immediately; otherwise the remaining pass runs and the winner is chosen by *confidence-weighted character mass* `sum(len(word) * (conf - 35) / 65)`. Mean confidence alone rewards a pass that reads *less* (one confident word beats six slightly less confident ones).
6. **Line-level gating.** Weak tokens are kept when their line holds a confident word (e.g. the mangled `Ctri+J` next to `Downloads`); a line of only weak tokens must still spell at least 4 letters/digits (so `main.py`, which Tesseract reads at ~0 confidence in monospace fonts, survives while 1-3 character icon noise does not).
7. **Gap-aware joining.** A space is inserted only if the pixel gap resembles one.
8. **UI-specific repair.** `Ctri+ Shift+ Del` -> `Ctrl+Shift+Del`; prose such as "hold shift + click" is left untouched.
9. **Fixed-pitch (monospace) repair.** A capture is treated as monospace only when two independent tests agree: the per-character width of whole words barely varies (CV <= 0.05; measured 0.001-0.042 for a code font vs >= 0.057 for proportional text) *and* the typical word gap is about one glyph cell. In such a capture the narrow `.` / `(` glyphs, which sit in a full-width cell, no longer look like spaces, so `glossary. lookup(text)` and `main. py` are re-glued (a real space measured >= 1.10 cells, the false splits 0.56-0.93). Proportional text is never touched, so `Finished. Next` keeps its space.
10. **Code / STEM token gating.** Weak but valid tokens survive the noise filters: code operators (`->`, `::`, `==`, `!=`), math symbols (`α β γ Δ Σ θ λ π Ω µ ∞ ≤ ≥ ≠ ≈`), short statements (`i++`, `x=1`) and an arithmetic operator standing *between* two operands (`lim x->0 ... = 1`). Border and icon noise at the edge of a row is still dropped.
11. **STEM spacing.** `f (x)` -> `f(x)`, `x _1` -> `x_1`, `O(n log n)` unchanged. Glue rules fire only when the pixel gap is *tighter than a word space* (0.45 glyph widths), so real spaces such as `for _ in x` or `a ^ b` are never removed.

### 4.3 Layout grouping

From word boxes the pipeline rebuilds lines, splits rows at very wide gaps (label ... value) while keeping a right-aligned shortcut attached to its label, then merges consecutive lines into a paragraph only if **all** hold: no trailing shortcut/ellipsis, not code-like (keywords, operators such as `->` `::` `==`, `self.`, `const`, file names, dotted identifiers), same font size, no left-edge indentation jump greater than 0.8 line heights unless the lines are centred (code / tree nesting is not wrapping), aligned left or centred, vertical gap within 0.55 line heights (0.9 if the next line clearly continues the sentence), and the previous line spans most of the block width. Results: a wrapped paragraph translates as one sentence, a menu stays one card per item.

### 4.4 Hybrid translation (`core/translator.py`)

`glossary -> LRU cache -> batch`. Uncached lines are joined into **one** request (split on newline, verified by count, per-line fallback otherwise). A circuit breaker limits a dead network to two failed calls, every call has a hard timeout, errors are never cached, and failures are reported as `Offline / Error` rather than disguised as translations. Glossary hits re-attach the original shortcut and ellipsis (`In…  (Ctrl+P)`).

### 4.5 UI correctness fixes

- The language box no longer reacts to every keystroke; only a confirmed choice (pick, Enter, focus-out) triggers a translation, and partial text never reaches the network or `history.json`.
- Returning from the History view neither re-translates nor writes a duplicate history entry.
- The captured image is processed in memory; no `capture.png` is written.

---

## 5. Usage

1. Press **`F8`** (or tray -> *Capture Screen to Translate*), drag over text, `Esc` / right-click cancels. `Ctrl+Shift+F8` captures the last region again (the result window hides itself first so it never OCRs its own translation); `Ctrl+Shift+F9` translates the text on the clipboard.
2. Pick a target language (type to filter, press Enter).
3. **Copy** the original or translation; **+ Save** stores the result in your Glossary (`glossary.json`).
4. **📌 Pin** keeps the window in place and lets the next capture update it; the dropdown beside the context pill locks the domain (e.g. *Academic*).
5. **History** shows the last 100 translations.

`python main.py --check` prints an environment diagnosis (missing packages, Tesseract path and packs, glossary, config, telemetry on/off). The device id and API key are hidden, so the output is safe to paste into a bug report.

---

## 6. Experimental evaluation

`scripts/benchmark.py` renders reproducible synthetic UI screenshots and compares three methods:

- **Raw Tesseract**: `image_to_string` with default settings.
- **Prototype pipeline**: the original app's OCR step (2x upscale + padding, PSM 6 -> 7 -> 11, first non-empty wins), re-implemented faithfully.
- **Adaptive pipeline**: this project.

```bash
python scripts/benchmark.py --samples 20 --seed 7 --baseline docs/benchmark_baseline_v1.json \
    --output docs/benchmark_results.md --json docs/benchmark_results.json
```

#### Experimental setup

- Date: 2026-11-26
- Platform: Linux 6.18.44-fc-v880, Python 3.12.3, Pillow 13.0.0
- Tesseract 5.3.4, OCR languages: `eng`
- Images: synthetic anti-aliased renders (not real screenshots)
- CJK case skipped (needs the `chi_sim` Tesseract pack and a CJK font)

#### OCR accuracy and latency

| Case | Method | CER | WER | Latency (ms, median) |
| :-- | :-- | --: | --: | --: |
| Light-mode menu + shortcuts (12-14 px) | Raw Tesseract | 23.9% | 24.7% | 125 |
| Light-mode menu + shortcuts (12-14 px) | Prototype pipeline | 1.1% | 6.4% | 171 |
| Light-mode menu + shortcuts (12-14 px) | Adaptive pipeline | 0.0% | 0.4% | 227 |
| Dark-mode menu + shortcuts (12-14 px) | Raw Tesseract | 28.4% | 33.7% | 187 |
| Dark-mode menu + shortcuts (12-14 px) | Prototype pipeline | 1.4% | 8.8% | 267 |
| Dark-mode menu + shortcuts (12-14 px) | Adaptive pipeline | 0.1% | 0.6% | 263 |
| Dark-mode IDE labels / code (monospace) | Raw Tesseract | 1.7% | 14.4% | 195 |
| Dark-mode IDE labels / code (monospace) | Prototype pipeline | 0.8% | 10.5% | 284 |
| Dark-mode IDE labels / code (monospace) | Adaptive pipeline | 0.1% | 0.9% | 216 |
| Dark-mode nested source code (monospace, indented) | Raw Tesseract | 3.6% | 10.5% | 203 |
| Dark-mode nested source code (monospace, indented) | Prototype pipeline | 0.2% | 2.4% | 323 |
| Dark-mode nested source code (monospace, indented) | Adaptive pipeline | 0.1% | 0.6% | 188 |
| STEM expressions in ASCII notation (14 px) | Raw Tesseract | 18.7% | 66.1% | 126 |
| STEM expressions in ASCII notation (14 px) | Prototype pipeline | 10.9% | 43.0% | 175 |
| STEM expressions in ASCII notation (14 px) | Adaptive pipeline | 11.3% | 44.6% | 325 |
| Small 10 px paragraph (3-4 lines) | Raw Tesseract | 1.2% | 7.0% | 118 |
| Small 10 px paragraph (3-4 lines) | Prototype pipeline | 0.0% | 0.0% | 172 |
| Small 10 px paragraph (3-4 lines) | Adaptive pipeline | 0.0% | 0.0% | 178 |
| 14 px wrapped paragraph, light + dark | Raw Tesseract | 0.2% | 0.8% | 134 |
| 14 px wrapped paragraph, light + dark | Prototype pipeline | 0.0% | 0.0% | 184 |
| 14 px wrapped paragraph, light + dark | Adaptive pipeline | 0.0% | 0.0% | 173 |

#### Summary (mean over cases)

| Subset | Method | CER | WER | Latency (ms) |
| :-- | :-- | --: | --: | --: |
| All cases | Raw Tesseract | 11.1% | 22.4% | 155 |
| All cases | Prototype pipeline | 2.0% | 10.1% | 225 |
| All cases | Adaptive pipeline | 1.7% | 6.7% | 224 |
| All cases | **Error reduction of adaptive vs raw / vs prototype** | 85% / 19% | 70% / 34% | |
| Dark-mode cases | Raw Tesseract | 11.2% | 19.5% | 195 |
| Dark-mode cases | Prototype pipeline | 0.8% | 7.2% | 291 |
| Dark-mode cases | Adaptive pipeline | 0.1% | 0.7% | 222 |
| Dark-mode cases | **Error reduction of adaptive vs raw / vs prototype** | 99% / 88% | 96% / 90% | |

#### Structure: output blocks == expected blocks

Menus should come out as one block per item (shortcut attached); a wrapped paragraph as one block.

| Case | Raw | Prototype | Adaptive |
| :-- | --: | --: | --: |
| Light-mode menu + shortcuts (12-14 px) | 45.0% | 100.0% | 100.0% |
| Dark-mode menu + shortcuts (12-14 px) | 40.0% | 100.0% | 100.0% |
| Dark-mode IDE labels / code (monospace) | 100.0% | 100.0% | 100.0% |
| Dark-mode nested source code (monospace, indented) | 60.0% | 100.0% | 100.0% |
| STEM expressions in ASCII notation (14 px) | 85.0% | 100.0% | 100.0% |
| Small 10 px paragraph (3-4 lines) | 0.0% | 0.0% | 100.0% |
| 14 px wrapped paragraph, light + dark | 0.0% | 0.0% | 100.0% |

#### Change of the adaptive pipeline vs. the baseline run

| Case | CER (before -> after) | WER (before -> after) | Structure (before -> after) |
| :-- | :-- | :-- | :-- |
| Light-mode menu + shortcuts (12-14 px) | 0.0% -> 0.0% | 0.4% -> 0.4% | 100.0% -> 100.0% |
| Dark-mode menu + shortcuts (12-14 px) | 0.1% -> 0.1% | 0.6% -> 0.6% | 100.0% -> 100.0% |
| Dark-mode IDE labels / code (monospace) | 0.7% -> 0.1% | 10.0% -> 0.9% | 90.0% -> 100.0% |
| Dark-mode nested source code (monospace, indented) | 0.2% -> 0.1% | 2.4% -> 0.6% | 100.0% -> 100.0% |
| STEM expressions in ASCII notation (14 px) | 14.0% -> 11.3% | 49.5% -> 44.6% | 100.0% -> 100.0% |
| Small 10 px paragraph (3-4 lines) | 0.0% -> 0.0% | 0.0% -> 0.0% | 100.0% -> 100.0% |
| 14 px wrapped paragraph, light + dark | 0.0% -> 0.0% | 0.0% -> 0.0% | 100.0% -> 100.0% |

_20 generated samples per case, seed 7. Error reduction = (old - new) / old; negative means the adaptive pipeline is worse._

### How to read these numbers

- **Synthetic data.** Images are clean anti-aliased renders with DejaVu fonts, not real screenshots, so absolute numbers will differ on your machine and on real UIs. Re-run the script on your own fonts before quoting figures.
- **English only.** The run used the `eng` pack; the CJK case runs automatically when `chi_sim` and a CJK font are installed and was skipped here. The `eng` pack cannot read Greek letters either, so the STEM case uses ASCII notation (`x_1`, `<=`, `->`) and Unicode symbols are covered by bounding-box unit tests instead.
- **Latency** was measured on a single-core Linux sandbox. Windows numbers were not measured.
- **The adaptive pipeline is not better everywhere.** On the STEM case it is slightly *worse* than the prototype (CER 11.3 % vs 10.9 %) and about twice as slow (the extra passes buy nothing when Tesseract itself misreads `_` and `^`). It wins where layout matters: menus, code and wrapped paragraphs.
- **Results depend on the seed.** The numbers above are exact for the command shown (`--samples 20 --seed 7`, re-run and confirmed identical for CER / WER). Another seed gives different draws; e.g. `--samples 8 --seed 42` gave dark-mode error reductions of 98 % / 72 % instead of 99 % / 88 %. Quote the command with every figure.
- **The 5-case summary of v1 (WER 2.2 %) is not comparable with the 7-case summary above.** The two new cases are deliberately hard; `STEM expressions` is dominated by Tesseract recognition errors the pipeline cannot repair (it drops `_` in `x_1`, reads `^` as `*` and `|` as `I`). The before/after table is therefore the honest comparison.
- **Development protocol.** The v2.0 code / monospace fixes were diagnosed on the *seed 7* failures, so seed 7 is **no longer a clean test set**. A check on seeds that were not used for diagnosis (1, 2, 3 x 20 samples, same generator, new draws; mean of the adaptive pipeline, baseline = the v1 engine) gives:

  | Case | CER before -> after | WER before -> after | Structure before -> after |
  | :-- | :-- | :-- | :-- |
  | Dark-mode IDE labels / code (monospace) | 1.0% -> 0.3% | 10.3% -> 2.2% | 100% -> 100% |
  | Dark-mode nested source code | 0.3% -> 0.1% | 3.3% -> 0.7% | 100% -> 100% |
  | STEM expressions (ASCII) | 15.0% -> 12.6% | 51.7% -> 47.3% | 100% -> 100% |

  Reproduce with `python scripts/benchmark.py --samples 20 --seed N --cases dark_ide,dark_code,stem_expr` for `N = 1, 2, 3`. The gain is smaller than on seed 7, which is what to expect once the tuning set is excluded. The fixed-pitch constants were also tuned on additional draws of the same generator, so a real-screenshot set remains the open validation step.
- **Remaining IDE errors** are recognition errors, not layout errors: Tesseract reads `lookup` as `lLookup` in one rendering of `return glossary.lookup(text)` and `main.py` as `Main.py`.
- **Proportional text is unaffected.** The light / dark menu and both paragraph cases give identical results before and after the v2.0 OCR changes, and none of 48 proportional test images was classified as monospace.

---

## 7. Testing

```bash
pip install -r requirements-dev.txt
pytest -v          # or, with no extra dependency: python -m unittest discover -s tests -t .
```

The suite needs neither Qt nor a Tesseract binary (CI runs it on Windows and Linux).

350+ tests cover glossary scoring (shortcut stripping, CJK normalisation, context boost/penalty), OCR preprocessing and geometry (synthetic PIL images, bounding-box fixtures, mocked Tesseract, monospace repair, code and STEM tokens), the translator (routing, caching, batching, offline handling, timeouts, stuck-request cap), configuration and context detection, exports (UTF-8 BOM, CSV formula neutralisation, Markdown escaping), the theme engine (WCAG contrast), and — added after the pre-release audit — **privacy and concurrency regressions**: telemetry never carries paths or text (a real traceback with a `C:\Users\...` path is fed through the pipeline), opting out discards queued events, shutdown is bounded when the network hangs, the glossary survives a read/save race, and `schema.sql` is parsed and compared with the Python allow-list so the two cannot drift. Where practical the regression tests were confirmed to fail against the original code (for example the glossary race); the privacy tests feed a real traceback with a `C:\\Users\\...` path through the pipeline.

The Qt layer, hotkey and Win32 calls need a real desktop; verify them with [`docs/MANUAL_QA.md`](docs/MANUAL_QA.md).

---

## 8. Installation

**1. Tesseract OCR** (UB Mannheim build on Windows): <https://github.com/UB-Mannheim/tesseract/wiki>. Tick the language data you need; supported packs:

```text
eng  vie  chi_sim  chi_tra  jpn  kor  fra  deu  rus  spa  tha
```

The app finds `tesseract.exe` via `PATH`, the standard `Program Files` folders or the path set in Settings; it never crashes on a hard-coded path.

**2. Clone and run**

```bash
git clone https://github.com/lenghiemgiaphu/UI_Screen_Translator_Tool.git
cd UI_Screen_Translator_Tool
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py --check      # optional diagnosis
python main.py
```

### Building a standalone `.exe`

The app ships with a one-file PyInstaller spec so it can be distributed without a Python install:

```bash
pip install -r requirements-dev.txt
python scripts/build_exe.py          # or: pyinstaller build.spec --clean --noconfirm
```

The result is `dist/ContextualUITranslator.exe` plus `dist/SHA256SUMS.txt` (publish both on the GitHub Release). Notes:

- **Tesseract is not bundled by default.** The `.exe` auto-discovers an installed `tesseract.exe` (via `PATH` / `Program Files`) or uses the path from Settings. For a fully standalone build copy a *complete* Tesseract install (`tesseract.exe`, its DLLs and the `tessdata` folder) into `vendor/tesseract/` before building; it is bundled and found automatically. A lone `tesseract.exe` is not enough. Check Tesseract's Apache-2.0 licence before redistributing it.
- **User data lives in `%APPDATA%\ContextualUITranslator`.** `config.json`, `database.json`, `glossary.json`, `history.json`, `app.log` and `session.lock` are created there, so the app works from `Program Files` or a read-only drive and settings survive updates. The bundled `database.json` is only a *seed* copied on first run. (Running from source keeps the files in the project folder.)
- **`--check`** is a source-run diagnostic; the packaged binary is a windowed tray app (no console).

---

## 9. Configuration (`config.json`, auto-created)

| Key | Default | Meaning |
| :-- | :-- | :-- |
| `last_target_lang` | `"Vietnamese"` | remembered across restarts |
| `hotkey` | `"f8"` | any `keyboard` combination, e.g. `"ctrl+shift+t"` |
| `retranslate_hotkey` | `"ctrl+shift+f8"` | capture the last region again; empty = disabled |
| `clipboard_hotkey` | `"ctrl+shift+f9"` | translate the clipboard text; empty = disabled (not `ctrl+shift+v`, which many apps use for "paste as plain text") |
| `save_history` | `true` | keep the last 100 translations in `history.json` (plain text, local; records show the year, old `DD/MM` records are still read) |
| `unpinned_behavior` | `"behind"` | an unpinned popup goes `"behind"` the window you click, or stays `"ontop"` |
| `keep_rescan_snapshot` | `true` | keep the last capture **in memory only** for Re-scan (never written to disk) |
| `overlay_geometry`, `glossary_geometry`, `database_geometry` | `{}` | window size / position per screen, written by the app |
| `glossary_header_state`, `database_header_state` | `""` | column layout of the manager tables (base64), written by the app |
| `tesseract_path` | `""` | empty = auto-detect |
| `auto_group_paragraphs` | `true` | merge wrapped lines before translating |
| `dark_mode_auto_invert` | `true` | invert dark-mode captures |
| `ocr_languages` | `[]` | empty = every installed supported pack |
| `theme` | `"academic_light"` | `"academic_light"` or `"studio_dark"`; a missing / invalid value falls back to the default |
| `telemetry_enabled` | `false` | **opt-in** switch for anonymous usage statistics (one-time question on first run when a Supabase project is configured, or Settings → Privacy) |
| `telemetry_prompted` | `false` | the one-time consent question has been answered |
| `device_uuid` | *(auto)* | random per-install id, generated once and persisted; not tied to identity |
| `supabase_url` | `""` | empty = nothing is ever sent; must be `https://` (or localhost for development). Your Supabase project URL, or `CUT_SUPABASE_URL` (environment values are never written back to `config.json`) |
| `supabase_anon_key` | `""` | the project's anon key (or `CUT_SUPABASE_KEY`); insert-only via RLS |

Invalid or hand-edited values fall back to the defaults.

---

## 10. Local stores (`database.json` and `glossary.json`)

`database.json` is the bundled seed data (edit it with *tray → Database Manager…*). `glossary.json` holds only what you saved with *Save* (*Glossary Manager*, which can copy entries over with *Import from Database…*); it is created by the first successful save, and the last three versions are kept as `glossary.json.bak1` … `.bak3`. An unreadable `glossary.json` is moved aside (`.corrupt`), never overwritten.

Every language-code field of an entry (`en`, `zh`, `zh-CN`; **not** the metadata keys `pinyin`, `context`, `src_lang`, `created`, `updated`, `origin`, `app`, `note`, `tags`, `starred`, `uses`, which live in `core/glossary.py:NON_LANGUAGE_KEYS`) is a searchable source term, and the entry must contain the target language code to be used. Input is NFKC-normalised, lower-cased, stripped of trailing shortcuts (`Ctrl+T`) and ellipses, then fuzzy-matched. The file is re-read when it changes, so edits apply on the next capture. The bundled Vietnamese terms are a starting point; review them before relying on them.

---

## 11. Limitations

1. **Windows-first.** Foreground detection uses Win32; on other systems the context is always `general`. The `keyboard` hook may need elevated rights to reach elevated windows.
2. **Selections spanning two monitors** are cropped from the monitor holding most of the selection.
3. **OCR quality varies** for stylised, rotated or very low-contrast text; CJK accuracy depends on the installed Tesseract packs.
4. **Pinyin and speech depend on the system.** Pinyin needs the `pypinyin` package (heteronyms get the most common reading, so a few characters can differ from the intended pronunciation). Speech uses the voices installed in Windows: Chinese, Japanese, Korean or Vietnamese voices must be added in *Settings -> Time & language -> Speech*, otherwise the default voice reads the text and may mispronounce it.
5. **Google Translate** via `deep-translator` is an unofficial endpoint (internet needed, may be rate-limited). Glossary hits work offline.
6. **Evaluation is synthetic** (see section 6); no real-screenshot dataset is included. Math notation depends on what Tesseract recognises: subscript underscores and carets are often lost and Greek letters need the `ell` / `equ` language data.
7. **Hotkey conflicts.** The `keyboard` library observes keys rather than reserving them, so another app that also uses the same key still fires. It installs a system-wide keyboard hook to detect the combinations (the app only ever registers hotkeys, it never records keystrokes), which some antivirus tools flag in unsigned builds.
8. **History is plain text.** `history.json` stores the recognised text of recent captures unencrypted on your machine. Turn it off in Settings → Privacy or use *Clear All*.
9. **The Windows layer is verified by hand, not by CI.** Foreground detection, High-DPI/multi-monitor capture, hotkeys and the packaged `.exe` follow [`docs/MANUAL_QA.md`](docs/MANUAL_QA.md); the test suite covers everything that does not need a desktop.
10. **Benchmark hardware.** The accuracy numbers were produced on Linux with synthetic images; they have not been repeated on Windows or on a real-screenshot set.

**Roadmap:** real-screenshot benchmark set, optional offline translation backend, cross-platform context detection.

---

## 12. Privacy

* **Screenshots** are processed locally by Tesseract and never written to disk (the snipper also releases the full-screen grabs as soon as you finish selecting).
* **Translation sends text to Google.** The text of lines that are *not* resolved by the glossary (or the cache) is sent over HTTPS to Google Translate through `deep-translator`. Glossary hits never leave your machine. If that is not acceptable for what is on your screen, do not translate it, or use only glossary lookups offline.
* **Local files** (`config.json`, `database.json`, `glossary.json`, `history.json`, `app.log`) are plain files in `%APPDATA%\ContextualUITranslator`. History can be disabled in Settings and erased with *Clear All*.
* **Usage statistics are opt-in** and off by default. If, and only if, you agree *and* a Supabase project is configured, the app sends validated numbers and enums (translation latency, OCR time, line count, source type, context domain, language code, feature name, exception class name with `file.py:line:function` frames, whether the previous session crashed) plus a random per-install id. It never sends screen content, recognised or translated text, clipboard, window titles, URLs, file names, directory names or exception messages. The database enforces the same limits with `CHECK` constraints and the app role can only `INSERT`. Details and the exact field list: [`docs/PRIVACY_AND_TELEMETRY.md`](docs/PRIVACY_AND_TELEMETRY.md).

---

## 13. Engineering notes: pre-release audit

Before the public release the project went through an adversarial review (privacy, concurrency, packaging, documentation truthfulness). It found real defects, among them error reports that carried file paths and OCR text, an opt-out that did not drain the queue, a Supabase script with invalid SQL, a lost-update race in the glossary, spreadsheet formula injection in CSV export, and GUI calls made from the keyboard-hook thread. Every finding, how it was reproduced and the fix are in [`docs/AUDIT_REPORT.md`](docs/AUDIT_REPORT.md); each fix has a regression test.

---

## 14. License

MIT, see [`LICENSE`](./LICENSE).
