# UICT-Natural: feasibility pilot

Question: do human translators of open-source programs translate the same short English UI term differently often enough, because of
its **meaning**, to replace the AI-drafted UICT items (RQ1, threat 7)?

Status: definitions and gate below were written on 2026-12-24 **before any count was made**. Results are added under "Result" afterwards.

## Sources
PO files at pinned commits, listed in `data/uict_natural/sources.json` with their SHA-256. All programs are under GPL-family licences and
this repository is MIT, so the PO files and strings extracted in bulk are **not** committed; the script downloads or reads them locally.

## Definitions (per target language: vi, zh-CN)
* **Term**: a `msgid` after NFKC, without mnemonic marks (`_`, `&`), trailing `...`, `…` or `:`, compared without case. Kept if it has 1 to 3
  words, at most 40 characters, and only letters, spaces and hyphens. Fuzzy, obsolete and empty entries and answers equal to the term are dropped.
* **Answer set** of a program for a term: its normalised translations (same clean-up; Chinese `(F)` mnemonics removed; Vietnamese tone
  placement `hoà` / `hòa` unified). A program has several answers when `msgctxt` separates them.
* **Shared**: answered by at least 2 programs. **Divergent**: two programs of different domains have disjoint answer sets.
* **Supported**: two domains with disjoint answers, where in each domain at least 2 programs share an answer.
* **Declared**: one program gives different answers to the same term under different `msgctxt`; its developers marked the ambiguity.
* **Doubly divergent**: the same pair of programs of different domains disagrees in both vi and zh-CN.

## Why divergence is not yet ambiguity
Two translators may choose synonyms. Two checks:
1. **Style baseline.** Disagreement rate of program pairs within a domain versus across domains, averaged per term, with a bootstrap over terms.
   If the rates are alike, the domain explains nothing and the disagreement is style.
2. **Screening.** A random sample (seed 1234) of 60 divergent terms per language is labelled `sense`, `synonym` or `error`. Labels by an AI assistant
   are a **screening aid, not evidence**, and are never used as gold data.

## Gate (fixed in advance)
* **Go** if, in at least one language, (lower 95 % Wilson bound of the `sense` share in the sample) x (number of divergent terms) >= 100.
* **Narrow** (declared and doubly divergent terms only) if the gate fails but those two sets together hold >= 100 terms.
* **Stop** and look for another source otherwise.

## Result (2026-12-24)
17 programs (15 with Vietnamese). Reproduce with `python scripts/uict_natural_pilot.py fetch` and `count`, both with `--po-dir <folder outside the repo>`.

| | vi | zh-CN |
| :-- | --: | --: |
| Terms / shared | 27130 / 2060 | 31355 / 2596 |
| Divergent | 913 | 837 |
| Supported | 11 | 8 |
| Declared | 413 | 283 |
| Disagreement within a domain / across domains | 43.2 % / 49.9 % | 32.0 % / 35.6 % |
| Difference, 95 % CI (points) | 6.8 [3.6, 9.6] | 3.6 [1.2, 6.1] |
| Same, only pairs inside the GNOME team | 8.5 [2.4, 14.9] | 4.7 [0.3, 9.4] |
| Same, all other pairs | 7.4 [4.0, 10.7] | 3.4 [0.7, 6.2] |
| AI screening: `sense` in the sample of 60 | 9 | 14 |
| Gate: lower Wilson bound x divergent terms (needs 100) | 73.9 | 120.9 |

Doubly divergent: 441 terms. Declared or doubly divergent: 928.

**Gate: Go, but only through zh-CN and only just.** Without the 4 zh-CN labels marked borderline the value is 78.0, below the gate. The labels
(`data/uict_natural/screening_ai.json`) were made by one AI assistant that knew the gate, so this must not be cited as a finding.

**What the pilot shows**
1. Most divergence is style, not meaning: programs of the *same* domain already disagree on 32 to 43 % of the shared terms.
2. The domain does carry some information, 3 to 9 points, also when the translation team is held constant. A context effect measured on natural data
   will therefore probably be small. This is an exploratory reading, not a test of H1.
3. "Supported" terms are too few (11 and 8, some of them only synonyms) to build a gold set by agreement between programs.

**Consequence for X1 v2 (proposal; run later the same day, see `QUESTIONS.md`, RQ1b and RQ1c).** Do not label senses. Hold out one program at a time and predict its human translation from the other programs:
same-domain programs (context) versus the most frequent translation overall (no context) versus a deliberately wrong domain. The gold is then a human
translation that neither the app nor the assistant wrote, and style noise affects all arms alike. Limits: programs are few per domain, domains were
assigned by the assistant, some PO files are old (2007 to 2014), and some translations are plain errors.
