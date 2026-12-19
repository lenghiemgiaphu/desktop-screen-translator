# OWNER_TODO - what only you can do, in order (v4.0.1)

Time estimates assume you start from this repository. Do them in this order; each unlocks the next.

1. **Make a clean environment and re-run everything (1 h).** The 4.0.0 results came from the *global* Python 3.14.6 with about 250 unrelated packages.
   Follow `docs/REPRODUCIBILITY.md` (clean venv, `pip-compile --generate-hashes`, `python scripts/make_notices.py`), then run
   `python -m pytest -q -rf --tb=short`, `python -m pytest tests/ui -q`, `python -m ruff check .`, `python -m mypy core`, and paste the **real** output into
   `CHANGELOG.md` ("Verification on Windows"). 4.0.1 fixed the six failures and all 30 mypy errors of your run by reading the code; **none of it has been run on Windows**.
   If `mypy core` prints `Success: no issues found`, delete `continue-on-error: true` from the `types` job in `.github/workflows/ci.yml`.
2. **Look at the three UI changes (20 min).** Re-capture the result popup (the Export arrow must sit on the label line), switch the UI language to Vietnamese and
   check the popup toolbar at its narrowest width, and try Settings > Hover (new "AI hover" checkbox, default off). Run `python scripts/make_screenshots.py` and open `assets/generated/`.
3. **Try the offline demo (5 min).** `python main.py --demo`. Check that it says which OCR backend it used, or that it used the images' known text.
4. **Read first (1.5 h).** `docs/research/QUESTIONS.md` (now with threats to validity), `docs/ARCHITECTURE.md`, `docs/CODE_TOUR.md`, `docs/AI_ASSISTANCE.md`; answer the 3 questions:
   which programme / audience, the licence plan (decision #35), which languages matter most.
5. **Check personal data (15 min).** `LICENSE` and the README clone URL contain your real name / GitHub user name; decide if you want that.
6. **Review the UICT dataset (about 8 h for 375 items x 2 languages; start with the 143 unseen terms).** Follow `data/uict/REVIEW.md`; you need a native Chinese reader for zh-CN
   and a second Vietnamese reviewer. The 208 items added in 4.0.1 are the least checked: nothing in them was verified against documentation. Until reviewed, X1 says NOT FOR REPORTING.
7. **Run the experiments (30 min).** `python -m experiments.run_all --seed 1234`; read `results/status.json` (it now lists `dataset.n_items` / `n_terms`). Quote only reviewed-item results, and only with `n_terms` next to `n_items`.
8. **Capture real screenshots (about 4 h).** The tooling now exists: `docs/research/SCREENSHOT_PROTOCOL.md`, `scripts/annotate_screens.py`, `scripts/screens_tools.py check`. Annotate at least 12 per category,
   have a second person check them, run `screens_tools.py freeze`, commit `FROZEN_TEST_SPLIT.json`, tune only on `dev`, evaluate `test` once.
9. **Windows-only manual QA (3 h).** `docs/MANUAL_QA.md`: 139 boxes, none ticked yet. Tick only what you saw.
10. **Windows performance (1 h).** `python scripts/measure_core.py` and a 30-minute soak; write only what you measured, with the machine description, in `docs/PERFORMANCE.md`.
11. **Accessibility (2 h).** Run Narrator over capture -> result -> Settings; note the first three problems in `docs/ACCESSIBILITY.md`; name the 35 unnamed input controls (see the audit).
12. **User study (2-3 weeks calendar, about 10 h work).** Validate the Vietnamese consent / SUS / answer key with a native reviewer; alternate the sequence (tool-first / manual-first) and record the `order` column;
    pilot with 3, then 12 participants; `python study/analyze.py` now reports per-participant success.
13. **Fill `docs/AI_ASSISTANCE.md` and `docs/DEVELOPMENT_LOG.md`** (30 min now, then dated entries).
14. **Rewrite `docs/DEFENSE_QA.md` in your own words and demo each claim** (3 h). Delete any answer you cannot defend.
15. **Record the demo (2 h)** with `docs/portfolio/DEMO_SCRIPT.md` on real captures; check no private content is on screen.
16. **Publish (1 h).** Tag a release, attach the `.exe` + SHA-256 (`.github/workflows/release.yml`); unsigned builds may trigger antivirus warnings.
17. **Write your personal statement** from `docs/portfolio/REFLECTION_QUESTIONS.md`. Nobody else writes it.

**Not done in 4.0.1 (be honest about it):** watch mode, explain + flashcard, CJK reading, vision, compare (all deliberately postponed: if you want Watch, it ships together with its X4 evaluation);
real-screenshot OCR results (X3 has tooling and no data), X4, X5; `requirements.lock` (needs your machine); a PySide6 prototype; any measurement of coverage, bandit, pip-audit or SBOM output (the CI jobs exist, nobody has seen them run);
a Windows run of anything.
