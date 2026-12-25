# What can the translations of open-source programs teach a screen translator? Two studies on UI labels

> Template. `python scripts/build_report.py` fills every double-brace placeholder from `results/`; it fails while a result is missing, stale, draft or
> synthetic. Passages marked *author* are for the author to write in own words; `--final` refuses to build while one is left. Target length: 8 to 10 pages.
> **No section may state a result that is not produced by the build.** Still waiting for data: text recognition on real screens (RQ3) and the study with users (RQ5), which is run last; they get a results section
> only when they have been run. The order of hypotheses, corrections and runs is in `QUESTIONS.md`.

## Abstract
*(author: write this last, 150 to 200 words, from the numbers below; name the negative results in the first half.)*

## 1 Introduction
Text on a screen is short and has no surrounding sentence. "Branch", "Layer" and "Frame" have different translations in a code editor, a drawing program and a
video player, so it seems natural to let the running application choose the terminology. Study A tests that idea against translations that people wrote.
Study B uses the same translations for another task: a person follows an English tutorial while the program is shown in another language, and a tool should find the control that a step names, or say that it is not there.

*(author: motivation in own words, and why a screen translator is the setting.)*

**Questions, study A.** Does the domain of the program predict which translation its human translators chose, better than the translation most programs use
(RQ1b)? Does it help as a soft weight (RQ1c)? Does it help on terms with several meanings (RQ1d)?

**Questions, study B.** Does a small encoder trained on such translations find the named label better than translation and an untrained encoder, and can it refuse reliably when the label is absent (RQ6)? Is it
usable when it marks up to three places instead of one (RQ7)? Does a second model that reads both labels together make refusing reliable (RQ8)?

**Contributions.** (1) A leave-one-program-out test on pinned open-source translation files that needs no AI-written gold data. (2) Three answers of study A, all negative, with
refutation criteria that were written down before each run; the first run of RQ1b was corrected and repeated (section 8.1). (3) A test, split by program, for finding and refusing a control across languages, and its results. (4) An open-source screen translator in which the tested mechanism is used.
No claim of novelty or of superiority over general translation engines is made.

## 2 Related work
*(author: find, read and cite sources on context-aware machine translation, software localisation and terminology, on following instructions on screens in other languages, and on models that refuse to answer; `QUESTIONS.md`, RQ6, lists three candidates; every citation checked by the author.)*

## 3 System
A Windows tray application reads a chosen screen region: optical character recognition, then a lookup in glossary, translation memory and engines. The foreground process,
window title and site give a domain (`core/context_detector.py`, `core/web_context.py`), which raises or lowers glossary entries by a fixed amount
(`core/glossary.py`). Study A tests the assumption behind that rule, not the whole application.

A prototype of an on-screen guide (`core/guide.py`) translates the label that a pasted instruction names and frames the matching text. Study B tests ways to do that matching. The trained model is not part of the
application.

## 4 Method
### 4.1 Study A
**Data.** Vietnamese, Simplified Chinese, Japanese, Korean, French, German, Spanish and Russian translation files of 17 programs at pinned commits, with recorded hashes; 15 of
them have a Vietnamese file and 16 a Korean one. The files are
under GPL-family licences and are not redistributed; a script fetches them. A term has one to three words. Definitions: `UICT_NATURAL_PILOT.md`.

**Task.** One program is held out. From the translations of a term in the other programs, a rule guesses the held-out program's own translation. Only *contested* terms count,
for which the programs, the held-out one included, use at least two answers.

**Rules.** `frequent` takes the most common translation and ignores the domain. `context` takes the most common translation within the held-out program's domain. `wrong` does the same with
each other domain, averaged, and shows whether the domain label carries information. `soft` adds {{soft.weight}} extra votes per program of the same domain; the weight was tuned on Vietnamese and Chinese only.

**Statistics.** The English term is the unit, because cases of one term are not independent. Intervals are 95 % bootstrap intervals over terms; p-values come from a sign-flip permutation
test, with Holm correction where there are two primary tests. A gain below 5 percentage points (1 point for the soft weight) counts as no useful gain, fixed in advance. A second bootstrap resamples whole held-out programs. It weights cases and not terms, and it does not decide the
verdicts of study A; it shows how far a result depends on single programs.

