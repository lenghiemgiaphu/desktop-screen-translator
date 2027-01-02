# Changelog
All notable changes. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Older history: `docs/CHANGES_v2.md`.

## [Unreleased]

### Added
- **Offline translation that can be switched on in Settings** (`core/offline_models.py`, `core/engines/local_model.py`): *Translation engines > Offline > Download* fetches an OPUS-MT model, checks it
  and ticks the engine. It needs no account and has no limit, and it answers when Google refuses requests. The libraries are in `requirements.txt` and in the `.exe`; until now the engine needed Argos
  Translate, which the `.exe` left out and no window could set up.
- **Film subtitles in Watch mode** (`core/subtitles.py`, a button on the watch card): light subtitles are taken out of the moving picture before they are read, and the film behind them no longer triggers
  readings. Not yet tried on a real film. X10 (`experiments/x10_subtitles.py`, RQ9) tests it on synthetic streams: the first run missed
  its criterion and showed a fault with thin letters; after the repair, a run on new streams met it.
- **Watch mode may use engines with your own key** (Settings > Hotkeys), off by default. After a service refuses a request, Watch mode leaves it alone for 30 seconds.

- **A demo of the button finder that runs in the browser** (`site/finder.html`): up to three marked labels or none, as in RQ10, in the seven languages that met its limits. Prepared screens work at once; for
  a visitor's own labels the two models (about 105 MB) are loaded on request and run on the visitor's computer. The page names the false marks and what was not measured. The application is unchanged.

### Changed
- **Study cards say when a card returns.** *Again* now reads "again today", because the card comes back in the same session; before, all four buttons of a new card read "1 d". The first two reviews still come after 1 and 6
  days for every passing grade, as in SM-2, and a line under the buttons says so. From the third review on, *Hard*, *Good* and *Easy* give different intervals: the grade changes the ease before the interval is computed.
  A card also shows its domain, its example sentence and the *Speak* button, which stays hidden while the sound would give the answer away.
- **Result window:** the source of an answer stays at the right edge in long rows too; the match is shown only when it is below 100 % (the tooltip always has it); the arrow of the language box stands next to the name; the
  triangle in the corner is gone (every edge still resizes the window); *Save (4)* reads *Save all (4)*.
- **Watch card:** a thin line between two translations, a picture of its own for *Film subtitles*, and more room between the card and the area.
- **Capture bar and first-run guide:** the keys in the hint are drawn as keys, `→ Vietnamese` names the target, the guide shows the real bar, and *Skip* stands away from *Back* and *Next*.
- Vietnamese texts use one spelling for tone marks (*Hủy*, *Xóa*, *Khóa*).

### Fixed
- **The icons of the watch card and the on-screen guide had no visible tooltips:** Qt shows none in a window that is never active.
- **Icons looked blurred on a second monitor with a larger scale.** Each icon now has a picture for every monitor. The jagged icons in the README came from the screenshot script, not from the application.

### Research
- **X11** (`experiments/x11_unsure.py`, `results/x11_unsure*`), exploratory, on the programs of RQ8: what to do when the model that finds controls is not sure. Its confident mistakes come almost only from screens that lack the
  control, and they mostly differ from it in one word. With the verifier, offers of up to three places stay away from more of these screens in seven of eight languages, hardly in Vietnamese. No earlier verdict changes, and nothing is in the application.
- **RQ10** (`experiments/x12_offers.py`): such offers were tested once on six new programs, with limits that were published first. They met them in seven of eight languages, and the verifier kept 6 to 18 more absent
  screens in 100 empty. In **Vietnamese** both hypotheses are refuted. Whether people choose well among the marks is not tested, and nothing is in the application.
- **RQ11** (`experiments/x13_engine_context.py`): whether the application name and a term saved earlier help a local language model on labels with several meanings. Tested once, with limits that were published first: no gain shown for
  either. A saved term helps where the program's translators used the same word and does as much harm where they did not, because the prompt makes it mandatory. The application is unchanged.
- **The test on real screens (RQ3) is ready to be filled; it has not been run.** `scripts/annotate_page.py` shows each screenshot beside the text that is typed, and lets a second person check it. The planned set is 60
  images instead of 108. Rules for comparing the OCR engines (RQ3b) and a goal for the time of a capture (RQ3c) were fixed before any screenshot was annotated. `experiments/x3_ocr.py` has a command line and the 95th
  percentile; `scripts/measure_latency.py --screens --offline` times every stage on the same pictures. The test split can no longer be frozen by accident before the second person has finished.
- **One paper instead of two.** The two-column `docs/research/paper/technical-report.tex` is now the paper, and the long `paper.tex` is deleted (it stays in the history). The sentences for every verdict of the user study moved into it
  word for word, with the criteria and the limits of the study. `build_report.py` checks it by default.
- **The paper describes the present state:** MyMemory, offline translation and film subtitles, with both runs of X10 marked SYNTHETIC. What was not measured is named.

### Documentation
- README, website, one-pagers and defence notes agree with the application again, and say which parts are newer than the release. The pictures of the engine settings and of Watch mode were rendered again.

## [4.3.2] - "A second translation service for the user study" (2027-01-01)
Only fixes. This is the version for the user study (RQ5); it replaces 4.3.1 before any participant took part.

- **MyMemory works for English text**, so it can stand in when Google refuses requests.
- **List items are translated as one text**, without the bullet.
- **Short results no longer stretch** over the window.

### Fixed
- **MyMemory never translated English.** The translator marks Latin text as "auto", and the engine refused that, so it could not stand in when Google refuses requests. It now guesses the
  language on this computer and takes English when unsure. Tested against a local stub server only.
- **List items were cut in two.** A bullet was read as `+` or `e` and made the first line start further left than the second, which then became a text of its own; two short items in a row
  could also become one text. The marker is now dropped and each item is one text.
- **Short result rows no longer stretch** over the free height of a tall result window. The four `popup_*` reference pictures changed with it.

### User study
- **The sessions use Google first and MyMemory when Google does not answer.** With Google alone, a refused request would have left the participant without a translation. The consent form names both services.
  The release itself still has only Google switched on. Hypotheses, margins and criteria of RQ5 are unchanged (`docs/research/QUESTIONS.md`, Amendments).

