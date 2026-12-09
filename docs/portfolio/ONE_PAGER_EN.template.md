# Contextual UI Screen Translator - one-page summary

**Problem.** Text on screen is short and has no context, so translation of UI terms is ambiguous ("Branch" in a code editor vs a
company form). **Idea.** Read the foreground application and site and use it to choose terminology; add a learned translation
memory and OCR tuned for UI text. **Scope of the claim.** This is a test of those mechanisms, not a claim to beat general engines.

**What I built.** A Windows tray app (Python, PyQt5, Tesseract): hotkey -> drag over text -> popup with context-aware translation;
glossary with application context, engine chain (online / offline / AI), SQLite translation memory, spaced-repetition study.

**Evidence (all numbers produced by `python scripts/build_report.py` from `results/`).**
- UICT dataset: {{x1.n_items}} items (reviewed only).
- Shipped glossary coverage of those items: {{x1.coverage_shipped_db_packs_vi}} (database + starter packs, Vietnamese).
- Context effect on ambiguous terms, oracle glossary: {{x1.oracle_ambiguous_acc_none_vi}} without context vs {{x1.oracle_ambiguous_acc_full_vi}} with context (a mechanism test).
- Translation memory (synthetic stream, fake engine): {{x2.templated_reduction_vs_cache_vi}} fewer engine calls than the cache alone.
- User study: {{study.n_participants}} participants, mean SUS {{study.sus_mean}}.

**Honest limits.** Windows-only features not verified by automated tests; Google default engine is unofficial; two target languages;
AI assistance disclosed in `docs/AI_ASSISTANCE.md`.
