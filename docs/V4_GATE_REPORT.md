# v4.0 report: what shipped, what is verified, what is missing

Prepared by an AI assistant with: Python 3.12.3, Linux sandbox, **no network, no Windows, no PyQt5, no pytest / ruff / mypy / rapidfuzz**,
Tesseract not exercised. All test counts below come from `python -m unittest discover -s tests -t .` (stdlib), not from pytest.

## Real test result
964 tests ran, OK, 2 skipped (baseline before my changes: 879 OK, 2 skipped). `tests/ui` (offscreen Qt), golden images, ruff and mypy were **not run**.
The README's older "~990 test functions" counts functions, not passes.

## Acceptance (tick = done and tested here; UNVERIFIED = written but needs Windows / tools)
| Item | Status |
| :-- | :-- |
| P0.1 clean tree, hygiene test | [x] runtime files removed, root `contextual-ui-translator`, hygiene tests pass. Real name in LICENSE / CITATION / README URL left for the owner to decide |
| P0.2 real pass counts | partial: unittest only (above) |
| P0.3 plain-http endpoints | [x] `core/netpolicy.py` + tests; Settings warning text UNVERIFIED (no Qt) |
| P0.4 Ctrl+C / native filter | [x] logic + tests with fakes; Qt wiring in `main.py` / `hotkeys_native.py` UNVERIFIED |
| P0.5 restore zip-bomb limits | [x] tests |
| P0.6 default-engine honesty | [x] docs; hint wiring UNVERIFIED |
| P1-P6 (watch, explain, CJK, hover, vision, compare) | [ ] not built (decision #38) |
| E0 research questions | [x] `docs/research/QUESTIONS.md` |
| E1 UICT | partial: 167 draft items (target 300), tools + datasheet + review workflow done; **0 reviewed, no kappa** |
| E2 screenshot tooling | [ ] not built |
| E3 X1, X2 | [x] harness + tests. X1 has **no reportable result** (needs reviewed items). X6 partial (taxonomies inside X1/X2). X3, X4, X5 NOT RUN |
| E4 study toolkit | [x] protocol, EN/VI consent + SUS (VI unvalidated), task cards, rubric, analyze.py + tests, synthetic fixtures; no study run |
| E5 report | [x] template + fail-closed builder; correctly refuses to build today |
| E6 reproducibility | partial: Dockerfile / reproduce scripts (never run), CITATION.cff; no lock file with hashes |
| E7 `--demo` | [ ] not built |
| Q1 coverage / hypothesis / fuzz | [ ] not done (importer robustness tests only for the backup zip) |
| Q2 mypy / bandit / pip-audit / SBOM | [ ] not run; CI `research` job added |
| Q3 threat model | [x] `docs/THREAT_MODEL.md` |
| Q4 accessibility doc | [ ] not written |
| Q5 licensing | [x] decision #35 + notices script (18 of 22 packages not installed here, so `THIRD_PARTY_NOTICES.md` is incomplete: regenerate in your venv). No PySide6 prototype |
| Q6 release engineering | partial: `--version`, CHANGELOG, templates, release workflow (never run) |
| Q7 performance budgets | [ ] nothing measured |
| D1 README | partial: honest section 0 + licence; not a full rewrite; no new screenshots |
| D2-D7 | [x] ARCHITECTURE, CODE_TOUR, DEFENSE_QA (45 Q), AI_ASSISTANCE, DEVELOPMENT_LOG, portfolio pack, OWNER_TODO |

## Measured here (commands in `docs/research/QUESTIONS.md`; synthetic, fake engine - mechanism check only)
`python -m experiments.run_all --seed 1234` (2000 lines per stream, commit `3789e0bd0f36+dirty`, Python 3.12.3). Engine calls, cache only -> cache + memory:
templated vi 572 -> 11 (98.1 % fewer); ru 572 -> 33 (94.2 %); ja 572 -> 400 (30.1 %, the word-order template is not learned);
mixed vi 375 -> 23, ru 375 -> 45, ja 375 -> 252. Agreement with always-call output 100 % and 0 wrong reuses in every cell.
**These numbers say nothing about real engines** (the fake engine follows rules written by the author) and 0 wrong reuse reflects the memory refusing to learn
ambiguous alignments, not a proof of correctness. X1 numbers exist only as `NOT FOR REPORTING` debug output and are not quoted.

## Open decisions for the owner
Licence plan (#35), whether to keep the personal name in LICENSE / CITATION, reviewers for UICT, and whether to build Track P next.
