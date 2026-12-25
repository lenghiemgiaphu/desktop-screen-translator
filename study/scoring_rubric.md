# Scoring rubric (blind scorer)

For each answer, compare with `answer_key_DRAFT.md` (confirmed by a native speaker before scoring) and give:
* **2** - the meaning in that application is correct and understandable in Vietnamese.
* **1** - partly right (correct general word but wrong sense for the application, or missing the key point).
* **0** - wrong, a different sense, a refusal / no answer, or a literal word-by-word translation that does not convey the meaning.

Rules: spelling / diacritic mistakes do not reduce the score unless the meaning changes; the scorer never sees the
participant id or the condition; ties between two scorers are resolved by discussion and the disagreement is recorded
(`study/collect.py compare` computes Cohen's kappa). An empty answer is 0 and is not shown to the scorers; kappa covers the written answers only.
