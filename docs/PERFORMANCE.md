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
| Import of config + core + engines + srs + sync (cold, median of 5 processes) | 280.958 ms |
| EngineChain.translate_batch overhead, 30 lines, instant fake engine | 0.030 ms |
| Glossary.term_hints, 30 lines against 5 000 entries | 4.628 ms |
| fit_font_size, one 300x18 box | 0.135 ms |
| build_lens_items, 30 regions on 900x600 | 47.440 ms |
| Command palette rank, 16 commands | 0.265 ms |
| find_duplicates, 5 000 entries | 50.029 ms |
| merge_snapshots (3-way), 5 000 + 5 000 entries | 13.171 ms |
OCR accuracy / latency of the available backends: `docs/benchmark_backends.md` (Tesseract only was available; Windows OCR and RapidOCR were not installed, so no number is claimed for them).

## Dependency sizes
`python scripts/dependency_sizes.py` prints the installed size of every (optional) dependency. In the sandbox only Pillow (20 MB), numpy (54 MB),
onnxruntime (62 MB) and openpyxl (0.8 MB) were installed; **PyQt5, keyring, Argos / CTranslate2, RapidOCR, WinRT and genanki sizes were not measured**.
The installer / exe growth must be measured by building with and without each extra (`build.spec` excludes the heavy ones by default).

## How to measure the GUI budgets on Windows
Task Manager -> Details for CPU / memory at idle for 5 minutes with the popup closed; for first paint use the `perf_counter` stamps around `render_results`
(add a temporary log line); for frame rate use *Full* effects with a 6-card result and watch for dropped frames (Xbox Game Bar -> Performance).

## Capture to translation: protocol (written before the first measurement and before any optimisation)
**Question.** From the release of the mouse button to the first paint of the translated cards, where does the time go, and which changes shorten it?

**Instrument.** `scripts/measure_latency.py` runs the real region crop, popup, worker thread, Tesseract, translator and card rendering on seeded
SYNTHETIC screens. Before the timed scans it runs one scan that is not counted. The order of the cases is shuffled in every round. Stages that run
inside another stage are shown as part of it. The network is **not** in the total: the default engine answers at once, and `--google` (off by
default) measures the real service on the synthetic text only.

**Decision rule for each change**, against the code before it, in alternating processes on the same machine:
1. *Same output.* Recognised text, block boxes and translations are identical in every case. Otherwise the change is rejected, whatever it saves.
   OCR quality is not measured here, so nothing that could alter it is accepted.
2. *Real gain.* The geometric mean over the cases of the ratio of median totals is at most 0.95, or at least 10 ms are saved on the median case;
   in both situations the 95 % bootstrap interval of the ratio (scans resampled inside each case) stays below 1.
3. *No victim.* No case gets slower by more than 5 % **and** more than 10 ms.
4. *Cost.* CPU time per scan (this process and its children, where the system reports it) rises by at most 25 %: watch mode scans continuously.
5. *Privacy.* No request, connection or cookie that the old code did not send.

A change that needs the network or a cold start to show its effect cannot meet rule 2 here. It is accepted only for a countable effect (connections
opened, processes started, modules imported), and is reported as such, without a claim in milliseconds for real use.
**Goal for all accepted changes together:** at least 20 % off the median total. The final figures come from a new run, not from the runs that selected
the changes. Changes that fail a rule are listed with their numbers.

**Amendment 1** (after the first measurement of the old code, before any changed code was measured). Loading the language models turned out to be the
largest part, and it can start at the hotkey. So each scan now begins with the hotkey step, followed by an assumed selection time of 300 ms, which is
short on purpose; 0 and 1000 ms are reported as well. The total still starts at the release of the mouse. CPU time is counted from the hotkey, so work
that is started early and thrown away is paid for in rule 4.

**Amendment 2** (after the candidates for Amendment 1 were measured, before the two-scan measurement). Running two passes at once ended in Tesseract's
30 s time-out on the 4-core test machine. The likely cause: each process starts one OpenMP thread per core and the threads of both wait by spinning. The
application can reach this state (watch mode or hover during a capture). `OMP_THREAD_LIMIT=1` did not change the time of a single scan, so rule 2 rejects
it as a speed-up of single scans. It gets its own test: `--two` reads each case and a full screen (1920x1080) in two threads at once. Accepted when the
output is the same, the geometric mean ratio of the medians is at most 0.9, and a single scan of the full screen is not slower by more than 5 % and 10 ms.

