# Research questions, hypotheses and refutation criteria (E0)

Status: written **before any reportable result exists**. The only runs made so far were mechanism checks on
`draft_ai` data (outputs stamped `NOT FOR REPORTING`, never committed). Edits after the first reportable run must be
listed in the "Amendments" table at the end - a hypothesis is never silently rewritten.

## Problem and contribution under test

Text on a screen is short and has no surrounding sentence. Machine translation of isolated UI strings is ambiguous
("Branch", "Merge", "Layer", "Frame", "Cell", "Stage", "Format"...). The project's claim is **not** that it translates
better than a general engine in general. It tests three narrower mechanisms:

1. use the **foreground application / site as context** to select the terminology of a user glossary;
2. a **learned translation memory** (placeholder templates) that answers repeated UI strings without an engine call;
3. an **adaptive OCR pipeline** tuned for UI text (dark mode, small fonts, menus, code).

No claim of "state of the art", "outperforms" or "novel" is made anywhere in the project without a measured comparison.

## Integrity rules for every experiment

* Headline numbers use `reviewed` UICT items only. `draft_ai` items (drafted by an AI assistant) can be run with
  `--allow-draft`, which stamps every output `NOT FOR REPORTING`.
* Every number in a document comes from `results/` or `study/results/` through `scripts/build_report.py`, which fails on
  a missing, stale (input-hash mismatch) or synthetic/draft result.
* All comparisons that were run are reported (Holm correction over the whole family); none is dropped.
* Synthetic fixtures (`example_*`) exist only to test scripts and are labelled `SYNTHETIC - NEVER CITE`.

## RQ1 - Does application context improve terminology accuracy on ambiguous UI terms?

* **Hypothesis H1.** With the same glossary, adding the foreground application (process, then window title, then site)
  increases normalised exact-match accuracy on the *ambiguity subset* of UICT versus domain = `general`.
* **Design.** X1 (`experiments/x1_context.py`): knowledge bases `shipped_db`, `shipped_db_packs`, `oracle`; context modes
  `none / process / process_title / full`; paired McNemar (exact), paired bootstrap CI of the accuracy difference,
  Cohen's h, Holm correction over all comparisons.
* **Metric.** Accuracy with unanswered = wrong, coverage, accuracy among answered; per language (vi, zh-CN) and subset
  (all, ambiguous, web-hosted).
* **Refuted if** (per KB, language) the Holm-adjusted p >= 0.05 **or** the 95 % bootstrap CI of the gain on the
  ambiguity subset includes 0, **or** the gain is < 5 percentage points. A gain only in the `oracle` KB and none in the
  shipped KBs means: context selects senses correctly *when the glossary has them*, but the shipped data are too small
  to matter - report exactly that.
* **Known limits.** `oracle` coverage is perfect by construction (a mechanism test). The shipped KB and the UICT draft
  were authored with the same assistant, so overlap is not independent evidence of real-world coverage. The MT-only
  baseline needs an engine; it is `NOT RUN` unless the owner records answers (`--mt-answers`).

## RQ2 - Does the learned-template translation memory reduce engine calls and latency without lowering accuracy?

* **Hypothesis H2.** On streams with templated strings, cache + memory makes fewer engine calls than cache alone and
  its output agrees with always-call output on >= 99 % of lines, with a wrong-reuse rate below 1 %.
* **Design.** X2 (`experiments/x2_tm.py`): synthetic Zipf-weighted streams, deterministic fake engine with vi / ru / ja
  rules (number formats, Russian plurals, Japanese word order). Optional real engine / owner-captured stream reported
  separately.
* **Refuted if** calls are not lower than the cache-only run on templated streams, **or** agreement < 99 %, **or** the
  upper bound of the Wilson 95 % CI of the wrong-reuse rate is >= 1 %.
* **Known limits.** The fake engine encodes the experimenter's rules; it validates the mechanism, not any real engine.
  Latency is local overhead only (engine latency is not simulated).

## RQ3 - Does the adaptive OCR pipeline reduce CER/WER on REAL UI screenshots versus raw Tesseract?

* **Hypothesis H3.** Adaptive < raw in CER and WER on the frozen real-screenshot test split, for dark-mode and small-font
  categories at least.
* **Design.** X3 on `data/screens/` (owner-captured; protocol in `docs/research/SCREENSHOT_PROTOCOL.md`). The test split is
  frozen (hash recorded) and never used for tuning. Backends: tesseract / windows / onnx / Auto, per category.
* **Refuted if** the paired bootstrap CI of (raw - adaptive) CER includes 0 on the test split.
* **Status.** `NOT RUN`: no real screenshot set exists. The README's synthetic benchmark (seed 7) was used for tuning
  and is **not** evidence for H3.

## RQ4 - Does Watch-mode gating reduce OCR/translation calls while keeping caption recall?

* **Status.** Watch mode (Track P1) is not implemented in this release, so RQ4 is **not testable yet**. Design retained in
  the handover document: frame gate + stability wait + text gate versus naive polling; recall of caption changes.

## RQ5 - Do users complete UI-terminology tasks faster / more accurately with the tool, and rate its usability (SUS)?

* **Hypothesis H5.** Within-subject: median task time lower and success rate higher with the tool than with manual
  lookup; SUS above 68 (the commonly quoted benchmark mean - [verify] source before citing).
* **Design.** `study/PROTOCOL.md`; analysis `study/analyze.py` (paired Wilcoxon signed-rank, bootstrap CI, effect size).
* **Refuted if** the paired CI of the time difference includes 0 and the success-rate difference is <= 0.
* **Status.** `NOT RUN`: the owner runs the study (pilot n >= 3, then n >= 12). No participant data exist in the repo.

## Amendments

| Date | Change | Reason |
| :-- | :-- | :-- |
| - | none yet | - |

## References (only items the author is sure exist; verify page numbers before final submission)

* McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages.
  *Psychometrika* 12(2), 153-157.
* Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement* 20(1), 37-46.
* Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics* 6(2), 65-70.
* Efron, B. (1979). Bootstrap methods: another look at the jackknife. *The Annals of Statistics* 7(1), 1-26.
* Gebru, T. et al. (2021). Datasheets for datasets. *Communications of the ACM* 64(12), 86-92 (arXiv:1803.09010).
* Brooke, J. (1996). SUS: a quick and dirty usability scale. In *Usability Evaluation in Industry*, Taylor & Francis.
* Smith, R. (2007). An overview of the Tesseract OCR engine. *Proc. ICDAR 2007*.
