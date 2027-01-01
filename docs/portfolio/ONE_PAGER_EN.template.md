# Contextual UI Screen Translator - one-page summary

**Problem.** Text on a screen is short and has no sentence around it, so one word can have several translations ("Branch" in a code editor and in a
company form). **Idea.** Let the running application choose the terminology. **What came out.** On translations that people wrote, following the domain of the program showed no gain.
A trained model finds a named control in another language better than the baselines, but cannot refuse reliably when the control is missing. No claim is made to beat general engines.

**What I built.** A Windows tray app (Python, PyQt5, Tesseract): press a key, drag over text, read the translation next to it.
A glossary with domains, a chain of engines (online, offline, AI), a memory of translations, flashcards.

**Evidence** (all numbers are filled in by `python scripts/build_report.py` from the result files; brackets are 95 % intervals)

- **Data.** Human translations of 17 open-source programs in eight languages, at pinned commits. All limits were fixed before each run.
- **Study A.** Following the program's domain minus taking the most common translation, in points: Vietnamese {{natural.vi.effect}}, Simplified Chinese {{natural.zh_CN.effect}}: **no gain shown**.
  As a soft weight on six new languages: {{soft.effect}}. On {{senses.marked.n_terms}} terms with several marked meanings: {{senses.marked.effect}}. No gain shown.
- **Study B.** Finding a named control among 30 labels in another language, trained encoder minus best baseline, in points: Vietnamese {{guide.vi.effect}}, Simplified Chinese {{guide.zh_CN.effect}}: **supported**. Refusing when the control is missing: **refuted**,
  also with a second model on six new programs in eight languages. Neither model is in the application. Lists of labels, not real screens.
<!-- if study != not run -->
- **Study C.** {{study.n_participants}} acquaintances, 12 labels each. The application helps (saves at least 20 % of the time to a correct answer, no relevant loss of correct answers): **{{study.H5}}**.
<!-- end -->
<!-- if study = not run -->
- **Study C**, with users: not run yet.
<!-- end -->
- **Not run:** text recognition on real screenshots. Translation memory, watch mode and film subtitles: checked on synthetic data only. The quality of the offline models was not measured.

**Limits.** Few programs per domain. The Windows-only features are checked by hand, not by automated tests. The default Google engine is an unofficial endpoint that may refuse requests; MyMemory or an offline model can stand in.
