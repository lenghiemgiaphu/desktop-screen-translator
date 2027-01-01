# CLAUDE.md

Windows tray app: hotkey -> screen region -> OCR -> context-aware translation. Python, PyQt5.
Reply to the owner in Vietnamese; code, comments, commits and repo docs stay in English.

## Hard rules
1. **Never run `git push`**, create remote tags/releases, or open/merge PRs. The owner publishes by hand.
   After a verified group of changes: summarise, then give 2-3 commands (`git add <paths>`, `git commit`, `git push`)
   with a Conventional Commits message. List explicit paths, never `git add -A`.
2. **Research integrity.** Never invent or embellish a number, reviewer, participant or result.
   - `draft_ai` data and synthetic/fake-engine runs are never evidence. Label them `NOT FOR REPORTING` / `SYNTHETIC`.
   - Never change an item's status to `reviewed`, fill in review or participant data, or tick MANUAL_QA for the owner.
   - Fix hypotheses and refutation criteria before a run; log changes in the Amendments table of `docs/research/QUESTIONS.md`.
   - Report negative results. Say NOT RUN / UNVERIFIED when that is the truth. Never tune on a frozen test split.
3. **AI disclosure** (owner, 2026-12-29) stands only in the section "Ethics and tools" of the paper and in one line of the README; add no log of AI work and
   no notes elsewhere. Never write that the owner wrote the code alone. Keep marks on unreviewed data (`draft_ai`): they are limits of the evidence.
   The owner studies the code after the final release: until then implement every part, unless the owner marks one as "mine".

## Architecture
- `main.py` AppController (tray, hotkeys, capture) -> `ui/app_extras.py` (engines, packs, profiles, timers).
- `core/` Qt-free logic. `context_detector` + `web_context` (domain), `glossary` (fuzzy match, +/-10 context),
  `translator` (stores -> TM -> cache -> engines), `tm` + `placeholders` (templates), `engines/`, `ocr/`, `ocr_engine`.
- `ui/` widgets; `overlay.py` is the popup, `result_card.py` one result in it. `ui/styles.py` holds all colours and is Qt-free.
- `docs/research/paper/technical-report.tex` is the only paper (two columns, about 5 pages) and the owner edits it: change it in place, never regenerate it. `%= name` comments tie its numbers to `results/` and its
  parameters to the code. Synthetic numbers stand only in its section "Checks on synthetic data"; captions there begin with SYNTHETIC. Deliver `.tex`, no PDF.
  Its sentences for the verdicts of RQ5 (`\whenstudy`) must not be reworded after the first session.
- `experiments/` X1-X4 and X7-X10; `data/uict`, `data/screens`; `study/`; `scripts/`.
- Lookup: best match among Glossary, enabled packs and Database (that order breaks ties) -> memory -> cache -> engines.

## Invariants
- `core/` never imports Qt or `ui/`, including `core/ocr/` and `core/engines/` (`tests/test_architecture.py`).
- Widgets are touched on the GUI thread only; hotkey callbacks only emit signals.
- Sensitive contexts: no history, no persisted memory, no online engine.
- Telemetry sends allow-listed numbers/enums only; a new field needs `docs/PRIVACY_AND_TELEMETRY.md` too.
- Stores write atomically and roll back on failure. Save never writes `database.json`.
- UICT statistics use the term, not the item, as the unit.

## Commands (PowerShell, repo root)
```powershell
python -m pytest -q -p no:hypothesispytest
python -m pytest tests/test_architecture.py tests/test_repo_hygiene.py -q
$env:QT_QPA_PLATFORM='offscreen'; python -m pytest tests/ui -q
$env:GOLDEN_STRICT='1'; python -m pytest tests/ui/test_golden.py -q
python -m ruff check .
python -m mypy core config.py
python scripts/uict_tools.py validate
python scripts/build_report.py
python -m experiments.run_all --seed 1234 --quick --out <temp dir>
python main.py --check
```
Clear `$env:GOLDEN_STRICT` afterwards. Regenerate goldens (`GOLDEN_UPDATE=1`) only for an intended visual change, and say so.
If OpenBLAS fails to allocate memory, set `$env:OPENBLAS_NUM_THREADS='1'`.

## Traps
- Keep `PyQt5<5.15.12`: 5.15.12 crashes QApplication on Windows.
- Do not set `QT_QPA_FONTDIR` in CI: `tests/ui/conftest.py` builds the font folder. Goldens depend on fonts and DPR.
- Hygiene tests scan untracked files too: no real profile paths, no CRLF, no broken relative links, no `print()` or
  TODO markers in `core/` or `ui/`. A new `core/`, `ui/` or `scripts/` module must be listed in `DESCRIPTION.md`.
- Running from source writes user data (config, tm.sqlite, backups/) into the repo root. It is git-ignored: never commit or delete it.
- Windows PowerShell 5.1 has no `&&`.

## Done means
Relevant tests, ruff and mypy were run and their real output reported; behaviour changes have a test; CHANGELOG and
affected docs agree with the code; anything unchecked on a real desktop is listed as UNVERIFIED.
