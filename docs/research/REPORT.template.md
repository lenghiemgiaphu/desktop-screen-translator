<!--# For whoever edits this file. `python scripts/build_report.py` fills it; the marks are explained at the top of that script.
No result is typed here: numbers come from `results/` and `study/results/`, the author's passages from `author_passages.md`, sources from
`references.json`. The text for every outcome of the user study was written before the study; choose none of it by hand. Target length: 8 to 10 pages. -->
<!-- if study = run -->
# What can the translations of open-source programs teach a screen translator? Two studies on UI labels and one with users
<!-- end -->
<!-- if study = not run -->
# What can the translations of open-source programs teach a screen translator? Two studies on UI labels
<!-- end -->

Nghiêm Gia Phú Lê

<!-- if build = rehearsal -->
> **SYNTHETIC - NEVER CITE.** A rehearsal: everything about users (study C) comes from invented data.

<!-- end -->
<!-- if build = draft -->
> **Draft.** Numbers are filled in from the result files. Passages marked *author* are still to be written by the author.
<!-- if study = not run -->
> The study with users (RQ5) has not been run; its method is fixed and stands in section 4.3.
<!-- end -->

<!-- end -->
## Abstract
{{author.abstract}}

## 1 Introduction
Text on a screen is short and has no surrounding sentence. "Branch", "Layer" and "Frame" have different translations in a code editor, a drawing program and a
video player, so it seems natural to let the running application choose the terminology. Study A tests that idea against translations that people wrote.
Study B uses the same translations for another task: a person follows an English tutorial while the program is shown in another language, and a tool should find the control that a step names, or say that it is not there.
Study C asks people: does the application help them to understand a label of a program?

{{author.motivation}}

**Questions, study A.** Does the domain of the program predict which translation its human translators chose, better than the translation most programs use
(RQ1b)? Does it help as a soft weight (RQ1c)? Does it help on terms with several meanings (RQ1d)?

**Questions, study B.** Does a small encoder trained on such translations find the named label better than translation and an untrained encoder, and can it refuse reliably when the label is absent (RQ6)? Is it
usable when it marks up to three places instead of one (RQ7)? Does a second model that reads both labels together make refusing reliable (RQ8)?

**Question, study C.** Do people reach a correct explanation of a label sooner with the application than with their usual way of looking things up, without giving fewer correct answers (RQ5)?

**Contributions.** (1) A leave-one-program-out test on pinned open-source translation files that needs no AI-written gold data. (2) Three answers of study A, all negative, with
refutation criteria that were written down before each run; the first run of RQ1b was corrected and repeated (section 9.1). (3) A test, split by program, for finding and refusing a control across languages, and its results.
<!-- if study = run -->
(4) A study with {{study.n_participants}} users whose criteria, and the sentences that report each possible outcome, were fixed before the first participant.
<!-- end -->
<!-- if study = not run -->
(4) A protocol for a study with users whose criteria, and the sentences that report each possible outcome, are fixed before the first participant.
<!-- end -->
(5) An open-source screen translator in which the tested mechanism is used.
No claim of novelty or of superiority over general translation engines is made.

## 2 Related work
{{author.related_work}}

## 3 System
A Windows tray application reads a chosen screen region: optical character recognition, then a lookup in glossary, translation memory and engines. The foreground process,
window title and site give a domain (`core/context_detector.py`, `core/web_context.py`), which raises or lowers glossary entries by a fixed amount
(`core/glossary.py`). Study A tests the assumption behind that rule, not the whole application.

A prototype of an on-screen guide (`core/guide.py`) translates the label that a pasted instruction names and frames the matching text. Study B tests ways to do that matching. The trained model is not part of the
application. Study C tests the application as a person meets it.

## 4 Method
### 4.1 Study A
**Data.** Vietnamese, Simplified Chinese, Japanese, Korean, French, German, Spanish and Russian translation files of 17 programs at pinned commits, with recorded hashes; 15 of
them have a Vietnamese file and 16 a Korean one. The files are
under GPL-family licences and are not redistributed; a script fetches them. A term has one to three words. Definitions: `UICT_NATURAL_PILOT.md`.

**Task.** One program is held out. From the translations of a term in the other programs, a rule guesses the held-out program's own translation. Only *contested* terms count,
for which the programs, the held-out one included, use at least two answers.

