# Screenshot protocol for X3 (OCR on real screens, RQ3)

Status: **no screenshot has been captured yet.** This protocol says how to build the set so that the number it produces can be
defended. Tooling: `scripts/annotate_screens.py`, `scripts/screens_tools.py`, `experiments/x3_ocr.py`.

## 1. What to capture
* **Your own screen, with the applications you really use**, at your real display scale. Do not resize, crop to a single word or
  re-compress: the OCR must see what the app sees. **PNG only** (the annotator refuses JPEG).
* **Capture a region, as when using the app**: about 5-12 lines of text in one column, not a whole window. Keep the longest side under
  900 px for most images: apart from very low strips, the app enlarges only smaller captures, so larger ones never test that step.
* **Target: 108 images.** The two primary categories (hypothesis H3) get 24 each: 8 applications, 3 different screens per application.
  The others are descriptive: 10 each for `light_ui`, `menu`, `dialog`, `code`, `web_page`; 5 each for `game_hud`, `cjk`.
  Fewer is allowed but the report must then say "n = k images" next to every number; below about 5 images a per-category number is an anecdote.
* **At most 3 images per application in a primary category** (enforced by the annotator and `check`). Always use the same `--app` label for the
  same application: the label is the unit of the analysis.
* Never retake or drop a screenshot because an OCR engine reads it badly.
* Categories (`--category`): `light_ui`, `dark_mode`, `small_font` (a capital letter is at most 9 px high in
  the PNG; zoom in to measure it and pass `--cap-height`), `menu`, `dialog`,
  `code` (editor / terminal), `web_page`, `game_hud`, `cjk` (Chinese / Japanese / Korean text).
* Vary the application, the theme, the window size and the monitor scale inside each category. Several screenshots of the same
  window state are one image, not many.
* Languages (`--lang`): `en`, `vi`, `zh-CN`, `ja`, `ko`, `mixed`. English UI is the main use case; do not add CJK images only because they
  are easy to read: say in the report how many images each language has.

## 2. Privacy (checked by you, recorded in the file)
Capture only windows that show nothing private: no mail, chats, names, account ids, tokens, URLs with session data, file names you
would not publish. Use a clean profile or a demo document. The annotator asks you to confirm (`--confirm-no-personal-data`) and stores
`contains_personal_data: false`; the checker rejects anything else. `data/screens/images/` is git-ignored: publishing the images is
a separate decision. `annotations.jsonl` (the expected text) is committed.

## 3. Annotating the expected text
* One UI string per line, **top to bottom, left to right, exactly as written** (capitals, punctuation, numbers, symbols inside words).
* Skip icons, decorative glyphs, rules, anything with no letter or digit; skip text that is cut off or unreadable to a human.
* Type it from the screen. **Do not pre-fill from an OCR engine**: correcting a machine's answer biases the reference towards that
  engine (the annotator has no such option on purpose).
* The `annotator` field is a short id (not a name or e-mail). `status` starts as `annotated`. A **second person** who re-reads every image
  against its text and fixes mistakes may set `checked`; until then the test-split result is stamped NOT FOR REPORTING.
* Run `python scripts/screens_tools.py check` after each session: it reports empty lines, stray spaces or tabs, wrong sizes, edited
  images (SHA-256), duplicate screenshots and missing files.

## 4. Dev / test split and the freeze
* The split is a function of the image id and the rule in `data/screens/split_config.json` (seed + 50 % test): adding images later never
  moves an existing one. Tune thresholds, preprocessing and backend choices **only on `dev`**.
* When all annotation is finished run `python scripts/screens_tools.py freeze` and commit `FROZEN_TEST_SPLIT.json`: it records the test ids
  and a SHA-256 over their images and expected lines. After that `check` fails if a test annotation or image changes, if a new image
  falls on the test side, or if the rule changes. `freeze --refreeze` is the deliberate exception and keeps the previous hash in the file.
* `x3_ocr` evaluates `dev` by default (stamped NOT FOR REPORTING). The `test` split is evaluated once, at the end, and only after a valid freeze.

## 5. What is measured and how to report it
Per backend and category: CER and WER micro-averaged (total edits over total reference length), mean per-image CER, median latency, and for
`tesseract_raw` vs the adaptive pipeline the paired difference per image (CER and WER) with a bootstrap CI that resamples applications.
The verdict on H3 follows the rule in `QUESTIONS.md` (RQ3). No WER is computed for Chinese and Japanese, which have no spaces between words. A backend that is not installed on the
machine is listed as not available; nothing is estimated. Report n (images) next to every figure and the machine, OCR languages and
Tesseract version used. With few applications the interval tends to be too narrow: give the number of applications too.

## 6. Threats to validity
Own-screen sampling (not a random sample of Windows users); one annotator unless a second person checks; Tesseract / OS versions change the
numbers; thresholds tuned on `dev` can still over-fit the small set; categories overlap (a dark code editor is both `dark_mode` and `code`:
choose by the main purpose and say so).
