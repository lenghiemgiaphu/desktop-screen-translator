# Architecture

Layers: `core/` (Qt-free logic, unit-tested), `ui/` (PyQt5, thin), `main.py` (tray, hotkeys, wiring), `config.py`, `experiments/` + `study/`
(research harness), `scripts/` (tools). Rule enforced by `tests/test_architecture.py`: `core/` never imports Qt or `ui/`.

## How a capture becomes a translation
![From a screen region to a translation](../assets/diagrams/how-it-works.svg)

1. Hotkey (`core/winhotkey.py`, `ui/hotkeys_native.py`) -> `main.py` asks `core/context_detector.py` (+ `core/web_context.py`) for the **foreground context** *before* the snipper opens.
   Meanwhile `AppExtras.prepare_capture` starts Tesseract on the thread pool (`core/ocr_warm.py`): it loads its models while the user selects.
2. `ui/snipper.py` crops the selected region (multi-monitor, High-DPI) into memory. Its bar (`ui/capture_bar.py`) only emits which mode was chosen; `main.py` decides who gets the next area.
3. A `QRunnable` (`ui/workers.py`) runs OCR: `core/ocr/selector.py` (`AutoOcr`) -> Tesseract / Windows OCR / RapidOCR; `core/ocr_engine.py` preprocesses and rebuilds lines / paragraphs.
4. `core/translator.py` (`HybridTranslator`): glossary stores (the best match of all stores; for equal matches user Glossary -> packs -> Database; `Glossary.lookup`) -> translation memory (`core/tm.py`) -> LRU cache -> engine chain (`core/engines/chain.py`).
5. `ui/overlay.py` shows the results as rows (`ui/result_card.py`); Save goes through `core/save_service.py`; Lens / hover use `core/lens_layout.py`.
   Watch mode (`ui/watch.py`) repeats steps 2 to 4 for one area; `core/watch.py` decides when, so most grabs never reach OCR.
   For film subtitles `core/subtitles.py` decides instead, in the worker pool, and hands OCR a picture in which only the letters are left.
   The on-screen guide (`ui/guide.py`) runs step 3 for one area, translates only the label of the current instruction and lets `core/guide.py` choose the place.
6. Metadata-only telemetry (opt-in) through `core/pipeline_events.py` and `core/telemetry.py`.

## Threading model
GUI thread: widgets only. Worker pool: capture post-processing, OCR, network, SQLite, file I/O. Timers: hover / watch / backup / sync run light checks on the GUI thread and hand work to the pool (sync also looks at its files there, because they may be on a network drive).
Shutdown: `aboutToQuit` -> `AppController.shutdown`, which saves everything; when a job is still running after that, `core.shutdown.leave` ends the process. Ctrl+C -> `core/shutdown.py`.

## Module map
See the tree in `DESCRIPTION.md` (section 3). New in v4.0: `core/netpolicy.py`, `core/shutdown.py`, `core/engine_hint.py`; `experiments/`; `study/`; `scripts/uict_tools.py`, `build_uict_draft.py`, `build_report.py`, `make_notices.py`.

## Decision log
`docs/DECISIONS.md` (#1-#38). Index of themes: engines #7-#10, study #11-#12, sync #13, hotkeys #14, UI #15-#19, context #20-#22, memory #23-#25, selection #26, guard #27, packs #28-#29, performance #30, v4.0 safety #31-#34, licence #35, research integrity #36-#38.