**Rules.** `frequent` takes the most common translation and ignores the domain; in the choice of word senses such a rule is known to be hard to beat [@mccarthy2004]. `context` takes the most common translation within the held-out program's domain. `wrong` does the same with
each other domain, averaged, and shows whether the domain label carries information. `soft` adds {{soft.weight}} extra votes per program of the same domain; the weight was tuned on Vietnamese and Chinese only.

**Statistics.** The English term is the unit, because cases of one term are not independent. Intervals are 95 % bootstrap intervals [@efron1979] over terms; p-values come from a sign-flip permutation
test, with Holm correction [@holm1979] where there are two primary tests. A gain below 5 percentage points (1 point for the soft weight) counts as no useful gain, fixed in advance. A second bootstrap resamples whole held-out programs. It weights cases and not terms, and it does not decide the
verdicts of study A; it shows how far a result depends on single programs.

### 4.2 Study B
**Data and split.** The same files, split by program: nine for training, one to choose the learning rate and the number of epochs, three to calibrate limits, four for the test (evince, gitg, inkscape, audacity). A *screen* is a list of
30 labels that are neighbours in one file; on an *absent* screen the named label is replaced by the next one. The main results use English terms that no training program contains.
RQ6 is tested in Vietnamese and Chinese, RQ7 in the other six languages on the same four programs. RQ8 is tested in all eight languages on six further programs (gnucash, kicad, geany, transmission, poedit, dia), the first
six of a list fixed in advance that had enough labels, with at most 50 screens per program and language.

**Model.** `multilingual-e5-small` [@wang2024] is trained so that an English label lies closer to its translation than to the translations of its neighbours; the word embeddings stay frozen. Three seeds. The baselines are the
encoder as published, offline machine translation followed by string comparison, and the same translations followed by the published encoder. RQ6 uses two translation models, Opus-MT [@tiedemann2020] and NLLB-200 [@nllb2022], RQ7 only NLLB-200.
For RQ8 a second model, the *verifier*, starts from the trained encoder and learns on the same nine programs to tell a label's own translation from similar labels around it. It reads the English label and the label that the
encoder found together, as in the re-ranking of search results [@nogueira2019]. Its score joins the best similarity and the lead over the second label in the decision to answer or to refuse.

**Refusing.** An answer is given only above a limit. The limit is the most lenient one for which the one-sided 95 % Clopper-Pearson bound [@clopper1934] of the share of wrong answers stays at or below 5 % on the calibration programs;
the search goes from strict to lenient and stops at the first failure.

**Criteria.** RQ6: a gain of at least 5 points over the best baseline; and with a limit calibrated on other programs at most 5 % wrong answers while at least 60 % of the present screens get the right one. RQ7, written after the result of
RQ6 and tested on six languages that RQ6 had not scored: the label is among the first three at least 3 points more often than for the best baseline; and it is marked on at least 85 % of the present screens with at most
2.0 marks on average, while at least 40 % of the absent screens stay empty. Every seed must pass. RQ8, written after both results and tested on six
programs that no experiment had used: at its own limit the second model gives at least 5 points more right answers with at most 5 % wrong ones; and it meets the bounds of RQ6. The statistics are those of study A,
with Holm correction over the languages of each question; a result whose interval over programs includes 0 is not claimed for other programs.

### 4.3 Study C
**Task.** Each participant explains 12 labels of three programs (VS Code, LibreOffice, Krita) in Vietnamese: six with the application and six with their usual way of looking things up, which may be a dictionary, a search, a translator, an AI chat or
nothing. Four sequences cross the order of the two conditions with the two sets of labels. The label is visible before the clock starts, so finding a menu is not measured. A task stops after 180 seconds.

**Measures.** The primary measure is the time to a *correct* answer: an answer that is not fully correct counts as 180 seconds, so a tool that makes people fast and wrong cannot win. The second measure is the share of fully correct answers.
Two people score the written answers without knowing participant or condition. Usability is asked with the System Usability Scale [@brooke1996].

**Statistics.** The participant is the unit. Times are compared as a ratio, application / usual way, of geometric means; intervals are 95 % t intervals over participants. Code gives the verdict.

**Criteria**, fixed before the first participant:

