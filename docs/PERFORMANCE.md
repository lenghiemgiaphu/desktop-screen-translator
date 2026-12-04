# Performance budgets

| Budget (from the handover) | Status |
| :-- | :-- |
| Popup first paint < 120 ms after OCR + translation are ready | **Not measured** (needs a Windows desktop). Nothing added in v3.0 runs on the GUI thread beyond painting: results are rendered once; the stagger animation starts after layout and only when effects are *Full*. |
| Animations 60 fps | **Not measured.** Fade / slide / pop use `QPropertyAnimation` (no per-frame Python). The skeleton shimmer repaints at about 30 fps and only while visible. |
| Idle CPU ~0 % | **Not measured.** Timers: theme poll every 4 s (one registry read), maintenance every 30 s (two `stat` calls and a date compare), hover poll every 120 ms **only when hover translate is enabled**, skeleton timer only while visible. |
| Idle RAM growth bounded | **Not measured.** The Re-scan snapshot is one image; the review log keeps at most 20 000 rows; the icon cache holds at most 512 pixmaps. |
| Startup to tray < 2 s without optional engines | **Not measured end to end.** Optional packages are imported lazily; the Qt-free import cost is below. |

## What was measured (Linux sandbox, Python 3.12, Qt-free code paths; `python scripts/measure_core.py`)

| Measurement | Median |
| :-- | --: |
| Import of config + core + engines + srs + sync (cold, median of 5 processes) | 64 ms |
| `EngineChain.translate_batch` overhead, 30 lines, instant fake engine | 0.016 ms |
| `Glossary.term_hints`, 30 lines against 5 000 entries | 1.95 ms (was 127 ms before a substring pre-check) |
| `fit_font_size`, one 300x18 box | 0.039 ms |
| `build_lens_items`, 30 regions on 900x600 | 13.4 ms |
| Command palette rank, 16 commands | 0.38 ms |
| `find_duplicates`, 5 000 entries | 20 ms |
| `merge_snapshots` (three-way), 5 000 + 5 000 entries | 9 ms |

OCR accuracy / latency of the available backends: `docs/benchmark_backends.md` (Tesseract only was available; Windows OCR and RapidOCR were not installed, so no number is claimed for them).

## Dependency sizes
`python scripts/dependency_sizes.py` prints the installed size of every (optional) dependency. In the sandbox only Pillow (20 MB), numpy (54 MB),
onnxruntime (62 MB) and openpyxl (0.8 MB) were installed; **PyQt5, keyring, Argos / CTranslate2, RapidOCR, WinRT and genanki sizes were not measured**.
The installer / exe growth must be measured by building with and without each extra (`build.spec` excludes the heavy ones by default).

## How to measure the GUI budgets on Windows
Task Manager -> Details for CPU / memory at idle for 5 minutes with the popup closed; for first paint use the `perf_counter` stamps around `render_results`
(add a temporary log line); for frame rate use *Full* effects with a 6-card result and watch for dropped frames (Xbox Game Bar -> Performance).
