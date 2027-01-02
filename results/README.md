Most files are git-ignored build outputs of `python -m experiments.run_all`; the ones named below are tracked.
`status.json` and `x2_*` come from `run_all --seed 1234` on 2026-12-25 with a synthetic stream and a fake engine: a mechanism check, not evidence. The recorded commit is a local one that is not on GitHub: the published `2f6fec7` plus the changes
that add the SYNTHETIC label and the status of the separate runs. The same command on `2f6fec7` itself gave the same numbers, apart from the timings. The files of 4.0.0 that stood here before had no commit and lacked the `adversarial` stream.
`x1_natural*`, `x1_soft*` and `x1_senses*` are tracked too: X1 v2, v3 and v4 on human translations of open-source programs, no gain shown (`docs/research/QUESTIONS.md`, RQ1b to RQ1d). They were run again from the clean commit
`654555f` on 2026-12-24, on files downloaded afresh and checked against the pinned hashes: every number equals that of the first runs.
`x10_subtitles*` is tracked: reading film subtitles on SYNTHETIC streams (RQ9). The first run did not support the hypothesis; `x10_subtitles_second*` is the run on new seeds after one repair. Both stand.
`x4_watch*` is tracked as well: watch mode gates on SYNTHETIC streams with real Tesseract, a mechanism check (`docs/research/QUESTIONS.md`, RQ4).
It comes from the clean commit `2f6fec7`; the first run had used uncommitted code and gave the same values.
`x7_guide*` is tracked: the one test run of RQ6, from the clean commit `7aae326`. `x7_errors*` is an exploratory look at its wrong answers, made after the result was known; quote it only as such. It was run from
uncommitted code (`05611e0b1701+dirty`, a local commit), so its provenance is weaker than that of the test runs.
`x8_shortlist*` is tracked: the one test run of RQ7, from the clean commit `071576a`.
`x9_verify*` is tracked: the one test run of RQ8, from the published commit `0b4594c` plus a local commit that only adds `data/uict_natural/sources_refusal.json`.
`x11_unsure*` is tracked: an exploratory look at the screens of RQ8 after the results were known; quote it only as such. It was made from a local commit that is not on GitHub. The scores of single labels are not kept here,
because they contain translated texts.
`x13_engine_context*` is tracked: the one test run of RQ11, from the published commit `87a4181`. The answers of the model are not kept here, because they belong to labels from the work of others.
`x12_offers*` is tracked: the one test run of RQ10, from the published commit `552541f` plus a local commit that only adds `data/uict_natural/sources_offers.json`.
A file whose JSON `banner` or first CSV line says NOT FOR REPORTING / SYNTHETIC must never be quoted as evidence. The one place for its numbers is the section
"Checks on synthetic data" of the paper, where every table says SYNTHETIC; `build_report.py` refuses them anywhere else.
