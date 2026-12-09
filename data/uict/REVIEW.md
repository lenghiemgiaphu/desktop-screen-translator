# Review workflow (about 20 minutes per 50 items per reviewer)

Goal: turn `draft_ai` items into `reviewed` ones, and measure agreement between two independent reviewers.

1. **Pick reviewers.** You (the owner) for vi; a native Chinese reader for zh-CN. For agreement you need a *second*
   independent reviewer for >= 30 % of items (randomly chosen: `python scripts/uict_tools.py stats` lists ids; choose with a
   seeded shuffle and write the seed down). Reviewers use short ids (`rev_vi_1`), never names or e-mails.
2. **Judge each gold, per language, without looking at the other reviewer's verdict.** Open the application, find the
   term in the context named by `app` and `cue`, then decide:
   * `accept` - the gold is an acceptable translation of the term in that context;
   * `edit` - wrong but you know the right one: give `replacement`;
   * `reject` - cannot be fixed (term does not exist in that UI, sense unclear). The item stays `draft_ai`.
3. **Record** one JSON line per (item, language, reviewer) in `data/uict/reviews.jsonl`:
   `{"id": "UICT-0001", "lang": "vi", "reviewer": "rev_vi_1", "verdict": "accept"}`
   (`"verdict": "edit", "replacement": "..."` for edits). Optionally add `"date": "YYYY-MM-DD"`.
4. **Check agreement:** `python scripts/uict_tools.py agreement` -> Cohen's kappa per language, raw agreement, share of
   double-reviewed items. Kappa is undefined (reported as null) when a rater never varies; say so in the report.
5. **Promote:** `python scripts/uict_tools.py promote` marks an item `reviewed` only if every language has an accept / edit and no
   reject. Commit the updated `uict_draft.jsonl` (rename to `uict_reviewed.jsonl` once you decide the set is final).
6. **Run:** `python -m experiments.run_all --seed 1234` now uses reviewed items only.

Ground rules: do not "accept" to be polite; a rejected item is useful data. Do not look up the term in the project's
glossary while judging. Keep the reviewer ids stable.