### 4.2 Study B
**Data and split.** The same files, split by program: nine for training, one to choose the learning rate and the number of epochs, three to calibrate limits, four for the test (evince, gitg, inkscape, audacity). A *screen* is a list of
30 labels that are neighbours in one file; on an *absent* screen the named label is replaced by the next one. The main results use English terms that no training program contains.
RQ6 is tested in Vietnamese and Chinese, RQ7 in the other six languages on the same four programs. RQ8 is tested in all eight languages on six further programs (gnucash, kicad, geany, transmission, poedit, dia), the first
six of a list fixed in advance that had enough labels, with at most 50 screens per program and language.

**Model.** `multilingual-e5-small` is trained so that an English label lies closer to its translation than to the translations of its neighbours; the word embeddings stay frozen. Three seeds. The baselines are the
encoder as published, offline machine translation followed by string comparison, and the same translations followed by the published encoder. RQ6 uses two translation models (Opus-MT and NLLB-200), RQ7 only NLLB-200.
For RQ8 a second model, the *verifier*, starts from the trained encoder and learns on the same nine programs to tell a label's own translation from similar labels around it. It reads the English label and the label that the
encoder found together. Its score joins the best similarity and the lead over the second label in the decision to answer or to refuse.

**Criteria.** RQ6: a gain of at least 5 points over the best baseline; and with a limit calibrated on other programs at most 5 % wrong answers while at least 60 % of the present screens get the right one. RQ7, written after the result of
RQ6 and tested on six languages that RQ6 had not scored: the label is among the first three at least 3 points more often than for the best baseline; and it is marked on at least 85 % of the present screens with at most
2.0 marks on average, while at least 40 % of the absent screens stay empty. Every seed must pass. RQ8, written after both results and tested on six
programs that no experiment had used: at its own limit the second model gives at least 5 points more right answers with at most 5 % wrong ones; and it meets the bounds of RQ6. The statistics are those of study A,
with Holm correction over the languages of each question; a result whose interval over programs includes 0 is not claimed for other programs.

## 5 Results of study A
### 5.1 RQ1b: following the domain does not beat the most common translation
| | Vietnamese | Simplified Chinese |
| :-- | --: | --: |
| Terms / held-out programs | {{natural.vi.n_terms}} / {{natural.vi.n_programs}} | {{natural.zh_CN.n_terms}} / {{natural.zh_CN.n_programs}} |
| `frequent` | {{natural.vi.rate_a}} | {{natural.zh_CN.rate_a}} |
| `context` | {{natural.vi.rate_b}} | {{natural.zh_CN.rate_b}} |
| `wrong` domain | {{natural.vi.wrong.rate_a}} | {{natural.zh_CN.wrong.rate_a}} |
| **`context` minus `frequent`**, points | {{natural.vi.effect}}, Holm p {{natural.vi.p_holm}} | {{natural.zh_CN.effect}}, Holm p {{natural.zh_CN.p_holm}} |
| Interval over programs | {{natural.vi.programs}} | {{natural.zh_CN.programs}} |
| Terms on which `context` / `frequent` is better | {{natural.vi.terms}} | {{natural.zh_CN.terms}} |
| `context` minus `wrong`, points | {{natural.vi.wrong.effect}} | {{natural.zh_CN.wrong.effect}} |
| Interval over programs | {{natural.vi.wrong.programs}} | {{natural.zh_CN.wrong.programs}} |

Verdicts: {{natural.vi.verdict}} (vi); {{natural.zh_CN.verdict}} (zh-CN). Over terms the right domain beats a wrong one, so the label is informative, but using it means ignoring the other
programs. In Vietnamese this advantage may depend on a few programs. `frequent` is better on more terms than `context`, but by small amounts; the mean, not this count, was fixed as the test.

### 5.2 RQ1c: a soft weight does not help either
On six languages not used for tuning ({{soft.n_terms}} terms, {{soft.n_cases}} cases) `soft` reached {{soft.rate_b}} and `frequent` {{soft.rate_a}}: a difference of {{soft.effect}} points, p {{soft.p}}.
Shuffled answers gave such a gain as well (p {{soft.shuffle_p}}). Verdict: {{soft.verdict}}. The interval over programs, {{soft.programs}}, is above 0 but far below
the 1 point required. The hard rule was worse than `frequent` there: {{soft.hard.effect}} points, p {{soft.hard.p}}, interval over programs {{soft.hard.programs}}.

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
| Interval over programs | {{senses.marked.programs}} | {{senses.divergent.programs}} |
| `context` minus `wrong`, points | {{senses.marked.wrong.effect}} | {{senses.divergent.wrong.effect}} |

Verdicts: {{senses.marked.verdict}} (`marked`); {{senses.divergent.verdict}} (`divergent`). Weighted by programs, `context` is worse than `frequent` on both sets; over terms, the test fixed in advance, no difference is shown.

