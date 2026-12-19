# Datasheet: UICT (UI Context Terms) - structure follows "Datasheets for Datasets" (Gebru et al.)

**Status of this release: DRAFT. Every item has status `draft_ai`. Nothing here is a reviewed gold standard.**

## Motivation
Evaluate whether the foreground application / site helps pick the right translation of ambiguous UI strings
(RQ1 in `docs/research/QUESTIONS.md`). Created by the project owner with an AI assistant's help.

## Composition
* Files: `uict_draft.jsonl` (items), `reviews.jsonl` (reviewer verdicts; **does not exist yet**), `example_reviews.jsonl`
  (**SYNTHETIC - NEVER CITE**, exists only to test the tools).
* One item = one *sense of a term in one application context*: `term`, `domain` (ide / office / design / gaming / browser /
  academic), foreground `process`, `window_title`, `host` (as the app would see them), `cue` (minimal usage cue),
  `ambiguity_type` (`polysemy` = Vietnamese gold differs between senses; `zh_variant` = only Chinese differs;
  `control_same` = context cannot matter; `unambiguous`), `gold` for `vi` and `zh-CN`, `source`, `annotators`, `status`.
* **Size (run `python scripts/uict_tools.py stats`; true numbers at 4.0.1): 375 items, 168 distinct terms, 138 terms with >= 2
  domains.** `n_items` is NOT the sample size for inference: items of one term share the term, the translations and often
  the cue, so they are not independent. **The effective unit is the term (`n_terms` = 168)**, and every experiment reports both
  `n_items` and `n_terms`. 34 of the 375 are "web" re-statements of an existing sense in a browser tab (same gold, different
  foreground context).
* By domain: ide 88, office 76, gaming 73, design 50, browser 49, academic 39 (browser and academic were 12 and 5 in 4.0.0).
  By ambiguity type: polysemy 190, zh_variant 53, control_same 102, unambiguous 30. All 375 are `draft_ai`; none is `reviewed`.
* Release 4.0.1 added 208 items / 103 terms (appended after the original 167, whose ids did not change) to balance the domains and
  to reach >= 150 distinct terms. They are as unchecked as the rest: `source.checked_against_documentation = false` on every item.
* `kb_overlap` (computed on load by `scripts/uict_tools.py`, never stored in the file, a stored value is a validation error):
  whether the item's term is also an English term of the shipped `database.json` or a starter pack. At 4.0.1: 61 items / 25 terms
  are "seen", 314 items / 143 terms "unseen" (`python scripts/uict_tools.py overlap`).
* Languages: en -> vi, en -> zh-CN only.

## Collection process
Terms and glosses were drafted by an AI assistant from general knowledge of applications such as VS Code, Word / Excel,
Figma / Photoshop, game clients and browsers. **They were not checked against current application releases or
documentation (`source.verified = false`)** and not copied from proprietary documentation. Window titles and hosts are
typical, hand-written, contain no personal data.

## Annotation and quality
* Single annotator (the AI draft). **No inter-annotator agreement exists yet**; `scripts/uict_tools.py agreement` prints
  "not computed" until >= 30 % of items have two independent reviewers (`REVIEW.md`).
* Known weaknesses: several Vietnamese / Chinese glosses are judgement calls (e.g. Figma "Frame", Photoshop "Guide"
  in vi, Chrome "Profile" in zh); some terms may not be single UI strings in the current releases; gaming senses
  depend on the title.
* **Contamination.** The project's `database.json`, the starter packs and these items were all drafted by the same assistant, so
  on "seen" terms the shipped glossary agrees with the gold partly because one author wrote both. X1 therefore reports seen and
  unseen terms separately and labels every headline block (see `docs/research/QUESTIONS.md`, threats to validity).
* **Small effective sample.** 168 terms, of which 143 are unseen; per-language ambiguity subsets are smaller still. Wide
  intervals are expected and are the honest result.

## Uses
Intended: RQ1 experiments (X1), after review. Not intended: training, ranking commercial MT systems, any claim about
languages other than vi / zh-CN.

## Distribution and licence
Suggested: CC BY 4.0 (the owner decides; the owner must also confirm that no third-party text is included). Not yet
published; no DOI.

## Maintenance
Owner. Changes go through `scripts/build_uict_draft.py` (draft items) and `scripts/uict_tools.py promote` (reviewed items).
