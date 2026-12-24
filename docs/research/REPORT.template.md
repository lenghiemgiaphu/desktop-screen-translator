# Does the application domain help choose the translation of a UI term? A negative result on 17 open-source programs

> Template. `python scripts/build_report.py` fills every double-brace placeholder from `results/`; it fails while a result is missing, stale, draft or
> synthetic. Passages marked *author* are for the author to write in own words; `--final` refuses to build while one is left. Target length: 6 to 8 pages.
> **No section may state a result that is not produced by the build.** The order of hypotheses, corrections and runs is in `QUESTIONS.md`.

## Abstract
*(author: write this last, 150 to 200 words, from the numbers below; name the negative result in the first half.)*

## 1 Introduction
Text on a screen is short and has no surrounding sentence. "Branch", "Layer" and "Frame" have different translations in a code editor, a drawing program and a
video player, so it seems natural to let the running application choose the terminology. This report tests that idea against translations that people wrote.

*(author: motivation in own words, and why a screen translator is the setting.)*

**Questions.** Does the domain of the program predict which translation its human translators chose, better than the translation most programs use
(RQ1b)? Does it help as a soft weight (RQ1c)? Does it help on terms with several meanings (RQ1d)?

**Contributions.** (1) A leave-one-program-out test on pinned open-source translation files that needs no AI-written gold data. (2) Three answers, all negative, with
refutation criteria that were written down before each run. (3) An open-source screen translator in which the tested mechanism is used.
No claim of novelty or of superiority over general translation engines is made.

## 2 Related work
*(author: find, read and cite sources on context-aware machine translation, software localisation and terminology; every citation checked by the author.)*

## 3 System
A Windows tray application reads a chosen screen region: optical character recognition, then a lookup in glossary, translation memory and engines. The foreground process,
window title and site give a domain (`core/context_detector.py`, `core/web_context.py`), which raises or lowers glossary entries by a fixed amount
(`core/glossary.py`). The experiments below test the assumption behind that rule, not the whole application.

## 4 Method
**Data.** Vietnamese, Simplified Chinese, Japanese, Korean, French, German, Spanish and Russian translation files of 17 programs at pinned commits, with recorded hashes. The files are
under GPL-family licences and are not redistributed; a script fetches them. A term has one to three words. Definitions: `UICT_NATURAL_PILOT.md`.

**Task.** One program is held out. From the translations of a term in the other programs, a rule guesses the held-out program's own translation. Only *contested* terms count,
for which the other programs offer at least two answers.

**Rules.** `frequent` takes the most common translation and ignores the domain. `context` takes the most common translation within the held-out program's domain. `wrong` does the same with
another domain and shows whether the domain label carries information. `soft` adds {{soft.weight}} extra votes per program of the same domain; the weight was tuned on Vietnamese and Chinese only.

**Statistics.** The English term is the unit, because cases of one term are not independent. Intervals are 95 % bootstrap intervals over terms; p-values come from a sign-flip permutation
test, with Holm correction where there are two primary tests. A gain below 5 percentage points (1 point for the soft weight) counts as no useful gain, fixed in advance.

## 5 Results
### 5.1 RQ1b: following the domain does not beat the most common translation
| | Vietnamese | Simplified Chinese |
| :-- | --: | --: |
| Terms / held-out programs | {{natural.vi.n_terms}} / {{natural.vi.n_programs}} | {{natural.zh_CN.n_terms}} / {{natural.zh_CN.n_programs}} |
| `frequent` | {{natural.vi.rate_a}} | {{natural.zh_CN.rate_a}} |
| `context` | {{natural.vi.rate_b}} | {{natural.zh_CN.rate_b}} |
| `wrong` domain | {{natural.vi.wrong.rate_a}} | {{natural.zh_CN.wrong.rate_a}} |
| **`context` minus `frequent`**, points | {{natural.vi.effect}}, Holm p {{natural.vi.p_holm}} | {{natural.zh_CN.effect}}, Holm p {{natural.zh_CN.p_holm}} |
| `context` minus `wrong`, points | {{natural.vi.wrong.effect}} | {{natural.zh_CN.wrong.effect}} |

