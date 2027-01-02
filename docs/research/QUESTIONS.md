# Research questions, hypotheses and refutation criteria (E0)

Status: H1 to H5 were written **before any reportable result existed**. Results on human translations exist for RQ1b, RQ1c, RQ1d and RQ11 (no gain shown), RQ6, RQ7 and RQ8 (finding supported, refusing refuted) and RQ10 (offers of up to three places supported in seven of eight languages, not in Vietnamese). RQ2 and RQ4 were
run on synthetic data only and are mechanism checks. RQ1 has no reportable result, because its items are `draft_ai`. RQ3 (real screens) and RQ5 (users) are NOT RUN. Edits after the first reportable run must be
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
* Every number in the report comes from `results/` or `study/results/` through `scripts/build_report.py`, which fails on
  a missing, stale (input-hash mismatch) or synthetic/draft result. The tables in this file are typed; `tests/test_build_report.py` compares their primary results with the result files.
* All comparisons that were run are in the result files; none is dropped. X1 v1 applies Holm to the whole family; from RQ1b on, Holm covers the primary tests named for each question, and everything else is labelled secondary.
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
  come from the same source, so overlap is not independent evidence of real-world coverage. The MT-only
  baseline needs an engine; it is `NOT RUN` unless the owner records answers (`--mt-answers`).

### Threats to validity of RQ1 (added in 4.0.1, before any reportable result)

1. **Non-independent items.** 375 items but 168 distinct terms (65 of 167 in 4.0.0). Item-level tests treat every item as an
   independent trial; with items nested in terms, they overstate certainty (synthetic demonstration with clustering changing the
   answer: `tests/test_experiments.py::ClusterStatsTests`). Mitigation: terms are resampled / compared as units.
2. **Contamination by shared authorship.** The shipped `database.json`, the starter packs and the UICT items come from the
   same source. A term present in both ("seen": 61 of 375 items, 25 terms at 4.0.1, computed by `scripts/uict_tools.py overlap`)
   can look correct because one source wrote both sides. Mitigation: X1 reports seen and unseen separately; the headline uses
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
* **Analysis set.** `contested` cases: the other programs offer at least two different answers (elsewhere no rule can matter). *Corrected after the first run: `contested` is decided per term, over all its programs (fourth entry in the Amendments).* All cases are reported next to it.
* **Statistics.** Unit: the term (mean difference over its cases, each term counts once). Bootstrap over terms, sign-flip permutation test of the mean difference (the exact sign test is reported next to it), Holm over the two primary tests
  (`context` minus `frequent`, `contested`, one per language). A second bootstrap over held-out programs shows whether the result depends on a few programs.
* **Refuted** for a language if the Holm-adjusted p >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 5 points (the threshold of H1), **or** the CI of
  `context` minus `wrong` is not above 0. A significant gain below 5 points is reported as "real but too small to matter". If the program-level CI includes 0, the
  result is not claimed for programs outside this set.
* **Secondary, fixed in advance:** all cases; `other_team` (a GNOME program is never predicted from another GNOME program); `one_vote` (one random program of the
  same domain versus one of another domain, which removes the advantage of having more votes).
* **Known limits.** Domains were assigned by an AI tool, `media` and `system` are not domains of the app, few programs per domain, some old or wrong
  translations, exact match punishes synonyms in every arm. The arms model the app's rule (a matching domain wins, otherwise ordinary order); OCR, window
  detection and the shipped glossaries are not tested. MT / LLM baselines: NOT RUN.

### Result of RQ1b (2026-12-24, corrected the same day): H1b is REFUTED in both languages, no gain shown

`python -m experiments.x1_natural --po-dir <dir>`, seed 1234; full tables in `results/x1_natural*`. Contested terms, match with the held-out human translation:

| | vi (453 terms, 14 programs) | zh-CN (482 terms, 16 programs) |
| :-- | --: | --: |
| `frequent` (no context) | 43.1 % | 49.2 % |
| `context` (same domain) | 42.1 % | 47.6 % |
| `wrong` domain | 36.1 % | 42.4 % |
| **`context` minus `frequent`**, 95 % CI | **-0.9** [-3.3, 1.5], Holm p = 0.45 | **-1.6** [-3.7, 0.6], Holm p = 0.28 |
| `context` minus `wrong`, 95 % CI | 6.0 [2.2, 9.8] | 5.2 [1.4, 9.2] |
| `one_same` minus `one_other`, 95 % CI | 8.9 [5.2, 12.8] | 5.8 [1.9, 9.8] |

* **Withdrawn numbers.** The first run said context was *worse* (-4.7 and -5.0 points, significant). That came from a biased choice of cases (fourth entry in the Amendments), not from
  the data. The verdict stays "refuted", the claim "context hurts" does not.
* The domain does carry information: the right domain beats a wrong one, and one program of the same domain is a better guide than one of another domain. It is not
  enough to make up for ignoring all other programs, which the hard rule does.
* In vi the program-level intervals of all three comparisons include 0, so the vi effects may depend on a few programs. In zh-CN the program-level interval of `context` minus `frequent` lies below 0: [-3.2, -0.6].
* The sign test, which the design asks to report, points the same way: `frequent` is better on 160 terms and `context` on 86 in vi, 162 and 74 in zh-CN (p < 0.001 each). It counts terms and ignores how large the differences are, and it is
  not the primary test (second entry in the Amendments).
* **What this does not say.** Most contested terms differ in style, not in meaning. Whether context helps on truly ambiguous terms (*Branch*, *Pattern*), or with a glossary
  entry that its user wrote for one program, was not tested. No MT / LLM baseline was run.

## RQ1c - Does the domain help as a SOFT weight? (X1 v3)

Written on 2026-12-24 after the RQ1b result, before the weight was tuned and before any file of the test languages was downloaded.

* **Hypothesis H1c.** Ranking answers by `votes of all other programs + w x votes of the same-domain programs` matches the held-out human translation more often
  than the votes alone (`w = 0`, the `frequent` arm of RQ1b).
* **Tuning (development data: vi and zh-CN, already seen).** `w` is chosen from 0, 0.1, 0.25, 0.5, 1, 2, 4 as the value with the highest mean of the two term-level rates
  on contested cases; on a tie the smaller value. The choice is written to `experiments/configs/x1_soft.json` and not changed afterwards. If `w = 0` wins, H1c is
  dropped and only the replication below is run.
* **Test data (never looked at before): ja, ko, fr, de, es, ru**, same 17 programs and commits, pinned in `data/uict_natural/sources_heldout.json`. Cases, contested set, ties and
  normalisation are exactly those of RQ1b. The test is run once.
* **Primary test (one):** `soft` minus `frequent` on contested cases, all six languages pooled. Unit: the English term, averaged over its cases in all languages, because languages share
  terms and programs. Bootstrap over terms and sign-flip permutation test.
* **Refuted if** p >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 1 point, **or** the gain is positive in fewer than 5 of the 6 languages, **or** the CI of `soft` minus
  `soft_wrong` (the same weight given to each other domain, averaged) is not above 0, **or** the gain is not above the shuffled gains (p >= 0.05; answers of each term dealt out
  at random among its programs, 200 times). The 1-point limit is only for choosing between two rules that cost the same; a
  statement that context helps users still needs the 5 points of H1.
* **Secondary:** each language alone (Holm over six); program-level CI; and a **replication of RQ1b** on the new languages: `context` (hard rule) minus `frequent`, expected to be negative.
* **Known limits.** Those of RQ1b. In fr / de / es a correct translation can equal the English word; such answers are dropped as untranslated, as before. The app's glossary holds one entry per
  meaning and has no votes, so a positive result would be a reason to change how packs are built, not proof that the present lookup is good.

### Result of RQ1c (2026-12-24, run once): H1c is REFUTED, no gain shown

Tuning chose `w = 0.25` (vi 43.1 to 44.5 %, zh-CN 49.2 to 50.0 %). `python -m experiments.x1_soft test --po-dir <dir>` (about 11 minutes), seed 1234; tables in `results/x1_soft*`.
Six new languages pooled: 775 terms, 10178 cases, 16 programs.

| Comparison | Rates | Difference, 95 % CI | p |
| :-- | :-- | --: | --: |
| **`soft` minus `frequent`** (primary) | 49.1 % / 48.7 % | **+0.4** [-0.5, 1.2] | 0.42 |
| `soft` minus `soft_wrong` | 49.1 % / 48.5 % | +0.5 [-1.1, 2.2] | 0.52 |
| `context` (hard rule) minus `frequent`, replication | 46.1 % / 48.7 % | **-2.6** [-3.8, -1.5] | < 0.001 |

* The gain of 0.8 to 1.5 points on the development languages did not hold on new ones. Alone, no language is significant after Holm; the gain is positive in 5 of 6 (de -0.5).
* The estimator is sound this time: on shuffled answers the mean gain is -0.05 points, and the real gain is not unusual among them (p = 0.17).
* The hard rule is worse than the most common translation on the new languages, in all six by sign, as predicted. It uses fewer votes, so this is about ignoring evidence, not
  about the domain being misleading.
* The program-level interval of the primary comparison is [0.1, 0.7]. It weights cases, was declared secondary and stays under the 1-point limit, so it does not change the verdict.
* **Together with RQ1b:** for ordinary UI terms, knowing the application domain adds nothing useful over knowing how most programs translate the term. The open question is
  the small set of truly ambiguous terms, which needs a data set where meaning, not style, separates the answers.

## RQ1d - Does the domain help on terms with several MEANINGS? (X1 v4)

Written on 2026-12-24 after RQ1b and RQ1c, before the experiment was coded and before the two term sets below were counted. **Disclosure:** all eight languages were
already used in RQ1b or RQ1c. Their overall results are known; results on these two sets are not. The pilot had counted "declared" terms per language (vi 413, zh-CN 283)
with a weaker definition. This is a re-analysis of seen data, not a test on new data.

* **Idea.** Synonyms are chosen by each translation team on its own, so a difference of style in one language says little about the next language. A difference of meaning
  should show in most languages. Meaning is therefore detected in the OTHER languages and the rules are scored in the target language, which takes no part in the choice.
* **Term sets (both blind to the domains and to the target language).**
  * `marked`: the developers of one program gave the term at least two `msgctxt` (no context counts as one), and for one pair of these contexts the translations differ in at
    least half of the other languages that have both, and in at least 3 of them.
  * `divergent`: two programs, of any domain, that both answer the term in at least 4 of the other languages have no answer in common in any of them.
* **Hypothesis H1d.** On such terms the app's rule (`context`: the most used answer in the same domain) matches a held-out program's translation more often than
  `frequent` (the most used answer overall).
* **Data and cases.** vi, zh-CN, ja, ko, fr, de, es, ru from the pinned files; normalisation, held-out program, contested terms, ties and arms as in RQ1b, plus `soft` with
  the frozen weight 0.25 of RQ1c. **One change:** a program can give several answers to one term (one per meaning), and a guess earns 1 / (number of its answers), because a user looks at one
  of them. RQ1b gave full credit for any of them, which would hide the ambiguity studied here.
* **Ceiling.** With this score no rule that knows only the application can exceed the mean of 1 / (number of answers). The ceiling is reported next to the rates.
* **Two primary tests:** `context` minus `frequent` on `marked` and on `divergent`, all languages pooled. Unit: the English term. Bootstrap over terms, sign-flip permutation test, Holm over the two.
* **Refuted** for a set if the Holm-adjusted p >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 5 points, **or** the CI of `context` minus `wrong` is not above 0, **or**
  the gain is not above the gains with the domain labels dealt out at random among the programs (500 times, p >= 0.05). A set with fewer than 30 terms gets the verdict "too few terms".
  If the program-level CI includes 0, the result is not claimed for other programs.
* **Secondary, fixed in advance:** `soft` minus `frequent`; each language alone for `context` minus `frequent`; `other_team` (no GNOME program predicted from another); the
  remaining contested terms (in neither set) as a contrast. Without correction, labelled as secondary.
* **Known limits.** Those of RQ1b. Inflected languages can translate one meaning in two forms (gender, number), so `marked` also catches grammar. Consistent disagreement can also
  come from an English word used loosely by one program. No person has checked the meanings.

