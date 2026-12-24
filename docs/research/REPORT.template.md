# Contextual UI Screen Translator: application context for ambiguous UI terms - technical report (template)

> Template: every double-brace placeholder is filled by `python scripts/build_report.py` from `results/` and `study/results/`. The build
> fails while a result is missing, stale, draft or synthetic. Text without placeholders is the author's to review and edit.
> Target length 6-8 pages. **No section may state a result that is not produced by the build.**

## Abstract
*(write last; 150-200 words: problem, method, what was measured on how many items, the main numbers below, the main limitation.)*
On {{x1.n_items}} UICT items ({{x1.n_terms}} distinct terms; items of one term are not independent, so every interval and test
resamples terms) a *mechanism test* with an oracle glossary, restricted to the {{x1.n_unseen_terms}} terms that are not in the shipped
glossaries, reached {{x1.oracle_ambiguous_unseen_acc_none_vi}} (no context) versus {{x1.oracle_ambiguous_unseen_acc_full_vi}} (full context)
on the Vietnamese ambiguity subset ({{x1.oracle_ambiguous_unseen_n_terms_vi}} terms; Holm-adjusted term-level sign test p = {{x1.oracle_ambiguous_unseen_holm_p_vi}}).

## 1 Introduction
Text on screen is short and lacks context; examples: "Branch", "Layer", "Frame". Contributions are limited to three mechanisms
(application-context glossary lookup, learned placeholder translation memory, adaptive OCR for UI text) and their measured
effects. No claim of novelty or superiority over general engines is made. *(author to write the motivation in own words.)*

## 2 Related work
*(cite only sources verified by the author: Tesseract - Smith 2007; translation memory and context-aware MT literature to be
found and verified; SM-2 as implemented for the Study window - Wozniak [verify]; dataset documentation - Gebru et al. 2021.)*

## 3 System design
Foreground process / title / host -> domain (`core/context_detector.py`, `core/web_context.py`); glossary lookup with
+10 / -10 context adjustment and a digit guard (`core/glossary.py`); engine chain with circuit breaker; translation memory
(`core/tm.py`, `core/placeholders.py`); OCR pipeline (`core/ocr_engine.py`).

## 4 Evaluation
### 4.1 RQ1 - context and terminology (X1)
Shipped glossary coverage of the UICT items: {{x1.coverage_shipped_db_vi}} (database only), {{x1.coverage_shipped_db_packs_vi}}
(database + starter packs). **Seen / unseen.** The items and the shipped glossaries were drafted by the same assistant, so terms that
appear in both ("seen") are contaminated. On the {{x1.n_unseen_items}} items whose term is *not* in a shipped glossary the shipped
packs answer only {{x1.shipped_packs_unseen_coverage_vi}} of the Vietnamese lookups (fuzzy matches): no oracle-free context effect can be
measured there. The gain from context with the shipped packs on *seen* terms is {{x1.shipped_packs_seen_diff_vi}}: **coverage-dependent
and contaminated, not a generalisable accuracy.** The oracle knowledge base has perfect coverage by construction and measures sense
selection only. Inference unit: the term (cluster bootstrap, exact term-level sign test); item-level tests are secondary.

### 4.2 RQ2 - translation memory (X2)
On the synthetic templated stream (Vietnamese) the memory removed {{x2.templated_reduction_vs_cache_vi}} of the engine calls
that the plain cache made; agreement with always-call output {{x2.templated_agreement_vi}}; wrong-reuse rate
{{x2.templated_wrong_reuse_rate_vi}}. The engine is a deterministic fake with rules written by the author.

### 4.3 RQ3 OCR, RQ4 Watch gating
RQ3 was not evaluated. RQ4 was run on synthetic streams only, which checks the mechanism and is not evidence about real screens (`docs/research/QUESTIONS.md`, RQ4).

### 4.4 RQ5 user study
{{study.n_participants}} participants; mean SUS {{study.sus_mean}}. *(add task-time and success statistics from `study_analysis.json`.)*

## 5 Threats to validity
Internal: draft gold reviewed by few people; tuning on a synthetic seed. External: two target languages, six domains, small
glossary. Construct: exact match is a strict proxy of translation quality; the oracle KB is not realistic coverage.

## 6 Limitations and ethics
Windows features unverified; Google default engine is unofficial; participant privacy per `study/PROTOCOL.md`; AI assistance
disclosed in `docs/AI_ASSISTANCE.md`.

## 7 Conclusion
*(only what the numbers support.)*

## Reproducibility checklist
Commit hash and environment are in each result file's `meta`; commands: `python -m experiments.run_all --seed 1234`,
`python scripts/build_report.py`.