### Website
- **A page that introduces the project** (`site/`, built by `scripts/build_site.py`): a demo that can be dragged over, the results including the refuted hypotheses, what has not been tested, and the download. Its charts are drawn
  from `results/` when it is built, and a test keeps the labels of the user study off the page. `.github/workflows/pages.yml` publishes it on GitHub Pages. The application is unchanged.

### Research
- **A short edition of the paper**, `docs/research/paper/technical-report.tex`: a technical report of four pages in two columns, with the system, the three studies and the limits. `build_report.py --paper <file>` and a test compare its
  numbers with `results/`, and it reads the same file with the values of the user study.
- **The paper is one LaTeX file**, `docs/research/paper/paper.tex`: figures, tables and references are inside, and it compiles with pdfLaTeX or on Overleaf without any script. It replaces the Markdown template, the
  separate passages of the author and the PDF made by a browser. `build_report.py` now compares every quoted number of the paper with `results/`; `--study` writes the values of the user study after it has been run.
- **The paper describes the whole application again**, under the title "Context-Aware Screen Translation of User-Interface Text": text recognition, context, choice of terms, translation memory, privacy, tests and parameters, as they
  are in 4.3.1. The checks on synthetic data have a section of their own, marked as no evidence. `build_report.py` compares the parameters with the source code and refuses synthetic numbers outside that section.
- **The paper is ready for the user study.** Method and results of RQ5 are in the paper, with a text for every possible verdict that was written before the study. `build_report.py --final` needs RQ5, but not
  the test of text recognition on real screens (RQ3); the paper states that as a limit and draws no conclusion about it.
- `docs/research/references.json` records what was opened to check each source of the paper.
- **The paper and the portfolio texts are easier to read, with the same numbers.** The paper lists its questions and the criteria of study B in tables, says what *refuted* means, and describes the system and the
  limit used for RQ7. Deck, poster, pitches, demo script and one-page summaries now tell the same story as the paper, the negative results included.
- The paper shows how the application works and the order of work (figures 1 and 2) and describes the lookup as the code does it.
- `build_report.py --rehearsal` tests the way from the study files to the paper with synthetic data, and stamps the paper.

### Documentation
- The paper says how one list of 30 labels gives 30 present and 30 absent screens; before, the number of terms seemed too large for the number of screens.
- **New diagrams** of the application, of the research questions with their results, and of the order of work, for the README, the paper and the poster (`scripts/make_diagrams.py`). They replace the Mermaid drawings of the README
  and `DESCRIPTION.md`. The old one said that the first store with an answer wins; in fact the best match of all stores wins, and the order decides only between equal matches.
- Four README pictures showed labels of the user study, or close relatives, or a translation of one. They now show other labels, and a test keeps the labels of the task cards out of the script that makes the pictures.

## [4.3.1] - "Fixes before the user study" (2026-12-25)
Only fixes. This is the version for the user study (RQ5).

- **The result window fits its rows again.** After a capture of one line, every later window had room for one line only.
- **After a short network failure, a new capture asks again at once** instead of repeating the old error for up to 30 seconds.
- **The Lens** draws the translation about as tall as the original text.

### Fixed
- **The result window remembered a size that nobody had chosen.** It stored its automatic height as if the user had set it, so the first capture decided the size of all later windows. Only a size dragged at the
  edge or the corner is remembered now. A size stored by an earlier version is forgotten once.
- A result window with a remembered size could reach below the screen, or cover the captured text near the right edge.
- **A capture within 30 s after a network failure showed the old error** without asking the service again; only *Retry* did. A rate limit is still remembered, because asking again would make it worse.
- The Glossary missed a few near matches exactly at the similarity limit (89.5 %, rounded to 90), because the quick check by length did not round. Found by a random test that compares the index with a full scan.
- **The Lens drew the translation much smaller than the original text** and left specks of the old letters around it. The painted area is now 2 px larger on every side, and a single line is about as tall as the
  text it replaces, if the translation is not too wide. **Not yet tried on a real desktop.**
- The language box of the result window cut the first letters of a long name such as *Chinese (Simplified)*.

## [4.3.0] - "Faster captures and redrawn windows" (2026-12-25)
This version closes the feature work: from here on only fixes.

- **Much faster captures:** loaded Tesseract processes wait between captures. On the owner's Windows computer with ten languages the median fell from 3.9 to 0.4 s (synthetic screens, network not counted). It needs memory: about 750 MB there. *Settings > OCR > Keep Tesseract ready* switches it off.
- **Settings, history, Glossary and the first-run guide** redrawn, completely in Vietnamese and English, with a search that ignores accents.
- **Fixed:** `F8` while Settings was open left a selector that could not be closed; the Lens stayed on the screen after its window was closed; damaged OCR language packs were skipped without a word.

### Changed
- **Captures no longer wait for Tesseract to load its languages.** Loaded processes wait between captures (*Settings > OCR > Keep Tesseract ready*, on by default). On the owner's Windows computer with ten languages, loading
  took about 3 s of every capture. Measured there on synthetic screens, without the network: median 3881 -> 428 ms, a single line 3299 -> 295 ms, the same text everywhere; only a page of 24 lines
  stays above one second (`docs/PERFORMANCE.md`). The price is memory: about 375 MB for each of two processes there; they stop after 30 minutes without a capture.
- **Translations appear sooner after a capture.** Tesseract loads its language models while the area is still being selected. On a Linux test machine with synthetic screens the median time from the release of the
  mouse to the cards fell from 348 to 111 ms without the network, with the same text. No gain for one-line areas, re-scan, watch mode and hover. On Windows with ten languages this step alone saved less (3410 -> 2805 ms); the entry above closes the rest.