## 6 Results of study B
### 6.1 RQ6: finding one label among 30, and refusing
| | Vietnamese | Simplified Chinese |
| :-- | --: | --: |
| Terms / programs | {{guide.vi.n_terms}} / {{guide.vi.n_programs}} | {{guide.zh_CN.n_terms}} / {{guide.zh_CN.n_programs}} |
| Encoder as published | {{guide.vi.untrained}} | {{guide.zh_CN.untrained}} |
| Best baseline | {{guide.vi.rate_a}} (`{{guide.vi.baseline}}`) | {{guide.zh_CN.rate_a}} (`{{guide.zh_CN.baseline}}`) |
| Trained encoder, mean of three seeds | {{guide.vi.rate_b}} | {{guide.zh_CN.rate_b}} |
| **Trained minus best baseline**, points | {{guide.vi.effect}}, Holm p {{guide.vi.p_holm}} | {{guide.zh_CN.effect}}, Holm p {{guide.zh_CN.p_holm}} |
| Interval over programs | {{guide.vi.programs}} | {{guide.zh_CN.programs}} |
| Refusing: wrong among the answers given, per seed | {{guide.vi.wrong_share}} | {{guide.zh_CN.wrong_share}} |
| Refusing: present screens answered right, per seed | {{guide.vi.present_right}} | {{guide.zh_CN.present_right}} |
| Refusing with the best baseline: wrong among answers / answered right | {{guide.vi.baseline_wrong}} / {{guide.vi.baseline_right}} | {{guide.zh_CN.baseline_wrong}} / {{guide.zh_CN.baseline_right}} |

Verdicts on finding: {{guide.vi.verdict_a}} (vi); {{guide.zh_CN.verdict_a}} (zh-CN). Verdicts on refusing: {{guide.vi.verdict_b}} (vi); {{guide.zh_CN.verdict_b}} (zh-CN).
The advantage in finding does not carry over to refusing: in Vietnamese the best baseline, under the same procedure, answered more screens than any seed of the trained encoder and kept the limit of 5 % wrong answers.

### 6.2 RQ7: marking up to three places
Is the label among the first three?

| | Terms | Best baseline | Trained | Gain, points | Holm p | Verdict |
| :-- | --: | --: | --: | --: | --: | :-- |
| Japanese | {{shortlist.ja.n_terms}} | {{shortlist.ja.rate_a}} (`{{shortlist.ja.baseline}}`) | {{shortlist.ja.rate_b}} | {{shortlist.ja.effect}} | {{shortlist.ja.p_holm}} | {{shortlist.ja.verdict_a}} |
| Korean | {{shortlist.ko.n_terms}} | {{shortlist.ko.rate_a}} (`{{shortlist.ko.baseline}}`) | {{shortlist.ko.rate_b}} | {{shortlist.ko.effect}} | {{shortlist.ko.p_holm}} | {{shortlist.ko.verdict_a}} |
| French | {{shortlist.fr.n_terms}} | {{shortlist.fr.rate_a}} (`{{shortlist.fr.baseline}}`) | {{shortlist.fr.rate_b}} | {{shortlist.fr.effect}} | {{shortlist.fr.p_holm}} | {{shortlist.fr.verdict_a}} |
| German | {{shortlist.de.n_terms}} | {{shortlist.de.rate_a}} (`{{shortlist.de.baseline}}`) | {{shortlist.de.rate_b}} | {{shortlist.de.effect}} | {{shortlist.de.p_holm}} | {{shortlist.de.verdict_a}} |
| Spanish | {{shortlist.es.n_terms}} | {{shortlist.es.rate_a}} (`{{shortlist.es.baseline}}`) | {{shortlist.es.rate_b}} | {{shortlist.es.effect}} | {{shortlist.es.p_holm}} | {{shortlist.es.verdict_a}} |
| Russian | {{shortlist.ru.n_terms}} | {{shortlist.ru.rate_a}} (`{{shortlist.ru.baseline}}`) | {{shortlist.ru.rate_b}} | {{shortlist.ru.effect}} | {{shortlist.ru.p_holm}} | {{shortlist.ru.verdict_a}} |

Marks at or above the calibrated limit, one value per seed:

