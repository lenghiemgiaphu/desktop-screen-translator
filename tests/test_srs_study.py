"""SM-2 scheduling (known intervals), queue, session, stats and quiz - all with an injected clock."""
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from core.glossary import Glossary
from core.srs import (MIN_EASE, START_EASE, SrsState, StudyCard, StudySession, build_queue, parse_due,
                      preview_intervals, schedule, state_from_entry)
from core.study import (ReviewLog, available_modes, cards_from_entries, compute_stats, entry_to_card, face_for,
                        make_quiz)

D0 = date(2026, 1, 1)


class Sm2Tests(unittest.TestCase):
    def test_known_interval_sequence_for_good_answers(self):
        state, today, seen = SrsState(), D0, []
        for _ in range(5):
            state = schedule(state, "good", today)
            seen.append(state.interval)
            today = state.due
        # SM-2: 1, 6, then x ease (2.5; "good" = quality 4 keeps it unchanged)
        self.assertEqual(seen, [1, 6, 15, 38, 95])

    def test_easy_raises_ease_and_hard_lowers_it(self):
        s = schedule(SrsState(), "easy", D0)
        self.assertAlmostEqual(s.ease, 2.6)
        h = schedule(SrsState(), "hard", D0)
        self.assertAlmostEqual(h.ease, 2.36)

    def test_the_grade_changes_the_interval_from_the_third_review_on(self):
        for reps, interval, expected in ((0, 0, (1, 1, 1)), (1, 1, (6, 6, 6)), (2, 6, (14, 15, 16))):
            preview = preview_intervals(SrsState(D0, interval, 2.5, reps, 0), D0)
            self.assertEqual((preview["hard"], preview["good"], preview["easy"]), expected)

    def test_ease_never_drops_below_the_floor(self):
        state = SrsState(D0, 10, 1.31, 5, 0)
        for _ in range(10):
            state = schedule(state, "hard", D0)
        self.assertGreaterEqual(state.ease, MIN_EASE)

    def test_again_restarts_and_counts_a_lapse_without_touching_ease(self):
        state = SrsState(D0, 30, 2.2, 6, 0)
        lapsed = schedule(state, "again", D0)
        self.assertEqual((lapsed.reps, lapsed.interval, lapsed.lapses, lapsed.ease), (0, 1, 1, 2.2))
        self.assertEqual(lapsed.due, D0 + timedelta(days=1))

    def test_failing_a_new_card_is_not_a_lapse(self):
        self.assertEqual(schedule(SrsState(), "again", D0).lapses, 0)

    def test_unknown_grade_is_rejected(self):
        with self.assertRaises(ValueError):
            schedule(SrsState(), "perfect", D0)

    def test_preview_matches_actual_scheduling(self):
        state = SrsState(D0, 6, 2.5, 2, 0)
        preview = preview_intervals(state, D0)
        for grade, days in preview.items():
            self.assertEqual((schedule(state, grade, D0).due - D0).days, days)
        self.assertEqual(preview["again"], 1)

    def test_state_round_trips_through_entry_fields(self):
        state = schedule(schedule(SrsState(), "good", D0), "good", D0 + timedelta(days=1))
        fields = state.to_fields(D0)
        self.assertEqual(state_from_entry({**fields}), state)

    def test_garbage_entry_values_fall_back_to_a_new_card(self):
        state = state_from_entry({"due": "not a date", "interval": -3, "ease": "x", "reps": True})
        self.assertEqual((state.due, state.interval, state.ease, state.reps), (None, 0, START_EASE, 0))
        self.assertIsNone(parse_due(""))
        self.assertEqual(parse_due("2026-03-04T10:00:00"), date(2026, 3, 4))


def card(eid, due=None, **kw):
    return StudyCard(eid, SrsState(due, 5 if due else 0), kw.get("context", ""), tuple(kw.get("tags", ())),
                     kw.get("starred", False))


