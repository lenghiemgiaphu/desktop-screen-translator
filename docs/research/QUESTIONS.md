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
  `none / process / process_title / full`. **Unit of analysis: the term** (UICT items of one term are not independent;
  see "Threats to validity"). Primary inference: cluster bootstrap CI of the accuracy difference (whole terms resampled),
  exact term-level sign test on per-term accuracy differences, Holm correction over all comparisons run. Secondary, labelled
  `_SECONDARY` in the output: item-level McNemar and item-level bootstrap/Wilson (they assume independent items and overstate
  certainty). Also reported: sign-flip permutation p, Cohen's h. Every table carries `n_items` and `n_terms`.
* **Metric.** Accuracy with unanswered = wrong, coverage, accuracy among answered; per language (vi, zh-CN) and subset
  (all, ambiguous, web-hosted, seen, unseen, ambiguous_unseen).
* **Headline.** The context-effect number is the oracle-KB *mechanism test on UNSEEN terms* (`ambiguous_unseen`), with the
  oracle caveat stated next to it; the oracle-free shipped-KB result on unseen terms (mostly coverage 0) and the
  coverage-dependent shipped-KB result on seen terms are reported beside it, each labelled in the output (`headline` block).
  A number on seen terms is never a headline.
* **Refuted if** (per KB, language) the Holm-adjusted term-level p >= 0.05 **or** the 95 % cluster-bootstrap CI of the gain on the
  ambiguity subset includes 0, **or** the gain is < 5 percentage points. A gain only in the `oracle` KB and none in the
  shipped KBs means: context selects senses correctly *when the glossary has them*, but the shipped data are too small
  to matter - report exactly that.
* **Known limits.** `oracle` coverage is perfect by construction (a mechanism test). The shipped KB and the UICT draft
  were authored with the same assistant, so overlap is not independent evidence of real-world coverage. The MT-only
  baseline needs an engine; it is `NOT RUN` unless the owner records answers (`--mt-answers`).

### Threats to validity of RQ1 (added in 4.0.1, before any reportable result)

1. **Non-independent items.** 375 items but 168 distinct terms (65 of 167 in 4.0.0). Item-level tests treat every item as an
   independent trial; with items nested in terms, they overstate certainty (synthetic demonstration with clustering changing the
   answer: `tests/test_experiments.py::ClusterStatsTests`). Mitigation: terms are resampled / compared as units.
2. **Contamination by shared authorship.** The shipped `database.json`, the starter packs and the UICT items were drafted by the
   same assistant. A term present in both ("seen": 61 of 375 items, 25 terms at 4.0.1, computed by `scripts/uict_tools.py overlap`)
   can look correct because one author wrote both sides. Mitigation: X1 reports seen and unseen separately; the headline uses
   unseen terms; seen-term numbers are labelled coverage-dependent and contaminated.
3. **The oracle is a mechanism test.** Its glossary is built from the gold of the same items, so coverage is perfect and the number
   measures sense selection only. On unseen terms the oracle-free (shipped-KB) comparison has almost no coverage, so the effect of
   context on a *real* glossary cannot be estimated from this dataset; that needs an independent glossary or real user vocabulary.
4. **Single, unreviewed annotator.** All items are `draft_ai`: gold translations may be wrong, and no inter-annotator agreement
   exists. Results stay `NOT FOR REPORTING` until items are reviewed (`REVIEW.md`).
5. **Window title / host are hand-written** and match the context rules the app ships; a real title would be noisier.
6. **Multiple comparisons.** 144 comparisons per run (3 KBs x 2 languages x 6 subsets x 4 context pairs) share one Holm family,
   which is conservative; subsets overlap, so the tests are not independent either.

7. **The oracle comparison is close to true by construction** (found in a design review on 2026-12-23, on `draft_ai` items, NOT FOR REPORTING).
   The hand-written title / host makes the app detect the gold domain on every item (375 of 375), and the oracle glossary holds the gold
   answer for that domain, so accuracy with full context cannot fail; the no-context arm resolves ties by entry order. Human review of
   the items does not remove this. A meaningful test needs naturally occurring ambiguity with independent gold translations, a
   most-frequent-sense baseline, a deliberately wrong context condition, and MT / LLM baselines. Until then the oracle number must not
   be presented as evidence that context helps. A feasibility count on real PO files is in [`UICT_NATURAL_PILOT.md`](UICT_NATURAL_PILOT.md).

## RQ1b - Does the application domain predict what a human translator of ANOTHER program chose? (X1 v2)

Written on 2026-12-24, before the experiment was coded or run. **Disclosure:** the feasibility pilot on the same files had already shown that programs of one
domain agree 3 to 9 points more often than programs of different domains, so the direction was expected. This is not a blind confirmation.

* **Hypothesis H1b.** For UI terms that programs translate differently, choosing the translation used by other programs of the same domain matches a
  held-out program's human translation more often than choosing the translation most programs use.
* **Data.** `data/uict_natural/sources.json` (17 programs; vi and zh-CN; terms and answers as defined in `UICT_NATURAL_PILOT.md`). The gold is the held-out
  program's own human translation; no AI-written or AI-labelled item is used.