| | Label marked (present) | Marks (present) | Nothing marked (absent) | Verdict |
| :-- | --: | --: | --: | :-- |
| Japanese | {{shortlist.ja.shown}} | {{shortlist.ja.places}} | {{shortlist.ja.empty}} | {{shortlist.ja.verdict_b}} |
| Korean | {{shortlist.ko.shown}} | {{shortlist.ko.places}} | {{shortlist.ko.empty}} | {{shortlist.ko.verdict_b}} |
| French | {{shortlist.fr.shown}} | {{shortlist.fr.places}} | {{shortlist.fr.empty}} | {{shortlist.fr.verdict_b}} |
| German | {{shortlist.de.shown}} | {{shortlist.de.places}} | {{shortlist.de.empty}} | {{shortlist.de.verdict_b}} |
| Spanish | {{shortlist.es.shown}} | {{shortlist.es.places}} | {{shortlist.es.empty}} | {{shortlist.es.verdict_b}} |
| Russian | {{shortlist.ru.shown}} | {{shortlist.ru.places}} | {{shortlist.ru.empty}} | {{shortlist.ru.verdict_b}} |

The bounds hold in four of six languages, the least that the rule fixed in advance asked for before the model may be considered for suggestions. Vietnamese and Chinese were not part of this test.

### 6.3 RQ8: refusing with a second model
The encoder's answer is checked by a model that reads the wanted and the found label together. Both arms give the same answers and differ in when they refuse. Wrong and right answers have one value per seed.

| | Terms | Without | With | Gain, points | Holm p | Verdict on the gain | Wrong among answers | Right on present screens | Verdict on use | At equal error: without / with |
| :-- | --: | --: | --: | --: | --: | :-- | --: | --: | :-- | --: |
| Vietnamese | {{refusing.vi.n_terms}} | {{refusing.vi.rate_a}} | {{refusing.vi.rate_b}} | {{refusing.vi.effect}} | {{refusing.vi.p_holm}} | {{refusing.vi.verdict_a}} | {{refusing.vi.wrong_share}} | {{refusing.vi.present_right}} | {{refusing.vi.verdict_b}} | {{refusing.vi.reach}} |
| Chinese | {{refusing.zh_CN.n_terms}} | {{refusing.zh_CN.rate_a}} | {{refusing.zh_CN.rate_b}} | {{refusing.zh_CN.effect}} | {{refusing.zh_CN.p_holm}} | {{refusing.zh_CN.verdict_a}} | {{refusing.zh_CN.wrong_share}} | {{refusing.zh_CN.present_right}} | {{refusing.zh_CN.verdict_b}} | {{refusing.zh_CN.reach}} |
| Japanese | {{refusing.ja.n_terms}} | {{refusing.ja.rate_a}} | {{refusing.ja.rate_b}} | {{refusing.ja.effect}} | {{refusing.ja.p_holm}} | {{refusing.ja.verdict_a}} | {{refusing.ja.wrong_share}} | {{refusing.ja.present_right}} | {{refusing.ja.verdict_b}} | {{refusing.ja.reach}} |
| Korean | {{refusing.ko.n_terms}} | {{refusing.ko.rate_a}} | {{refusing.ko.rate_b}} | {{refusing.ko.effect}} | {{refusing.ko.p_holm}} | {{refusing.ko.verdict_a}} | {{refusing.ko.wrong_share}} | {{refusing.ko.present_right}} | {{refusing.ko.verdict_b}} | {{refusing.ko.reach}} |
| French | {{refusing.fr.n_terms}} | {{refusing.fr.rate_a}} | {{refusing.fr.rate_b}} | {{refusing.fr.effect}} | {{refusing.fr.p_holm}} | {{refusing.fr.verdict_a}} | {{refusing.fr.wrong_share}} | {{refusing.fr.present_right}} | {{refusing.fr.verdict_b}} | {{refusing.fr.reach}} |
| German | {{refusing.de.n_terms}} | {{refusing.de.rate_a}} | {{refusing.de.rate_b}} | {{refusing.de.effect}} | {{refusing.de.p_holm}} | {{refusing.de.verdict_a}} | {{refusing.de.wrong_share}} | {{refusing.de.present_right}} | {{refusing.de.verdict_b}} | {{refusing.de.reach}} |
| Spanish | {{refusing.es.n_terms}} | {{refusing.es.rate_a}} | {{refusing.es.rate_b}} | {{refusing.es.effect}} | {{refusing.es.p_holm}} | {{refusing.es.verdict_a}} | {{refusing.es.wrong_share}} | {{refusing.es.present_right}} | {{refusing.es.verdict_b}} | {{refusing.es.reach}} |
| Russian | {{refusing.ru.n_terms}} | {{refusing.ru.rate_a}} | {{refusing.ru.rate_b}} | {{refusing.ru.effect}} | {{refusing.ru.p_holm}} | {{refusing.ru.verdict_a}} | {{refusing.ru.wrong_share}} | {{refusing.ru.present_right}} | {{refusing.ru.verdict_b}} | {{refusing.ru.reach}} |