class QueueTests(unittest.TestCase):
    def test_due_first_most_overdue_first_then_limited_new(self):
        cards = [card("n1"), card("n2"), card("n3"), card("d_old", D0 - timedelta(days=5)),
                 card("d_today", D0), card("future", D0 + timedelta(days=2))]
        q = build_queue(cards, D0, new_limit=2, rng=random.Random(1))
        ids = [c.entry_id for c in q]
        self.assertEqual(ids[:2], ["d_old", "d_today"])
        self.assertEqual(len(ids), 4)
        self.assertNotIn("future", ids)

    def test_review_limit_and_zero_limits(self):
        cards = [card(f"d{i}", D0 - timedelta(days=i)) for i in range(10)]
        self.assertEqual(len(build_queue(cards, D0, review_limit=3)), 3)
        self.assertEqual(build_queue(cards, D0, review_limit=0, new_limit=0), [])

    def test_filters(self):
        cards = [card("a", starred=True, tags=["x"], context="ide"), card("b", tags=["y"], context="office")]
        rng = random.Random(0)
        self.assertEqual([c.entry_id for c in build_queue(cards, D0, only_starred=True, rng=rng)], ["a"])
        self.assertEqual([c.entry_id for c in build_queue(cards, D0, tags=["Y"], rng=rng)], ["b"])
        self.assertEqual([c.entry_id for c in build_queue(cards, D0, context="ide", rng=rng)], ["a"])

    def test_starred_new_cards_come_first(self):
        cards = [card("a"), card("b"), card("s", starred=True)]
        self.assertEqual(build_queue(cards, D0, new_limit=1, rng=random.Random(3))[0].entry_id, "s")


class SessionTests(unittest.TestCase):
    def make(self, cards):
        t = {"now": 0.0}
        sess = StudySession(cards, clock=lambda: D0, timer=lambda: t["now"])
        return sess, t

    def test_walks_the_queue_and_collects_updates(self):
        sess, t = self.make([card("a"), card("b")])
        t["now"] = 4
        sess.answer("good")
        t["now"] = 10
        sess.answer("easy")
        self.assertTrue(sess.finished)
        s = sess.summary
        self.assertEqual((s.reviewed, s.new_cards, s.correct, s.again), (2, 2, 2, 0))
        self.assertAlmostEqual(s.seconds, 10)
        self.assertEqual(set(s.updates), {"a", "b"})
        self.assertEqual(s.updates["a"].due, D0 + timedelta(days=1))

    def test_failed_card_returns_after_a_gap_and_is_scheduled_for_tomorrow(self):
        sess, _ = self.make([card("a"), card("b"), card("c"), card("d"), card("e")])
        sess.answer("again")
        order = []
        while not sess.finished:
            order.append(sess.current().entry_id)
            sess.answer("good")
        self.assertEqual(order, ["b", "c", "d", "a", "e"])
        self.assertEqual(sess.summary.again, 1)
        self.assertEqual(sess.summary.reviewed, 6)
        self.assertEqual(sess.summary.new_cards, 5)

    def test_accuracy_and_empty_session(self):
        sess, _ = self.make([card("a"), card("b")])
        sess.answer("again")
        sess.answer("good")
        self.assertEqual((sess.summary.reviewed, sess.summary.correct), (2, 1))
        self.assertAlmostEqual(sess.summary.accuracy, 0.5)
        empty, _ = self.make([])
        self.assertTrue(empty.finished)
        self.assertIsNone(empty.current())
        self.assertEqual(empty.summary.accuracy, 0.0)


def glossary_data():
    return {
        "GL_0001": {"en": "Branch", "vi": "Nhánh", "context": "ide", "src_lang": "en", "starred": True},
        "GL_0002": {"en": "Commit", "vi": "Cam kết", "context": "ide", "src_lang": "en"},
        "GL_0003": {"en": "Branch", "vi": "Chi nhánh", "context": "office", "src_lang": "en"},
        "GL_0004": {"en": "Save", "vi": "Lưu", "context": "global", "src_lang": "en",
                    "due": "2025-12-30", "interval": 6, "ease": 2.5, "reps": 2, "lapses": 0},
        "GL_0005": {"zh": "设置", "en": "Settings", "vi": "Cài đặt", "pinyin": "shèzhì", "src_lang": "zh"},
        "GL_0006": {"en": "OnlyEnglish"},
    }