| Part | Supported if | Refuted if |
| :-- | :-- | :-- |
| Time (H5a) | the interval of the ratio lies below 1 and the estimate is at most 0.80 | the interval lies above 0.80 |
| Correctness (H5b) | the interval of the difference lies above -15 points | the interval lies below 0 |
| Both (H5) | both parts are supported | one part is refuted |
| Usability (H5c) | the interval of the mean lies above 68 | the interval lies below 68 |

Everything else is "not shown", which is neither a trend nor partial support. Below 12 participants with at least four tasks in each condition no verdict is given. The value 68 is the mean score of 500 products [@sauro2013]. H5c is reported next to
H5 and cannot rescue it. In a simulation with assumed effects, 24 participants show a saving of 40 % at unchanged correctness in 83 % of the studies and one of 30 % in 64 %; a smaller gain would often be missed.

**Sample.** The target is 24 adults who read Vietnamese and some English and use a computer at least weekly. They are relatives of the author and friends of these relatives, at most four from one household or circle of friends:
a sample of acquaintances, not of users in general. Recruiting stops at 24 or on a closing date set beforehand, and the data are analysed once, after that.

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

![Study A: change in matches when a rule follows the domain, with 95 % intervals](../../assets/charts/rq1-context.svg)

*Figure 1. The main comparisons of study A. No rule reaches the gain that was required.*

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

![Study B: how often the right label is found, best baseline and trained encoder](../../assets/charts/rq6-rq7-finding.svg)

*Figure 2. Finding the named label: first choice (RQ6) and among the first three (RQ7, next section).*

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

Every interval of the gain over programs lies above 0. Marks at or above the calibrated limit, one value per seed:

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
The encoder's answer is checked by a model that reads the wanted and the found label together. Both arms give the same answers and differ in when they refuse. First the gain: present screens answered right, mean of three seeds.

| | Terms | Without | With | Gain, points | Holm p | Verdict on the gain |
| :-- | --: | --: | --: | --: | --: | :-- |
| Vietnamese | {{refusing.vi.n_terms}} | {{refusing.vi.rate_a}} | {{refusing.vi.rate_b}} | {{refusing.vi.effect}} | {{refusing.vi.p_holm}} | {{refusing.vi.verdict_a}} |
| Chinese | {{refusing.zh_CN.n_terms}} | {{refusing.zh_CN.rate_a}} | {{refusing.zh_CN.rate_b}} | {{refusing.zh_CN.effect}} | {{refusing.zh_CN.p_holm}} | {{refusing.zh_CN.verdict_a}} |
| Japanese | {{refusing.ja.n_terms}} | {{refusing.ja.rate_a}} | {{refusing.ja.rate_b}} | {{refusing.ja.effect}} | {{refusing.ja.p_holm}} | {{refusing.ja.verdict_a}} |
| Korean | {{refusing.ko.n_terms}} | {{refusing.ko.rate_a}} | {{refusing.ko.rate_b}} | {{refusing.ko.effect}} | {{refusing.ko.p_holm}} | {{refusing.ko.verdict_a}} |
| French | {{refusing.fr.n_terms}} | {{refusing.fr.rate_a}} | {{refusing.fr.rate_b}} | {{refusing.fr.effect}} | {{refusing.fr.p_holm}} | {{refusing.fr.verdict_a}} |
| German | {{refusing.de.n_terms}} | {{refusing.de.rate_a}} | {{refusing.de.rate_b}} | {{refusing.de.effect}} | {{refusing.de.p_holm}} | {{refusing.de.verdict_a}} |
| Spanish | {{refusing.es.n_terms}} | {{refusing.es.rate_a}} | {{refusing.es.rate_b}} | {{refusing.es.effect}} | {{refusing.es.p_holm}} | {{refusing.es.verdict_a}} |
| Russian | {{refusing.ru.n_terms}} | {{refusing.ru.rate_a}} | {{refusing.ru.rate_b}} | {{refusing.ru.effect}} | {{refusing.ru.p_holm}} | {{refusing.ru.verdict_a}} |

Then the use: with the second model, one value per seed, against the bounds of 5 % wrong and 60 % right.

