# User study protocol (RQ5) - run by the owner

**Status: toolkit only. No study has been run; the repository contains no participant data.**
All Vietnamese wording (consent, SUS, task cards) is an AI draft and must be validated by you / a native reviewer.

## 1. Question and design
Do people complete UI-terminology tasks faster and more correctly with the tool than with their usual manual lookup,
and how usable do they rate it (SUS)? **Within-subject**, counterbalanced: each participant does half of the tasks with the
tool and half with the manual baseline (their own browser, dictionary or translator of choice, written down).
Counterbalancing: participants alternate which condition comes first (A-B / B-A) and the task-to-condition assignment is
swapped between the two groups (task set 1 with tool for odd participants, with manual for even ones).

**Order counterbalancing (how to do it and how it is checked).** Assign participants to the two sequences in strict alternation
(P01 tool-first, P02 manual-first, P03 tool-first, ...) so that the numbers differ by at most 1 at any time; do not choose
the sequence by who "seems comfortable". Record in `tasks.csv` the optional column `order` = the order in which that participant
did the task (1, 2, 3, ...). `python study/analyze.py` then reports how many participants did the tool first / the manual
baseline first and adds a note when they differ by more than 1; without the `order` column it says that order effects
cannot be checked. Counterbalancing spreads learning and fatigue across conditions but does not remove them: with fewer than
about 12 participants the order groups are too small to test for an order effect, so it is only reported descriptively.
Every task should be done under BOTH conditions across participants; the script lists tasks done under one condition only
(their difficulty would be confounded with the condition).

## 2. Participants
Adults (18+) who can read English UI text and Vietnamese; target **pilot n >= 3, then n >= 12**. Recruit from classmates /
online communities; no payment-dependent pressure; no one the owner grades or supervises. Under-18 participants require a
guardian / school consent and are best left out.

## 3. Materials
`task_cards.md` (9 cards, 3 applications: VS Code, LibreOffice, Krita - all free, so every participant can install them),
`scoring_rubric.md`, `sus_EN.md` / `sus_VI.md`, `consent_EN.md` / `consent_VI.md`, `answer_key_DRAFT.md` (not shown to participants).

## 4. Procedure (about 35 minutes)
1. Consent (read aloud + signature or typed agreement). Assign an anonymous id (`p01`...). Do not write names beside ids.
2. 3-minute demonstration of the tool (hotkey, drag, popup); the participant tries once on a neutral screen.
3. Tasks: for each card the participant opens the application, finds the target, and writes (or says) what it means / does in
   Vietnamese. Start the timer when the card is read; stop at the written answer. Cap 3 minutes per card (record 180 s, score as
   given). The facilitator never hints.
4. SUS questionnaire after the tool condition (10 items).
5. Short debrief: what was confusing; may withdraw data now.

## 5. Scoring (blind)
Photograph / copy only the participant's *answers* (text), strip ids and condition, shuffle, and let a second person score with
`scoring_rubric.md` (0 / 1 / 2). Record the scorer id. Only after scoring join scores to conditions in `tasks.csv`.

## 6. Privacy and data minimisation
* Anonymous ids only; no screen recording; **no screen content is stored**; the optional session logger (off by default) stores
  action names and timestamps only.
* Keep the consent sheets (paper / separate folder) apart from the CSVs. Right to withdraw until the data are analysed.
* No data go into the repository: `study/data/` is git-ignored.

## 7. Data files (`study/data/`)
`tasks.csv`: `participant_id, task_id, condition (tool|manual), time_s, score (0|1|2)` plus optional `order, scorer_id`
(`order` is needed for the counterbalancing check in section 1).
`sus.csv`: `participant_id, q1 ... q10` (1-5), optional `language`.
Analysis: `python study/analyze.py --data study/data`. Fixtures in `study/example_data/` are **SYNTHETIC - NEVER CITE**.

## 8. Power and threats to validity (honest note)
* **Success is analysed per participant.** The pooled success rate over all tasks is descriptive only (participants who did more
  tasks weigh more; the tasks of one participant are not independent). The script reports each participant's success rate per
  condition and tests the paired per-participant difference (exact Wilcoxon, bootstrap CI of the mean difference).
* n = 12 in a within-subject design can detect only large effects; the exact Wilcoxon test cannot reach p < 0.05 with fewer than
  6 non-zero pairs. Report effect sizes and bootstrap CIs, not just p.
* Internal: learning effects (mitigated by counterbalancing, not removed); the facilitator is the developer (experimenter bias:
  use a script, do not hint); task cards were written by the developer and may favour the tool.
* Construct: time-to-answer and a 0/1/2 rubric measure terminology correctness only, not comprehension of a whole screen.
* External: small convenience sample of students; three applications; Vietnamese target only.
* SUS: Brooke (1996); the Vietnamese version here is *not* a validated instrument.
