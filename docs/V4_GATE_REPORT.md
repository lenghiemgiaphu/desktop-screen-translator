# v4.0.1 report ("Close the gaps honestly"): what shipped, what is verified, what is missing

Prepared by an AI assistant with: Python 3.12.3, Linux sandbox, **no network, no Windows, no PyQt5, no pytest / ruff / mypy / hypothesis / rapidfuzz /
pypinyin / coverage / bandit**; openpyxl and Pillow were present. All counts below come from `python -m unittest discover -s tests -t .` (stdlib), not from pytest.
The owner's own Windows run of 4.0.0 is recorded in `CHANGELOG.md` ("Verification on Windows"); **nothing in 4.0.1 has been run on Windows.**

> **Later update (4.0.2).** This report describes the assistant's sandbox at the time 4.0.1 was prepared and is kept as written. Since then
> `CHANGELOG.md` ("Verification on Windows") records an owner run on Windows: 1259 passed, 4 skipped, including `tests/ui` and 16 golden tests,
> `ruff` and `mypy core` clean, 92 % coverage, and lock files generated. CI also runs the offscreen UI and golden jobs on Windows. So the
> rows below marked UNVERIFIED or "not generated" for those tools are superseded. Interactive desktop checks (`MANUAL_QA.md`), the review of
> UICT items, X1, X3 and the user study are **still open**.

## Real test result
| Run | Result |
| :-- | :-- |
| Owner, Windows, global Python 3.14.6, pytest, 4.0.0 | 1088 passed, **6 failed**, 3 skipped; `ruff`: all checks passed; `mypy core/`: **30 errors** |
| Assistant, sandbox, unittest, 4.0.0 as received | 964 tests OK, 2 skipped |
| Assistant, sandbox, unittest, 4.0.1 | **1124 tests OK, 6 skipped** (2 pypinyin missing, 2 PyQt5 missing, 2 `requirements.lock` not generated) |
| `tests/ui` (offscreen Qt), golden images, ruff, mypy, hypothesis, coverage | **not run** in 4.0.1: UNVERIFIED until the owner runs them (see OWNER_TODO step 1) |

The 6 failures of the owner's run were analysed one by one (root causes in `CHANGELOG.md`): 1 product bug (SQLite handle left open, recovery broken on Windows),
5 test bugs / test-environment issues. The 30 mypy errors were fixed in the code by reading it; whether `mypy core` is now at zero is **UNVERIFIED**.

## Acceptance tick-list
Tick = done and tested here (unittest). UNVERIFIED = written but needs Windows / a tool that is not here. [ ] = not done.

| Item | Status |
| :-- | :-- |
| 1.1 hygiene: runtime files removed, test fails on the dirty tree and passes on the clean one | [x] |
| 1.2 CHANGELOG environment block from the owner's real `pip freeze` | [x] (PyQt5; PySide6 installed but unused; global interpreter noted) |
| 1.3 CITATION.cff version + pointer, agreement test | [x] |
| 1.4 README "Status and evidence", stale test counts removed | [x] |
| 1.5 Export arrow inside the label | [x] QSS/label logic and tests; the offscreen layout test and the look on screen: **UNVERIFIED** |
| 2.1 six failing tests | [x] causes found and fixed; re-run on Windows **UNVERIFIED**. The two Qt ones (lens payload, context page) were fixed by reading code and cannot run here |
| 2.2 ruff findings | [x] nothing to fix: the owner's ruff run passed (the handoff said 2 findings) |
| 2.3 mypy on core/ | 24 code errors fixed + 6 stub issues configured; **zero is UNVERIFIED**; CI job still non-blocking |
| 3.1 cluster-aware statistics, n_items / n_terms everywhere, tests where clustering changes the answer | [x] |
| 3.2 computed `kb_overlap`, seen / unseen in X1, labelled headline, threat to validity | [x] |
| 3.3 dataset: browser >= 25, academic >= 25, >= 150 distinct terms | [x] browser 49, academic 39, 168 terms; **all draft_ai, none checked** |
| 3.4 study: per-participant success, counterbalancing note and report | [x] |
| 4.1 annotator, checker, split with frozen hash, X3 (NOT RUN without data) | [x] tooling and tests on generated images; **no real screenshot exists** |
| 4.2 `main.py --demo` | [x] headless; runs offline; without an OCR backend it says so |
| 4.3 `scripts/make_screenshots.py` | written, `--list` and the no-Qt path tested; **rendering UNVERIFIED** (no Qt here) |
| 4.4 `requirements.lock` with hashes | [ ] **not generated**: exact commands in `docs/REPRODUCIBILITY.md`; validator test waits for the file |
| 4.5 CI: coverage, bandit, pip-audit, SBOM; hypothesis properties; importer fuzz | jobs written (informational, commands **UNVERIFIED**); properties and fuzz [x] (stdlib driver; hypothesis wrapper untried); **no coverage number exists** |
| 4.6 `docs/ACCESSIBILITY.md` | [x] measured items and an explicit not-tested list; no assistive technology was used |
| 5.1 hover precision + cheap engines + LLM cap | [x] logic, config, tests; the Qt wiring in `_hover_tick` and the Settings widgets **UNVERIFIED** |
| 5.2 Vietnamese UI | [x] key parity, placeholders, no hard-coded literals (tests); layout at minimum width in both languages **UNVERIFIED** (test written, skipped without PyQt5) |
| 5.3 no Watch / Explain / CJK / Vision / Compare | [x] not built, as instructed |
| Review of UICT items by humans, user study, real-screenshot OCR, Windows QA | [ ] owner (see OWNER_TODO) |

## Bugs the new tests found in the product (not only in the tests)
1. `TranslationMemory._connect()` left a half-open SQLite handle: damaged-file recovery failed on Windows (WinError 32).
2. Importers raised `csv.Error`, `RecursionError` (deeply nested JSON, also in `parse_pack`), `zipfile.BadZipFile`, and a plain `ValueError` where the packs dialog expects `PackError`.
3. `tr("hover.hint", key=...)` raised `TypeError` (a placeholder named `key`); the Vietnamese popup toolbar still said "Glossary".
4. `check_rows` in the new screenshot tool compared a single new record with the frozen split (found by its own test).

## Measured here (commands; synthetic, fake engine: mechanism check only)
`python -m experiments.run_all --seed 1234` (Python 3.12.3, commit `24bbe31`, `rapidfuzz` not installed so the pure-Python fallback ran): X2, calls to the engine,
cache only -> cache + memory: templated vi **98.1 %** fewer, agreement with always-call **100 %**, wrong reuse **0.0 %** (re-measured, same as 4.0.0).
These numbers say nothing about real engines (the fake engine follows rules written by the author). X1 is **NOT RUN** (no reviewed item); X3 **NOT RUN** (no screenshots);
X4, X5 NOT RUN; X6 partial. The dataset in `results/status.json`: 375 items, 168 terms, 61 items / 25 terms seen, 314 items / 143 terms unseen, all `draft_ai`.
`python scripts/audit_accessibility.py`: 172 colour pairs over 4 themes, 0 failures, lowest text ratio 4.52; 119 controls found, 16 with an accessible name, 35 inputs without one, 0 `setTabOrder` calls.

## Open decisions for the owner
Licence plan (#35); whether to keep your personal name in LICENSE / CITATION; who reviews the UICT items; whether to build Watch (it must ship together with its X4 evaluation); whether to make the `types` CI job blocking after your first clean `mypy core`.