| | Wrong among answers | Right on present screens | Verdict on use | At equal error: without / with |
| :-- | --: | --: | :-- | --: |
| Vietnamese | {{refusing.vi.wrong_share}} | {{refusing.vi.present_right}} | {{refusing.vi.verdict_b}} | {{refusing.vi.reach}} |
| Chinese | {{refusing.zh_CN.wrong_share}} | {{refusing.zh_CN.present_right}} | {{refusing.zh_CN.verdict_b}} | {{refusing.zh_CN.reach}} |
| Japanese | {{refusing.ja.wrong_share}} | {{refusing.ja.present_right}} | {{refusing.ja.verdict_b}} | {{refusing.ja.reach}} |
| Korean | {{refusing.ko.wrong_share}} | {{refusing.ko.present_right}} | {{refusing.ko.verdict_b}} | {{refusing.ko.reach}} |
| French | {{refusing.fr.wrong_share}} | {{refusing.fr.present_right}} | {{refusing.fr.verdict_b}} | {{refusing.fr.reach}} |
| German | {{refusing.de.wrong_share}} | {{refusing.de.present_right}} | {{refusing.de.verdict_b}} | {{refusing.de.reach}} |
| Spanish | {{refusing.es.wrong_share}} | {{refusing.es.present_right}} | {{refusing.es.verdict_b}} | {{refusing.es.reach}} |
| Russian | {{refusing.ru.wrong_share}} | {{refusing.ru.present_right}} | {{refusing.ru.verdict_b}} | {{refusing.ru.reach}} |

*Without* and *With* are the shares of present screens answered right, each arm at its own calibrated limit. Part of the gain comes from limits that were stricter than necessary for the first arm. The last column of the second table removes this: it is
the share answered right at the limit that gives exactly 5 % wrong answers on the test data. It uses the solutions, so it compares the arms and is not a rate that a user would get.
In Vietnamese a seed for which no limit was found counts as giving no answers, so the verdict on the gain says little there. The first arm, too, gave more than 5 % wrong answers with some seeds in Chinese and Spanish. Every interval of the gain over programs lies above 0.

![Study B: right answers with the second model, one dot per training seed](../../assets/charts/rq8-refusing.svg)

*Figure 3. The second model against the bound for use. In no language do all seeds meet both bounds.*

<!-- if study = run -->
<!-- if build = rehearsal -->
## 7 Results of study C (SYNTHETIC - NEVER CITE)
<!-- end -->
<!-- if build != rehearsal -->
## 7 Results of study C
<!-- end -->
### 7.1 Sessions
Sessions ran from {{record.first_session}} to {{record.last_session}} with version {{record.app_version}} of the application. Recruiting stopped because of this reason fixed in advance: {{record.stopped_because}} (closing date {{record.closing_date}}).
The data hold {{study.n_participants}} participants from {{study.groups}} households or circles of friends, the largest with {{study.largest_group}} people. {{study.n_included}} of them count for the verdict; {{study.n_excluded}} had
too few finished tasks. Not among them: {{record.n_pilot}} pilot participants, {{record.n_knew_labels}} who had been told the labels, and {{record.n_withdrawn}} who withdrew. Single tasks left out because of an interruption from outside: {{record.n_tasks_left_out}}.
Age: {{study.age_band}}. Computer use: {{study.computer_use}}. Participants who began with the application / with their usual way: {{study.order}}.

Agreement of the two scorers before discussion: kappa {{record.scorer_kappa}} [@cohen1960] on {{record.n_double_scored}} answers. Deviations from the protocol: {{record.deviations}}
<!-- if record.answer_key_checked = no -->
**No native speaker who knows the programs had confirmed the answer key**, so the scores rest on a key drafted by an AI assistant.
<!-- end -->

### 7.2 RQ5: time and correctness
<!-- if study.H5 != insufficient data -->
| | Result [95 % interval] | Verdict |
| :-- | --: | :-- |
| Time to a correct answer, application / usual way | {{study.time_ratio}} | {{study.time}} |
| Share of correct answers, application minus usual way, points | {{study.success_difference}} | {{study.success}} |
| **Both (H5)** | | **{{study.H5}}** |

