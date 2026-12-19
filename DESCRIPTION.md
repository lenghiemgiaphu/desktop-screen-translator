<div align="center">

# Contextual UI Screen Translator

**Press a hotkey, drag over any text on screen, and get a translation that knows *which application* you are looking at.**
Adaptive OCR with pluggable backends · context-weighted glossary · translation-engine chain (online, offline, AI) · spaced-repetition study · five themes

Python · PyQt5 · Tesseract OCR · Win32 API (ctypes)

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PyQt5-41CD52?style=flat-square&logo=qt&logoColor=white)](https://pypi.org/project/PyQt5/)
[![OCR](https://img.shields.io/badge/OCR-Tesseract-4B8BBE?style=flat-square)](https://github.com/UB-Mannheim/tesseract/wiki)
[![Target](https://img.shields.io/badge/Target-Windows%2010%2F11-0078D6?style=flat-square&logo=windows&logoColor=white)](#8-installation)
[![License](https://img.shields.io/badge/License-MIT-16A34A?style=flat-square)](./LICENSE)

[Overview](#1-overview) · [What's new](#14-whats-new-in-v30) · [Architecture](#3-architecture) · [Technical highlights](#4-technical-highlights) · [Evaluation](#6-experimental-evaluation) · [Install](#8-installation) · [Limitations](#11-limitations)

</div>

---

## 0. v4.0 "evidence-grade" release: what is and is not here

**One-minute pitch.** A Windows tray app: press a hotkey, drag over text on screen, and a popup shows a translation chosen with the
help of the *foreground application* (VS Code, Word, Figma, a game, a website). The research question this project tests is narrow:
**does application context help pick the right term for ambiguous UI strings** (for example *Branch* in a code editor vs a company
form), and do a learned translation memory and an OCR pipeline tuned for UI text help? It does **not** claim to beat general
translation engines.

**What v4.0 adds (all with tests; Qt-free logic is unit-tested, Windows behaviour is UNVERIFIED until you run `docs/MANUAL_QA.md` "v4.0"):**
endpoint safety (`core/netpolicy.py`), clean Ctrl+C shutdown, zip-bomb limits on backup restore, an honest note and one-time hint about
the unofficial default engine, a reproducible research harness (`python -m experiments.run_all`), the UICT dataset tooling, a user-study
toolkit (`study/`), a fail-closed report builder, and the portfolio documents (`docs/`).

**Evidence status (honest):**

| Item | Status |
| :-- | :-- |
| UICT dataset (`data/uict/`) | 375 draft items over 168 distinct terms (the unit of analysis: items of one term are not independent), **all `draft_ai`**, none reviewed or checked against documentation, no inter-annotator agreement yet; 61 items / 25 terms also appear in the shipped glossaries (contaminated, reported separately) |
| X1 context ablation | harness done and tested (cluster-aware statistics, seen / unseen terms); **no reportable result** until items are reviewed |
| X2 translation memory | runs on synthetic streams with a fake engine (mechanism check only); see `results/` after running |
| X3 real-screenshot OCR | tooling built and tested on generated images (`scripts/annotate_screens.py`, `scripts/screens_tools.py`, `experiments/x3_ocr.py`); **not run**: no real screenshot has been annotated |
| X4 watch gating, X5 Windows profile | **not run** (no Watch mode, no Windows machine) |
| User study (RQ5) | toolkit only; **no participants, no data** |
| Technical report | template builds only from reportable results; currently refuses to build |

Numbers elsewhere in this README (section 6) come from the older synthetic benchmark (seed 7, used for tuning) and are not evidence
of performance on real screens. Windows-only features were written without a Windows desktop and are not verified.
**AI assistance** in this project is disclosed in [`docs/AI_ASSISTANCE.md`](docs/AI_ASSISTANCE.md). Start here:
[`docs/research/QUESTIONS.md`](docs/research/QUESTIONS.md), [`OWNER_TODO.md`](OWNER_TODO.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
Reproduce: `pip install -r requirements.txt && python -m unittest discover -s tests -t . && python -m experiments.run_all --seed 1234 --quick`.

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
| Evidence | none | a unit-test suite (incl. regression tests for every audited bug; last measured counts: see README "Status and evidence"), CI on Windows + Linux, a reproducible CER / WER / latency benchmark |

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
| **Translation engine chain** (v3.0) | Ordered, optional engines with per-engine pacing, back-off, circuit breaker and automatic fallback: Google (default, only one enabled), MyMemory, LibreTranslate, **offline** (Argos packs), DeepL, Azure, and a **context-aware AI engine** (Anthropic or any OpenAI-compatible endpoint). The badge names the engine that answered. See section 14.2 and [`docs/ENGINES.md`](docs/ENGINES.md). |
| **OCR backends** (v3.0) | Tesseract (default), Windows built-in OCR, RapidOCR (ONNX); `Auto` picks per script and falls back on empty / weak results. Experimental UI Automation text (off). |
| **Lens, hover, selection** (v3.0) | Translated text drawn over the original region (click-through, never captured); hold a key and hover to translate a line; select several cards (click / Ctrl / Shift) to save, export or copy only those. |
| **Study** (v3.0) | SM-2 spaced repetition on your Glossary (term / translation / listening / pinyin cards), quiz mode, statistics and streaks, Anki `.apkg` export. |
| **Glossary power tools** (v3.0) | Duplicate / conflict resolver, bulk edit, find & replace, import preview (CSV, XLSX, Anki, TMX / TBX, JSON), per-application rules, custom domains, sync folder, rolling backups. |
| **Command palette** (v3.0) | `Ctrl+K` in the popup and in the manager: fuzzy actions and, in the manager, entries. |
| **Themes** (v3.0) | Academic Light, Studio Dark, Midnight Glass, Sepia Paper and *System* (follows Windows live); optional Windows accent colour; visual effects Full / Reduced / Off. |
| **Languages of the UI** (v3.0) | English and Vietnamese (`core/i18n.py`; every key exists in both - tested). The tray menu, command palette, card menu, study window, Settings and the first-run guide use it; the popup toolbar labels and some older dialog texts are still English only (see limitations). |

Target languages: English · Vietnamese · Chinese (Simplified / Traditional) · Japanese · Korean · French · German · Spanish · Russian · Thai.

---

### 2.1 New in v3.1

| Feature | What it does |
| :-- | :-- |
| **Site-level context** | A browser is no longer just "browser": built-in and user rules (host / title contains / title starts, plain text, no regex) decide `academic` for arXiv, `ide` for GitHub, ... The pill reads e.g. *Chrome - GitHub (IDE)*. Precedence: manual lock > user web rules > user app rules > built-in web rules > process list > title hints. Optional (off, experimental): the address-bar host through UI Automation. |
| **Digit-safe glossary** | A candidate whose numbers differ from the line's is rejected: "Step 2" is never answered with the entry of "Step 1". |
| **Translation memory** | Learns templates from real engine answers ("3 files changed" -> "{0} files changed") and answers "12 files changed" with zero engine calls (badge *Memory*). Numbers / file names are never stored. SQLite `tm.sqlite`; clear it in Settings > Privacy. |
| **Selected text** | `Ctrl+Shift+F10` (tray too) translates the selection without OCR: UI Automation first, a guarded Ctrl+C fallback second; refuses password fields, elevated windows and the sensitive list. The popup opens next to the cursor (so does the clipboard hotkey). |
| **Corrections** | Card menu: *Edit translation* / *Edit recognised text*. The same correction twice offers "Always use it in <domain>?"; OCR fixes are applied only to exact strings and can be undone. |
| **Domain packs** | `.cutpack.json` files with a manifest + SHA-256, strict validation, preview before import. Lookup: Glossary -> packs -> Database. Three unreviewed starter packs in `starter_packs/`. |
| **Guard rails** | Password managers: no history, no memory file, no online engine, shield in the pill. Per-application profiles (language, engines, OCR, compact, domain). |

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
├── config.py                   # config.json manager, data dir (incl. portable mode), Tesseract auto-discovery
├── core/                       # Qt-free engine (unit-tested and benchmarked headlessly)
│   ├── context_detector.py     # foreground process/title (ctypes) -> domain; custom domains + per-app rules
│   ├── demo.py                 # v4.0.1 `main.py --demo`: offline flow on bundled SYNTHETIC images (glossary + memory only, no Qt)
│   ├── hover.py                # v4.0.1 hover translate: block under the cursor, cheap-engine policy, per-minute LLM cap
│   ├── jsonsafe.py             # v4.0.1 json.load(s) that turns RecursionError (deeply nested JSON) into a plain ValueError
│   ├── ocr_engine.py           # preprocessing, multi-pass OCR, bounding-box layout (the Tesseract backend core)
│   ├── glossary.py             # context-weighted fuzzy matching, term hints, thread-safe persistence
│   ├── glossary_tools.py       # duplicates / conflicts, bulk edit, find & replace, import preview + commit
│   ├── glossary_view.py        # rows of the manager table: language pair per row, search, filters (Qt-free)
│   ├── translator.py           # glossary -> LRU cache -> engine chain (or the legacy single backend)
│   ├── engines/                # base, chain (breaker, back-off, fallback), registry, google, mymemory, libretranslate,
│   │                           #   deepl, azure, llm (context-aware prompts), offline (Argos), http, codes, ratelimit
│   ├── ocr/                    # OcrBackend interface: tesseract, windows_ocr, onnx_ocr, selector (Auto), uia
│   ├── secrets.py              # API keys in the Windows Credential Manager (keyring) - never in config / logs
│   ├── srs.py                  # SM-2 scheduling, study queue and session (injectable clock)
│   ├── study.py                # card faces, review log, statistics, multiple-choice quiz
│   ├── sync.py                 # sync-folder three-way merge, conflict copies, rolling backups
│   ├── exporter.py             # Anki CSV (UTF-8 BOM, formula-safe) and Markdown notes
│   ├── exporter_extra.py       # full JSON backup (round-trip) and Anki .apkg (optional genanki)
│   ├── save_service.py         # Save scan results into the Glossary (clean text, language rules, one write)
│   ├── langguess.py            # offline source-language guess for Save (script, Latin heuristic, "und")
│   ├── undo.py                 # snapshot undo / redo stack (manager window)
│   ├── rescan.py               # Re-scan planning: snapshot vs live grab, thumbnail hash, blank detection
│   ├── lens_layout.py          # Lens / hover geometry: DPI mapping, background colour, font fitting, wrapping
│   ├── command_palette.py      # fuzzy ranking for Ctrl+K
│   ├── winhotkey.py            # RegisterHotKey registry, hotkey parsing (no keyboard hook needed)
│   ├── winsys.py               # light / dark apps, accent colour, animation switch, Windows build
│   ├── integration.py          # autostart (HKCU Run key) and portable mode
│   ├── updates.py              # opt-in GitHub release check (never downloads)
│   ├── diagnostics.py          # redacted diagnostics for the crash dialog / Settings
│   ├── i18n.py                 # English + Vietnamese UI strings
│   ├── telemetry.py            # validated allow-list, scrubbed error payloads, opt-in dispatcher
│   ├── pipeline_events.py      # builds the numbers-only translation_events row
│   ├── pronunciation.py        # automatic Pinyin (optional pypinyin) + voice-language guess for TTS
│   ├── session_guard.py        # crash detection via a lock file (no crash reporter)
│   ├── text_utils.py           # CJK spacing, shortcut repair, STEM symbol/spacing helpers, language guess, numeric_tokens (digit guard)
│   ├── web_context.py          # v3.1 site rules (host / title, no regex), browser-title parsing, the context precedence chain
│   ├── web_host.py             # v3.1 optional address-bar host through UI Automation (timeout, 2 s cache, hostname only)
│   ├── placeholders.py         # v3.1 templates with typed slots ({0} files changed), strict alignment, Russian plurals
│   ├── tm.py                   # v3.1 translation memory (SQLite, WAL, 50 000 rows, corrupt file moved aside)
│   ├── corrections.py          # v3.1 corrections ("twice" suggestion) and exact OCR-fix memory
│   ├── packs.py                # v3.1 domain packs (.cutpack.json): strict validation, preview, store, export without personal data
│   ├── sensitive.py            # v3.1 sensitive applications (password managers) and per-application profiles
│   ├── selection.py            # v3.1 selected-text capture orchestration (UIA first, guarded copy fallback) and popup placement
│   ├── netpolicy.py            # v4.0 endpoint policy: https always, plain http only for localhost (LAN behind an explicit toggle)
│   ├── shutdown.py             # v4.0 exception-safe native event filter and SIGINT (Ctrl+C) handler
│   ├── engine_hint.py          # v4.0 one-time hint that the default Google engine is an unofficial endpoint
│   ├── metrics.py              # CER / WER
│   ├── history.py              # last-100 history store
│   └── languages.py            # supported languages + typed-name resolution
├── ui/
│   ├── snipper.py              # multi-monitor, High-DPI region selector
│   ├── overlay.py              # result cards (compact, selectable, more menu), toolbar, pin, domain lock, palette, lens payload
│   ├── selection_grab.py       # v3.1 Win32 side of the selected-text capture (UIA, SendInput, clipboard backup / restore) - unverified
│   ├── packs_dialog.py         # v3.1 domain packs window (import with preview, enable, reorder, remove, export)
│   ├── context_settings.py     # v3.1 Settings > Context (website rules + Test box, sensitive applications, profiles)
│   ├── pinnable.py             # PinnableWindow mixin: pin, send-behind-on-deactivation, geometry; frameless edge resize
│   ├── zorder.py               # Windows z-order helpers (SetWindowPos, DwmFlush, capture exclusion); no-ops elsewhere
│   ├── dwm.py                  # DwmSetWindowAttribute: dark title bar, Mica / acrylic backdrop, rounded corners (feature-detected)
│   ├── workers.py              # QRunnable pipeline job + signals
│   ├── app_extras.py           # engines, OCR backends, theme state, sync / backup timers, updates, lens, hover, onboarding
│   ├── settings_dialog.py      # settings with left navigation, engine list, Test connection, key vault
│   ├── onboarding.py           # first-run guide (4 steps)
│   ├── glossary_dialog.py      # Glossary / Database manager (filters, detail panel, tools, palette, import preview)
│   ├── tools_dialogs.py        # duplicates, bulk edit, find & replace, import preview dialogs
│   ├── detail_panel.py         # collapsible entry details
│   ├── study_window.py         # review / quiz / statistics window (keyboard-only)
│   ├── palette_dialog.py       # command palette window
│   ├── key_capture.py          # hotkey field that records the shortcut and shows conflicts
│   ├── hotkeys_native.py       # Qt native-event filter that forwards WM_HOTKEY
│   ├── lens.py                 # in-place Lens overlay and hover card
│   ├── effects.py              # optional fade / slide / pop animations (no-ops when effects are Reduced / Off)
│   ├── toast.py                # in-window toast
│   ├── skeleton.py             # shimmer placeholders (timer runs only while visible)
│   ├── illustrations.py        # vector empty / error / offline illustrations drawn in theme colours
│   ├── icon_data.py            # embedded SVG icon set (Qt-free)
│   ├── icons.py                # token-coloured, DPI-sharp QIcon rendering
│   ├── tts.py                  # non-blocking, injection-safe text-to-speech (PowerShell, text via stdin)
│   ├── services.py
│   └── styles.py               # Qt-free design tokens + five themes + WCAG helper + accent derivation
├── tests/                      # unittest/pytest-compatible tests, incl. privacy + schema-contract regressions
│   └── ui/                     # offscreen Qt tests (pytest-qt) and golden-image tests; skipped without PyQt5 / pytest-qt
├── starter_packs/             # v3.1 three small en -> vi packs (Git / VS Code, Chrome / Windows settings, Excel / Word), reviewed = false
├── scripts/
│   ├── make_starter_packs.py   # regenerates starter_packs/ (skips terms the bundled Database already has)
│   ├── benchmark.py            # CER / WER / latency benchmark of the Tesseract pipeline
│   ├── benchmark_backends.py   # the same cases for every available OCR backend
│   ├── measure_core.py         # micro-measurements of the Qt-free v3 code paths
│   ├── build_uict_draft.py     # v4.0 regenerates the AI-drafted UICT items (status draft_ai)
│   ├── uict_tools.py           # v4.0 UICT validate / stats / overlap / Cohen kappa / promote / export (reviewed-only guard); kb_overlap is computed
│   ├── screens_tools.py        # v4.0.1 real-screenshot OCR set: schema, consistency checker, dev/test split, frozen test hash
│   ├── audit_accessibility.py  # v4.0.1 static accessibility audit (contrast, accessible names, shortcuts); numbers feed docs/ACCESSIBILITY.md
│   ├── annotate_screens.py     # v4.0.1 CLI annotator (expected text per line; deliberately no OCR pre-fill)
│   ├── make_demo_images.py     # v4.0.1 renders assets/demo/*.png (synthetic UI drawings) + demo.json
│   ├── make_screenshots.py     # v4.0.1 renders the real widgets offscreen into assets/generated/ (+ MANIFEST.json); needs PyQt5
│   ├── build_report.py         # v4.0 fills the report template from results/; fails on missing, stale or draft results
│   ├── make_notices.py         # v4.0 THIRD_PARTY_NOTICES.md from installed package metadata (never from memory)
│   ├── dependency_sizes.py     # on-disk size of the (optional) dependencies
│   ├── build_exe.py            # PyInstaller wrapper -> dist/ContextualUITranslator.exe + SHA256SUMS.txt
│   ├── build_installer.py      # Inno Setup installer + SHA-256 checksums
│   └── make_release_zip.py     # clean source zip (forward-slash paths, no user data)
├── installer/                  # Inno Setup script (per-user install, autostart option)
├── build.spec                  # PyInstaller one-file spec
├── .github/workflows/ci.yml    # tests (Windows + Linux, 3.9 / 3.12), ruff, offscreen Qt, golden images, import smoke, mypy
├── supabase/schema.sql         # telemetry tables, RLS, CHECK constraints, analytics views (p50/p95, D7, crash-free)
├── docs/                       # privacy, engines, decisions, performance, installer, audit, benchmarks, manual QA, changelog
├── database.json               # bundled Database (31 curated entries, optional "context" field); glossary.json is created by the first Save
├── requirements.txt            # runtime (bounded versions)
├── requirements-extras.txt     # optional extras with licences (keyring, Argos, RapidOCR, WinRT, genanki, openpyxl, UI Automation)
├── requirements-dev.txt        # + pytest, pytest-qt, ruff, mypy, PyInstaller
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
6. **`Ctrl+K`** opens the command palette; **`Ctrl+R`** re-scans, **`Ctrl+E`** exports, **`Ctrl+M`** toggles the compact view, click / `Ctrl` / `Shift` select cards (then Save / Export act on the selection), **`Ctrl+Shift+L`** toggles the Lens, tray -> *Study...* starts a review.

`python main.py --demo` runs the whole flow offline on bundled synthetic UI images (glossary and translation memory only: no key, no network; if no OCR backend is installed it says so and uses the images' known text, which is not OCR; source runs only: the packaged .exe is a windowed app without a console). `python main.py --check` prints an environment diagnosis (missing packages, Tesseract path and packs, glossary, config, telemetry on/off). The device id and API key are hidden, so the output is safe to paste into a bug report.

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

The suite needs neither Qt nor a Tesseract binary (CI runs it on Windows and Linux). `pytest tests/ui` runs the offscreen Qt layer and `GOLDEN_UPDATE=1 pytest tests/ui/test_golden.py` regenerates the golden images (see the docstring of that file).

The test suite covers glossary scoring (shortcut stripping, CJK normalisation, context boost/penalty), OCR preprocessing and geometry (synthetic PIL images, bounding-box fixtures, mocked Tesseract, monospace repair, code and STEM tokens), the translator (routing, caching, batching, offline handling, timeouts, stuck-request cap), configuration and context detection, exports (UTF-8 BOM, CSV formula neutralisation, Markdown escaping), the theme engine (WCAG contrast), and — added after the pre-release audit — **privacy and concurrency regressions**: telemetry never carries paths or text (a real traceback with a `C:\Users\...` path is fed through the pipeline), opting out discards queued events, shutdown is bounded when the network hangs, the glossary survives a read/save race, and `schema.sql` is parsed and compared with the Python allow-list so the two cannot drift. Where practical the regression tests were confirmed to fail against the original code (for example the glossary race); the privacy tests feed a real traceback with a `C:\\Users\\...` path through the pipeline.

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
| `selection_hotkey` | `"ctrl+shift+f10"` | translate the selected text at the cursor (v3.1); empty = disabled |
| `selection_uia_only` | `false` | selected text: UI Automation only, never send Ctrl+C |
| `web_rules` | `[]` | site rules `{kind, pattern, domain, label?}`; max 200, patterns <= 80 chars, plain text |
| `web_context_uia` | `false` | EXPERIMENTAL: read the browser address-bar host (hostname only, 150 ms timeout) |
| `share_site_with_ai` | `false` | AI engines receive the short site name besides the domain |
| `tm_persist` | `"auto"` | translation memory on disk: `auto` (= `save_history`) / `on` / `off` |
| `sensitive_guard` | `true` | password managers: no history, no memory file, no online engine |
| `sensitive_processes` / `sensitive_titles` | built-in lists | editable lists of process names / title keywords |
| `app_profiles` | `{}` | `{ "acrobat.exe": {target_lang, engines, ocr_engine, compact, domain} }` |
| `pack_order` | `[]` | ids of the enabled domain packs, lookup order |
| `corrections_suggest` | `true` | offer "always use this" after the same correction is made twice |
| `hotkey` | `"f8"` | any `keyboard` combination, e.g. `"ctrl+shift+t"` |
| `lens_hotkey` | `"ctrl+shift+l"` | toggle the Lens overlay (see v3.0 below); empty = disabled |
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
| `telemetry_enabled` | `false` | **opt-in** switch for anonymous usage statistics (one-time question on first run when a Supabase project is configured, or Settings → Privacy) |
| `telemetry_prompted` | `false` | the one-time consent question has been answered |
| `device_uuid` | *(auto)* | random per-install id, generated once and persisted; not tied to identity |
| `supabase_url` | `""` | empty = nothing is ever sent; must be `https://` (or localhost for development). Your Supabase project URL, or `CUT_SUPABASE_URL` (environment values are never written back to `config.json`) |
| `supabase_anon_key` | `""` | the project's anon key (or `CUT_SUPABASE_KEY`); insert-only via RLS |
| `theme` | `"academic_light"` | `academic_light`, `studio_dark`, `midnight_glass`, `sepia_paper` or `system` (follow Windows); invalid -> default |
| `effects` | `"full"` | `full`, `reduced`, `off` (off = no animation / translucency; also forced when Windows animations are off) |
| `use_accent_colour` | `false` | derive the accent from the Windows accent colour (contrast clamped to AA) |
| `popup_opacity` | `100` | opacity of an unpinned popup, 85-100 |
| `compact_mode`, `hover_actions` | `false` | single-line result rows; card buttons shown only on hover / focus |
| `ui_language` | `"auto"` | `auto`, `en`, `vi` |
| `translation_engines` | Google on, the rest off | ordered `[{"id", "enabled"}]` |
| `engine_settings` | `{}` | non-secret per-engine settings (endpoint, model, region, prices). **API keys are never stored here**: they live in the Windows Credential Manager |
| `llm_usage` | zeros | token counters for the AI engine's cost estimate |
| `ocr_engine` | `"auto"` | `auto`, `tesseract`, `windows`, `onnx` |
| `ocr_ui_automation` | `false` | EXPERIMENTAL: read native controls through UI Automation |
| `app_rules` | `{}` | `{"acrobat.exe": "academic"}`: per-application domain lock |
| `custom_domains` | `{}` | `{"medical": {"label": "Medical", "boost": 12, "penalty": 8}}` |
| `sync_folder` | `""` | off; a OneDrive / Dropbox / share folder that holds a merged copy of `glossary.json` |
| `backup_interval_hours`, `backup_keep` | `24`, `14` | rolling zip backups in `<data>/backups` (0 = off) |
| `hotkey_backend` | `"auto"` | `auto` (RegisterHotKey, keyboard hook as fallback), `native`, `keyboard` |
| `lens_hotkey` | `"ctrl+shift+l"` | toggle the Lens overlay; empty = disabled |
| `hover_translate`, `hover_modifier` | `false`, `"alt"` | hold the modifier and hover text to translate it (off by default) |
| `auto_hide_seconds` | `0` | close an unpinned popup after N seconds (0 = never) |
| `keep_examples` | `false` | opt-in: keep the scanned sentence as an example of a saved term |
| `study_new_per_day`, `study_reviews_per_day`, `study_mode` | `20`, `200`, `term_to_translation` | Study limits and the last card type |
| `autostart` | `false` | start with Windows (HKCU Run key) |
| `update_check`, `update_repo` | `false`, project repo | opt-in: ask GitHub for the latest release (never downloads) |
| `onboarding_done` | `false` | the first-run guide has been shown |
| `study_geometry`, `settings_geometry` | `{}` | window geometry written by the app |

Invalid or hand-edited values fall back to the defaults.

---

## 10. Local stores (`database.json` and `glossary.json`)

`database.json` is the bundled seed data (edit it with *tray → Database Manager…*). `glossary.json` holds only what you saved with *Save* (*Glossary Manager*, which can copy entries over with *Import from Database…*); it is created by the first successful save, and the last three versions are kept as `glossary.json.bak1` … `.bak3`. An unreadable `glossary.json` is moved aside (`.corrupt`), never overwritten.

Every language-code field of an entry (`en`, `zh`, `zh-CN`; **not** the metadata keys `pinyin`, `context`, `src_lang`, `created`, `updated`, `origin`, `app`, `note`, `tags`, `starred`, `uses`, which live in `core/glossary.py:NON_LANGUAGE_KEYS`) is a searchable source term, and the entry must contain the target language code to be used. Input is NFKC-normalised, lower-cased, stripped of trailing shortcuts (`Ctrl+T`) and ellipses, then fuzzy-matched. The file is re-read when it changes, so edits apply on the next capture. The bundled Vietnamese terms are a starting point; review them before relying on them.

---

## 11. Limitations

**v3.1 additions (read this first).** Everything in v3.1 that touches Windows was written WITHOUT a Windows desktop and is **unverified**: the selected-text grab (UI Automation, `SendInput`, clipboard backup / restore, elevation check), the address-bar host reader, the popup placement on several monitors with mixed scaling, and the Settings / Packs windows. Their pure logic is unit-tested with fakes (`tests/test_v31_core.py`); the steps to verify the rest are in `docs/MANUAL_QA.md` ("v3.1"). The digit guard makes the fuzzy glossary stricter on purpose: "Step 2" no longer matches "Step 1" (it goes to the engine instead). The glossary scan is indexed by number-set and length; with the pure-Python `ratio` fallback (no `rapidfuzz`) a 50 000-term pack measured 0.7 s per line in the author's sandbox, with `rapidfuzz` installed the target is < 20 ms but that was **not measured** there. The three starter packs are small (about 30 entries each) and *not reviewed* by a native speaker.

1. **Windows-first.** Foreground detection uses Win32; on other systems the context is always `general`. The `keyboard` hook may need elevated rights to reach elevated windows.
2. **Selections spanning two monitors** are cropped from the monitor holding most of the selection.
3. **OCR quality varies** for stylised, rotated or very low-contrast text; CJK accuracy depends on the installed Tesseract packs.
4. **Pinyin and speech depend on the system.** Pinyin needs the `pypinyin` package (heteronyms get the most common reading, so a few characters can differ from the intended pronunciation). Speech uses the voices installed in Windows: Chinese, Japanese, Korean or Vietnamese voices must be added in *Settings -> Time & language -> Speech*, otherwise the default voice reads the text and may mispronounce it.
5. **Google Translate** via `deep-translator` is the default engine but an unofficial endpoint: not a stable API, it may rate-limit, change or stop working, and its terms may not allow automated use (v4.0 shows a one-time hint; see `docs/ENGINES.md`). Glossary hits work offline.
6. **Evaluation is synthetic** (see section 6); no real-screenshot dataset is included. Math notation depends on what Tesseract recognises: subscript underscores and carets are often lost and Greek letters need the `ell` / `equ` language data.
7. **Hotkeys.** v3.0 registers them with the native `RegisterHotKey` call (no keyboard hook, no administrator rights); a combination that another program already owns is reported instead of firing twice. The legacy `keyboard` hook is kept as a fallback (`hotkey_backend`) and may need elevated rights to reach elevated windows; some antivirus tools flag it in unsigned builds.
8. **History is plain text.** `history.json` stores the recognised text of recent captures unencrypted on your machine. Turn it off in Settings → Privacy or use *Clear All*.
9. **The Windows layer is verified by hand, not by CI.** Foreground detection, High-DPI/multi-monitor capture, hotkeys and the packaged `.exe` follow [`docs/MANUAL_QA.md`](docs/MANUAL_QA.md); the test suite covers everything that does not need a desktop.
10. **Benchmark hardware.** The accuracy numbers were produced on Linux with synthetic images; they have not been repeated on Windows or on a real-screenshot set.

11. **v3.0 was written without a Windows desktop.** Everything that does not need one is covered by the Qt-free tests (they run in CI). The offscreen Qt tests, the golden images and every Windows behaviour (native hotkeys, DWM materials, Windows OCR, click-through Lens, autostart, installer) are written but **not yet verified on a real machine**; follow [`docs/MANUAL_QA.md`](docs/MANUAL_QA.md) section "v3.0".
12. **Translation engines.** Alternative engines are optional and only Google is on by default; MyMemory / LibreTranslate terms and Argos / RapidOCR / WinRT package availability must be re-checked before you rely on them ([`docs/ENGINES.md`](docs/ENGINES.md)). No offline pack list is shipped: Argos reports what it offers at run time.
13. **Interface language.** English and Vietnamese cover the new v3.0 surfaces and the tray menu; the popup toolbar labels (Re-scan, Export, Glossary, Save and their status texts) and some older dialog texts are still English only. The language catalogue has keys for them already (`popup.*`).
14. **Not done in v3.0:** a card "add note" action and a free-form "report wrong OCR" action (the card menu has copy source / both and web search), and a recorded performance run on Windows ([`docs/PERFORMANCE.md`](docs/PERFORMANCE.md)).

**Roadmap:** real-screenshot benchmark set, verifying the Windows-only features on real machines, more UI languages, cross-platform context detection.

---

## 12. Privacy

* **Screenshots** are processed locally by Tesseract and never written to disk (the snipper also releases the full-screen grabs as soon as you finish selecting).
* **Translation sends text to the engines you enabled.** Only Google is on by default; it receives the text of lines that the glossary and cache did not resolve (HTTPS, unofficial endpoint). Every other engine is OFF until you turn it on in Settings, which names where the text goes:

  | Engine | Leaves this computer? | Where / what is sent |
  | :-- | :-- | :-- |
  | Glossary / Packs / Database / cache / translation memory | no | - |
  | Google (default) | yes | recognised text of unresolved lines |
  | MyMemory | yes | recognised text, language pair (optional e-mail you typed) |
  | LibreTranslate | only if the server is remote | text to the endpoint you configured; must be `https://` unless it is `localhost` (v4.0) |
  | Offline (Argos) | no | runs locally with downloaded packs |
  | DeepL / Azure | yes | text (+ the application name as DeepL's `context`) with **your** key |
  | AI (LLM) | yes, unless the endpoint is `localhost` | text, application name, domain, and the few glossary terms found in the lines (as hard constraints) with **your** key. **Never screenshots** |

  API keys are stored in the Windows Credential Manager (`keyring`); with no `keyring` installed they stay in memory for the session. They are never written to `config.json`, the log or telemetry.
* **v3.1 local data.** `tm.sqlite` (translation memory) holds *templates* of translated UI lines ("{0} files changed" and their translation), never the concrete numbers / file names; `corrections.json` holds your corrections and OCR fixes (counters are keyed by a hash). Both are local, both can be cleared in Settings > Privacy, and neither is ever sent anywhere. Window titles, hosts and URLs are used for matching only: they are not logged, not stored and not sent to telemetry or AI engines (AI engines receive the *domain*; the short site name only when you tick *Share site name*). The selected-text copy fallback sends Ctrl+C to the foreground application, which may leave an entry in Windows clipboard history (this app restores your clipboard and marks the restore so that it stays out of history); *UI Automation only* avoids the clipboard completely.
* **Update check is opt-in** (off): one GET to `api.github.com` with the app version in the User-Agent; nothing is downloaded or installed.
* **Local files** (`config.json`, `database.json`, `glossary.json`, `history.json`, `app.log`) are plain files in `%APPDATA%\ContextualUITranslator`. History can be disabled in Settings and erased with *Clear All*.
* **Usage statistics are opt-in** and off by default. If, and only if, you agree *and* a Supabase project is configured, the app sends validated numbers and enums (translation latency, OCR time, line count, source type, context domain, language code, feature name, exception class name with `file.py:line:function` frames, whether the previous session crashed) plus a random per-install id. It never sends screen content, recognised or translated text, clipboard, window titles, URLs, file names, directory names or exception messages. The database enforces the same limits with `CHECK` constraints and the app role can only `INSERT`. Details and the exact field list: [`docs/PRIVACY_AND_TELEMETRY.md`](docs/PRIVACY_AND_TELEMETRY.md).

---

## 13. Engineering notes: pre-release audit

Before the public release the project went through an adversarial review (privacy, concurrency, packaging, documentation truthfulness). It found real defects, among them error reports that carried file paths and OCR text, an opt-out that did not drain the queue, a Supabase script with invalid SQL, a lost-update race in the glossary, spreadsheet formula injection in CSV export, and GUI calls made from the keyboard-hook thread. Every finding, how it was reproduced and the fix are in [`docs/AUDIT_REPORT.md`](docs/AUDIT_REPORT.md); each fix has a regression test.

---

## 14. What's new in v3.0

### 14.1 Look and feel
Design tokens (4 px spacing grid, radii 6 / 10 / 14, elevation, motion 90 / 160 / 240 ms, a type scale with Segoe UI Variable and explicit CJK fallbacks) live in `ui/styles.py`; five themes, all text pairs WCAG AA (the tests check every theme, and every derived accent colour). Vector icons, shimmer skeletons, drawn empty / error / offline illustrations, a Save pop, staggered card entry (only when effects are *Full*), a compact one-line mode, glossary-hit highlighting, a left-navigation Settings dialog, a first-run guide, key-capture hotkey fields with instant conflicts, and `Ctrl+K`.

### 14.2 Engines
`Glossary -> Database -> cache -> engine chain`. Each engine has its own pacing, retry with jittered back-off, a circuit breaker (rejected keys pause for ten minutes, quotas for an hour) and automatic fallback to the next enabled engine; the badge shows who answered. The AI engine builds a prompt from the application, domain, text kind and the matching glossary terms, asks for strict JSON with one string per line, validates the shape (any mismatch falls through to the next engine), caps tokens and counts usage for an estimated cost. Details, terms of use and how to add an engine: [`docs/ENGINES.md`](docs/ENGINES.md).

### 14.3 OCR
`AutoOcr` chooses between Tesseract, Windows OCR and RapidOCR (ONNX) from the setting and the installed language packs and keeps the better of two results when the first is weak. `scripts/benchmark_backends.py` measures whichever backends are installed; the published numbers ([`docs/benchmark_backends.md`](docs/benchmark_backends.md)) cover **only Tesseract**, because the others were not installed where this was written.

### 14.4 Lens, hover, selection
The Lens maps OCR boxes to screen pixels at any DPI scale (error below one pixel, tested at 100-300 %), samples the background from the frame around each box, picks black or white text with at least 4.5:1 contrast, fits the font size by search and wraps CJK text without breaking before closing punctuation. It is click-through and excluded from captures where Windows supports it (`SetWindowDisplayAffinity`). Hover translate grabs only a 320x56 px strip around the cursor, after the cursor has settled, at most about three times a second, and only while its modifier key is held (off by default).

### 14.5 Study
Cards come from your Glossary; the schedule (`due`, `interval`, `ease`, `reps`, `lapses`) is stored inside each entry, so it travels with backups, sync and JSON export. SM-2 as published: first two successes 1 and 6 days, then interval x ease; a lapse restarts without touching the ease. Review keys: `Space` reveals, `1`-`4` grade. Quiz distractors come from the same context first. Statistics (due, retention over 30 days, streak, forecast, per-context) are computed from the data and the review log (`study_log.json`, ids and grades only, no text).

### 14.6 Power tools and app-level
Duplicate finder with side-by-side conflict resolution, bulk edit, find and replace with a preview, import preview with a per-row report, sync folder (three-way merge by entry id and `updated`, conflict copies kept, an unreadable remote file is never overwritten), scheduled zip backups, per-application rules and custom domains, `RegisterHotKey` hotkeys, autostart, portable mode (put a file named `portable.flag` next to the exe; data goes to `data/`), an opt-in update check, redacted diagnostics, an Inno Setup installer.

---

## 15. License

The source code in this repository is MIT, see [`LICENSE`](./LICENSE). **Binary releases bundle PyQt5, which is available under GPLv3
or a commercial licence; they are therefore distributed under GPL-3.0-or-later terms with the corresponding source** (decision #35;
this is not legal advice and the owner must confirm). Third-party licences: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