- The connection to Google is reused for up to 60 s, without cookies. Nothing is contacted before there is a line to translate.
- **Settings, history, Glossary and the first-run guide redrawn** in the style of the capture bar (`ui/form_kit.py`), in all four themes and completely in Vietnamese. **Not yet tried on a real desktop.**
  - *Settings:* a search box (`Ctrl+F`), pictures to choose the theme, one line of explanation where it is needed. Options that have no effect at the moment are disabled.
  - *History:* a window of its own, by day, with search, language filter, copy, save to the Glossary, and deleting one capture with Undo. It no longer replaces the result on the screen.
  - *Glossary:* one line for search and *Add*, one for the filters; the ID, date and use count are hidden until chosen (right-click on the header). `Ctrl+N` adds, `Ctrl+F` searches.
  - *First run:* four new steps. It can look for Tesseract again after the installation, and it refuses a capture key that another function uses.
- **Search ignores accents** in these windows: `cai dat` finds `Cài đặt`. In the Glossary the words may stand in any order.
### Fixed
- **`F8` while Settings or another dialog was open** put a selector over the whole screen that took no click, and `Esc` closed the dialog behind it. Hotkeys and the tray menu now bring the open dialog to the front;
  a dialog that opens during a selection (an update notice, say) closes the selector.
- **The Lens stayed on the screen** after its window was closed and during the next capture, and it appeared even when the window had been closed before the translation was ready.
- Running the first-run guide from Settings and then pressing *Save* wrote the old hotkey, theme and Tesseract path back.
- **On-screen guide:** labels that begin with a verb were cut: *Edit > Select All* was searched as "All", *Click Open Recent* as "Recent".
- History: a few rows were stretched over the whole height of the window.
- Three failures of a waiting Tesseract over the whole running time switched the faster captures off until the next start. Now only three failures in a row do.
- **A damaged OCR language pack is now reported** (at the start, in Settings and by `python main.py --check`). Tesseract skipped it without a word, so that language was misread.
- Two OCR scans at the same time (a capture while watch mode or hover reads) could block each other until the 30 s time-out. Each Tesseract process now uses one thread.
- *Cancel* in Settings now also takes back an API key that *Test connection* had stored.
- The entry editor of the Glossary ignored the chosen theme; the context filter showed English names in the Vietnamese interface.
- The study window had a light background and unreadable labels in the dark themes. Several buttons and headers of the study window and of the Glossary tools (duplicates, bulk edit, replace, import) were still in English.
- The button *Manage language packs* in Settings did nothing and was removed.
### Added
- **X8** (`experiments/x8_shortlist.py`, `results/x8_shortlist*`; RQ7 in `docs/research/QUESTIONS.md`) was run once on six languages. Finding the named label among the first three: supported in all six. Marking up to
  three places within the bounds fixed before: supported in ja, fr, es and ru, **refuted in ko and de**. The model is still not part of the application.
- **X9** (`experiments/x9_verify.py`, `experiments/x9_model.py`, `results/x9_verify*`; RQ8 in `docs/research/QUESTIONS.md`): a second model that reads the wanted and the found label together, to notice that a control is missing. Run once on six new programs
  in eight languages. More right answers than before (+8 to +20 points), supported in five languages; **good enough for a single answer: refuted in all eight**. The application has not changed.
### Tests and tooling
- `tests/ui/test_qt_app.py` starts the whole application offscreen with a stand-in OCR and engine, and checks how hotkeys, dialogs, selector, popup and Lens work together.
- `scripts/measure_latency.py` measures a capture stage by stage and compares two versions; the rules for accepting a change were written first.
- **Report** (`docs/research/REPORT.template.md`, `scripts/build_report.py`): a second study with RQ6 and RQ7, filled from the result files. The passages marked *author* are still for the author to write.
- **Research review:** every number in the report template and in `QUESTIONS.md` was compared with `results/`. One value was corrected (RQ1c, `soft` minus `soft_wrong`: +0.5, not +0.6); no verdict changed. The report now also
  shows results that were left out: intervals over programs, refusing by the baselines, and the gain of X9 at equal error (6 to 12 points instead of 8 to 20). X2 and X4 were run again, X2 results are labelled SYNTHETIC, and
  `status.json` no longer calls experiments NOT RUN that have a result.

## [4.2.0] - "Capture bar, watch mode and a safer glossary sync" (2026-12-25)
**Update recommended if you use a sync folder:** up to 4.1.1, a missing sync folder (drive unplugged, cloud folder not ready) could empty the Glossary.

- **Capture bar:** after `F8`, choose between translating an area, Watch, Guide, Lens and selected text. Dragging at once still translates.
- **Watch mode:** the translation of a chosen area is renewed when its text changes. It pauses when another or a sensitive window appears, and uses free engines only.
- **On-screen guide (prototype):** paste the steps of a tutorial, and the control that each step names is framed.
- **Google Cloud engine:** the official API with your own key, off by default.
- **New result window**, a shorter tray menu and a complete Vietnamese interface.
- **Fixed:** memory that grew with every popup, slow exit, and translation that stayed off after the network was back.

### Added
- **On-screen guide, first prototype** (tray menu; `core/guide.py`, `ui/guide.py`): paste the steps of a tutorial, choose the program's area, and the control that each step names is framed, also when the
  program is shown in another language. It points only at text read from the screen, says so when it finds nothing or several places, and translates only the pasted label. The limits are set by hand,
  icons without text cannot be found, and steps do not advance by themselves. **Not yet tried on a real desktop.**
- **X7** (`experiments/x7_guide.py`, `experiments/x7_model.py`; RQ6 in `docs/research/QUESTIONS.md`): a small sentence encoder, trained on human translations of nine open-source programs, must find the label
  that an English instruction names on a Vietnamese or Chinese screen, and must refuse when it is absent. **Finding: supported** (vi +8.7, zh-CN +8.0 points over the best of five baselines on four held-out programs). **Refusing: refuted** in both languages, so the
  model is not part of the application. The trained weights are not in the repository; NLLB-200, one of the baselines, is licensed for non-commercial use only.