<!-- end -->
<!-- if study.H5 = supported -->
H5 is supported. The estimated saving of time reaches the 20 % that was required, the interval excludes that there was no saving, and a loss of 15 points or more in correct answers is excluded. How large the saving is remains
as uncertain as the interval is wide.
<!-- end -->
<!-- if study.H5 = not shown -->
H5 is not shown. The study can say neither that the application helps nor that it does not. This is not a trend and not partial support.
<!-- end -->
<!-- if study.H5 = refuted -->
H5 is refuted: the application did not help in the way that was fixed in advance.
<!-- end -->
<!-- if study.H5 = insufficient data -->
No verdict is given, because fewer than 12 participants finished enough tasks. The numbers below only describe this group.
<!-- end -->
<!-- if study.time = refuted -->
The interval of the time lies above 0.80, so a saving of 20 % or more is excluded for this sample.
<!-- end -->
<!-- if study.success = refuted -->
Fewer answers were correct with the application, and the interval of this loss does not include 0.
<!-- end -->

Checks fixed in advance, which do not decide the verdict:

| | Result [95 % interval] |
| :-- | --: |
| Time ratio, labels instead of participants as the unit | {{study.time_ratio_over_tasks}} |
| Time ratio, groups of acquaintances as the unit | {{study.time_ratio_over_groups}} |
| Correct answers, groups as the unit, points | {{study.success_over_groups}} |
| Time ratio without the penalty for wrong answers | {{study.time_ratio_wrong_answers_not_penalised}} |
| Time ratio, only labels that the participant did not know | {{study.time_ratio_without_known_labels}} |
| Correct answers if partly right counts, points | {{study.partly_right}} |

<!-- if study.tasks_include_1 = yes -->
The interval over labels includes 1, so nothing is claimed for labels other than these 12.
<!-- end -->
<!-- if study.groups_include_1 = yes -->
The interval over groups includes 1, so any difference in time rests on a few groups of acquaintances.
<!-- end -->
As a description of everybody who took part: the median time was {{study.median_time_tool}} with the application and {{study.median_time_manual}} without it (Wilcoxon p {{study.wilcoxon_p}}); the mean share of correct answers was
{{study.success_tool}} and {{study.success_manual}} (Wilcoxon p {{study.success_wilcoxon_p}}).

### 7.3 Usability
<!-- if study.sus != insufficient data -->
The mean SUS score was {{study.sus_mean}}. Verdict against 68: {{study.sus}}.
<!-- end -->
<!-- if study.sus = insufficient data -->
Too few participants filled in the SUS for a verdict.
<!-- end -->
This is weak evidence in either case: the Vietnamese wording is not a validated translation, and people who know the author may be kind.
In interviews in Bangalore, people were about 2.5 times more likely to prefer the one of two identical versions that they took for the interviewer's own [@dell2012].

<!-- end -->
<!-- if study = not run -->
## 7 Results of study C
NOT RUN. This section is filled in from the analysis of the sessions. Until then nothing here says that the application helps its users.

<!-- end -->
## 8 Discussion
{{author.discussion}}

## 9 Threats to validity
### 9.1 Study A
* **A corrected analysis.** The first analysis of RQ1b chose its cases in a way that was biased against `context`. An impossible result in the tuning step exposed it; its numbers were withdrawn and the
  experiment was run again (`QUESTIONS.md`, fourth entry of 2026-12-24).
* **Order of writing.** The criteria of study A were written before each run, but they entered the public history together with the results, so a reader cannot check the order. The criteria of RQ6 to RQ8 were published before their test runs.
* **Not blind.** A pilot on the same files had shown the direction before RQ1b was written. RQ1d reuses languages already seen.
* **Labels.** The domains were assigned by an AI assistant. The meanings in RQ1d were chosen by a rule and checked by no person.
* **Strict measure.** Exact match counts a synonym as wrong, in every arm.
* **Few programs per domain.** In Vietnamese the intervals over programs include 0. In Chinese, on the six new languages and on both sets of RQ1d they lie below 0 for `context` minus `frequent`: there the hard rule may be
  worse, not only useless. No gain is hidden by the choice of the term as the unit.