class StudyMaterialTests(unittest.TestCase):
    def setUp(self):
        self.g = Glossary(data=glossary_data(), kind="glossary")
        self.entries = self.g.list_entries()

    def test_cards_need_two_languages_and_carry_state(self):
        cards, infos = cards_from_entries(self.entries, "vi")
        self.assertEqual(len(cards), 5)
        self.assertNotIn("GL_0006", infos)
        by_id = {c.entry_id: c for c in cards}
        self.assertTrue(by_id["GL_0001"].state.is_new)
        self.assertTrue(by_id["GL_0004"].state.is_due(D0))
        self.assertTrue(by_id["GL_0001"].starred)

    def test_faces_for_each_mode(self):
        _c, info = entry_to_card("GL_0001", glossary_data()["GL_0001"], "vi")
        f = face_for(info, "term_to_translation")
        self.assertEqual((f.prompt, f.answer), ("Branch", "Nhánh"))
        f = face_for(info, "translation_to_term")
        self.assertEqual((f.prompt, f.answer), ("Nhánh", "Branch"))
        f = face_for(info, "listening")
        self.assertEqual((f.prompt, f.speak_text, f.speak_lang, f.answer), ("", "Branch", "en", "Branch"))
        self.assertEqual(face_for(info, "pinyin").prompt, "Branch", "pinyin mode degrades without Han text")
        _c, zh = entry_to_card("GL_0005", glossary_data()["GL_0005"], "vi")
        self.assertIn("pinyin", available_modes(zh))
        f = face_for(zh, "pinyin")
        self.assertEqual((f.prompt, f.answer, f.speak_lang), ("设置", "shèzhì", "zh"))

    def test_studying_does_not_bump_updated_but_content_edits_do(self):
        eid = "GL_0002"
        before = self.g.get_entry(eid).get("updated")
        state = schedule(SrsState(), "good", D0)
        self.assertTrue(self.g.update_entry(eid, **state.to_fields(D0)))
        entry = self.g.get_entry(eid)
        self.assertEqual(entry["due"], "2026-01-02")
        self.assertEqual(entry.get("updated"), before, "SRS progress must not look like an edit")
        self.g.update_entry(eid, note="x")
        self.assertIsNotNone(self.g.get_entry(eid).get("updated"))

    def test_srs_fields_are_not_mistaken_for_languages(self):
        from core.glossary import entry_languages
        entry = {"en": "A", "vi": "B", "due": "2026-01-02", "interval": 3, "ease": 2.5, "reps": 1, "lapses": 0,
                 "example": "An example sentence."}
        self.assertEqual(set(entry_languages(entry)), {"en", "vi"})

    def test_invalid_srs_values_are_ignored_by_update_entry(self):
        g = Glossary(data=glossary_data(), kind="glossary")
        g.update_entry("GL_0001", due="soon", ease=99, interval=-1, reps=True)
        e = g.get_entry("GL_0001")
        for key in ("due", "ease", "interval", "reps"):
            self.assertNotIn(key, e)


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.entries = Glossary(data=glossary_data(), kind="glossary").list_entries()

    def rows(self, *items):
        return [{"d": d.isoformat(), "id": "x", "g": g, "c": c} for d, g, c in items]

    def test_counts_come_from_the_data(self):
        stats = compute_stats(self.entries, [], D0, "vi")
        self.assertEqual((stats.total_cards, stats.new_cards, stats.due_today, stats.learned), (5, 4, 1, 1))
        self.assertIsNone(stats.retention_30d)
        self.assertEqual(stats.streak, 0)
        self.assertEqual(stats.forecast[0], 1)
        self.assertEqual(sum(stats.forecast), 1)

    def test_retention_streak_and_context_breakdown(self):
        rows = self.rows((D0, "good", "ide"), (D0, "again", "ide"), (D0 - timedelta(days=1), "easy", "office"),
                         (D0 - timedelta(days=2), "good", "office"), (D0 - timedelta(days=4), "good", "office"))
        stats = compute_stats(self.entries, rows, D0, "vi")
        self.assertAlmostEqual(stats.retention_30d, 4 / 5)
        self.assertEqual(stats.streak, 3)                 # today, -1, -2 (-3 missing)
        self.assertEqual(stats.studied_today, 2)
        self.assertAlmostEqual(stats.by_context["ide"]["retention"], 0.5)
        self.assertEqual(stats.by_context["office"]["reviews"], 3.0)
        self.assertEqual(dict(stats.daily)[D0.isoformat()], 2)

    def test_streak_survives_until_the_end_of_the_next_day(self):
        rows = self.rows((D0 - timedelta(days=1), "good", ""), (D0 - timedelta(days=2), "good", ""))
        self.assertEqual(compute_stats(self.entries, rows, D0, "vi").streak, 2)
        rows = self.rows((D0 - timedelta(days=2), "good", ""))
        self.assertEqual(compute_stats(self.entries, rows, D0, "vi").streak, 0)

    def test_old_reviews_fall_out_of_the_30_day_window(self):
        rows = self.rows((D0 - timedelta(days=60), "again", ""), (D0, "good", ""))
        self.assertEqual(compute_stats(self.entries, rows, D0, "vi").reviews_30d, 1)

    def test_review_log_persists_atomically_and_ignores_garbage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "study_log.json"
            log = ReviewLog(path)
            log.add(D0, "GL_1", "good", "ide")
            log.save()
            self.assertEqual(ReviewLog(path).rows[0]["id"], "GL_1")
            self.assertNotIn("text", path.read_text())
            path.write_text("not json")
            self.assertEqual(ReviewLog(path).rows, [])
            path.write_text('[{"d": "2026-01-01", "g": "good"}, 5, {"d": 3}]')
            self.assertEqual(len(ReviewLog(path).rows), 1)