### Result of RQ1d (2026-12-24, run once): H1d is REFUTED on both sets, no gain shown

`python -m experiments.x1_senses run --po-dir <dir>` (under 2 minutes), seed 1234; tables in `results/x1_senses*`. Eight languages pooled, 16 held-out programs.

| | `marked` (102 terms, 2402 cases) | `divergent` (106 terms, 1641 cases) |
| :-- | --: | --: |
| `frequent` (no context) | 48.5 % | 48.0 % |
| `context` (same domain) | 47.1 % | 45.8 % |
| Ceiling of any rule that knows only the application | 89.5 % | 93.2 % |
| **`context` minus `frequent`** (primary), 95 % CI | **-1.4** [-3.9, 1.3], Holm p = 0.30 | **-2.2** [-4.8, 0.5], Holm p = 0.24 |
| `context` minus `wrong` domain | 5.1 [1.2, 9.1] | 3.5 [-1.1, 8.1] |
| Gain with random domain labels, mean (p of the real labels) | -5.6 (p = 0.010) | -5.6 (p = 0.024) |
| `soft` minus `frequent` (secondary, no correction) | 1.8 [0.2, 3.7] | 1.1 [-0.8, 3.0] |

* **The 5 points of H1 are outside both primary intervals.** On this data the lack of a gain is not only a lack of precision.
* The program-level intervals of the primary comparison lie below 0 on both sets: [-5.1, -1.3] and [-5.9, -1.0]. They weight cases and do not decide the verdict, but they are a sign that the hard rule may be worse, not only useless.
* The domain carries information here too: the real labels beat random ones. As in RQ1b, following the domain alone loses more, by ignoring the other programs, than it wins.
* `soft` is above zero on `marked` only. It is one of many uncorrected secondary tests, its weight was tuned on two of the eight languages, and it is far below 5 points: a hint, not a finding.
* No single language shows a gain (highest: ja on `marked`, 2.4 [-2.7, 8.3]). The contrast set (692 terms in neither set) gives -2.3 [-3.4, -1.1], much like the other two.
* The ceiling is below 100 % because one program uses one term with several translations (for example a verb and an adjective). Knowing the application cannot separate those; the role of the text on
  the screen might. That was not tested.
* **What this does not say.** It does not test a glossary that a user wrote for one program, nor MT / LLM baselines. Whether the terms really differ in meaning was decided by a rule, not checked by a person.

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
* **Result (synthetic streams, fake engine; `results/x2_translation_memory*`, run again on 2026-12-25).** On the three streams to which H2 applies, none of its refutation criteria is met. Calls to the engine with cache only and with cache plus memory:
  `templated` 572 and 16 (vi), 38 (ru), 14 (ja); `mixed` 375 and 28, 50, 26; `static` 12 and 12, because nothing is left to save. Agreement is 100 % and the upper bound of the wrong-reuse rate 0.2 %. On `adversarial` every family except `http_error` shows
  0 wrong reuses; with that family 7.7 to 18.2 % of the answers from the memory are wrong. This says that the mechanism follows the rules of the fake engine, and nothing about real engines.
* **Still open.** Wording that depends on an arbitrary value ("HTTP 404 (not found)") is reused wrongly for another value. The `http_error` family of the
  `adversarial` stream measures this and shows wrong reuses by design; how often real engines answer like that is NOT MEASURED.

## RQ3 - Does the adaptive OCR pipeline reduce CER/WER on REAL UI screenshots versus raw Tesseract?

* **Hypothesis H3.** Adaptive < raw in CER on the frozen real-screenshot test split, in the dark-mode category **and** in the
  small-font category. WER and the other seven categories are secondary and descriptive.
* **Design.** X3 on `data/screens/` (owner-captured; protocol in `docs/research/SCREENSHOT_PROTOCOL.md`). The test split is
  frozen (hash recorded) and never used for tuning. Backends: tesseract / windows / onnx / Auto, per category.
  Half of the images are test images. Target: 20 images from 10 applications in each of the two primary categories, 60 images in all.
* **Measure.** Mean per-image difference (raw - adaptive) in CER, with a 95 % bootstrap CI that resamples applications.
* **Verdict** (`h3_verdict` in `experiments/x3_ocr.py`, test split only), checked in this order:
  *insufficient data* if a primary category has fewer than 5 applications in the test split;
  *supported* if both CIs lie entirely above 0; *refuted* if at least one lies entirely below 0; otherwise *not shown*.
  Both categories must pass, so no correction for multiple tests is needed for "supported".
* **Known limit.** About 7 or 8 applications per category in the test split is a small sample: the percentile CI tends to be too narrow, and
  "not shown" is a likely outcome even if a small gain exists.
* **Status.** `NOT RUN`: no real screenshot set exists. The README's synthetic benchmark (seed 7) was used for tuning
  and is **not** evidence for H3.

### RQ3b - Does another OCR engine read real screens better than the adaptive pipeline? (secondary)
* **Design.** Same test split and same run as RQ3. Windows OCR and the ONNX engine, each against the adaptive Tesseract pipeline, over all test
  images together. An engine that is not installed is left out and named.
* **Measure.** Mean per-image difference in CER (`tesseract` minus the other engine), with a 97.5 % bootstrap CI that resamples applications:
  two comparisons share the error of 5 %.
* **Verdict** (`backend_verdicts`): *insufficient data* below 5 applications; *lower error* if the CI lies above 0; *higher error* if it lies
  below 0; otherwise *no difference shown*. Only *lower error* is a reason to change the order of the engines in *Auto*, and speed counts too.
* No direction is predicted: nothing is known about these engines on such pictures. Status: `NOT RUN`.

### RQ3c - How long does a capture take on real screens? (secondary)
* **Design.** `scripts/measure_latency.py --screens --offline` on the owner's computer: every annotated image once, in random order, 4 s between
  captures, translation by the offline model. Both splits are used, because no text is compared. The network is not measured.
* **Measure.** Median and 95th percentile (nearest rank) of the time from the release of the mouse to the painted cards, in total and per stage
  (cut, popup, OCR, lookup and translation, cards).
* **Goal**, fixed before any real screen was timed: median at most 1000 ms, as in `docs/PERFORMANCE.md`, **and** 95th percentile at most 2000 ms. *Met* needs both;
  otherwise *not met*, and the slowest stage is named. With 60 images the 95th percentile rests on the three or four slowest captures. Status: `NOT RUN`.

## RQ4 - Does Watch-mode gating reduce OCR/translation calls while keeping caption recall?

Watch mode re-translates a chosen screen area whenever its text changes (`core/watch.py`, `ui/watch.py`).

* **Hypothesis H4.** Compared with reading the area at every tick (every 250 ms), the gate avoids at least 70 % of the OCR calls and
  loses at most 2 points of caption recall, in each of the five kinds of stream below.
* **Design (X4, `experiments/x4_watch.py`).** SYNTHETIC streams of 60 s, 640 x 96 px, drawn with Pillow; captions last 1 to 5 s:
  `idle` (one text, blinking caret), `plain` (captions change on a still background, blinking caret), `typed` (letters appear one by one),
  `fade` (captions fade in and out), `video` (moving, noisy background that never stands still). OCR is real Tesseract on the drawn frames.
* **Policies.** `naive` reads every tick; `frame_only` reads whenever the picture changed; `gate` is the application's rule: wait until the
  picture is stable for 200 ms (two equal grabs) or has been changing for 0.75 s, and treat pictures already read with the same text as known.
* **Measures.** Primary: share of OCR calls avoided, and recall = captions of which at least one fully visible frame was read.
  Secondary: captions whose text was read correctly, distinct texts sent for translation (every policy has the same cache), delay, cost of the gate.
* **Seeds.** 1-3 are for development. 101-112 are the test streams (12 per kind) and are run once, after the constants are fixed.
* **Verdict.** *Supported* only if, for every kind, the 95 % bootstrap CI (over streams) of the avoided share lies at or above 70 % and
  the CI of (gate - naive) recall lies at or above -2 points. Otherwise *not supported*, and the kinds that fail are named.
* **Limits.** The streams were written by the author of the gate, with one font family and invented motion. They test the mechanism; they do
  not show how the gate behaves on real films or games, and the simulation ignores the time that OCR takes.
* **Result (test seeds, one run, 2026-12-24): H4 supported on the synthetic streams, with a serious reservation about `video`.**

  | Kind | OCR calls avoided | Recall, gate - naive (points) | Read correctly, naive / gate | Texts sent per minute, naive / gate |
  | :-- | :-- | :-- | :-- | :-- |
  | `idle` | 99.2 % | 0.0 | 100 % / 100 % | 2.0 / 1.0 |
  | `plain` | 81.3 % [80.4, 82.3] | 0.0 | 89.2 % / 89.2 % | 25.8 / 15.1 |
  | `typed` | 86.3 % [85.5, 86.9] | 0.0 | 91.0 % / 91.0 % | 61.6 / 21.3 |
  | `fade` | 89.1 % [88.8, 89.5] | -0.6 [-1.9, 0.0] | 92.5 % / 91.9 % | 10.2 / 10.2 |
  | `video` | 75.0 % | -0.5 [-1.5, 0.0] | **8.5 % / 1.9 %** | 239.7 / 60.0 |

* **What the primary measure hides.** Recall counts captions that were *looked at*, not captions that were *read*. On the moving, noisy background Tesseract
  almost never reads the text, and the gate, with fewer attempts, reads even less. Watch mode is therefore not shown to be useful for text over a film; saving calls there saves mostly
  useless calls. This measure was fixed before the run and is not changed now; a next version needs correct reading as a primary measure.
* The 60 texts per minute of `video` are mostly misreadings. The application stops at 30 requests per minute; X4 does not model that limit.
* The margin of `fade` is thin: its lower bound is -1.9 points and the limit is -2.
* **Status.** Mechanism check only: nothing has been measured on a real film, game or desktop.
* **Reproduction.** The first run used code that was not committed yet (`09f66ab+dirty`). On 2026-12-25 the test seeds were run again from the clean published commit `2f6fec7`: apart from the measured cost of the gate in ms, every value is identical.
  The tracked files are those of the second run. It is not new evidence.

## RQ5 - Do users complete UI-terminology tasks faster / more accurately with the tool, and rate its usability (SUS)?

**Status: `NOT RUN`.** No participant has taken part and no participant data exist. The criteria below were proposed by the assistant on 2026-12-25 at the owner's request; they are in force once the owner has
read and committed them, and must not change after the first participant of the main study.

* **Setting.** Within-subject: each participant explains 12 labels of three programs in Vietnamese, 6 with the tool and 6 with their usual way of looking things up (`study/PROTOCOL.md`). Four sequences cross the
  order of the conditions with the set of labels.
* **Primary measure of time: time to a correct answer.** Seconds from seeing the label to finishing the answer, at most 180. An answer that is not fully correct (score 0 or 1) counts as 180 seconds, so a tool that makes people
  fast and wrong cannot win. Per participant: mean of the log times with the tool minus mean without it. The result is read as a ratio, tool / usual way.
* **Interval.** 95 % t interval over participants. The unit is the participant, not the task.

| Part | Supported if | Refuted if | Otherwise |
| :-- | :-- | :-- | :-- |
| **H5a (time)** the tool saves at least 20 % | the interval of the ratio lies below 1 **and** the estimate is at most 0.80 | the interval lies above 0.80 | not shown |
| **H5b (correctness)** nothing relevant is lost | the interval of the difference in the share of correct answers lies above -15 points | the interval lies below 0 (checked first) | not shown |
| **H5 (both)** | H5a **and** H5b are supported | H5a **or** H5b is refuted | not shown |
| **H5c (usability)** SUS above 68 | the interval of the mean lies above 68 | the interval lies below 68 | not shown |

* **What may be claimed.** "The tool helps" only if H5 is supported. *Not shown* must not be written as a trend or as partial support. H5c is reported next to H5 and cannot rescue it. H5 needs both parts, so no
  correction for multiple tests is applied. With fewer than 12 complete participants the verdict is *insufficient data* and only a description is given. The code (`h5_verdict` in `study/analyze.py`) decides, not the reader.
