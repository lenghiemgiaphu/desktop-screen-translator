# Contributing

## General Rules
1. Open an issue first for anything larger than a typo.
2. Keep `core/` Qt-free; add tests for new logic.
3. Run `python -m unittest discover -s tests -t .` (and `pytest`, `ruff check .`, `mypy core/` if installed) before a PR.
4. Privacy rules apply: no window titles, URLs, captured text, or file names in logs or telemetry.
5. Data you add (terms, translations) must be marked `draft_ai` if AI-generated and carry a source you are allowed to use.
6. One work package per commit; update `README.md`, `DESCRIPTION.md`, `CHANGELOG.md`, `DECISIONS.md`, and `MANUAL_QA.md` when behavior changes.
7. Never commit `config.json`, `history.json`, `glossary.json`, `app.log`, backups, or screenshots with private content (`tests/test_repo_hygiene.py` checks).

## Contributing Domain Packs (`community_packs/`)

You do not need to write Python code to improve translation accuracy. To contribute a terminology pack for an app, field, or game:

1. **Create the pack:** Copy `community_packs/_template.cutpack.json` (or export a curated glossary from the app) and save it as:
   `community_packs/<domain>-<topic>-<src>-<tgt>.cutpack.json`
2. **Focus on context-sensitive terms:** Prioritize short UI labels and domain-specific phrases (typically 50–300 terms) where generic machine translation picks the wrong sense.
3. **Provenance & AI disclosure:** Fill in `source` and `license` (e.g., `CC0-1.0` or `MIT`), and set `"draft_ai": true` for any AI-assisted pack or entry. Do not submit scraped proprietary dictionaries.
4. **Safety & hygiene:** Use UTF-8 encoding with `LF` line endings, plain text values only, and strip all personal notes or credentials.
5. **Update the index & test:** Add one row to `community_packs/README.md`, then run `python -m pytest` to confirm JSON validity and repository hygiene checks pass.
