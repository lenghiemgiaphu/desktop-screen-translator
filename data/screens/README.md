# Real-screenshot OCR set (RQ3 / X3)

**Status: EMPTY.** No screenshot has been captured or annotated yet, so X3 reports `NOT RUN`. Nothing in this folder is a result.

* Protocol: [`docs/research/SCREENSHOT_PROTOCOL.md`](../../docs/research/SCREENSHOT_PROTOCOL.md).
* Annotate: `python scripts/annotate_screens.py add shot.png --category dark_mode --lang en --app "VS Code" --annotator me --confirm-no-personal-data`
* `small_font` images also need `--cap-height N` (height of a capital letter in the PNG, at most 9 px).
* Check: `python scripts/screens_tools.py check`
* Split rule (frozen here): `split_config.json`. An image is `test` or `dev` from its id alone; adding images later never moves one.
* Freeze the test split once everything is annotated: `python scripts/screens_tools.py freeze`, then commit `FROZEN_TEST_SPLIT.json`.
* Evaluate: `python -m experiments.x3_ocr` is run by `python -m experiments.run_all` (dev split, always NOT FOR REPORTING);
  the test split is only evaluated after the freeze: `python -c "from experiments import x3_ocr; print(x3_ocr.execute('test'))"`.
* `images/` is git-ignored: screenshots can show private content. `annotations.jsonl` holds the expected text and is committed.