*Without* and *With* are the shares of present screens answered right, each arm at its own calibrated limit. Part of the gain comes from limits that were stricter than necessary for the first arm. The last column removes this: it is
the share answered right at the limit that gives exactly 5 % wrong answers on the test data. It uses the solutions, so it compares the arms and is not a rate that a user would get.
In Vietnamese a seed for which no limit was found counts as giving no answers, so the verdict on the gain says little there. The first arm, too, gave more than 5 % wrong answers with some seeds in Chinese and Spanish.

## 7 Discussion
*(author: what the answers of both studies mean for the design of the application and for other tools, only as far as the numbers go.)*

## 8 Threats to validity
### 8.1 Study A
* **A corrected analysis.** The first analysis of RQ1b chose its cases in a way that was biased against `context`. An impossible result in the tuning step exposed it; its numbers were withdrawn and the
  experiment was run again (`QUESTIONS.md`, fourth entry of 2026-12-24).
* **Not blind.** A pilot on the same files had shown the direction before RQ1b was written. RQ1d reuses languages already seen.
* **Labels.** The domains were assigned by an AI assistant. The meanings in RQ1d were chosen by a rule and checked by no person.
* **Strict measure.** Exact match counts a synonym as wrong, in every arm.
* **Few programs per domain.** In Vietnamese the intervals over programs include 0. In Chinese, on the six new languages and on both sets of RQ1d they lie below 0 for `context` minus `frequent`: there the hard rule may be
  worse, not only useless. No gain is hidden by the choice of the term as the unit.
### 8.2 Study B
* **Lists, not screens.** Icons, recognition errors and position are missing. Nothing here shows that the guide works on a desktop.
* **Data seen before.** The published encoder and the translation models may have been trained on these same public translations. Our own split protects only against our own training.
* **Few test programs.** RQ6 and RQ7 rest on four, RQ8 on six. In RQ6 and RQ7 two of them hold most of the cases, and GNOME programs share translators. The languages of RQ7 are new to the test; the programs and their English labels are not.
* **RQ7 and RQ8 follow from RQ6.** They were suggested by a refuted hypothesis and an exploratory look at the errors. RQ8 was tested on new programs, RQ7 on new languages only.
* **Limits do not carry over well.** In RQ8 several limits that kept the wrong answers below 5 % on the calibration programs exceeded it on the new ones.
* **Baselines.** Google, the default engine of the application, was not among them. Opus-MT, the better translation model for Chinese in RQ6, was left out of RQ7.
* **Development numbers.** The runs on the development and calibration programs that shaped RQ8 are described in `QUESTIONS.md`; their output was not kept, so only the test can be checked from the repository.

### 8.3 Both
* **What was not tested.** A glossary that a user wrote for one program; machine translation or language models as baselines in study A; text recognition on real screens (RQ3, not run);
  benefit for users (RQ5, not run). The translation memory (RQ2) and watch mode (RQ4) were checked on synthetic data only and are not evidence.

## 9 Ethics and AI assistance
No personal data was used. An AI assistant wrote most of the code, the experiment designs and the first draft of this report; details are in `docs/AI_ASSISTANCE.md`.
*(author: state your own part truthfully and follow the disclosure rules of the venue.)*

## 10 Conclusion
*(author: two or three sentences, only what the numbers support.)*

## Reproducibility
Each result file records commit, environment, seed and input hashes. The commit recorded for RQ8 (`8d1ad86`) is a local one that is not in the public history: it is the published commit `0b4594c` plus the list of pinned files
(`data/uict_natural/sources_refusal.json`). Commands: `python -m experiments.x1_natural --po-dir <dir>`, `python -m experiments.x1_soft test --po-dir <dir>`,
`python -m experiments.x1_senses run --po-dir <dir>`, `python -m experiments.x7_guide test --po-dir <dir> --models <dir>`, `python -m experiments.x8_shortlist --po-dir <dir> --models <dir>`,
`python -m experiments.x9_verify test --po-dir <dir> --new-dir <dir> --models <dir>`, `python scripts/build_report.py`. The trained weights are identified by their SHA-256 in `experiments/configs/x7_guide.json` and `x9_verify.json`; they are not in the repository.