* **How the numbers were chosen** (judgement, before any data). 20 %: a smaller gain would hardly justify installing a program. 15 points: a little less than one label in six. A limit of 10 points would be nicer but
  could rarely be shown with the number of people one student can invite. 68: the mean SUS score of 500 products (Sauro, "10 things to know about the System Usability Scale", MeasuringU, 2013, opened on 2026-12-25). The Vietnamese SUS is not validated, so
  H5c is weak evidence in any case.
* **Sample.** 24 participants, plus 3 to 5 pilot participants who are never counted. A closing date is written down before the first main session. Recruiting stops at 24 or on that date, whichever comes first, and the analysis is run
  once, after that. Nobody looks at times or scores by condition before.
  Participants are relatives of the owner and their friends (planned for the Tet holiday of 2027), at most 4 per household or circle of friends, all using a computer at least weekly. The paper must call this a sample of acquaintances.
* **What this design can show.** Simulated people, assumed effects (`python study/plan.py size`); this describes the design and is not a result. Share of simulated studies in which H5 is supported / refuted:

  | Assumed truth | n = 12 | n = 16 | n = 24 | n = 32 |
  | :-- | --: | --: | --: | --: |
  | no effect | 1 / 30 % | 1 / 39 % | 1 / 55 % | 0 / 70 % |
  | 30 % faster, same correctness | 33 / 2 % | 43 / 2 % | 64 / 2 % | 70 / 2 % |
  | 40 % faster, same correctness | 47 / 2 % | 62 / 3 % | 83 / 2 % | 92 / 2 % |
  | 30 % faster, more correct | 72 / 0 % | 86 / 0 % | 98 / 0 % | 99 / 0 % |
  | 40 % faster, but less correct | 2 / 41 % | 3 / 55 % | 4 / 74 % | 3 / 86 % |

  With 12 people a real gain is more likely than not to be missed unless the tool also makes answers more correct.
* **Exclusions, fixed in advance.** Left out: a participant with fewer than 4 finished tasks in one condition, a participant who had been told the labels beforehand, and a single task interrupted from outside (a phone call, a power cut). All are counted in the report. **Not** left out:
  slow or poor participants, wrong answers, and failures of the tool. If the tool crashes or reads the label wrongly, the time runs on.
* **Secondary, fixed in advance, never part of the verdict:** the ratio with an interval over tasks (if it includes 1, nothing is claimed for other labels); the ratio without the penalty for wrong answers; the ratio on labels that
  the participant did not know before; correctness when partly right counts; time and correctness with an interval over groups (households or circles of friends) instead of persons, with the numbers by age band and computer use; median times and Wilcoxon tests as planned in 4.0.
* **Threats.**
  1. The developer wrote the cards and runs the sessions. Blind scoring and a fixed script reduce this; they do not remove it. People may rate a tool more kindly when its author is in the room.
  2. Twelve labels of three programs stand for all labels. The interval over tasks shows how fragile this is, but 12 is few.
  3. None of the labels is in the bundled `database.json` (`tests/test_study_plan.py` checks this), so the test is about the tool as it meets an unknown label, not about its hand-made entries.
  4. The usual way may include an AI chat or the same online translator that the tool calls. That is the honest comparison, and it can make the gain small.
  5. A convenience sample of acquaintances. They may want to please the author, which affects SUS most and effort with the tool too; H5c from such a sample must not be quoted without this remark.
  6. People of one household resemble each other and can tell each other the labels, so they are not fully independent and the interval over persons may be too narrow. If the interval over groups includes a time ratio of 1, the
     paper says that the result rests on a few groups. The simulation above does not model groups.
  7. Ages and computer skills differ widely. Each person is compared with themselves, which removes the difference in level, but a mean may hide that the tool helps one age group only; 24 people are too few to test that.

## RQ6 - Can a small local model find the control that an English instruction names on a screen in another language?

Written on 2026-12-24, before any model was chosen by its result, before the experiment (X7) was coded, and before any pair was built from the files. **Status: ran once on 2026-12-24. H6a is supported, H6b is refuted, both for vi and zh-CN.**
The guide in the app (`core/guide.py`) uses the text baseline `translate` described here. Its limits (80, 25, 5) were set by hand and are **not calibrated**.

* **Setting.** A person follows an English tutorial ("click *Merge Down*") while the program is shown in Vietnamese or Chinese. The rule may only choose one of the labels on the screen, or answer
  "not here". It never outputs coordinates.
* **Data.** The pinned PO files of `data/uict_natural/sources.json` and `sources_heldout.json`: `msgid` is the English label, `msgstr` a human translation. A **screen** is synthetic: 30 different short
  labels that are neighbours in the file of one program and language, one of which is the target. An **absent** screen is the same screen with the target replaced by the next label. Half of all screens are absent.
* **Split by program**, fixed by the order of the SHA-256 of the names among programs with both languages. Test: evince, gitg, inkscape, audacity. Calibration: vlc, blender, gnome-control-center. Training: the others.
  A model is trained on the training programs only, in all languages. Terms that also occur in a training program are `seen`; the headline uses `unseen` terms.
* **Arms.** `lexical` (string similarity with the English label), `memory` (the translation most training programs use, then string similarity), `translate` (machine translation, then string similarity: the
  method of the app), `embed` (a multilingual sentence encoder as published), `tuned` (the same encoder trained on the pairs, other labels of the same program as negatives).
* **Hypothesis H6a (finding).** On present screens with unseen terms, `tuned` picks the right label more often than **the better of** `translate` and `embed`.
  *Refuted* for a language (vi, zh-CN) if the Holm-adjusted p >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 5 points. Unit: the English term; bootstrap over terms, sign-flip permutation test,
  Holm over the two languages. The program-level interval is reported next to it; if it includes 0, nothing is claimed for other programs.
* **Hypothesis H6b (refusing).** The refusal limit is the lowest score for which the one-sided 95 % Clopper-Pearson bound of the share of wrong answers among given answers is at most 5 % on the calibration programs.
  *Supported* only if, on the test programs with both kinds of screens, that share is at most 5 % **and** at least 60 % of the present screens get the right answer. If no limit reaches 5 %, H6b is refuted.