### Results (2026-12-25)
**Read this first.** Linux cloud machine with 4 cores, Tesseract 5.3.4 with five language packs, Qt offscreen, SYNTHETIC screens, no network. Windows starts
processes more slowly and other machines have other packs, so these figures do **not** describe the application on a real desktop. **NOT RUN on Windows.**

Final run: 12 scans per case and version, processes alternating, 300 ms from the hotkey to the release.

| Case | Before ms | After ms | Ratio |
| :-- | --: | --: | --: |
| button (90x30), one line | 287 | 289 | 1.01 |
| menu, light | 347 | 108 | 0.31 |
| menu, dark | 314 | 77 | 0.24 |
| IDE, dark | 352 | 111 | 0.31 |
| code, dark (two passes) | 821 | 583 | 0.71 |
| paragraph | 325 | 83 | 0.25 |
| small font | 319 | 83 | 0.26 |
| article (900x420) | 484 | 247 | 0.51 |
| settings page (1200x700) | 495 | 261 | 0.53 |

Geometric mean ratio 0.407 [0.401, 0.411]; median over all scans 348 -> 111 ms; same output in every scan; CPU time x0.70; no slower case.
The result depends on the selection time: with 1000 ms the ratio is 0.408, with 0 ms it is 0.976 [0.961, 1.009], **no gain**. Re-scan, watch mode and hover
have no selection step and gain nothing either.

**Where the time went before:** Tesseract 91 %, of which about 180 to 210 ms per process is loading four of the five language models (76 ms with `eng` alone against
287 ms with all, light menu). Building the cards 3 %, looking for usable OCR engines 2 %, everything else 2 %.

**Two scans at once** (`--two`): with Tesseract's own number of threads 4.6 to 30 s, and in 7 of 10 cases both scans ended in the time-out; with one
thread each, 0.27 to 0.88 s, practically the time of one scan. Same text; a single full screen took 873 ms either way.

| Change | Measured against the code before it | Verdict |
| :-- | :-- | :-- |
| Start Tesseract at the hotkey (`core/ocr_warm.py`), mode 6 | ratio 0.399 [0.395, 0.407], CPU x1.03, same output | **kept** |
| One OpenMP thread for each Tesseract process | single scan 1.004 [0.989, 1.019], CPU x0.68; two scans at once: see above | **kept** (Amendment 2) |
| Keep the connection to Google open for 60 s | 3 requests: 1 connection instead of 3 (test with a local server) | **kept**, no claim in ms; real service NOT RUN |
| Import `deep-translator` at the hotkey | moves a one-time import of 52 to 74 ms out of the first translation | **kept**, first translation only |
| Also start mode 7 (a single line) early | 0.844 [0.830, 0.856]; the button falls from 283 to 47 ms, but CPU x1.34 | rejected: rule 4 |
| Also start mode 11 (second pass) early | 0.966 [0.948, 0.985]; code from 557 to 320 ms, CPU x1.33 | rejected: rules 2 and 4 |
| Run the second pass at the same time as the first | time-out after 30 s; this led to Amendment 2; not tried again with one thread | rejected |
| Look for Tesseract once instead of at every scan | 0.957 [0.942, 0.973], 4 ms saved | rejected: rule 2 on this machine |
| Faster PNG compression for Tesseract's input | 1.016 [0.997, 1.043] | rejected: no gain |

*Look for Tesseract once* deserves another look on Windows, where starting a process costs more: the line "look for usable OCR engines" shows it.

### Measure it on your computer
```powershell
python scripts/measure_latency.py --cold --json "$env:TEMP\before.json"
python scripts/measure_latency.py --json "$env:TEMP\after.json"
python scripts/measure_latency.py --compare "$env:TEMP\before.json" "$env:TEMP\after.json"
```
Each of the first two takes one to a few minutes; leave the computer alone meanwhile. `--cold` leaves out the head start only, not the thread limit.
Windows does not report the CPU time of child processes, so the CPU figure means nothing there.
