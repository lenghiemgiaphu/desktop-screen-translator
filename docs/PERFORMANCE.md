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
processes more slowly and other machines have other packs, so these figures do **not** describe the application on a real desktop. For Windows see the second round below.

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

## Second round: Windows
**The owner's measurement** (2026-12-25, Windows 11, 12 cores, Python 3.12.10, ten language packs, 8 scans per case, SYNTHETIC screens, instant engine): `--cold` against
the head start, median over all scans **3410 -> 2805 ms**, geometric mean ratio 0.825 [0.783, 0.841], 660 ms saved on the median case, same output everywhere.
The gain is far smaller than on the cloud machine (0.407): a Tesseract pass takes about 3.3 s there instead of 0.3 s, and a selection of 300 ms hides
only a small part of that. Even a single word took 3.1 s. (The CPU figure x0.54 of that report is void: Windows does not report child processes.)

**Amendment 3** (after that measurement, before any measurement of the change). Candidate: keep one loaded process ready *between* captures, for a block of
text (mode 6) and for a single line (mode 7), and replace a used one at once. The script therefore waits 4 s between captures (`--gap`), about the time to read
a translation, and starts like the application, with the processes loaded. Rules 1 to 5 stay, with two additions. CPU: a process counts for the capture that uses
it, so only the initial load and a final leftover are extra. Memory: at most 600 MB in total with ten packs, and a setting must switch it off. **Goal on the owner's
computer: a median of at most 1000 ms**, and a single line as well. *Look for Tesseract once* is tested again there, because its stage took 32 to 51 ms on Windows.

### Where the 3 seconds go (measured on the owner's computer, Tesseract 5.5.3, menu image, median of 5)
| Languages | ms |
| :-- | --: |
| `eng` alone | 218 |
| `chi_sim` / `jpn` / `kor` alone (packs of 53 / 36 / 15 MB that also hold the older recogniser) | 1092 / 808 / 699 |
| all ten | 3258 |
| all ten, process already loaded: from sending the image to the complete table | **259** |

So about 3.0 of 3.3 s is loading, repeated for every capture. A loaded process holds 374 MB. All five loaded runs gave the same bytes as the ordinary way.

**The memory limit of Amendment 3 is not met:** two processes hold about 750 MB with these ten packs, not 600. The owner was asked and chose two processes
(2026-12-25), because one process would leave single lines at about 3 s. With smaller packs it is less (about 225 MB each on the cloud machine).

**Rejected: `--oem 1`** (load only the newer recogniser). It cuts the ordinary run from 3258 to 1858 ms and the memory to 237 MB, but of 117 synthetic images only
51 gave the same table and 34 gave other words (5 of the 39 undisturbed images). Some words were better, some worse; rule 1 allows no difference.

**Found on the way:** the owner's `vie.traineddata` was damaged (bytes replaced as if it were text). Tesseract lists such a pack and then skips it silently, so all
OCR there ran without Vietnamese. The application now reports damaged packs (`core/ocr_packs.py`). All Windows figures above are without the Vietnamese pack.
After the owner agreed, it was replaced by the official one (tessdata_fast 4.1.0): all ten packs load, 3176 ms for the same image.

### Second round on the cloud machine
Ten packs (small ones, so loading is only about 0.5 s), 3 scans per case, 1.5 s between captures, `--cold` against processes kept ready: ratio 0.280 [0.267, 0.302],
single line 561 -> 89 ms, same output, CPU x1.11. The case with a second pass (code, dark) gains least, 0.80. A version that also kept the second-pass mode ready
reached 0.231, but would hold a third process.

### Second round: final measurement on the owner's computer
**Run by the owner** (2026-12-25, Windows 11, Python 3.12.10, 12 cores, ten language packs including the repaired Vietnamese one, instant engine without network,
SYNTHETIC screens, 4 scans per case, 300 ms from the hotkey to the release). Before: `--cold`, no pause between captures. After: processes kept ready, 4 s between captures.

| Case | Before ms, median (slowest) | After ms, median (slowest) | Ratio |
| :-- | --: | --: | --: |
| button (90x30), one line | 3299 (4376) | 295 (346) | 0.09 |
| menu, light | 4160 (4742) | 414 (457) | 0.10 |
| menu, dark | 3605 (5034) | 297 (446) | 0.08 |
| IDE, dark | 3753 (5191) | 416 (624) | 0.11 |
| code, dark | 3742 (4279) | 627 (736) | 0.17 |
| paragraph | 3984 (4070) | 323 (440) | 0.08 |
| small font | 3909 (4530) | 337 (469) | 0.09 |
| article (900x420) | 4484 (5687) | 738 (1015) | 0.16 |
| settings page (1200x700), 24 lines | 4784 (7435) | 1108 (1282) | 0.23 |

Median over all scans **3881 -> 428 ms**; geometric mean ratio 0.115 [0.093, 0.128]; 3572 ms saved on the median case; same output in every case; no slower case; the first scan
after the start 4105 -> 636 ms. **The goal of Amendment 3 is met**: the median is below 1000 ms, and a single line as well. The settings page alone stays above it.
Rule 4 (CPU) could not be checked: Windows does not report the CPU time of child processes. The memory limit was not met (see above).

Of the 428 ms, OCR takes 79 % (345 ms), building the cards 37 ms, the popup 20 ms and preparing the image 12 ms.

**What this does not say.** The time of the network comes on top. Four scans per case are few, so the slowest values are only a hint. A capture that follows the last one
within about 3 s may find the next process still loading and then takes longer; that case was not measured. Real screens were not measured: `--screens --offline` does it once `data/screens/` is filled; its goal is fixed in `docs/research/QUESTIONS.md` (RQ3c).