### 9.2 Study B
* **Lists, not screens.** Icons, recognition errors and position are missing. Nothing here shows that the guide works on a desktop.
* **Data seen before.** The published encoder and the translation models may have been trained on these same public translations; the data of the encoder include about 160 million translation pairs [@wang2024]. Our own split protects only against our own training.
* **Few test programs.** RQ6 and RQ7 rest on four, RQ8 on six. In RQ6 and RQ7 two of them hold most of the cases, and GNOME programs share translators. The languages of RQ7 are new to the test; the programs and their English labels are not.
* **RQ7 and RQ8 follow from RQ6.** They were suggested by a refuted hypothesis and an exploratory look at the errors. RQ8 was tested on new programs, RQ7 on new languages only.
* **Limits do not carry over well.** In RQ8 several limits that kept the wrong answers below 5 % on the calibration programs exceeded it on the new ones. The bound promises 5 % only for data drawn like the calibration data, and a new program is not. That
  a model judges itself badly outside its domain is known from question answering [@kamath2020].
* **Baselines.** Google, the default engine of the application, was not among them. Opus-MT, the better translation model for Chinese in RQ6, was left out of RQ7.
* **Development numbers.** The runs on the development and calibration programs that shaped RQ8 are described in `QUESTIONS.md`; their output was not kept, so only the test can be checked from the repository.

### 9.3 Study C
* **The author ran it.** The author of the application led the sessions, and the AI assistant that wrote most of its code also drafted the labels. Scoring without knowing the condition and a fixed script reduce this; they do not remove it.
* **Acquaintances.** The participants know the author or each other. They may want to please, and people of one household resemble each other, so the interval over participants may be too narrow.
* **Twelve labels of three programs** do not stand for all labels. None of them is in the bundled database of the application.
* **The usual way is a mixture.** It may include the same online translator that the application calls. That is the honest comparison, and it can make a difference small.
* **What a mean hides.** The application may help one age group only. The study is too small to test this.

### 9.4 What was not tested
* **Text recognition on real screens (RQ3) was not run.** A design exists, but no set of real screenshots. This paper therefore draws no conclusion about how well the application reads real screens. In study C a label that is read wrongly
  costs the application time and correct answers, but such errors are not measured on their own.
* **Mechanisms checked on synthetic data only.** The translation memory (RQ2) and watch mode (RQ4). They are not evidence, and no number of them is given.
* **Other comparisons.** A glossary that a user wrote for one program; machine translation or language models as baselines in study A.

## 10 Ethics and AI assistance
Studies A and B use no personal data.
<!-- if study = run -->
Study C was done with adults who gave informed consent and could withdraw. Data are kept under anonymous codes, no screen was recorded, and only totals are published. {{record.ethics}}
<!-- end -->
<!-- if study = not run -->
Study C will be done with adults who give informed consent and can withdraw. No participant data exist.
<!-- end -->

An AI assistant (Claude, Anthropic) wrote most of the code of the application and of the experiments. It also proposed the hypotheses and criteria of the three studies, ran studies A and B, and drafted this paper except for the passages that the
author wrote: the abstract, the motivation, related work, the discussion, this section's last paragraph and the conclusion. The wording of the questionnaires and the answer key of study C were drafted by the assistant too. The criteria of RQ7, RQ8 and RQ5 were published by the author
before the runs. Details: `docs/AI_ASSISTANCE.md`.

{{author.own_part}}

## 11 Conclusion
{{author.conclusion}}

## Reproducibility
Each result file records commit, environment, seed and input hashes. The commit recorded for RQ8 (`8d1ad86`) is a local one that is not in the public history: it is the published commit `0b4594c` plus the list of pinned files
(`data/uict_natural/sources_refusal.json`). Commands (`<dir>` is a folder outside the repository):

```text
python -m experiments.x1_natural --po-dir <dir>
python -m experiments.x1_soft test --po-dir <dir>
python -m experiments.x1_senses run --po-dir <dir>
python -m experiments.x7_guide test --po-dir <dir> --models <dir>
python -m experiments.x8_shortlist --po-dir <dir> --models <dir>
python -m experiments.x9_verify test --po-dir <dir> --new-dir <dir> --models <dir>
<!-- if study = run -->
python study/analyze.py --data study/data
<!-- end -->
python scripts/build_report.py
```

The trained weights are identified by their SHA-256 in `experiments/configs/x7_guide.json` and `x9_verify.json`; they are not in the repository.
<!-- if study = run -->
The data files of study C are not published, to protect the participants; the analysis records their SHA-256.
<!-- end -->

## References
{{references}}