- **Guide suggestions, a prototype that is off by default** (a box in the guide's dialog, `guide_suggestions`): when a control is not found, up to three similar places are marked with dashed, numbered frames, and the card
  says that none of them may be right. It compares strings with a limit set by hand. **Not tried on a real desktop.** The experiment on such marks with the trained model (X8, RQ7) is written down but NOT RUN.
- **Google Cloud engine** (`core/engines/google_cloud.py`): the official Cloud Translation API with your own key, off by default. The default *Google* engine is unchanged and needs no key.
  Hover translate and watch mode never use the paid engine. Setup and prices: `docs/ENGINES.md`. Tested against a local stub server only, **not yet with a real key**.
- **Watch mode** (`Ctrl+Shift+F11` or the tray menu; `core/watch.py`, `ui/watch.py`): choose an area, and its translation appears next to it and is renewed when the text changes.
  It pauses when another or a sensitive window appears, asks free engines only (at most 30 requests per minute) and writes nothing to the history. **Not yet tried on a real desktop.**
  Text over a moving picture is mostly misread by Tesseract; still backgrounds work better.
- **X4** (`experiments/x4_watch.py`, `results/x4_watch*`): the gates of watch mode on SYNTHETIC streams. They avoid 75-99 % of the OCR calls; the hypothesis holds there, and the
  reservations are listed in `docs/research/QUESTIONS.md`, RQ4.
- **X1 v4** (`experiments/x1_senses.py`, `results/x1_senses*`): the same comparison on about 100 terms with several meanings, detected in the languages other than the one scored.
  **No gain shown** for "same domain wins" (-1.4 and -2.2 points, both within the error). Lookup behaviour is unchanged. See `docs/research/QUESTIONS.md`, RQ1d.
- **Capture bar** (`ui/capture_bar.py`): after `F8` a bar over the frozen screenshot offers five modes (area, Watch, Guide, Lens, selected text) and the target language. Dragging at once translates as before.
  **Not yet tried on a real desktop.**
- Watch, Guide, History and Domain Packs in `Ctrl+K`; corner marks around the watched area and *Change area* on the watch card; the guide card shows the progress as dots.
### Tests and tooling
- **Report** (`docs/research/REPORT.template.md`, `scripts/build_report.py`): rewritten around the three experiments on human translations (RQ1b to RQ1d), so it builds from the results
  that exist. The oracle test and the synthetic experiments are no longer quoted with numbers. `--final` lists what is still missing for a final paper.
- **X1 v2, v3 and v4 run again from a clean commit** on freshly downloaded files: every number is identical. `build_report.py --final` now lists only the passages that the author has to write.
- **Windows CI fixed:** a test of the X3 tooling drew its images with Pillow, whose PNG bytes depend on the platform. The dev/test side follows from the hash of the file, so on Windows
  too few images fell on the test side. The test now writes the same bytes everywhere. The application was not affected.
- **X3 design fixed before the first screenshot** (still NOT RUN): half of the images are test images, the interval resamples applications, WER gets a paired comparison, and the
  result states a verdict on H3. The annotator needs `--cap-height` for `small_font` and accepts at most 3 images per application in the two primary categories.
- `ruff` now also reports unused names and likely bugs (rules `F` and `B`); 51 unused imports removed. `mypy` also checks `config.py`.
### Changed
- **New result window.** One header line, then the rows with the translation first, then one footer line. With the same three lines the first translation starts 54 px from the top instead of 199 px.
  Only the active row shows its buttons. Export, History, Glossary, the domain and the other ways to re-scan are in the `⋯` menu. A window size that you saved earlier is kept. **Not yet tried on a real desktop.**
- The tray menu has 12 entries instead of 18; the rest moved into three submenus, nothing was removed.
- The popup, its messages, error texts, language names and the messages of the tray icon are now translated too; before, many were English in the Vietnamese interface.
- `ui/result_card.py` holds the result card; it was moved out of `ui/overlay.py` (1681 to 1190 lines) without a change in behaviour or appearance.
- **One translation path.** The default setup (only Google) and a list of several engines now run the same code in `core/engines/chain.py`; the second copy in `core/translator.py` is gone.
  3000 random scenarios gave the same requests, translations and errors as before in the default setup. With several engines the behaviour improves:
  - lines that one engine cannot translate go to the next engine, and the lines it did translate are kept;
  - Google's line-by-line fallback respects the request rate, and each request has its own time limit;
  - *Retry* also asks an engine that is paused after errors (not after a rejected key or a used-up quota);
  - stuck requests are limited per engine.
- When every allowed engine is paused only because the network failed, the next capture asks them again at once. Before, translation could stay off for up to 5 minutes after the network was back.
### Fixed
- **Capture bar:** the language chosen in the bar was ignored when a popup was pinned or the application's profile sets a language. It now counts for that capture, and the bar shows the
  language that the capture will really get. Watch mode still follows the profile.
- **Capture bar:** `F8` while the guide or *Select a new area* waited for its area turned the next drag into an ordinary translation without a word. The bar now appears and shows the mode.
- **On-screen guide:** starting new instructions from the capture bar and then pressing `Esc` left the running guide with the new steps under the old card. It now keeps its own steps.
- **On-screen guide (privacy):** with one of the app's own cards or a second program inside the area, the engine limit of the program's profile could be missed, and the pasted label could go to
  an engine that the profile excludes. The limits of all programs found in the area now hold together. Screen text was never sent.
- The frames, the guide card, the corner marks and the hover card are left out of screenshots (Windows 10 2004 and later), so watch mode and the next capture do not read them. A pinned popup is
  left out while the guide looks. **Not yet tried on a real desktop.**
- **On-screen guide:** an error while the screen was being read could leave the guide running without its card, and so without a *Stop* button. The card now always comes back and says that the screen could not be read.
- **Sync folder could empty the Glossary.** When the sync folder or its `glossary.json` was missing (drive unplugged, cloud folder not mounted yet, file deleted), the next sync took this for "everything was
  deleted" and removed every entry that was not edited since the last sync. The other direction was affected too: a lost local file could empty the shared copy, and choosing another folder could delete entries.
  Now a missing or empty side never deletes anything, and the last synced state is kept per folder. If entries are missing on your computer, look at `glossary.json.bak1` to `.bak3` and the `backups` folder.
- An entry saved while a sync was running could be overwritten. A failed sync, and an edit made during a sync, are now synced again after 30 seconds instead of after the next change.
  The state of the sync folder is read outside the GUI thread, so an unreachable network folder no longer freezes the application.
- **Memory:** every closed popup stayed in memory, about 4 MB each (829 MB after 200 popups in a test on Linux, now 99 MB).
- **Quit while busy:** the process stayed alive until all running and waiting jobs were done (30 s in a test on Linux with 20 slow jobs, now 1 s).
- The default Google engine had no time limit for a silent connection (after sleep or a change of network). Four such requests made it refuse to work until the application was restarted.
- Hover translate: a failed job showed "something went wrong", and without a network the jobs piled up. Now one job runs at a time.
- *Check for updates* said "up to date" without a network. It now says that the check failed, and the daily check is tried again after an hour.
- Watch mode: an unexpected error stopped it while the card still said *Watching*; a permission prompt or a change of resolution ended it after about a second; a new target language or engine was used only when
  the text changed.
- A browser that does not answer the question for its address no longer costs one more thread for every capture.

## [4.1.1] - "No screen text in the log" (2026-12-24)
**Update recommended, above all if you share logs or diagnostics.** When a request failed, for example without a network, the text to translate was written to the local file
`app.log`, and *Copy diagnostics* could copy it.

- **Privacy:** failed requests are logged without the text. *Copy diagnostics* removes such text from older logs too, and only counts your application, site and title rules.
- **Privacy:** with every engine unticked in Settings, Google was still used. Now nothing is sent and the card says that all engines are off.
- **Old log files are not changed.** To remove earlier text, quit the app and delete `app.log` and `app.log.1` in `%APPDATA%\ContextualUITranslator`.
- **Errors:** a failure in one application no longer blocks the same text in another one for 30 seconds, and "Error 403" on the screen is no longer taken for a rejected key.

### Fixed
- **Text in `app.log` (privacy).** The messages of `deep-translator` and `requests` quote the text or the full URL. The log now has the kind of error, its class and the HTTP status only
  (`failure_label` in `core/engines/base.py`). The text was not sent anywhere by this defect, but it stayed on the disk and in copied diagnostics.
- **All engines off (privacy).** An engine list without any enabled engine was treated like the default setup.
- **Diagnostics.** The report keeps stack frames and exception classes and drops exception messages and source lines. `app_profiles`, `web_rules`, `custom_domains` and the lists of
  sensitive applications and titles are only counted. Hotkeys are shown again (they were hidden because their name contains "key").
- **Error classification** looked for words such as "403" or "quota" in messages that quote the screen, which could pause an engine for ten minutes or an hour.
- **Remembered failures** are kept per engine limits and sensitivity, and are forgotten when the engine settings change.
### Tests
- `tests/test_privacy_paths.py`: the real engines behind a socket-level guard. No connection is attempted for sensitive applications or for applications limited to `offline`.

## [4.1.0] - "Per-app privacy limits and a safer translation memory" (2026-12-24)
**Update if you limit any application to certain engines:** up to 4.0.2, text of an application set to `offline` could still be sent to Google.

- **Privacy:** the engine limit of an application now holds for every capture, pinned popups and hover translate. If no enabled engine is allowed, nothing is sent and the card says why.
- **Translation memory:** no more wrong reuse between 0, 1 and other numbers. Lines with numbers in Chinese, Japanese, Korean and Thai are now remembered.
- **After updating:** templates the memory learned by itself are rebuilt once. Your own corrections stay.
- **Research:** a test on human translations showed no gain from application context for ordinary UI terms.

### Fixed
- **Application profile of a reused popup.** A pinned popup, "Select a new area" and Re-translate without an open popup kept the engines and OCR
  engine of the previously captured application, so text of an application restricted to an offline engine could go to an online one. The profile is
  now applied on every capture, and each job carries its own engine list. The open window keeps its language and compact mode.
- **Profile engines with only Google enabled (privacy).** The default single-engine path ignored a profile's engine list, so an app limited to
  `offline` was still sent to Google. It now sends nothing and the card says why; glossary and memory answers still work. The limit is passed with
  every call instead of being shared state, and is part of the cache key.
- **Hover translate** used the engine limits of the last capture and the context of the foreground window. It now uses the window under the cursor,
  for the profile and for the sensitive-application guard, and does nothing over the app's own windows or a window whose process cannot be read.
- **Update check** asks the renamed repository `desktop-screen-translator`; the former name stored in older config files is replaced on load. (The former
  name still worked through GitHub's redirect.)
- **"What's new"** showed v3.1 notes from source and a dead reference in the packaged app. It now shows the section of the running version from
  `CHANGELOG.md`, which `build.spec` bundles (present in a local test build; the window itself is UNVERIFIED).
- **Translation memory, wrong reuse.** A template learned from one number answered every number: "5 fichiers sélectionnés" for 1 file, "Mã thoát 1 (lỗi)"
  for exit code 0. The numbers 0 and 1 (and 0 / 1 / 100 %) are now remembered separately in every language, at the price of a few more engine calls.
  Templates the memory learned from an engine before this version are deleted once and learned again; plain lines and your corrections stay.
  Not solved: wording that depends on another value ("HTTP 404 (not found)").
- **Translation memory, Chinese / Japanese / Korean / Thai.** Numbers and file names that touch such text (`3个文件`, `9ページ中2ページ目`) are now learned, and the
  engine's own punctuation is kept. A Korean particle right after a value is refused, because it depends on the value's pronunciation. A file name followed by
  such text (`report.pdfを開く`) is recognised, so the name is no longer stored as part of a plain line.
### Removed
- The setting "read native controls through UI Automation" (`ocr_ui_automation`): it was never connected to anything. An old config file still loads.
### Release
- The release workflow stops when the tag is not the app version and takes the summary of the GitHub release from this file (`scripts/release_notes.py`).
### Tests
- X2 has an `adversarial` stream (synthetic, fake engine) for the memory defects above. The tracked `results/x2_*` files are older and do not contain it.
- The "no Qt / no `ui` import" rules now scan `core/engines/` and `core/ocr/` too (no violation found). New `test_capture_profile.py`, `test_release_notes.py`.
### Added
- **X1 v2** (`experiments/x1_natural.py`, `results/x1_natural*`): leave-one-program-out test on human translations. The hypothesis that "same domain wins"
  beats the most common translation was **refuted** in Vietnamese and Chinese (no gain shown). A bias in the first version of the analysis was found and corrected before release.
- **X1 v3** (`experiments/x1_soft.py`, `results/x1_soft*`): the domain as a soft weight, tuned on Vietnamese and Chinese and tested once on six other languages: **no gain shown**
  (+0.4 points). Lookup behaviour is therefore unchanged.
- `scripts/uict_natural_pilot.py`, `data/uict_natural/`, `docs/research/UICT_NATURAL_PILOT.md`: feasibility count of naturally ambiguous UI terms in the translations
  of 17 open-source programs (pinned commits; no translation is copied into this repository). Exploratory, not evidence for RQ1.
- `CLAUDE.md` and `.claude/` (working rules; a hook and deny rules against publishing to GitHub by accident).
### Documentation
- README: working `git clone` command; states where application context does and does not apply. `CITATION.cff`: current repository URL.
- `docs/research/QUESTIONS.md`: records that the X1 oracle comparison is close to true by construction, and two translation-memory defects.
- Contradictions removed from the gate report, threat model, reproducibility guide and `results/README.md`.

## [4.0.2] - "WinRT TTS, CJK readings, quick notes, and green Windows CI" (2026-12-23)
### Added
- **WinRT OneCore TTS & speech-rate control** (`config.py`, `ui/tts.py`, `ui/study_window.py`, `ui/settings_dialog.py`, `core/i18n.py`, `requirements-extras.txt`, `tests/test_tts.py`):
  - Optional `winrt-Windows.Media.SpeechSynthesis` backend on Windows 10/11 with automatic fallback to PowerShell SAPI5 (`CUT_TTS_RATE`).
  - Adds `tts_backend` (`"auto"`, `"winrt"`, `"sapi5"`), `tts_rate` (`0.5`–`2.0`, default `1.0`), and `tts_voice`, plus `0.75x–1.25x` selectors in Study and Settings.
- **Japanese & Korean readings** (`core/text_utils.py`, `core/pronunciation.py`, `core/translator.py`, `core/study.py`, `ui/overlay.py`, `requirements-extras.txt`, `tests/test_pronunciation.py`):
  - Pure-Python Revised Romanization of Korean (zero extra dependencies) and optional lazy-loaded `pykakasi` Japanese reading (Kana-gated; GPL-3.0 licence note).
  - Unified `reading_side()` / `has_cjk_reading_script()` rendering in popup cards and Study mode with no storage schema change.
- **Quick note & tags on save + optional bundle hooks** (`core/save_service.py`, `core/glossary.py`, `ui/overlay.py`, `core/i18n.py`, `build.spec`, `tests/test_save_service.py`, `tests/ui/test_qt_overlay_save.py`):
  - Adds `saved_note()` and optional `note`/`tags` arguments on `save_results()`, quick note/tags UI on cards (`Esc` closes only the editor), and conditional `winrt` / `pykakasi` collection in `build.spec` (returns `[]` when extras are absent).

### Fixed
- Cap `PyQt5>=5.15.9,<5.15.12` in `requirements.txt` and CI to avoid a Windows `QApplication` crash (`0xC0000005`) introduced in `PyQt5 5.15.12`.
- Switch `core/rescan.py` pixel reads to `get_flattened_data()` when available to avoid Pillow deprecation warnings.
- Update `README.md`, `DESCRIPTION.md` (fix legacy repo URL, duplicate `lens_hotkey`, add `tts_*` keys and v4.0.2 section), `CITATION.cff`, and `installer/ContextualUITranslator.iss`.

### Tests & CI
- Keep Qt `offscreen` at 1× DPR in root `conftest.py` (High-DPI scaling enabled only on non-offscreen platforms) so golden baselines stay consistent.
- Make toolbar export-arrow checks DPR-aware and stub `startSystemResize` in the corner-drag resize test (`tests/ui/test_qt_overlay_toolbar.py`).
- Move `ui` and `golden` jobs to `windows-latest` (Server 2025) with explicit timeouts and `faulthandler_exit_on_timeout=true`; ignore missing `pykakasi` stubs in `mypy` and unpatched Pillow CVE in `pip-audit`.

## [4.0.1] - "Close the gaps honestly" (2026-12-13)
### Fixed / hygiene
- Runtime files (`tm.sqlite*`, `study_log.json`) and a broken 1x4 px image (`assets/Screenshot 2026-12-09 192105.png`) removed from the tree.
  `config.data_dir()` is the repository when the app runs from source, so every store the app writes is now in `.gitignore` and in the
  forbidden list of `tests/test_repo_hygiene.py` (which also checks that every PNG in `assets/` is a real image).
- `CITATION.cff` version and the "README section 0" pointer corrected; `tests/test_version_consistency.py` keeps `config.APP_VERSION`,
  `CITATION.cff` and the installer default in agreement.
- CHANGELOG "Verification on Windows" rewritten from the owner's real `pip freeze` (PyQt5, not PySide6).
- Export / Glossary-manager menu buttons: Qt's own `::menu-indicator` was drawn at "bottom right" (below the label, over the border).
  It is switched off in `components_qss` and the arrow `▾` is part of the label (`ui.styles.menu_label`), so it stays on the label line
  and follows the button's text colour in every theme. Offscreen layout test at the popup minimum width: UNVERIFIED (no Qt here).

### Fixed: the 6 failing tests of the owner's Windows run (root causes)
- **Product bug.** `TranslationMemory._connect()` left the SQLite connection open when the file was damaged, so on Windows the
  damaged file stayed locked and the "move it aside and start empty" recovery failed with `WinError 32`. The connection is now closed
  on failure (`test_a_failed_connect_releases_the_file_handle` fails on the old code). The second `WinError 32` test only
  forgot to close its memory before the temp folder was removed.
- **Test bugs** (assertions corrected, reasons in the test comments): `test_windows_backend_is_unavailable_off_windows` asserted a platform
  fact that is false on Windows with `winrt-*` (it now tests "modules cannot be loaded -> unavailable"); the Lens payload test built a popup
  without a capture rectangle, for which `None` is the documented answer; the Context page test used the non-existent kind `regex-like`
  (it fell back to `host`, which correctly drops a non-hostname).
- `test_no_user_data_or_artifacts_in_the_tree`: see hygiene above.

### Changed: static typing
- All 30 mypy errors of the owner's run addressed in the code (no blanket `type: ignore`): `FixOutcome` is a dataclass (a NamedTuple field
  `count` shadowed `tuple.count`), `entry_tag_list()` replaces five unsafe `entry.get("tags")` patterns, `Glossary.pack_id/pack_name` declared, and so on.
  Missing stubs: per-module `ignore_missing_imports` in `pyproject.toml` (deep_translator, thefuzz, pytesseract, uiautomation) and
  `types-openpyxl` in requirements-dev. CI no longer passes `--ignore-missing-imports`. The "types" job stays non-blocking until the owner
  has seen `Success: no issues found` (mypy could not be run where the fixes were made).

### Research harness (Phase 3)
- **Cluster-aware statistics.** UICT items are not independent (4.0.0: 167 items, 65 terms). `experiments/stats.py` adds a cluster bootstrap
  (whole terms resampled), an exact term-level sign test and a sign-flip permutation test. X1's primary inference is the cluster bootstrap CI +
  the exact term-level sign test (Holm over all comparisons); item-level McNemar / bootstrap / Wilson stay as columns marked `_SECONDARY`.
  `n_items` and `n_terms` are in every X1 table, `x1_context.json`, `results/status.json` (new `dataset` block) and the DATASHEET. The
  permutation p is Monte-Carlo above 16 informative terms and has a floor of 1/(reps+1): with Holm over 144 comparisons that floor made a
  unanimous result look non-significant in `--quick` runs, which is why the exact sign test is the primary p.
- **Contamination.** `scripts/uict_tools.py` computes `kb_overlap` (term in `database.json` / starter packs) on load; a stored value is a
  validation error. X1 reports `seen` / `unseen` / `ambiguous_unseen` subsets and a labelled `headline` (mechanism test on unseen terms;
  oracle-free shipped-KB on unseen terms; coverage-dependent shipped-KB on seen terms). Threats to validity added to `docs/research/QUESTIONS.md`
  with an amendment row. Report and portfolio templates use the unseen numbers.
- **Dataset.** 167 -> 375 draft items, 65 -> 168 distinct terms; browser 12 -> 49, academic 5 -> 39. All `draft_ai`, none checked against
  documentation (`source.checked_against_documentation = false` on every item). Earlier ids unchanged.
- **Study analysis.** Per-participant success rates and a paired per-participant test (the pooled rate is labelled descriptive), an
  order-counterbalancing report (needs the optional `order` column) and a task/condition balance check; `study/PROTOCOL.md` explains the alternation.

### Tooling (Phase 4)
- **Real-screenshot OCR set (X3).** `scripts/annotate_screens.py` (CLI, no OCR pre-fill on purpose), `scripts/screens_tools.py` (consistency checker, deterministic dev/test split from the image id,
  `freeze` records a SHA-256 of the test split in `data/screens/FROZEN_TEST_SPLIT.json`, `check` then fails on any change), `experiments/x3_ocr.py` (CER / WER micro-averaged per category,
  latency, raw-vs-adaptive Tesseract bootstrap; every installed backend; **NOT RUN** when there is no screenshot, when the test split is not frozen or the set is inconsistent). `docs/research/SCREENSHOT_PROTOCOL.md`
  (referenced since 4.0.0 but missing) written. No real screenshot exists: X3 has tooling and no result.
- **`python main.py --demo`**: the flow offline on four bundled SYNTHETIC images (`assets/demo/`, made by `scripts/make_demo_images.py`), glossary + memory only, the online backend refuses; says whether it used an OCR
  backend or the images' known text. A test blocks sockets to prove it. (Source runs only: the packaged `.exe` is a windowed app.)
- **`scripts/make_screenshots.py`** renders the real widgets offscreen into `assets/generated/` with a `MANIFEST.json`; it never overwrites the Windows captures in `assets/`. Rendering is UNVERIFIED (no Qt here).
- **Reproducibility.** `docs/REPRODUCIBILITY.md` has the exact `pip-compile --generate-hashes` and `make_notices.py` steps for a clean venv; `requirements.lock` was **not** generated (no network); `tests/test_lockfile.py` validates it once it exists.
- **Property and fuzz tests.** `tests/test_properties.py` (placeholder round-trip, translation-memory key stability, glossary index == full scan; seeded stdlib driver plus a hypothesis wrapper when installed; mutation-checked)
  and `tests/test_importer_fuzz.py` (CSV, Anki text, TMX/TBX, JSON, XLSX, packs, backups: only a `ValueError` with a message may escape). **Product bugs found and fixed:** `csv.Error` and
  `RecursionError` (nested JSON, `core/jsonsafe.py`) escaped the importers, a damaged `.xlsx` raised `BadZipFile`, `parse_pack` let a plain `ValueError` bypass the dialog's `PackError`.
- **CI.** Informational jobs `coverage` (prints the measured report), `security` (bandit, pip-audit), `sbom` (CycloneDX); `mypy core` without the global `--ignore-missing-imports`; `tests/test_ci_config.py`. The command lines of the new tools were
  not run (UNVERIFIED). No coverage number has been measured.
- **`docs/ACCESSIBILITY.md`** from `scripts/audit_accessibility.py` (static): measured items and an explicit list of what was not tested; `tests/test_accessibility_doc.py` keeps the numbers honest. 35 inputs have no accessible name,
  no `setTabOrder`, the app ignores Windows High Contrast.

### Product (Phase 5, nothing else was built)
- **Hover translate** translates the OCR block under the cursor (smallest box on overlap, nearest within 12 px, else nothing) instead of the longest line; uses cheap engines only by default (never DeepL / Azure);
  the LLM only with the new setting "AI hover" and at most `hover_llm_per_minute` (default 6) per rolling minute; `translate_texts(engines=...)` can only narrow the profile filter. Logic and tests in `core/hover.py`; Qt wiring UNVERIFIED.
- **Vietnamese UI complete** for the popup toolbar and the older dialogs: 122 new key pairs in `core/i18n.py`, `popup.glossary` and `set.glossary` were untranslated, `tr(key, /, **values)` no longer breaks on a `{key}` placeholder,
  tests for key parity, placeholders, untranslated strings and hard-coded literals. Layout at the minimum popup width in both languages: test written, UNVERIFIED.
- Not built, as instructed: Watch mode, Explain, CJK reading, Vision, Compare.

### Verification (4.0.1, sandbox only)
Python 3.12.3 on Linux, stdlib `unittest`: **1124 tests OK, 6 skipped** (pypinyin x2, PyQt5 x2, lock file x2) from 964 at the start. Not run: `pytest`, `tests/ui`, golden images, `ruff`, `mypy`, hypothesis, any Windows step. See `docs/V4_GATE_REPORT.md` for the tick-list.

## [4.0.0] - "Evidence-grade release" (partial: see Not done; Windows behaviour unverified)
### Added (release engineering)
- `--version` flag, `CHANGELOG.md`, CONTRIBUTING, CODE_OF_CONDUCT (placeholder), issue / PR templates, `release.yml` (template, never run), Dockerfile (never run), `scripts/reproduce.*`, CITATION.cff, pre-commit config, CI job `research`.
### Security
- Endpoint policy `core/netpolicy.py`: https always; plain http only for localhost; LAN http behind `allow_lan_http` (AI engine, LibreTranslate, Azure, telemetry). Fixes `http://localhost.evil.com` passing a prefix check in telemetry.
- `core/sync.py restore_backup`: member-count, size, total-size and compression-ratio caps; validate-before-write.
### Fixed
- KeyboardInterrupt raised inside the native event filter (`core/shutdown.py`, SIGINT handler in `main.py`). Windows behaviour unverified.
### Added
- One-time hint about the unofficial default engine (`core/engine_hint.py`, config `engine_hint_shown`, EN/VI strings).
- Research harness `experiments/` (X1 context ablation, X2 translation memory, stats, provenance, `run_all`).
- UICT dataset draft (167 items, all `draft_ai`) and `scripts/uict_tools.py`; user-study toolkit `study/`; `scripts/build_report.py`.
- Documents: research questions, datasheet, review workflow, decisions #31-#38, threat model, owner to-do, portfolio pack.
### Not done
- Track P1-P6 (watch mode, explain, CJK reading, hover precision, vision, compare); X3-X5; Windows verification; the PySide6 option.

### Verification on Windows
- **Environment:** Windows, Python 3.14.6, clean `.venv` installed from `requirements.lock` + `requirements-dev.lock` (plus `openpyxl`).
- **Tests:** `1259 passed, 4 skipped, 0 failed` (`1121 passed, 4 skipped` non-UI; `138 passed` under `tests/ui`, including `16/16` golden tests after regenerating `glossary_*.png`).
  - *Note:* Run with `-p no:hypothesispytest`, `OPENBLAS_NUM_THREADS=1`, and `QT_QPA_FONTDIR=C:\Windows\Fonts` due to Windows Application Control blocking native `.pyd` wheels (`hypothesis._native`, compiled `mypy`), tight virtual-memory commit limit, and PyQt5 `offscreen` font lookup.
- **Coverage:** `92%` overall (`8043` statements, `2688` branches).
- **Lint & Types:** `ruff check .` passed with 0 errors; `mypy core` (`--no-binary mypy`) reported `Success: no issues found in 68 source files`.
- **Offline demo & screenshots:** `python main.py --demo` succeeded using `OCR: tesseract`; `python scripts/make_screenshots.py` generated all 6 screenshots cleanly.
- **Extras caveat:** `rapidocr-onnxruntime<2,>=1.3` does not publish wheels for Python 3.14 (`<3.13` required), so `THIRD_PARTY_NOTICES.md` still flags optional extras not installed in this Python 3.14 venv.

| Item | Value (as reported) |
| :-- | :-- |
| Python | 3.14.6, the **global** interpreter (`...\Programs\Python\Python314\Lib\site-packages`), not a clean venv: about 250 packages, many unrelated to this project (streamlit, torch, langchain, ...) |
| Qt binding used | **PyQt5 5.15.11** (PyQt5-Qt5 5.15.2, PyQt5_sip 12.19.0); `pytest.ini` pins `qt_api = pyqt5`. PySide6 6.12.0 is *also installed* in that interpreter but the code does not import it. The earlier heading "PySide6 6.12.0" was wrong |
| Test tools | pytest 8.4.2, pytest-qt 4.5.0, ruff 0.17.4, mypy 1.20.2 |
| Libraries present | rapidfuzz 3.14.6, thefuzz 0.22.1, pytesseract 0.3.13, deep-translator 1.11.4, pypinyin 0.55.0, openpyxl 3.1.5, Pillow 12.3.0, numpy 2.5.4, winrt-* 3.2.1 (Windows OCR available) |
| Libraries absent (optional paths never exercised) | keyring, argostranslate, rapidocr-onnxruntime, hypothesis, coverage |

| Tool | Result |
| :-- | :-- |
| `python -m pytest -q -rf --tb=long` | **1088 passed, 6 failed, 3 skipped**, 29 warnings, 117.95 s |
| `python -m ruff check .` | All checks passed (the rule set is deliberately narrow: `E9,F63,F7,F82`) |
| `python -m mypy core/` | **30 errors in 18 files** (65 source files): 6 missing stubs / modules, 24 annotation or `None` issues |

The 6 failures: `test_windows_backend_is_unavailable_off_windows` (asserts "unavailable" but the test runs on Windows with `winrt-*`
installed), `test_no_user_data_or_artifacts_in_the_tree` (app.log, config.json, history.json, session.lock found in the checkout),
`test_persistence_and_corruption_recovery` and `test_a_sensitive_match_writes_nothing_and_calls_no_online_engine` (WinError 32: an
SQLite file is still open when the temporary folder is deleted), `test_lens_payload_pairs_results_with_blocks_after_empty_results_are_dropped`
(`lens_payload()` returned `None`) and `test_context_page_round_trip_and_test_box` (`values()["web_rules"]` empty after adding a row).
An earlier hand-written note in this file (1089 passed / 5 failed, ruff "2 failed") does not match the output pasted for this release and is replaced.
