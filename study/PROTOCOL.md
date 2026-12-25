# User study protocol (RQ5) - run by the owner

**Status: toolkit only. No study has been run; the repository contains no participant data.**
All Vietnamese wording (consent, SUS, task cards) is an AI draft and must be validated by you / a native reviewer.

Hypotheses, margins and verdict rules are in `docs/research/QUESTIONS.md` (RQ5). This file says how to run the sessions.

## 0. Checklist before the first main session
1. Check every path and wording in `task_cards.md` on the installed versions, and write the versions down.
2. Have a native speaker who knows the three programs confirm `answer_key_DRAFT.md`, the consent form and the Vietnamese SUS.
3. If you study at a school or university, ask whether it requires an ethics approval. Do this first; it can take weeks.
4. Run 3 to 5 pilot sessions. Change cards, wording and timing as needed. Pilot data stay in `study/data/pilot/` and never enter the analysis.
5. Write down the closing date of recruitment and the app version, commit them with the final cards, and change nothing after that.
6. Make the schedule once and keep it: `python study/plan.py schedule --participants 24 > study/data/schedule.csv`.

## 1. Design
Do people reach a correct explanation of an interface label sooner with the tool than with their usual way of looking things up,
without losing correctness? **Within-subject**: each participant does one set of 6 cards with the tool and the other set without it.
The schedule crosses which condition comes first with which set is done with the tool. This gives four sequences, and each block of four
participants contains every sequence once, in random order. Take the next free line for each new participant; never choose a
sequence for a person. If someone does not come, the next person takes that line.
Counterbalancing spreads learning and fatigue across the conditions; it does not remove them.

## 2. Participants
Adults (18+) who read Vietnamese and some English. **Target 24**, at least 12 complete ones for any verdict; numbers divisible by 4 keep
the sequences balanced. Nobody you grade or supervise, and nobody who has used the tool or helped to build it. Do not turn people away for
knowing a program already; it is recorded per card. Leave out people under 18 unless your school has approved it and a guardian has signed.

**Relatives and their friends** may take part (the owner's plan of 2026-12-25: during the Tet holiday of 2027). It is a sample of acquaintances, and the
paper must say so. These rules were added for it:
* **Who.** The participant uses a computer at least once a week and reads short English words. Ask this before the invitation, not after a
  poor session. Age is no reason to leave out an adult.
* **Free choice.** Say that no is a normal answer and that you will not ask twice. Do not let an older relative sign someone up. Nobody is told
  how another person did, not even as a joke at dinner.
* **Honest answers.** Say: "I need to find out whether this helps. If it does not, that is just as useful to me." Do not say that you hope it works
  or that it is for a university application until the session is over.
* **Groups.** People of one household, or friends invited by the same person, form a group (`g01`, `g02`, ...). At most 4 people per group, so that 24
  people come from at least 6 groups.
* **No leaks.** One person at a time in a closed room. Test one household on the same day, one after the other, and ask each person not to
  talk about the labels until everyone is done. Ask at the start: "Has anybody told you what the words are?" Whoever knows them is left out
  and counted; the next person takes that line of the schedule.
* **Number.** 24 is fixed now. Many more volunteers are no reason to go on: stopping or continuing after a look at the data makes chance results look
  real. To test more people, change the number **before** the first main session.
* **Pilot before the holiday**, with 3 to 5 other people (classmates), so that the cards are final when you travel.

## 3. Materials
`task_cards.md` (12 cards; VS Code, LibreOffice, Krita), `answer_key_DRAFT.md` (never shown to participants), `scoring_rubric.md`,
`consent_VI.md` / `consent_EN.md`, `sus_VI.md` / `sus_EN.md`. One computer, used by everybody, with the three programs in English.

**State of the tool, the same for everyone:** the released version, a new empty profile before **each** participant (no history, glossary,
memory or cache of earlier people), no packs, default engine, target language Vietnamese, internet on.

## 4. Session (about 45 minutes)
1. Consent. Give the anonymous id from the schedule. Do not write names beside ids.
2. Demonstrate the tool for 3 minutes by a fixed script; the participant tries it on two labels that are not on the cards.
3. Ask for the age band (18-29, 30-49, 50+) and how often they use a computer (daily, weekly). Ask how the participant usually looks up such words and write it down. In the usual-way condition everything is allowed that they
   normally use, on this computer or their phone: dictionary, search, translator, AI chat, or nothing. Only this tool is not.
4. Do the 12 cards in the order of the schedule. For each card:
   * open the program so that the label is **visible before the timer starts**; finding the menu is not what is measured;
   * point at the label, say "What does this do in this program?" and start the timer;
   * stop when the participant says "done" after writing one line in Vietnamese. After 180 seconds stop and score what is there;
   * then ask "Did you already know this label before today?" and record 1 or 0.
   With the tool they may also use nothing, but no other source. Never hint, never say whether an answer is right.
   If the tool fails, the timer runs on; write it in `note`.
5. SUS after the last card, about the tool only. Leave the room or turn away while it is filled in.
6. A short talk: what was confusing? The participant may withdraw the data now.

## 5. Scoring (blind)
Copy the written answers into one list without id and condition, and shuffle it. Two people score it separately with `scoring_rubric.md`
(0 / 1 / 2); at least one of them must not have been in the sessions. Report their agreement (Cohen's kappa), settle differences by
discussion, and only then join the scores to `tasks.csv`. Do not run `analyze.py` on the main data before this point.

## 6. Privacy and data minimisation
* Anonymous ids only; no screen recording; **no screen content is stored**; the optional session logger (off by default) stores
  action names and timestamps only.
* Keep the consent sheets (paper / separate folder) apart from the CSVs. Right to withdraw until the data are analysed.
* The tool sends the text of the captured label to its online translation engine; the consent form says so. Open only empty or sample files.
* Relatives can recognise each other in a small sample: publish no row, quote or age of a single person, only totals.
* No data go into the repository: `study/data/` is git-ignored.

## 7. Data files (`study/data/`)
`tasks.csv`: `participant_id, order, task_id, condition (tool|manual), time_s, score (0|1|2), known_before (0|1), note`. The first four
columns come from the schedule. Leave out the row of a task that was interrupted from outside, and write down that you did.
`sus.csv`: `participant_id, q1 ... q10` (1-5), optional `language`.
`participants.csv`: `participant_id, group, age_band, computer_use`. No names, no family relation. Keep the list of who is who with the consent sheets.
Analysis: `python study/analyze.py --data study/data`. Fixtures in `study/example_data/` are **SYNTHETIC - NEVER CITE**.

## 8. Limits
The expected power, the exclusions and the threats to validity are in RQ5 of `docs/research/QUESTIONS.md`. In short: 24 people can show a
large gain, not a small one; the developer runs the sessions; 12 labels and a circle of acquaintances do not stand for everyone; and the
Vietnamese SUS is **not** a validated instrument (original: Brooke 1996).
