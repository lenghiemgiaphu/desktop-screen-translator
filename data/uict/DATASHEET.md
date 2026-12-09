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
* **Size (run `python scripts/uict_tools.py stats`): 167 items, 65 distinct terms, 57 terms with >= 2 domains.** This is
  below the 300-item target; 23 of the 167 are "web" re-statements of an existing sense in a browser tab (same gold,
  different foreground context), so they are not independent senses.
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
* Overlap with the shipped glossary: the project's `database.json` and starter packs were drafted in the same way, so
  coverage numbers measured with them are not independent.

## Uses
Intended: RQ1 experiments (X1), after review. Not intended: training, ranking commercial MT systems, any claim about
languages other than vi / zh-CN.

## Distribution and licence
Suggested: CC BY 4.0 (the owner decides; the owner must also confirm that no third-party text is included). Not yet
published; no DOI.

## Maintenance
Owner. Changes go through `scripts/build_uict_draft.py` (draft items) and `scripts/uict_tools.py promote` (reviewed items).