Verdicts: {{natural.vi.verdict}} (vi); {{natural.zh_CN.verdict}} (zh-CN). The right domain beats a wrong one, so the label is informative, but using it means ignoring the other programs.

### 5.2 RQ1c: a soft weight does not help either
On six languages not used for tuning ({{soft.n_terms}} terms, {{soft.n_cases}} cases) `soft` reached {{soft.rate_b}} and `frequent` {{soft.rate_a}}: a difference of {{soft.effect}} points, p {{soft.p}}.
Shuffled answers gave such a gain as well (p {{soft.shuffle_p}}). Verdict: {{soft.verdict}}. The hard rule was worse than `frequent` there: {{soft.hard.effect}} points, p {{soft.hard.p}}.

### 5.3 RQ1d: terms with several meanings
Most contested terms differ in style and not in meaning. Two sets were therefore chosen without looking at the target language: `marked` (the developers separated the uses with a context mark and the
other languages translate them differently) and `divergent` (two programs share no answer in any other language).

| | `marked` | `divergent` |
| :-- | --: | --: |
| Terms / cases | {{senses.marked.n_terms}} / {{senses.marked.n_cases}} | {{senses.divergent.n_terms}} / {{senses.divergent.n_cases}} |
| `frequent` | {{senses.marked.rate_a}} | {{senses.divergent.rate_a}} |
| `context` | {{senses.marked.rate_b}} | {{senses.divergent.rate_b}} |
| Best possible for a rule that knows only the application | {{senses.marked.ceiling}} | {{senses.divergent.ceiling}} |
| **`context` minus `frequent`**, points | {{senses.marked.effect}}, Holm p {{senses.marked.p_holm}} | {{senses.divergent.effect}}, Holm p {{senses.divergent.p_holm}} |
| `context` minus `wrong`, points | {{senses.marked.wrong.effect}} | {{senses.divergent.wrong.effect}} |

Verdicts: {{senses.marked.verdict}} (`marked`); {{senses.divergent.verdict}} (`divergent`).

## 6 Discussion
*(author: what the three answers mean for the design of the application and for other tools, only as far as the numbers go.)*

## 7 Threats to validity
* **A corrected analysis.** The first analysis of RQ1b chose its cases in a way that was biased against `context`. An impossible result in the tuning step exposed it; its numbers were withdrawn and the
  experiment was run again (`QUESTIONS.md`, fourth entry of 2026-12-24).
* **Not blind.** A pilot on the same files had shown the direction before RQ1b was written. RQ1d reuses languages already seen.
* **Labels.** The domains were assigned by an AI assistant. The meanings in RQ1d were chosen by a rule and checked by no person.
* **Strict measure.** Exact match counts a synonym as wrong, in every arm.
* **Few programs per domain.** Several program-level intervals include 0, so the results are not claimed for other programs.
* **What was not tested.** A glossary that a user wrote for one program; machine translation or language models as baselines; text recognition on real screens (RQ3, not run);
  benefit for users (RQ5, not run). The translation memory (RQ2) and watch mode (RQ4) were checked on synthetic data only and are not evidence.

## 8 Ethics and AI assistance
No personal data was used. An AI assistant wrote most of the code, the experiment designs and the first draft of this report; details are in `docs/AI_ASSISTANCE.md`.
*(author: state your own part truthfully and follow the disclosure rules of the venue.)*

## 9 Conclusion
*(author: two or three sentences, only what the numbers support.)*

## Reproducibility
Each result file records commit, environment, seed and input hashes. Commands: `python -m experiments.x1_natural --po-dir <dir>`, `python -m experiments.x1_soft test --po-dir <dir>`,
`python -m experiments.x1_senses run --po-dir <dir>`, `python scripts/build_report.py`.
