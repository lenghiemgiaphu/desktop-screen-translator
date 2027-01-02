# Defense Q&A (draft - rewrite every answer in your own words and demo each claim)

Rules: say only what you can show. Numbers: use only those in `results/` (after you run the experiments) or the README's older synthetic
benchmark, always with "synthetic, seed 7, tuned on it". Where an answer says [run it], produce the output live. Delete answers you cannot defend.

## A. Problem and contribution
1. **What problem does it solve?** Short UI strings are ambiguous out of context ("Branch" in a code editor vs a company form); the tool reads the foreground application and picks terminology accordingly. Demo: capture "Branch" in VS Code and in Word.
2. **What is original?** Not the pieces (OCR, glossary, engines exist). The narrow, testable idea is that the running application can choose between translations; my test on human translations found no gain. New work here are the tests: one program held out at a time, limits fixed before each run, negative results reported. I do not claim it beats Google/DeepL in general.
3. **Why not just use Google Translate / Lens?** General engines see no application context; mine does for terms in the glossary but covers far fewer terms. Honest limit: coverage of the shipped glossary is small (31 database entries + three starter packs).
4. **Who is the user?** Students / developers reading foreign-language software UIs; user study not yet run, so I cannot claim usability results.
5. **What did you measure and what not?** Eight results on human data. Four are about context, all without a gain: neither "same domain wins" (X1 v2) nor a soft domain weight tested on six new languages (X1 v3) predicts a translator's choice better than the most common translation (RQ1b, RQ1c), and "same domain wins" shows no gain on about 100 terms with several meanings either (X1 v4, RQ1d). A local language model gained nothing measurable from the program's name or from a term saved earlier (RQ11): the term helps where the translators used the same word and harms where they used another. My first X1 v2 analysis was biased; a shuffle test exposed it and the numbers were withdrawn. Four are about finding a named control on a screen in another language: a small trained encoder finds it more often than every baseline (RQ6, RQ7), but it cannot refuse reliably when the control is missing (RQ6), and a second model did not reach the bounds for use in any of eight languages (RQ8). Marking up to three places is usable by limits fixed in advance in seven languages, but not in Vietnamese, and no person has tried it (RQ10). So none of these models is in the app. Otherwise mechanism tests (X1 oracle; X2, X4 and X10 on synthetic streams, where X10, film subtitles, missed its criterion in the first run and met it on new streams after one repair) and an older synthetic OCR benchmark; no real-screenshot OCR, no user study, no Windows profile. [show `results/status.json`]
6. **What would refute your main hypothesis?** `docs/research/QUESTIONS.md` lists refutation criteria written before results.

