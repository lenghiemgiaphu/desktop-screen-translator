# Contributing
1. Open an issue first for anything larger than a typo. 2. Keep `core/` Qt-free; add tests for new logic. 3. Run
`python -m unittest discover -s tests -t .` (and `pytest`, `ruff check .`, `mypy core/` if installed) before a PR.
4. Privacy rules apply: no window titles, URLs, captured text or file names in logs or telemetry. 5. Data you add (terms, translations) must
be marked `draft_ai` if AI-generated and carry a source you are allowed to use. 6. One work package per commit; update README, CHANGELOG, DECISIONS and MANUAL_QA.
Never commit `config.json`, `history.json`, `glossary.json`, `app.log`, backups or screenshots with private content (`tests/test_repo_hygiene.py` checks).
