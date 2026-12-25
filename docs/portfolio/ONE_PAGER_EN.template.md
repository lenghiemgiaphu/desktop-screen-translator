# Contextual UI Screen Translator - one-page summary

**Problem.** Text on screen is short and has no context, so translation of UI terms is ambiguous ("Branch" in a code editor vs a
company form). **Idea.** Read the foreground application and site and use it to choose terminology; add a learned translation
memory and OCR tuned for UI text. **Scope of the claim.** This is a test of those mechanisms, not a claim to beat general engines.

**What I built.** A Windows tray app (Python, PyQt5, Tesseract): hotkey -> drag over text -> popup with context-aware translation;
glossary with application context, engine chain (online / offline / AI), SQLite translation memory, spaced-repetition study.

**Evidence (all numbers produced by `python scripts/build_report.py` from `results/`).**
- Data: human translations from 17 open-source programs, eight languages, pinned by hash. Following the program's domain was compared with taking the most common translation.
- Contested terms, difference in points with 95 % CI: Vietnamese {{natural.vi.effect}}, Simplified Chinese {{natural.zh_CN.effect}}: **no gain shown**.
- As a soft weight on six new languages: {{soft.effect}}. On {{senses.marked.n_terms}} terms with several marked meanings: {{senses.marked.effect}}. No gain shown.
- Finding a named control among 30 labels in another language, trained encoder minus best baseline: Vietnamese {{guide.vi.effect}}, Simplified Chinese {{guide.zh_CN.effect}}: supported. Refusing when the control is missing: **refuted**,
  also with a second model on six new programs in eight languages. Neither model is in the application. Lists of labels, not real screens.
<!-- if study != not run -->
- Study with {{study.n_participants}} acquaintances, 12 labels each. The application helps (saves at least 20 % of the time to a correct answer, no relevant loss of correct answers): **{{study.H5}}**.
<!-- end -->
<!-- if study = not run -->
- Not run: user study.
<!-- end -->
- Not run: text recognition on real screenshots. Translation memory and watch mode: checked on synthetic data only.

**Honest limits.** Windows-only features not verified by automated tests; Google default engine is unofficial; few programs per domain;
AI assistance disclosed in `docs/AI_ASSISTANCE.md`.