* **Design.** X1 v2 (`experiments/x1_natural.py`), leave one program out. A case is a (held-out program, term) with at least one other program of the same domain
  and one of another domain. Three arms see the same other programs: `frequent` (most used answer, no context), `context` (most used answer inside the
  held-out program's domain, ties broken by overall use) and `wrong` (the same rule with each other domain, averaged). A tie counts as the chance of a random pick.
* **Analysis set.** `contested` cases: the other programs offer at least two different answers (elsewhere no rule can matter). All cases are reported next to it.
* **Statistics.** Unit: the term (mean difference over its cases, each term counts once). Bootstrap over terms, sign-flip permutation test of the mean difference (the exact sign test is reported next to it), Holm over the two primary tests
  (`context` minus `frequent`, `contested`, one per language). A second bootstrap over held-out programs shows whether the result depends on a few programs.
* **Refuted** for a language if the Holm-adjusted p >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 5 points (the threshold of H1), **or** the CI of
  `context` minus `wrong` is not above 0. A significant gain below 5 points is reported as "real but too small to matter". If the program-level CI includes 0, the
  result is not claimed for programs outside this set.
* **Secondary, fixed in advance:** all cases; `other_team` (a GNOME program is never predicted from another GNOME program); `one_vote` (one random program of the
  same domain versus one of another domain, which removes the advantage of having more votes).
* **Known limits.** Domains were assigned by the assistant, `media` and `system` are not domains of the app, few programs per domain, some old or wrong
  translations, exact match punishes synonyms in every arm. The arms model the app's rule (a matching domain wins, otherwise ordinary order); OCR, window
  detection and the shipped glossaries are not tested. MT / LLM baselines: NOT RUN.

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
* **Defects found by direct probes on 2026-12-23, which the original streams did not exercise; fixed on 2026-12-24.** (a) A value that touches a CJK,
  kana or Hangul character was never learned (`3个文件已更改`, `9ページ中2ページ目`), which also explains why the ja `page` family saved no calls.
  (b) Wrong reuse happened: plural agreement outside Russian (`5 fichiers sélectionnés` answers "1 files selected") and value-dependent
  meaning (`Mã thoát 1 (lỗi)` answers "Exit code 0"). The old streams showed a wrong-reuse rate of 0 all the same, so that number was
  not evidence of safety.
* **Still open.** Wording that depends on an arbitrary value ("HTTP 404 (not found)") is reused wrongly for another value. The `http_error` family of the
  `adversarial` stream measures this and shows wrong reuses by design; how often real engines answer like that is NOT MEASURED.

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
| 2026-12-10 (4.0.1) | RQ1 design: primary inference is now a cluster bootstrap CI plus an exact term-level sign test (Holm over all comparisons); item-level McNemar / bootstrap / Wilson kept as SECONDARY; seen / unseen subsets, a labelled headline and threats to validity added; dataset grown from 167 to 375 draft items (65 to 168 terms) | UICT items are clustered by term and the shipped glossaries share an author with the items. Made BEFORE any reportable run: every item is still `draft_ai`, so no result was seen that could have motivated it. |
| 2026-12-24 (after 4.0.2) | RQ2: a fourth stream, `adversarial`, is added to X2 (vi / fr / ru / ja / ko): numbers glued to CJK text, number agreement outside Russian, wording that changes at 0 or 1, Korean particles, and one family (`http_error`) whose wording depends on arbitrary values. Fixed before the run: H2 and its refutation criteria still apply to `static` / `templated` / `mixed` only; on `adversarial` every family except `http_error` must show 0 wrong reuses, and `http_error` is reported as a limit that is not solved. | The old stream could not expose the defects listed under RQ2. The cases were chosen together with the fix, so this is a regression check and not independent evidence of safety. |
| 2026-12-24 (after 4.0.2) | RQ1b / H1b added with experiment X1 v2 on human translations of open-source programs; X1 v1 stays as a mechanism check only. | The X1 oracle comparison is close to true by construction (RQ1, threat 7). Written after the pilot count and before X1 v2 existed. |
| 2026-12-24, second entry (before X1 v2 was run on real data) | RQ1b: the primary p-value is the sign-flip permutation test instead of the exact sign test; the sign test stays in every table. | On invented data with a planted gain of 13 points the sign test gave p = 0.12: it ignores the size of the differences, while the hypothesis is about the mean. No X1 v2 result on real data had been seen. |

## References (only items the author is sure exist; verify page numbers before final submission)

* McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages.
  *Psychometrika* 12(2), 153-157.
* Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement* 20(1), 37-46.
* Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics* 6(2), 65-70.
* Efron, B. (1979). Bootstrap methods: another look at the jackknife. *The Annals of Statistics* 7(1), 1-26.
* Gebru, T. et al. (2021). Datasheets for datasets. *Communications of the ACM* 64(12), 86-92 (arXiv:1803.09010).
* Brooke, J. (1996). SUS: a quick and dirty usability scale. In *Usability Evaluation in Industry*, Taylor & Francis.
* Smith, R. (2007). An overview of the Tesseract OCR engine. *Proc. ICDAR 2007*.