## B. Technical
7. **How does context detection work?** Win32 foreground process + title (+ optional host) -> `PROCESS_MAP` / title hints / site rules with a documented precedence chain.
8. **How is a glossary match scored?** Fuzzy ratio on normalised text (threshold 80), +10 for a matching domain, -10 for conflicting ones; a boost only re-ranks; digit guard rejects different numbers.
9. **Why the digit guard?** "Step 2" must not return "Step 1"; `numeric_tokens` compares the number sets.
10. **What is the engine chain?** Ordered engines with pacing, jittered back-off, per-engine circuit breaker and fallback; errors not cached.
11. **How does the translation memory learn?** From real engine answers: replace numbers / names with typed slots, align them in the translation; refuse when not unambiguous.
12. **What is wrong reuse and did you see any?** A memory answer that differs from the engine's. In X2 (synthetic, fake engine) [run it]: report the actual table; number-format cases make the memory refuse to learn (no saving). Up to 4.0.2 the table showed 0 wrong reuses although direct probes found some (plural forms, wording for 0 or 1): the stream did not contain them. The `adversarial` stream now does; one family (`http_error`) is still wrong and is reported.
13. **Is X2 evidence about real engines?** No: the fake engine has rules I wrote. It tests the mechanism only.
14. **How does the OCR pipeline work?** Dark-mode inversion, adaptive scaling, line-count-driven PSM passes chosen by confidence-weighted character mass, layout grouping.
15. **How good is the OCR?** Older benchmark (synthetic DejaVu renders, seed 7, English): adaptive beats raw Tesseract in CER/WER, but seed 7 was used for tuning and real UIs are untested. The STEM case is worse than the prototype. [show `docs/benchmark_results.md`]
16. **Why is the Lens text readable?** Background estimated from the frame around the box; black/white chosen by WCAG contrast >= 4.5:1.
17. **How does SM-2 work?** Intervals 1 day, 6 days, then interval x ease (the grade changes the ease first); lapse restarts; ease clamps; stored in the glossary entry.
18. **How do you handle threads?** OCR / network / SQLite in workers; GUI only touches widgets; `tests/test_architecture.py` enforces layering.
19. **Why Python + PyQt5?** Fast to build; trade-off: licence (GPLv3 or commercial) and packaging size; PySide6 is the LGPL alternative (decision #35, not prototyped).
20. **Why Tesseract and optional Windows OCR / ONNX?** Free, offline, scriptable; backends are pluggable; only Tesseract was benchmarked.

## C. Evaluation and statistics
21. **Why McNemar?** Paired binary outcomes (same items, two conditions); exact test for small discordant counts.
22. **Why bootstrap and Holm?** CI of the accuracy difference without distribution assumptions; Holm controls the family-wise error over the primary tests named for each question before the run; everything else is labelled secondary.
23. **What is the oracle KB and why is it not cheating?** It is labelled a mechanism test (perfect coverage by construction); I never present it as coverage.
24. **Is UICT reliable?** Not yet: 375 draft items over 168 distinct terms (the unit of analysis), none reviewed, no agreement statistic. After review I report Cohen's kappa. [show `uict_tools.py stats`]
25. **What is Cohen's kappa and why undefined sometimes?** Chance-corrected agreement; undefined if a rater never varies.
26. **Why only 168 terms?** Time; items of one term are not independent, so the honest sample size is the number of terms (168 of 375 items, 34 of them re-statements in a browser context), and the statistics resample terms.
27. **How do you avoid test-on-train?** Test programs, languages and criteria fixed before each run, and new programs for RQ8 and RQ10; a frozen test split for real screenshots (tooling built, no screenshot yet); reviewed-only guard; synthetic seed 7 declared contaminated.
28. **Threats to validity?** Internal (draft gold, tuning on synthetic), external (UICT: two languages, six domains; translation files: eight languages, 17 and 6 programs, lists of labels and not real screens), construct (exact match is strict).
29. **What does the user study do?** Within-subject, tool vs usual lookup, 12 labels, target 24 people. The tool must save at least 20 % of the time to a *correct* answer and must not cost correctness; code gives the verdict. Criteria were fixed before any participant. [not run]
30. **Why can a small pilot never be "significant"?** With n non-zero pairs the exact two-sided p cannot go below 2/2^n; the script says so.

30a. **Has anybody tried this before?** Koneru et al. (2023) gave a translation model a tag of the repository: it helped on applications seen in training and hurt on unseen ones. My study A asks a narrower question (which existing translation to choose) and also finds no gain for a held-out program. Sources: `docs/research/references.json`; read them before you cite them.
30b. **Why does the final paper not test OCR on real screens?** It was postponed. The paper says so and draws no conclusion about it; in the user study a misread label costs the tool time and correct answers.

## D. Privacy, security, ethics
31. **What leaves the computer?** Only text to online engines you enabled (Google by default; the offline engine sends nothing), opt-in numeric telemetry, opt-in update check. Never screenshots. `docs/THREAT_MODEL.md`.
32. **Is the default Google engine OK?** Unofficial endpoint: it can rate-limit or stop and its terms may not allow automated use; I added an honest note and a one-time hint. It did refuse requests from my computer. MyMemory or a downloaded offline model can then answer; I have not measured how good either is.
33. **What did the plain-http bug allow?** API key + text over http to any host, and `http://localhost.evil.com` passed a prefix check in telemetry; fixed by parsing the URL (`core/netpolicy.py`, tests).
34. **How do you protect against zip bombs?** Member count, size and compression-ratio caps, validated before writing.
35. **Password managers?** Sensitive guard: no history / memory / online engine; selected-text refuses password fields and elevated windows.
36. **Study ethics?** Adults, informed consent, anonymous ids, no screen recording, right to withdraw, data not committed.
37. **Prompt injection?** Screen text is data; LLM output validated as strict JSON; no images sent.
38. **Licensing?** MIT source; binaries bundling PyQt5 follow GPL-3.0-or-later; confirm with a lawyer / alternatives (decision #35).

## E. Limitations and reflection
39. **What does not work / is unverified?** Windows-only behaviour (hotkeys, DWM, Lens click-through, clipboard fallback) was written without a Windows desktop; see `docs/MANUAL_QA.md`.
40. **What would you do differently?** Start with the real-screenshot set and a reviewed dataset before building features; get a second reviewer early.
41. **What is the biggest risk to your conclusions?** Study A: few programs per domain, and domains assigned by an AI tool. Study B: lists of labels, not real screens, and only four and six test programs. User study: I run it myself, with people who know me. The unreviewed UICT items are not used for any result.
42. **Which part can you explain best / least?** Be honest; use `docs/CODE_TOUR.md` to close gaps.
43. **What would you build next?** Real-screenshot OCR evaluation, watch mode measured on real films and games, reviewed UICT >= 300 items, PySide6 migration.
44. **Why should we believe your numbers?** Every number in the report comes from a script and a result file stamped with commit and environment; the experiments on translations need the pinned files and, for RQ6 to RQ8 and RQ10, the trained weights; the report build refuses draft / stale results.