class QuizTests(unittest.TestCase):
    def setUp(self):
        self.entries = Glossary(data=glossary_data(), kind="glossary").list_entries()

    def test_questions_have_one_correct_unique_option(self):
        qs = make_quiz(self.entries, "vi", 10, rng=random.Random(5))
        self.assertGreaterEqual(len(qs), 4)
        info = {eid: e for eid, e in self.entries}
        for q in qs:
            self.assertEqual(len(set(q.options)), len(q.options))
            self.assertLessEqual(len(q.options), 4)
            correct = info[q.entry_id]["vi"]
            self.assertEqual(q.options[q.correct_index], correct)
            self.assertEqual(sum(o.casefold() == correct.casefold() for o in q.options), 1)

    def test_distractors_prefer_the_same_context(self):
        data = {f"GL_{i}": {"en": f"w{i}", "vi": f"v{i}", "context": "ide", "src_lang": "en"} for i in range(6)}
        data.update({f"GL_o{i}": {"en": f"x{i}", "vi": f"o{i}", "context": "office", "src_lang": "en"} for i in range(6)})
        entries = Glossary(data=data, kind="glossary").list_entries()
        for q in make_quiz(entries, "vi", 20, rng=random.Random(2)):
            ctx_prefix = "v" if q.options[q.correct_index].startswith("v") else "o"
            self.assertTrue(all(o.startswith(ctx_prefix) for o in q.options), q)

    def test_reverse_direction_and_too_few_entries(self):
        q = make_quiz(self.entries, "vi", 3, rng=random.Random(1), direction="to_term")[0]
        self.assertEqual(q.direction, "to_term")
        one = Glossary(data={"GL_1": {"en": "A", "vi": "B"}}, kind="glossary").list_entries()
        self.assertEqual(make_quiz(one, "vi"), [])

    def test_identical_translations_are_never_offered_as_distractors(self):
        data = {"GL_1": {"en": "Run", "vi": "Chạy", "src_lang": "en"}, "GL_2": {"en": "Execute", "vi": "chạy", "src_lang": "en"}}
        entries = Glossary(data=data, kind="glossary").list_entries()
        self.assertEqual(make_quiz(entries, "vi"), [])


if __name__ == "__main__":
    unittest.main()


class DailyLimitTests(unittest.TestCase):
    def test_studied_today_counts_reviews_and_new_cards(self):
        from core.study import ReviewLog, studied_today
        log = ReviewLog()
        log.add(D0, "a", "good", "", new=True)
        log.add(D0, "a", "again", "")
        log.add(D0, "b", "good", "", new=True)
        log.add(D0 - timedelta(days=1), "c", "good", "", new=True)
        self.assertEqual(studied_today(log.rows, D0), (3, 2))
        self.assertEqual(studied_today([], D0), (0, 0))