* **Details fixed on 2026-12-24 before any arm was scored** (tenth entry in the Amendments; only the number of labels per program had been counted).
  * *Labels*: the terms and normalisation of `UICT_NATURAL_PILOT.md`, in file order. Untranslated labels are dropped; of equal terms or equal translations in one file the first is kept. Every run of 31 neighbours is one
    block: each of its first 30 labels is the target once (present), and the 31st takes its place on the absent screen.
  * *Development program*: gnumeric, the first training program in the hash order, is taken out of training. Learning rate (2e-5, 5e-5 or 1e-4) and number of epochs (1 to 3)
    are chosen on it, by the mean rate of right answers on unseen terms in vi and zh-CN, and nowhere else.
  * *Encoder*: `intfloat/multilingual-e5-small` (MIT). `tuned` is trained with three seeds; its rate is the mean of the three. Word embeddings stay frozen.
  * *Machine translation*: two offline models, Opus-MT (`opus-mt-en-vi`, `opus-mt-en-zh`, the family behind the app's offline engine) and NLLB-200 (`nllb-200-distilled-600M`). NLLB was added because Opus-MT,
    tried on ten invented English phrases, translated Vietnamese sentences well and single labels badly. Google, the default of the app, is NOT RUN, so a result says nothing about it.
  * *One more baseline*, `translate_embed`: translate, then the untrained encoder compares the translation with the labels. In H6a `tuned` must beat **the best of five** on the test programs: `embed`, and `translate` and
    `translate_embed` with each of the two translation models.
  * *Refusal score*: logistic regression on the best similarity and its lead over the second, fitted on gnumeric, one per arm and language. The limit is searched from strict to lenient in steps of 1 % of the
    calibration cases, starting at 200 answers, and the search stops at the first step whose bound exceeds 5 %. Calibration uses unseen terms and at most 50 blocks per program and language, because blender is far larger than the others.
  * *H6b* is judged per language on unseen terms and must hold for each of the three seeds. All terms together are secondary.
* **Settings chosen on gnumeric (2026-12-24): learning rate 1e-4, 3 epochs.** Right answers on present screens with unseen terms, seed 1. These are development numbers: the program was used to choose,
  so they are too optimistic and answer nothing.

  | Rate | Epoch | vi | zh-CN | mean |
  | :-- | --: | --: | --: | --: |
  | untrained | 0 | 60.2 % | 75.6 % | 67.9 % |
  | 2e-5 | 1 / 2 / 3 | 80.9 / 82.5 / 82.8 % | 89.1 / 89.8 / 90.4 % | 85.0 / 86.2 / 86.6 % |
  | 5e-5 | 1 / 2 / 3 | 83.1 / 84.0 / 84.6 % | 90.1 / 91.2 / 91.6 % | 86.6 / 87.6 / 88.1 % |
  | 1e-4 | 1 / 2 / 3 | 83.1 / 84.3 / 84.3 % | 91.8 / 92.0 / 92.2 % | 87.5 / 88.2 / **88.3 %** |

  The two highest rates differ by 0.2 points, too little to prefer one for any reason but the rule. The best value lies at the edge of the grid; the grid was not extended, because it was fixed first. The 5e-5 run is older than a change that computes
  texts of similar length together; that changes rounding and dropout only.

  The baselines on the same program, for orientation (vi / zh-CN): `embed` 60.1 / 75.6 %, `translate_opus` 14.8 / 83.7 %, `translate_embed_opus` 16.1 / 86.4 %, `translate_nllb` 61.6 / 74.5 %,
  `translate_embed_nllb` 72.9 / 79.0 %; the three trained seeds 84.3, 84.4, 85.3 / 92.2, 92.8, 91.8 %. The SHA-256 of the trained weights is in `experiments/configs/x7_guide.json`.
* **Result** (`results/x7_guide.json`, from the clean commit `7aae326`, which froze the code, settings and weights). Unseen terms on the four test programs.

  | H6a: right label among 30 | terms | best baseline | tuned (3 seeds) | gain [95 % CI] | Holm p | interval over programs |
  | :-- | --: | --: | --: | --: | --: | --: |
  | vi | 4620 | 70.7 % (`translate_embed_nllb`) | 79.4 % | +8.7 [7.4, 10.0] | 0.0001 | [5.6, 20.9] |
  | zh-CN | 4810 | 80.1 % (`translate_embed_opus`) | 88.1 % | +8.0 [6.9, 9.1] | 0.0001 | [7.2, 9.4] |

  | H6b: refusing | seed 1 | seed 2 | seed 3 |
  | :-- | --: | --: | --: |
  | vi: wrong among answers / right on present screens | 2.5 / 7.6 % | no limit found | no limit found |
  | zh-CN: wrong among answers / right on present screens | 3.1 / 36.4 % | 3.8 / 39.8 % | 3.7 / 37.9 % |

  * **H6a is supported** in both languages. The training adds 24.2 (vi) and 15.9 points (zh-CN) to the same encoder as published. With 60 labels the gain stays (+9.3 and +8.8).
  * **H6b is refuted** in both languages. For vi two of three seeds never reach 5 % wrong answers on the calibration programs; for zh-CN the limit holds on the test programs, but fewer than 40 % of the present
    screens get the right answer, not 60 %.
  * **The trained encoder does not refuse better than the best baseline in vi.** Under the same procedure (secondary, fixed in advance) `translate_embed_nllb` found a limit in vi: 3.2 % wrong among its answers and 12.3 % right on present
    screens, more than any seed of `tuned`. In zh-CN both Opus-MT baselines exceeded 5 % wrong answers (7.0 and 7.4 %), and both NLLB baselines kept the limit with 23.1 and 19.8 % right, less than `tuned`.
  * All terms together, seen and unseen, give the same picture: +9.9 (vi) and +8.5 points (zh-CN) over the best baseline. The `seen` terms alone were announced as a secondary result but are not in the result file.
  * The interval over programs rests on four programs, and inkscape and audacity hold 96 % of the vi cases. The threats below apply, above all: lists of strings are not a desktop, and Google was not a baseline.
  * The first start of the run was cut off by a restart of the machine during the translation step, before it computed or printed any score. The same command was started again; translations already made were reused.
  * Encoding one instruction and 30 labels took 0.03 s on 4 CPU cores (median).
* **Why refusing fails (exploratory, `results/x7_errors.json`, looked at after the result).** At 10 % of all cases answered, 92 to 96 % of the wrong answers come from *absent* screens. In the calibration programs the most
  confident ones are close relatives of the missing control: "Opus audio decoder" for "Opus audio encoder", "Number of columns" for "Number of rows", or a real synonym such as "Rename Folder" for "Rename Directory".
  The similarity measures how related two labels are, not whether they name the same control. The screens are hard in this respect, because the stand-in is a neighbour in the file. When the target is on the screen it is
  among the first three labels in 91 % (vi) and 96 % (zh-CN) of the cases, against 84 % and 91 % for the best baseline.
* **Consequence.** The model is **not** built into the guide, whose rule is to refuse rather than to point at a wrong control. Two follow-ups are possible, each with its own hypothesis fixed first and data that this test did not
  use: a second model that compares two labels directly and is trained on such pairs, or an answer in the form of up to three marked places from which the user chooses.
* **Secondary, fixed in advance:** `seen` terms; each arm with the same refusal procedure (answers given at 5 % wrong); 60 labels instead of 30; time per screen on a CPU.
* **Threats.**
  1. The screens are lists of strings. Icons without text, OCR errors, position and steps that depend on each other are not tested. A result here is not evidence that the guide works on a desktop.
  2. Public encoders and translation services may have been trained on these same open-source translations. This can flatter `translate`, `embed` and `tuned`; the split protects only against our own training.
  3. The limit is calibrated on other programs than the tested ones, so the usual guarantee (calibration and test data drawn alike) does not hold strictly; H6b tests whether it holds in practice.
  4. The files were used in RQ1b to RQ1d. Those runs compared answers between programs and did not measure this task, but the data are not new.
  5. Several GNOME programs share translators, so test and training programs are not fully independent.
* **Related work.** UGIF (arXiv:2211.07615) follows English how-to steps on phone interfaces in other languages; MPR-GUI (arXiv:2512.00756) measures the gap between languages in screen understanding;
  SafeGround (arXiv:2602.02419) calibrates refusals of models that point at controls. That these three exist was checked online on 2026-12-25; the author still has to read them. No claim of being first is made.

## RQ7 - Does marking up to three places work where a single answer was refuted?

Written on 2026-12-24 after the result of RQ6, before the experiment (X8, `experiments/x8_shortlist.py`) was run on any program. **Status: ran once on 2026-12-25. H7a is supported in all six languages, H7b in four of six (refuted in ko and de).**
The criteria were published before the run.

* **Why.** H6b was refuted: a single confident answer is too often a close relative of a missing control. The guide could instead mark up to three places and let the user choose. That is honest only if few places
  are marked and if often nothing is marked when the control is absent; three marks on every screen would help nobody.
* **What is already known, and so cannot count as confirmation.** The four test programs in vi and zh-CN are used up. The exploratory look at them gave the idea (target among the first three: 91 % and 96 %).
* **Data.** The same four test programs (evince, gitg, inkscape, audacity) in **ja, ko, fr, de, es, ru**. The files are pinned and on disk since RQ1c; no arm of X7 was ever scored on them. Nothing is downloaded.
  Labels, blocks, screens and the definition of unseen terms are those of RQ6.
* **Models.** The three encoders of X7 as frozen, without further training. They saw these six languages in the nine training programs.
* **Marking rule.** The three most similar labels are marked, if their similarity is at or above a limit. The limit of an arm and language keeps 90 % of the targets on the calibration programs (vlc, blender,
  gnome-control-center) in that language: at most 50 blocks per program, unseen terms.
* **H7a (finding).** On present screens the target is among the first three labels more often for `tuned` (mean of three seeds) than for the best of `embed`, `translate_nllb` and `translate_embed_nllb`.
  *Refuted* for a language if the Holm-adjusted p (over six languages) >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 3 points. Statistics as in H6a. If the interval over programs includes 0, nothing is
  claimed for other programs.
* **H7b (marking).** *Supported* for a language only if for **each** of the three seeds the target is marked on at least 85 % of the present screens, at most 2.0 places are marked on them on average, **and** nothing is
  marked on at least 40 % of the absent screens.
* **How the numbers were chosen.** The margin of 3 points is smaller than in RQ6 because the rates are closer to 100 %. The bounds of H7b are judgements about what is useful, made after a look at the calibration programs of
  RQ6 in vi and zh-CN only (each program judged with the limit of the other two). There zh-CN marked 84 to 94 % of the targets with 1.2 to 1.7 places and left 46 to 71 % of the absent screens empty; vi left only
  17 to 49 % empty and would miss the bounds. No file in the six languages was looked at.
* **Decision rule.** The model is considered for the guide only if H7a and H7b hold in most (at least four) of the six languages, and then only for suggestions, never for a single answer.
* **Threats.** Those of RQ6, and: the six files of a program share the English labels with the vi and zh-CN files, so the programs are not new, only the languages; a success says nothing new about vi, the main language of
  the owner; Opus-MT and Google are not among the baselines; whether people choose correctly among three marks is a question for the user study.
* **Result** (`results/x8_shortlist.json`, from the clean commit `071576a`). Unseen terms on the four test programs. Values of H7b in %, one per seed.

  | | terms | H7a: best baseline | tuned | gain [95 % CI] | target marked (>= 85) | marks (<= 2.0) | absent screens left empty (>= 40) | H7b |
  | :-- | --: | --: | --: | --: | --: | --: | --: | :-- |
  | ja | 4770 | 90.9 % (`embed`) | 97.2 % | +6.3 [5.5, 7.0] | 86.1 / 85.9 / 85.4 | 1.33 / 1.31 / 1.30 | 65.9 / 67.0 / 66.9 | yes |
  | ko | 5183 | 85.9 % (`translate_embed_nllb`) | 95.4 % | +9.5 [8.6, 10.5] | 84.7 / 84.2 / 85.1 | 1.45 / 1.41 / 1.43 | 58.0 / 59.7 / 58.7 | **no** |
  | fr | 4669 | 92.6 % (`embed`) | 96.7 % | +4.1 [3.4, 4.7] | 86.3 / 86.3 / 86.0 | 1.33 / 1.33 / 1.31 | 65.0 / 65.1 / 65.8 | yes |
  | de | 4573 | 88.6 % (`translate_embed_nllb`) | 95.0 % | +6.4 [5.5, 7.3] | 84.9 / 84.5 / 84.5 | 1.38 / 1.39 / 1.37 | 61.5 / 61.1 / 61.8 | **no** |
  | es | 5238 | 94.0 % (`translate_embed_nllb`) | 98.0 % | +3.9 [3.3, 4.5] | 90.4 / 89.6 / 89.7 | 1.36 / 1.34 / 1.33 | 65.7 / 66.8 / 67.1 | yes |
  | ru | 5247 | 89.1 % (`translate_embed_nllb`) | 95.6 % | +6.5 [5.7, 7.3] | 85.5 / 86.1 / 85.6 | 1.41 / 1.43 / 1.41 | 59.1 / 58.7 / 59.8 | yes |

  * **H7a is supported** in all six languages (Holm p = 0.0003 each); every interval over the four programs lies above 0.
  * **H7b is supported** in ja, fr, es and ru and **refuted** in ko and de, where two (ko) and all three (de) seeds mark the target on slightly fewer than 85 % of the present screens. ja and ru pass by about 1 point or
    less, so the line between the languages should not be read as a real difference.
  * On 33 to 42 % of the screens without the control something is marked all the same.
  * The limits keep 90 % of the targets of the calibration programs, but 84 to 90 % were marked on the test programs: a promise calibrated on other programs does not carry over exactly to a new one.
  * **Decision rule:** both hypotheses hold in four of six languages, the least that was required. The model **may be considered** for suggestions, not for a single answer. Vietnamese and Chinese were not part of this
    test, and the calibration look above suggests that Vietnamese would miss the bound for empty screens. Nothing in the application has changed.
* **In the app.** The guide has a prototype of the display (off by default): when nothing is found, up to three whole texts that resemble the label are marked with dashed, numbered frames. It compares **strings** and uses
  a limit set by hand (60). It does not contain the model, and X8 does not test it.

## RQ8 - Can a second model that reads both labels together tell when the control is not there?

Written on 2026-12-25 after the results of RQ6 and RQ7. **Status: ran once on 2026-12-25. H8a is supported in five of eight languages, H8b is refuted in all eight.** The criteria were published before the run.

* **Why.** H6b was refuted: when the control is missing, the encoder points at a close relative. A look at such mistakes on the development and calibration programs of RQ6 shows one pattern: mostly a single word differs
  ("Minimum GOP size" for "Maximum GOP size", "Install Windows Service" for "Uninstall Windows Service"). The encoder turns a label into one vector before anything is compared, and these vectors are nearly equal.
* **Method.** The encoder of X7 still picks the label. A *verifier* then reads the English label and the picked label together and says how likely they name the same control. It starts from the encoder and adds 22 million weights; the word embeddings (96 million) are frozen and shared.
  It is trained on the nine training programs only: each label with its own translation (right) and with the two most similar other labels of a screen placed at random around it (wrong). The decision to refuse is that of RQ6 with one more number:
  logistic regression, fitted on gnumeric, on best similarity, lead **and the verifier's score**; the limit is found by the same search on vlc, blender and gnome-control-center.
* **Arms.** `similarity` (two numbers: exactly the procedure refuted in RQ6) and `verified` (three numbers). Both give the same answer on every screen and differ only in when they stay silent, so finding is not tested again.
* **What was tried on the development and calibration programs, and so cannot count as confirmation.**
  * *Two cheaper ideas did not help* (throwaway script, not kept in the repository; right answers on present screens at 5 % wrong, mean of the eight languages, each program judged with a decision fitted on the three others; best similarity and lead alone: 47.5 %).
    Checking whether another English label of the training programs explains the found text better: 46.3 %. The mean similarity of the three encoders: 48.5 %.
  * *The verifier*: one setting was tried (learning rate 1e-4, 2 epochs, 2 wrong labels per right one) and kept; no grid was searched. The first seed was trained with a draft of `x9_model.py` that made the same steps (the loss after 200 steps is identical); seeds 2 and 3 were trained
    with the file as it is. The three hashes are in `experiments/configs/x9_verify.json`. Letting the verifier choose among the first three labels was looked at with the first seed and was not better, so the encoder's pick stays.
  * *The whole procedure* (`x9_verify dev`: each of the three calibration programs judged with the limit of the two others; unseen terms; mean of three seeds; wrong answers of the three programs together). These are development numbers and answer nothing.

    | | vi | zh-CN | ja | ko | fr | de | es | ru |
    | :-- | --: | --: | --: | --: | --: | --: | --: | --: |
    | `similarity`: right answers on present screens, % | 3.4 | 41.4 | 48.0 | 29.4 | 51.1 | 50.8 | 60.5 | 14.8 |
    | `verified`: right answers on present screens, % | 3.0 | 55.0 | 66.4 | 55.4 | 62.9 | 60.9 | 68.6 | 30.7 |
    | `similarity`: wrong among given answers, % | 3.4 | 3.6 | 3.8 | 3.4 | 4.0 | 3.9 | 3.9 | 3.3 |
    | `verified`: wrong among given answers, % | 2.9 | 4.1 | 3.9 | 4.0 | 4.1 | 4.0 | 3.8 | 4.2 |
    | `similarity`: `reach`, % | 23.1 | 48.9 | 54.0 | 42.5 | 56.3 | 56.8 | 63.9 | 40.9 |
    | `verified`: `reach`, % | 31.0 | 61.2 | 71.8 | 63.7 | 66.3 | 67.0 | 72.3 | 52.6 |
  * In vi mostly no limit is found: among the most confident answers more than 5 % are wrong for both arms. Many of them are real mistakes, but the Vietnamese files also hold loose translations and near-synonyms.
* **Data for the test.** The four test programs of RQ6 are used up in all eight languages, and the calibration programs have now been looked at closely. The test therefore needs programs that no experiment has touched.
  `data/uict_natural/candidates_refusal.json` lists twelve in a fixed order, those outside GNOME first. The command `pin` goes down the list and keeps the first **six** that have at least 155 usable labels (five screens) in vi **and** zh-CN; it records the
  commit, hashes and label counts of all it opened, and scores nothing. The list was written from memory: no file on it was opened, and some paths may not exist. At most 50 evenly spaced screens per program and language are used, so that a
  large program does not decide alone. Labels, screens (30 labels, half of them without the control) and unseen terms are those of RQ6.
* **Languages.** vi, zh-CN, ja, ko, fr, de, es, ru, each judged on its own. A language with fewer than four new programs is *not judged*. If fewer than four programs are found at all, the test is not run.
* **H8a (gain).** At its own limit, `verified` gives the right answer on more present screens than `similarity` at its own (mean of three seeds). *Refuted* for a language if any seed has more than 5 % wrong answers among those it gives, **or** the
  Holm-adjusted p (over the judged languages) >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 5 points. Unit and tests as in H6a. If the interval over programs includes 0, nothing is claimed for other programs.
* **H8b (usable refusing).** The bounds of H6b, not lowered: for **each** of the three seeds at most 5 % of the given answers are wrong **and** at least 60 % of the present screens get the right answer. A seed for which no limit is found refutes it.
* **Expectation, written before the test.** From the table above: H8a holds in most languages other than vi. H8b is open: ja, fr, de and es lie above 60 %, zh-CN and ko a few points below, ru and vi far below. The 5 % bound is the weak point: on a single program it was
  exceeded in 9 of the 72 development runs of `verified`, and one seed above it refutes the hypothesis. For **Vietnamese, the main language of the owner, both are expected to fail**. It is tested all the same.
* **Decision rule.** The verifier is considered for a single answer in the guide only in languages in which H8a **and** H8b hold, behind a switch that is off by default, and after a check on real screens. In the other languages nothing changes.
* **Secondary, fixed in advance:** `reach`, the share of present screens answered rightly at the limit that gives exactly 5 % wrong answers on the test data. It uses the solutions, so it compares the arms and promises nothing. Also: numbers per
  program, and the time per answer.
* **Threats.** Those of RQ6, and: (1) part of the counted mistakes are not mistakes for a user ("Rename Folder" for "Rename Directory"; "MTP Device" for "MTP devices"), which makes the test stricter than practice by an unknown amount; nobody has judged
  these cases by hand. (2) Half of the screens lack the control; the share of wrong answers depends on this choice. (3) The stand-in is a neighbour in the file and the training mistakes are chosen the same way, so the verifier is trained for this kind of screen.
  (4) Some candidates belong to GNOME and share translators with the training programs. (5) The model comes from the same small encoder; a larger one was not tried.
* **Result** (`results/x9_verify.json`, run once on 2026-12-25). The criteria, code and weights were published in commit `0b4594c`; the run used that commit plus one local commit (`8d1ad86`) that only adds the list of pinned files, so its hash is
  not on GitHub. New programs, by the rule: **gnucash, kicad, geany, transmission, poedit, dia** (audacious had no usable file at the listed path in vi). Unseen terms; values per seed in %; `-` = no limit found.

  | | terms | right on present screens, `similarity` -> `verified` | gain [95 % CI] | wrong among answers (<= 5) | right on present screens (>= 60) | `reach` | H8a | H8b |
  | :-- | --: | --: | --: | --: | --: | --: | :-- | :-- |
  | vi | 3567 | 3.3 -> 13.6 % | +10.4 [9.7, 11.0] | - / 2.3 / 1.4 | - / 23.9 / 17.3 | 31.5 -> 40.8 | yes | **no** |
  | zh-CN | 4197 | 36.4 -> 47.8 % | +11.4 [10.6, 12.3] | 5.3 / 5.0 / 4.0 | 49.8 / 49.7 / 44.7 | 37.6 -> 49.4 | **no** | **no** |
  | ja | 3978 | 39.7 -> 54.7 % | +15.0 [14.0, 16.0] | 4.7 / 4.8 / 4.7 | 54.8 / 57.1 / 52.7 | 44.1 -> 55.7 | yes | **no** |
  | ko | 3981 | 28.2 -> 48.4 % | +20.3 [19.2, 21.3] | 4.0 / 4.0 / 4.2 | 48.4 / 49.8 / 47.6 | 41.2 -> 51.9 | yes | **no** |
  | fr | 3544 | 49.9 -> 59.4 % | +9.5 [8.6, 10.4] | 4.4 / 4.5 / 4.8 | 59.5 / 59.7 / 59.5 | 55.0 -> 60.7 | yes | **no** |
  | de | 4176 | 43.5 -> 53.7 % | +10.2 [9.4, 11.0] | 5.9 / 5.1 / 5.9 | 54.5 / 52.8 / 54.4 | 45.9 -> 52.0 | **no** | **no** |
  | es | 4249 | 57.5 -> 65.3 % | +7.8 [7.0, 8.6] | 6.0 / 5.6 / 5.6 | 65.8 / 65.4 / 65.3 | 54.3 -> 62.2 | **no** | **no** |
  | ru | 4287 | 30.6 -> 40.0 % | +9.4 [8.6, 10.2] | 3.0 / 3.0 / 2.7 | 40.4 / 40.7 / 39.6 | 42.7 -> 51.6 | yes | **no** |

  * **H8b is refuted in all eight languages.** The verifier is not good enough for a single answer. fr missed the 60 % by half a point at an allowed share of wrong answers; ja and ko kept within 5 % wrong with 48 to 57 % right; de, es and zh-CN
    exceeded 5 % wrong; ru reached 40 %; in vi one seed found no limit.
  * **H8a is supported in vi, ja, ko, fr and ru** and **refuted in zh-CN, de and es**, there only because at least one seed gave more than 5 % wrong answers. The gain itself is 8 to 20 points in every language, every Holm p is 0.0004, and every interval
    over the six programs lies above 0.
  * The support in vi is worth little: the rule counts a seed without a limit as "no answers", not as a failure of H8a. Vietnamese goes from 3 to 14 % right answers.
  * At equal shares of wrong answers (`reach`, uses the solutions) the verifier adds 6 to 12 points. Part of the larger gain of H8a in ko comes from limits that were stricter than necessary for `similarity`.
  * **Limits do not carry over well.** They were set so that the bound stays below 5 % on the calibration programs, yet 7 of the 23 limits of `verified` gave more than 5 % on the new ones; dia and gnucash were the hardest. This is threat 3 of RQ6, now
    observed. `similarity` had the same problem: 5 of its 22 limits, all in zh-CN and es.
  * The development numbers above and the count of 9 in 72 runs cannot be checked from the repository: the output of `x9_verify dev` was not kept. They can be produced again with the pinned files and the weights.
  * The expectation written before the run was too optimistic for H8b in ja, fr, de and es and too pessimistic for H8a in vi.
  * The verifier adds 0.02 s per instruction on 4 CPU cores (median).
* **Consequence.** By the decision rule nothing is built into the guide. The six programs are used up for this question in all eight languages.

### Follow-up to RQ8 (X11, EXPLORATORY): what should the guide do when the model is not sure?

The questions and measures were written on 2027-01-02, after the results of RQ6 to RQ8 and before the first report of `experiments/x11_unsure.py` was computed. It looks again at the six programs of RQ8, which are used up, so it can
suggest a hypothesis but confirm none. **The verdicts of RQ6 to RQ8 stay as they are.** No model was trained, and every file was one that an earlier experiment had used.

* **Question.** Finding a control is *selective prediction*: the guide may answer or stay silent. RQ8 judged one limit. Here the whole trade-off is looked at, and a third choice between the two: mark up to three places.
* **Measures** (models, screens, fitting and calibration programs of RQ8; mean of the three seeds; unseen terms).
  1. *Risk and coverage*: the share of wrong answers when only the most confident 5, 10, ... 100 % of the cases are answered, and the area under that curve; for all screens and for present screens only.
  2. *Calibration*: promised against observed share of right answers in ten bins, and the expected calibration error (ECE).
  3. *Mistakes*: the wrong ones among the most confident 20 % of the cases, sorted by how the **English** labels differ. For comparison, the same for the second label of screens that were answered right. Words are compared by a rule; nobody judged the pairs.
  4. *Offers*: up to three places are marked if they lie above a limit that keeps 90 % of those calibration targets that are among the first three. `plain` uses the similarity, as in RQ7; `verified` adds the lead and the verifier's opinion of each place.
  5. *Three ways to behave*: one answer or silence (RQ8), offers only, and one answer if sure, else an offer, else silence.
* **Result** (`results/x11_unsure.json`; values in %, model with verifier unless stated).

  | | vi | zh-CN | ja | ko | fr | de | es | ru |
  | :-- | --: | --: | --: | --: | --: | --: | --: | --: |
  | Area under the curve: similarity / verified / best possible | 28.8 / 27.4 / 22.2 | 26.5 / 25.2 / 20.8 | 25.6 / 24.1 / 20.2 | 26.9 / 25.4 / 21.2 | 23.6 / 22.7 / 19.2 | 25.5 / 24.4 / 20.3 | 22.4 / 21.5 / 18.3 | 26.2 / 25.1 / 20.8 |
  | Wrong when 30 % are answered, all screens | 10.7 | 7.0 | 5.3 | 6.7 | 4.1 | 6.5 | 4.4 | 6.8 |
  | Wrong when 50 % are answered, all screens | 27.3 | 23.7 | 22.1 | 24.6 | 20.5 | 22.8 | 17.0 | 24.3 |
  | Wrong when 50 % are answered, present screens only | 1.4 | 0.6 | 0.4 | 0.3 | 0.1 | 0.5 | 0.2 | 0.3 |
  | ECE, calibration programs / new programs | 2.6 / 2.0 | 2.0 / 2.7 | 1.8 / 1.9 | 1.7 / 2.8 | 2.1 / 2.8 | 1.9 / 3.3 | 3.1 / 2.7 | 1.5 / 2.9 |
  | Promised minus observed where 50 to 90 % were promised | 4.8 | 3.2 | 4.5 | 10.1 | 5.5 | 10.3 | 0.1 | 5.7 |
  | Confident mistakes that differ in one word (usual for a near label) | 56 (27) | 66 (28) | 59 (27) | 64 (30) | 82 (31) | 61 (28) | 56 (31) | 64 (27) |
  | Confident mistakes with an opposite word (usual) | 15 (2) | 3 (2) | 5 (2) | 10 (2) | 6 (2) | 5 (2) | 4 (2) | 11 (3) |
  | Offers, control marked: `plain` -> `verified` | 87.5 -> 87.3 | 82.4 -> 80.2 | 81.2 -> 78.2 | 81.7 -> 79.0 | 84.8 -> 85.1 | 82.7 -> 81.7 | 87.8 -> 86.8 | 81.5 -> 80.9 |
  | Offers, absent screens left empty: `plain` -> `verified` | 37.9 -> 40.2 | 63.3 -> 75.3 | 69.9 -> 83.4 | 63.7 -> 75.2 | 67.7 -> 73.1 | 65.1 -> 74.6 | 70.1 -> 79.7 | 64.7 -> 71.3 |
  | Three ways in one, present screens: right answer / offer with the control / silent | 14 / 74 / 4 | 48 / 32 / 16 | 55 / 23 / 19 | 49 / 31 / 16 | 60 / 26 / 11 | 54 / 28 / 15 | 65 / 21 / 11 | 40 / 41 / 15 |
  | Three ways in one, absent screens: wrong answer / offer / silent | 0 / 59 / 40 | 2 / 23 / 75 | 2 / 14 / 83 | 2 / 23 / 75 | 3 / 24 / 73 | 3 / 23 / 75 | 4 / 17 / 80 | 1 / 27 / 71 |

  ![Wrong answers against the share of cases answered, per language](../../assets/charts/x11-risk-coverage.svg)

* **What it suggests.**
  * **The risk comes from missing controls, not from confusion among the labels that are there.** If the control is on the screen, the more confident half of the answers is at most 1.4 % wrong. With half of the screens lacking it, 88 to 99 % of the
    confident mistakes are made on those screens. At most half of the cases can be answered right then, so the two curves differ also because the task differs.
  * **The confidence is roughly honest on average, but not at the fine scale that a 5 % limit needs.** The calibration error is 2 to 3 points. Where the model promises 50 to 90 %, it promises up to 10 points too much (ko, de). This fits the
    finding of RQ8 that 7 of 23 limits did not hold on new programs. The promise also assumes that half of the controls are missing; with another share it is wrong by an unknown amount.
  * **A confident mistake is typically a label with one other word** (56 to 82 %, about twice the usual share for a near label). *Opposite* words such as "Install" and "Uninstall", the examples quoted so far, are more frequent than usual but only 3 to 15 %
    of these mistakes. The counts are small (29 to 63 per language), and the list of opposites is ours.
  * **The verifier makes offers better in seven languages:** 5 to 14 more absent screens in 100 stay empty, for 0 to 3 fewer marked controls. In Vietnamese the gain is 2 points, and its interval over programs includes 0.
  * **Offers reach many controls that a single answer misses** (21 to 41 of 100 present screens, 74 in Vietnamese), but an offer is no promise: with half of the controls missing, only 48 to 58 % of the offers hold the control. Vietnamese would show an
    offer on 59 % of the screens that lack it.
* **Not measured:** whether a person picks the right one of two or three marks, or notices that none fits. That needs people.

## RQ10 - Are offers of up to three places usable on new programs, and does the verifier make them better?

Written on 2027-01-02 after X11, before any file of the new programs was opened. **Status: ran once on 2027-01-02. H10a and H10b are supported in seven of eight languages and refuted in Vietnamese.** The criteria were published before the download and the run.

* **Why.** X11 suggests that the verifier helps more in choosing what to offer than in giving one answer. X11 looked at used programs, so the idea needs data that did not suggest it.
* **Models, screens, scores.** Those of X9 and X11, without further training: three seeds, 30 labels, half of the screens without the control, unseen terms, at most 50 screens per program and language.
* **Marking rule.** The three most similar labels are marked if their score is at or above a limit. The limit keeps **95 %** of the targets that are among the first three on vlc, blender and gnome-control-center. X11 used 90 %. 95 % was chosen on the six programs of RQ8
  (table `limits` of X11), because with 90 % most languages mark the control on fewer than 85 % of the present screens.
* **Data.** `data/uict_natural/candidates_offers.json` lists fourteen programs in a fixed order, those outside GNOME first. The rule of RQ8 applies: `pin` keeps the first **six** with at least 155 usable labels in vi and zh-CN, records the commit, hashes and
  counts of all it opened, and scores nothing. The list was written from memory; some paths may not exist. A language with fewer than four new programs is *not judged*.
* **H10a (the verifier helps).** On absent screens `verified` leaves nothing marked more often than `plain` (means of three seeds). *Refuted* for a language if the Holm-adjusted p (over the judged languages) >= 0.05, **or** the 95 % CI includes 0, **or** the gain is
  < 5 points, **or** the 95 % CI of the difference in marked controls on present screens reaches -5 points. Unit and tests as in H6a. If the interval over programs includes 0, nothing is claimed for other programs.
* **H10b (usable offers).** The bounds of H7b, not changed: with `verified`, for **each** seed, the control is marked on at least 85 % of the present screens, at most 2.0 places are marked on them on average, **and** at least 40 % of the absent screens stay empty.
* **Expectation, written before the test.** On the used programs the gain in empty screens at this limit was 10 to 15 points in zh-CN, ja and ko, 8 in es, 6 in fr, 4 in de and ru, and below 0 in vi. H10a is expected to hold in zh-CN, ja, ko and es, to be
  open in fr, and to fail in de, ru and vi. H10b held there in every language but vi, in zh-CN, ja and ko by about 1 point or less, so some of these three may well fail. **Vietnamese is expected to fail both**: about 78 % of its absent screens got a mark.
* **Decision rule.** Offers from the model are considered for the guide only in languages in which H10b holds, off by default, marked as suggestions with a visible "none of these", and only after people have tried them. The verifier is added only where H10a holds too.
* **Secondary:** the same numbers for `plain` with the bounds of H10b.
* **Threats.** Those of RQ6 and RQ8. Most candidates are GTK programs, and some share translators with the training programs. Whether people choose well among the marks is not tested.
* **Result** (`results/x12_offers.json`, run once on 2027-01-02). The criteria and code were published in commit `552541f`; the run used that commit plus one local commit (`2f0fdaa`) that only adds the list of pinned files, so its hash is not on
  GitHub. New programs, by the rule: **gramps, hexchat, thunar, caja, deluge, mousepad** (remmina and pcmanfm had too few labels in vi). Unseen terms; values per seed in %. ja is judged on five programs, because hexchat has no ja file at the listed path.

  | | terms | control marked, `plain` -> `verified` | absent screens empty, `plain` -> `verified` | gain in empty screens [95 % CI] | marked (>= 85) | marks (<= 2.0) | empty (>= 40) | H10a | H10b |
  | :-- | --: | --: | --: | --: | --: | --: | --: | :-- | :-- |
  | vi | 2178 | 89.2 -> 88.6 % | 24.2 -> 23.6 % | -0.6 [-1.8, 0.5] | 88.6 / 88.1 / 88.7 | 1.43 / 1.43 / 1.40 | 25.4 / 22.7 / 22.8 | **no** | **no** |
  | zh-CN | 2599 | 90.7 -> 89.6 % | 44.4 -> 58.2 % | +13.9 [12.3, 15.5] | 89.0 / 89.4 / 88.7 | 1.13 / 1.14 / 1.14 | 56.0 / 55.0 / 56.8 | yes | yes |
  | ja | 2058 | 94.3 -> 94.3 % | 45.7 -> 63.8 % | +18.2 [16.4, 20.1] | 94.7 / 94.4 / 94.1 | 1.14 / 1.12 / 1.12 | 62.5 / 65.1 / 64.3 | yes | yes |
  | ko | 1241 | 85.6 -> 85.1 % | 48.2 -> 55.0 % | +6.7 [4.6, 8.9] | 85.9 / 85.5 / 85.7 | 1.12 / 1.14 / 1.11 | 51.1 / 53.3 / 49.2 | yes | yes |
  | fr | 2477 | 94.0 -> 94.1 % | 46.5 -> 53.6 % | +7.2 [5.8, 8.6] | 94.2 / 94.2 / 94.6 | 1.14 / 1.13 / 1.14 | 53.1 / 53.9 / 50.3 | yes | yes |
  | de | 2466 | 93.8 -> 93.7 % | 44.1 -> 50.2 % | +6.0 [4.5, 7.6] | 93.6 / 94.1 / 93.9 | 1.13 / 1.14 / 1.12 | 50.2 / 48.7 / 50.0 | yes | yes |
  | es | 2372 | 93.4 -> 92.5 % | 50.8 -> 62.1 % | +11.3 [9.7, 12.9] | 92.8 / 92.5 / 92.9 | 1.08 / 1.07 / 1.08 | 60.5 / 63.6 / 61.5 | yes | yes |
  | ru | 2515 | 90.5 -> 90.6 % | 43.9 -> 49.6 % | +5.7 [4.3, 7.1] | 91.3 / 91.0 / 91.3 | 1.20 / 1.16 / 1.19 | 46.5 / 49.5 / 47.1 | yes | yes |

  * **H10a is supported in seven of eight languages and refuted in vi**, where the verifier changed nothing that could be shown (p = 0.30). Every interval over programs lies above 0, except in vi. In ru, de and ko the gain is small (5.7 to 6.7 points), and its
    95 % interval reaches below the 5 points asked of the estimate.
  * **H10b is supported in the same seven languages and refuted in vi**: 23 to 25 % of the absent screens stay empty there, where 40 % are needed. ko holds by half a point for the marked controls, so another set of programs could turn it.
  * **The expectation was wrong in three places, each time too low:** H10a holds in de and ru, where it was expected to fail, and in fr, where it was open. vi failed both, as expected.
  * *Secondary:* `plain` meets the three bounds of H10b in the same seven languages, often narrowly for the empty screens (lowest seed 40.9 % in ru, 41.1 % in zh-CN, 41.3 % in de). The verifier is therefore an improvement of the offers, not what makes them usable.
  * *Computed after the result, so a description only:* half of the screens here lack the control, and then a screen with marks holds the control among them in 60 to 71 % of the cases in the seven languages and in 51 % in vi. Most marked screens carry one mark (78 to 88 %; vi 66 %).
  * **What it does not show.** 35 to 54 % of the screens without the control still get a mark in the seven languages. Whether people then see that none fits is not measured, and the screens are lists of strings. The bound of 40 % is a judgement from RQ7, not a proof of usefulness.
  * The scores depend very slightly on how labels are batched: on the calibration programs, scored again here, 0.1 % of the proposed labels differ from those of X11.
* **Consequence of the decision rule.** Offers with the verifier may be considered for the guide in zh-CN, ja, ko, fr, de, es and ru, off by default and with a visible "none of these", after people have tried them. In Vietnamese they are not considered. Nothing has been built.
  The six programs are used up for confirmation in all eight languages.

## RQ11 - Do the application name and a saved term help a language model on ambiguous labels?

Written on 2027-01-02, before the model was downloaded and before any label was sent to it. **Status: ran once on 2027-01-02, after this text was on GitHub (commit `87a4181`). H11a and H11b are refuted.**

* **Why.** RQ1b to RQ1d asked whether the *domain* picks the right one of several human translations. It did not, and those verdicts stand. They left two things open: what a language model does with the application name, and what a term
  is worth that the user saved in the same program. This is a new question about these two. It does not repeat or replace RQ1.
* **The circle to avoid.** If the saved term is also the tested label, the glossary holds the answer and wins by construction (RQ1, threat 7). Here a saved term is tested only on **other, longer labels** of the same program that contain it
  (saved: "Layer"; tested: "New Layer"), and the answer is the whole translation that the program's translators wrote for that label. Whether the output merely contains the saved word is not counted as success, because the prompt orders that.
* **Data.** The human translations of RQ1b to RQ1d (17 programs, vi and zh-CN), at the pinned commits. No UICT item is used: all of them are `draft_ai`. The terms are those of RQ1d, `marked` or `divergent`, which are chosen from the other languages
  and never from the target, and only if the programs translate them in at least two ways (`contested`). **Disclosure:** these files were used before, but never to score a translation engine.
* **Left out:** terms that the prompt of the application explains itself ("Branch"). They would be answered by the prompt and not by the context.
* **Engine.** Gemma 4 E4B (Q4_0, Apache-2.0, revision and SHA-256 in `experiments/configs/x13_engine_context.json`) on a CPU, temperature 0, one label per request, with the unchanged prompt and parser of `core/engines/llm.py`. An answer
  that the parser refuses counts as wrong; an outage stops the run.
* **Part A, the term alone.** At most 3 programs per term and language. Arms: `plain` (no application), `domain` (only the domain), `app` (name and domain, as the application sends them), `wrong` (name and domain of a program of another domain), `mt`
  (Opus-MT, the model family of the offline engine).
* **Part B, longer labels.** Labels of 2 to 5 words; at most 2 programs per term and language and 2 labels per program. Arms: `app` (no entry), `saved` (the term as this program translates it), `other` (the term as a program of another domain
  translates it, with no answer in common), `mt`. Labels in which the translators did *not* use the saved word stay in: there the entry can do harm.
* **Score.** Exact match after the normalisation of RQ1b, 1 / (number of answers of the program) as in RQ1d. Correct synonyms count as wrong in every arm, so the rates are no measure of quality; only differences between arms are read.
* **H11a.** `app` beats `plain` in part A. **H11b.** `saved` beats `app` in part B. Both languages pooled; unit: the English term; bootstrap over terms, sign-flip permutation test, Holm over the two.
* **Refuted** if the Holm-adjusted p >= 0.05, **or** the 95 % CI includes 0, **or** the gain is < 5 points, **or** the gain is not positive in both languages, **or** the CI of the control (`app` minus `wrong`; `saved` minus `other`) is not above 0. Fewer than 30
  terms: "too few terms". If the interval over programs includes 0, nothing is claimed for other programs.
* **Expectation, written before the run.** H11a: a small gain, probably below 5 points, because in RQ1b and RQ1d the right domain beat a wrong one by only 4 to 6 points. H11b: supported, because the entry and the answer come from the same
  translators; the size is what is unknown.
* **Secondary, fixed in advance, no correction:** `domain` and `wrong` minus `plain`; `app` minus `mt`; `other` minus `app`; `saved` minus `mt`; each language; similarity (rapidfuzz ratio) instead of exact match; part B split by whether the translators used the
  saved word; unusable answers per arm.
* **Order of the run.** `count` gives the number of cases. `dev` sends at most 40 German cases to check the set-up and prints no score. Then `test` runs once. Nothing in the prompt is tuned.
* **Threats.** (1) The model may have seen these public translations in training, and the name of a program could recall them; `domain` is less exposed to this, so a gain of `app` without one of `domain` may be memory. (2) H11b shows that a saved term carries over to
  new labels, not that users save good terms. (3) `mt` is another and smaller model: its difference to the language model says nothing about context. Google and paid models are NOT RUN. (4) One small model; larger ones may differ.
  (5) The domains were assigned by an AI tool; for media and system programs the application sends no domain. (6) With 100 to 200 terms the interval may be about 4 points wide on each side, so "no gain shown" would not mean "no effect".

### Result of RQ11 (2027-01-02, run once): H11a and H11b are REFUTED, no gain shown

`python -m experiments.x13_engine_context test`, commit `87a4181`, seed 1234; tables in `results/x13_engine_context*`. Both languages pooled; gains in points with the 95 % CI over terms.

| | Terms / labels | Rates | Difference | Holm p |
| :-- | --: | --: | --: | --: |
| **H11a: application name, `app` minus `plain`** | 332 / 1315 | 31.9 % / 30.3 % | **+1.5** [-0.1, 3.2] | 0.14 |
| Control: `app` minus `wrong` | 332 / 1315 | 31.9 % / 29.9 % | +2.0 [0.5, 3.5] | - |
| **H11b: saved term, `saved` minus `app`** | 154 / 791 | 20.0 % / 20.3 % | **-0.3** [-3.6, 3.1] | 0.85 |
| Control: `saved` minus `other` | 154 / 791 | 20.0 % / 9.3 % | +10.7 [6.7, 14.6] | - |
| Secondary: `saved` minus `app`, translators used the saved word | 135 / 418 | 32.1 % / 20.0 % | +12.1 [7.4, 17.2] | - |
| Secondary: `saved` minus `app`, translators used another word | 129 / 373 | 4.4 % / 19.1 % | -14.7 [-19.5, -10.3] | - |

* **The 5 points lie outside both primary intervals.** On this data and with this model the lack of a gain is not only a lack of precision.
* **H11b was expected to be supported, and this was wrong.** In 373 of the 791 longer labels the program's own translators did not use the saved word. In some the English word has another meaning ("Power": an exponent, energy), in others they only worded it differently ("Edges"); how many of each was not counted. The prompt
  calls saved terms mandatory, so the model follows them there too. What the entry wins where it fits, it loses where it does not. The split uses the human answer, which nobody has in real use: it explains the result and is no way to choose.
* An entry from a program of another domain does clear harm: `other` minus `app` is -11.0 [-13.8, -8.1].
* **Application name:** small at best. `domain` alone changes nothing (0.0 [-0.8, 0.8]), so the hint above zero in zh-CN (+2.8 [0.6, 5.1], uncorrected; vi +0.2 [-1.2, 1.7]) comes with the name and may be memory (threat 1). A wrong name does no measurable harm (-0.5 [-1.5, 0.6]).
* The language model matches the translators more often than Opus-MT (+16.5 [13.8, 19.2] on the terms, `app` minus `mt`). It is another and larger model; this says nothing about context.
* With similarity instead of exact match: +1.7 [0.2, 3.0] for the name and +0.5 [-1.4, 2.4] for the saved term. Five answers could not be used (3 `saved`, 2 `other`) and count as wrong.
* **What this does not say.** The terms were chosen because they are ambiguous, which is the hardest case for a fixed entry; names and unambiguous terms were not tested. A label that *is* the saved entry is answered by the glossary without a model, and that is not in question
  here. Exact match hides correct synonyms. Google, paid and larger models: NOT RUN.
* **About the run.** To save time the 6397 requests were sent by two processes, one half of the terms each, through the same functions, and `test` then read all answers from the cache; therefore the token counters in the result file are 0. On 25 German requests the answers were
  identical with one server and with two. No score was computed before all answers were there.

## RQ9 - Can film subtitles be read on a moving background?

X4 (RQ4) showed that Watch mode almost never reads text over a moving picture: 1.9 % of the captions. Its primary measure counted captions that were *looked at*. This question makes correct reading the primary measure.

* **Idea under test (`core/subtitles.py`).** A subtitle stands still while the film behind it moves. The darkest value of each pixel over the last grabs keeps light text and lets the moving background fall away; what stays light and
  thin is text. The same picture of the letters tells when the subtitle changes, so the film itself no longer triggers readings.
* **Hypothesis H9.** On every kind of stream below, `subtitles` reads at least 80 % of the captions exactly, reads at least 20 points more than `gate` (the Watch mode of 4.3.1), and sends at most 1.5 texts for each caption.
* **Design (X10, `experiments/x10_subtitles.py`).** SYNTHETIC streams of 30 s, 900 x 130 px, 4 grabs per second, JPEG-compressed. Captions of one or two lines last 1.25 to 5 s, with gaps of 0 to 1 s. Size (24 to 40 px), font, colour (white, yellow) and
  edge (outline, shadow, half-transparent box) are drawn at random for each stream. Backgrounds: `still` (a scene that does not move), `pan` (slow camera), `action` (fast movement and cuts), `bright` (a light scene with a slow camera), `noise` (the generator of
  X4's `video`). Scenes are coloured 1/f noise with light spots, a common stand-in for natural pictures.
* **Time.** Unlike X4, each reading blocks the next two grabs (0.5 s), for both policies.
* **Measures.** Primary: share of captions whose text was read exactly (`core.watch.text_key`) in at least one grab. Secondary: texts sent per caption, readings per minute, delay until the right text, texts sent while no caption is shown.
* **Seeds.** 1-4 are for development. 201-212 are the test streams (12 per kind), run once after the constants are fixed. They use other sentences and one font that development did not use.
* **Verdict.** *Supported* only if, for **every** kind, the lower end of the 95 % bootstrap CI (over streams) is at least 80 % for the share read and at least +20 points for the difference to `gate`, and the mean number of texts per caption is at most 1.5.
  Otherwise *not supported*, and the kinds and limits that failed are named.
* **Limits.** As in RQ4, the author of the method also wrote the streams. Light text with a dark edge is assumed; dark or coloured subtitles, karaoke effects and hand-drawn signs are outside the method. Translation is not tested. Nothing here is a real film.
* **About the commits.** `b863ab3` and `35f315e`, named here and in the result files, are commits of a working branch. Its steps entered this repository as one commit, so the history here does not prove that the
  hypothesis came before the runs; only the dated entries in the Amendments table say so.
* **Result (test seeds, one run, 2027-01-01, commit `b863ab3`): H9 is not supported.** The gain and the texts per caption pass for every kind; the share read exactly passes only for `pan`.

  | Kind | Read, Watch mode of 4.3.1 | Read, `subtitles` [95 % CI] (limit: lower end >= 80 %) | Gain, lower end (>= 20) | Texts per caption (<= 1.5) |
  | :-- | --: | --: | --: | --: |
  | `still` | 0 % | 91.0 % [**75.5**, 100] | 75.5 | 1.0 |
  | `pan` | 0 % | 97.0 % [90.9, 100] | 90.9 | 1.0 |
  | `action` | 0 % | 91.7 % [**75.9**, 100] | 75.9 | 1.0 |
  | `bright` | 0 % | 81.7 % [**65.6**, 94.0] | 65.6 | 1.0 |
  | `noise` | 3.8 % | 90.7 % [**73.2**, 100] | 69.5 | 1.0 |

  * **Cause, looked at after the run.** In four of the 60 streams almost nothing was read (0 to 12 %), all with letters of 24 to 27 px: "They w never be eve us". A rule in `core/subtitles.py` dropped every letter that is one pixel wide after
    thresholding, which an *i*, *l* or *I* is at that size. The development streams did not show it. The other errors are single letters where a light scene touches the dark edge.
* **Second run, fixed before it is made.** The rule is removed; nothing else in the method changes. The seeds 201-212 suggested this, so they are development data now. Seeds 301-312 are new; streams, limits and verdict are those above.
  The result stands beside the first one and does not replace it.
* **Result of the second run (new seeds, one run, 2027-01-01, commit `35f315e`): every limit is met for every kind.**

  | Kind | Read, Watch mode of 4.3.1 | Read, `subtitles` [95 % CI] | Gain, lower end | Texts per caption |
  | :-- | --: | --: | --: | --: |
  | `still` | 0 % | 96.8 % [91.8, 100] | 91.8 | 1.0 |
  | `pan` | 0 % | 96.1 % [91.5, 100] | 91.5 | 1.0 |
  | `action` | 0 % | 99.1 % [97.2, 100] | 97.2 | 1.0 |
  | `bright` | 0 % | 93.5 % [86.1, 100] | 86.1 | 1.0 |
  | `noise` | 7.2 % | 100 % | 86.7 | 1.0 |

* **What this does and does not show.** The method works on pictures that fit its assumptions, after one repair that the first run suggested. The median delay until the right text is 0.5 s, without the time of reading and translating. Nothing was measured on
  a real film. That check, with subtitles counted by hand, is in `docs/MANUAL_QA.md` and NOT RUN.

## Amendments

| Date | Change | Reason |
| :-- | :-- | :-- |
| 2026-12-10 (4.0.1) | RQ1 design: primary inference is now a cluster bootstrap CI plus an exact term-level sign test (Holm over all comparisons); item-level McNemar / bootstrap / Wilson kept as SECONDARY; seen / unseen subsets, a labelled headline and threats to validity added; dataset grown from 167 to 375 draft items (65 to 168 terms) | UICT items are clustered by term and the shipped glossaries share an author with the items. Made BEFORE any reportable run: every item is still `draft_ai`, so no result was seen that could have motivated it. |
| 2026-12-24 (after 4.0.2) | RQ2: a fourth stream, `adversarial`, is added to X2 (vi / fr / ru / ja / ko): numbers glued to CJK text, number agreement outside Russian, wording that changes at 0 or 1, Korean particles, and one family (`http_error`) whose wording depends on arbitrary values. Fixed before the run: H2 and its refutation criteria still apply to `static` / `templated` / `mixed` only; on `adversarial` every family except `http_error` must show 0 wrong reuses, and `http_error` is reported as a limit that is not solved. | The old stream could not expose the defects listed under RQ2. The cases were chosen together with the fix, so this is a regression check and not independent evidence of safety. |
| 2026-12-24 (after 4.0.2) | RQ1b / H1b added with experiment X1 v2 on human translations of open-source programs; X1 v1 stays as a mechanism check only. | The X1 oracle comparison is close to true by construction (RQ1, threat 7). Written after the pilot count and before X1 v2 existed. |
| 2026-12-24, second entry (before X1 v2 was run on real data) | RQ1b: the primary p-value is the sign-flip permutation test instead of the exact sign test; the sign test stays in every table. | On invented data with a planted gain of 13 points the sign test gave p = 0.12: it ignores the size of the differences, while the hypothesis is about the mean. No X1 v2 result on real data had been seen. |
| 2026-12-24, third entry (after the RQ1b result) | RQ1c / H1c added: a soft domain weight, tuned on vi / zh-CN, tested once on six languages not yet downloaded. | Suggested by the RQ1b result, so it needs data that did not suggest it. |
| 2026-12-24, fourth entry (**after** the RQ1b result; before any test language of RQ1c was downloaded) | **Correction of an error in X1 v2.** `contested` is now decided per term, not per case, in RQ1b and RQ1c. RQ1b was run again and its first numbers are withdrawn; the RQ1c weight is tuned again; a shuffle check is added to RQ1c. | The first tuning gave an impossible result: using the domain only to break ties was worse than a random pick. On shuffled answers, where the domain cannot matter, that arm showed -2.3 (vi) and -2.9 (zh-CN) points instead of 0, and 0.0 after the change. The old rule was biased against context. |
| 2026-12-24, fifth entry (after RQ1c, before X1 v4 was coded or its term sets counted) | RQ1d / H1d added: the same comparison on terms whose meanings differ, chosen from the languages other than the target. | RQ1b and RQ1c could not separate style from meaning. The languages were already seen, which is disclosed in RQ1d. |
| 2026-12-24, sixth entry (before any screenshot was captured) | RQ3 / H3 and the X3 protocol: test share 30 % to 50 %; 24 images in each of dark mode and small font (108 in total as before); CER is primary and both categories must pass, WER is secondary; the CI resamples applications instead of images; at most 3 images per application in a primary category; "small font" means capital letters at most 9 px high in the PNG; "not shown" is separated from "refuted". | With 12 images per category and 30 % test, a category had 3.6 test images on average. The old rule did not say which CI decides, treated screenshots of one application as independent, and did not say what the 11 px referred to. No screenshot or X3 result existed. |
| 2026-12-24, seventh entry (before X4 was coded or run) | RQ4 / H4: hypothesis, streams, measures, seeds and verdict written down. | Watch mode is now being built, so RQ4 becomes testable. The earlier text named the gates and "recall" but gave no thresholds. |
| 2026-12-24, eighth entry (after the X4 development seeds, before any test seed was run) | RQ4: the longest wait of the gate is 0.75 s instead of 1 s. | On the development streams a moving picture was read every 1.25 s, so captions of 1 s were missed (`video`: -2.1 points of recall). Now it is read once per second, which is also the shortest caption the streams contain. |
| 2026-12-24, ninth entry (before X7 was coded or any pair was built) | RQ6 / H6a / H6b added: finding the control named in an English instruction on a screen in another language, and refusing when it is not there. | The owner chose on-screen guidance as the next direction. |
| 2026-12-24, tenth entry (after the labels per program were counted, before any arm was scored or a model trained) | The experiment is now called X7: the first text said X5, a name already taken by the Windows profile. RQ6: details that the first text left open (labels, development program, encoder, translation model, refusal score, search for the limit). Two changes make the test harder: the extra baselines (`translate_embed`, a second translation model), and H6b judged on unseen terms with every seed. | A strong and obvious baseline was missing. Taking the lowest limit that passes among many would pick a lucky one; stopping at the first failure avoids that. |
| 2026-12-24, eleventh entry (after the development program was scored; no calibration or test program had been scored) | RQ6: learning rate, epochs and the three trained models are frozen in `experiments/configs/x7_guide.json`. Hypotheses, margins and refutation criteria are unchanged. The code of the test run was checked from end to end on training programs only. | RQ6 asks for the settings to be fixed before the test. The gain over the best baseline on the development program was about 12 points (vi) and 6 points (zh-CN), so the 5-point margin may well refute H6a for Chinese; it stays. |
| 2026-12-24, twelfth entry (**after** the RQ6 result) | RQ6: result added; an exploratory look at the wrong answers (`experiments/x7_errors.py`) added and labelled as such. Hypotheses, margins and criteria are unchanged. | The analysis was suggested by the refuted H6b. The four test programs are used up in vi and zh-CN: they cannot confirm an improvement that this result suggested. |
| 2026-12-24, thirteenth entry (after the RQ6 result, before X8 was run on any program) | RQ7 / H7a / H7b added: marking up to three places, to be tested in six languages that X7 did not score. | Suggested by the refuted H6b and an exploratory number, so it needs data that did not suggest it. |
| 2026-12-25, fourteenth entry (**after** the RQ7 result) | RQ7: result added. Hypotheses, bounds and the decision rule are unchanged, although ko and de missed one bound by about 1 point or less. | The run of X8 from commit `071576a`. The four test programs are now used up in all eight languages. |
| 2026-12-25, fifteenth entry (after the RQ7 result, before any new program was downloaded) | RQ8 / H8a / H8b added: refusing with a verifier that reads both labels together, to be tested on programs that no experiment has used. | Suggested by the refuted H6b and by a look at the wrong answers on the development and calibration programs, so it needs data that did not suggest it. |
| 2026-12-25, sixteenth entry (**after** the RQ8 result) | RQ8: result added. Hypotheses, bounds and the decision rule are unchanged, although fr missed one bound by half a point. | The run of X9. The six new programs are now used up. |
| 2026-12-25, seventeenth entry (review of all numbers against `results/`) | No hypothesis, criterion or verdict is changed. One value corrected: `soft` minus `soft_wrong` in RQ1c is +0.5, not +0.6. Added from the existing result files: program-level intervals and sign tests (RQ1b, RQ1d), refusing by the baselines (RQ6), limits of `similarity` (RQ8). RQ2 has a result section; X2 was run again because the tracked files predated the `adversarial` stream. X4 was run again from a clean commit, with identical values. | The results that were left out are mostly unfavourable to the tested idea, so they must be visible next to the others. |
| 2026-12-25, eighteenth entry (before any participant, pilot included) | RQ5: H5 split into H5a (time to a correct answer), H5b (correctness) and H5c (SUS), with margins, three possible verdicts, a sample size, a stopping rule, exclusions, and rules for a sample of relatives and their friends. 12 cards instead of 9; "Problems" is dropped because it is in the bundled database. The verdict is computed by code. | The old rule refuted H5 only if the time showed no gain **and** correctness did not rise at all. In a simulation with 12 people it let a useless tool pass in 45 % of the studies and a fast but misleading one in 86 %. It also counted a fast wrong answer as a gain in time. No data had been seen. |
| 2026-12-25, nineteenth entry (before any participant) | RQ5: the source of the value 68 is named. The report text for every possible verdict is written down. No hypothesis, margin or criterion is changed. | The value was marked for checking. Text written before the data cannot be coloured by them. |
| 2026-12-29, twentieth entry (before any participant) | The paper moved from a Markdown template to `paper/paper.tex`, with the sentences for every verdict of RQ5 word for word. No hypothesis, margin or criterion is changed. | The owner edits and compiles the paper in LaTeX. |
| 2026-12-29, twenty-first entry (before any participant) | The paper has the title "Context-Aware Screen Translation of User-Interface Text" and a section with the numbers of the synthetic checks (RQ2, RQ4, drawn pictures), marked SYNTHETIC. No hypothesis, margin, criterion or verdict is changed, and the sentences for RQ5 are untouched. | The owner wants the system and its checks described as fully as in version 2.0. X2 and the drawn-picture benchmark were run again with 4.3.1 (commit `2855522`): every count and error rate is identical, only times differ. |
| 2027-01-01, entry for version 4.3.2 (before any participant, pilot included) | RQ5: the sessions use version 4.3.2 instead of 4.3.1, and the profile of the sessions switches MyMemory on behind Google. The consent form names both services. No hypothesis, margin or criterion is changed. | Google refused requests from the owner's computer on several days. With Google alone, that would have measured an outage and not the tool. Two services may translate the same label differently; the session notes say when MyMemory answered. |
| 2027-01-01, twenty-second entry (before X10 was coded or run) | RQ9 / H9 added: reading subtitles on a moving background, with correct reading as the primary measure. | The owner wants to follow film subtitles. X4 showed that the present Watch mode cannot, and that its primary measure hid this. The paper is not changed. |
| 2027-01-01, twenty-third entry (after the X10 development seeds, before any test seed was run) | RQ9: the constants of `core/subtitles.py` are fixed. Hypothesis, streams, measures and limits are unchanged. | On the development streams (4 per kind) the share read is at least 94 % for every kind; the Watch mode of 4.3.1 read none, and 11 % on `noise`. Ten settings of six constants were compared; most work went into the rules themselves, with the same streams in view, so these numbers are optimistic. |
| 2027-01-01, twenty-fourth entry (**after** the RQ9 result, before the second run) | RQ9: result added, H9 is not supported. A second run on new seeds is announced, after the removal of one rule. Limits and verdict are unchanged. | The first run showed that the rule deletes thin letters in small type. A repair that the test data suggested needs new data. |
| 2027-01-01, twenty-fifth entry (**after** the second run of RQ9) | RQ9: result of the second run added beside the first. No limit or verdict rule is changed. | The run of X10 from commit `35f315e`. Seeds 201-212 and 301-312 are used up. |
| 2027-01-01, twenty-sixth entry (before any participant, pilot included) | `paper/paper.tex` is deleted; the two-column `paper/technical-report.tex` is the only paper. The sentences for every verdict of RQ5 moved into it word for word, with the criteria, the checks and the limits of the study. It also reports both runs of X10, marked SYNTHETIC. No hypothesis, margin, criterion or verdict is changed. | The owner wants one short paper. The deleted file remains in the history (last in commit `7231361`), so the sentences can be compared. |
| 2027-01-02, entry for RQ3 (no screenshot annotated, no X3 result; two trial pictures of 2026-12-24 lie in the ignored folder, no engine was run on them for this change) | RQ3: the planned set is 60 images instead of 108: 20 from 10 applications (2 each) in each primary category instead of 24 from 8, and 4 each in five descriptive categories; `game_hud` and `cjk` are no longer planned. RQ3b (Windows OCR and ONNX against the adaptive pipeline) and RQ3c (time on real screens) are added with their rules. H3, its measure and its verdict are unchanged. | The owner runs the user study in the same weeks. Applications are the unit of the analysis, so more applications with fewer images each cost less and lose little: the chance that both categories reach 5 applications in the test split is 96 %, against 98 % before. The app has three OCR engines and no rule said how to compare them. |
| 2027-01-02, entry for X11 (**after** the results of RQ6 to RQ8) | An exploratory look at the six programs of RQ8 added (`experiments/x11_unsure.py`), labelled as such. Its measures were fixed before its first report; the table `limits` was added after it, to choose the limit of RQ10. No hypothesis, limit or verdict of RQ6 to RQ8 is changed. | The owner asked what the guide should do when the model is not sure. |
| 2027-01-02, entry for RQ10 (after X11, before any new program was opened) | RQ10 / H10a / H10b added: offers of up to three places with the verifier, on programs that no experiment has used. | Suggested by X11, so it needs data that did not suggest it. |
| 2027-01-02, entry for the result of RQ10 (**after** the run) | RQ10: result added. Hypotheses, bounds and the decision rule are unchanged, although the written expectation was wrong in three languages. | The run of X12 from commit `2f0fdaa`. The six new programs are now used up in all eight languages. |
| 2027-01-02, entry for RQ11 (before the model was downloaded or any answer was seen) | RQ11 / H11a / H11b added (X13, `experiments/x13_engine_context.py`): the application name and a saved term as input of a language model. RQ1 to RQ1d and their verdicts are unchanged. | RQ1b and RQ1d named the two open points: a term that the user saved for one program, and baselines with MT and a language model. |
| 2027-01-02, entry for the result of RQ11 (**after** the run) | RQ11: result added. Hypotheses, limits and arms are unchanged, although the written expectation for H11b was wrong. | The run of X13 from commit `87a4181`. These terms are now used up for questions about this prompt. |

## What the paper needs (decided on 2026-12-25)

* The final paper needs the result of RQ5. It does not need RQ3: the owner postponed the real-screen test, so the paper states it as a limit and draws no conclusion about recognition on real screens. `build_report.py --final` follows this rule.
* The sentences for every verdict of RQ5 stand in `paper/technical-report.tex` (section 4.3) and are chosen by the values that `build_report.py --study` writes. They must be committed before the first main session and not be reworded after it.
* Facts about the sessions that no data file holds (dates, version, pilot, exclusions, kappa, ethics) go into the file `study_record.json` beside the analysis, which the build checks.

## Reproduction

On 2026-12-24 RQ1b, RQ1c and RQ1d were run again with the same seeds from the clean commit `654555f`, because the first runs had used code that was not committed yet. The 133 translation files
were downloaded afresh and matched their pinned hashes. All values and verdicts are identical to the first runs. This shows that the numbers can be reproduced; it is not new evidence for or
against a hypothesis, because data, code and seeds are the same.

## References

The sources of the paper are in `references.json`, with what was opened to check each one on 2026-12-25 (`text`, `abstract` or only the bibliographic `record`). Others used in this file:

* McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages.
  *Psychometrika* 12(2), 153-157.
* Gebru, T. et al. (2021). Datasheets for datasets. *Communications of the ACM* 64(12), 86-92 (arXiv:1803.09010).
* Smith, R. (2007). An overview of the Tesseract OCR engine. *Proc. ICDAR 2007*.
