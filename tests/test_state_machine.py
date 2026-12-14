import random
import unittest
from pathlib import Path
import sys
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from main import MituController, pick_round_questions


class TestPhase8StateMachine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent
        cls.script = yaml.safe_load((root / "script.yaml").read_text(encoding="utf-8"))
        cls.cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
        cls.kind_by_id = {q["id"]: q["kind"] for q in cls.script["questions"]}

    def _make_controller(self, inputs):
        played_clips = []
        played_sfx = []
        eye_states = []
        score_views = []
        it = iter(inputs)

        def listen_fn(_timeout):
            try:
                return next(it)
            except StopIteration:
                return ("timeout", None, None)

        ctrl = MituController(
            script=self.script,
            cfg=self.cfg,
            play_clip_fn=lambda c: played_clips.append(c),
            play_sfx_fn=lambda s: played_sfx.append(s),
            listen_fn=listen_fn,
            set_eye_fn=lambda e: eye_states.append(e),
            show_quiz_fn=lambda q, c, r: None,
            show_score_fn=lambda s: score_views.append(s),
            sleep_fn=lambda _s: None,
            rng=random.Random(42),
        )
        return ctrl, played_clips, played_sfx, eye_states, score_views

    def _make_live_controller(self):
        played_clips = []
        played_sfx = []
        eye_states = []
        score_views = []
        pending = []

        def listen_fn(_timeout):
            if pending:
                return pending.pop(0)
            return ("timeout", None, None)

        ctrl = MituController(
            script=self.script,
            cfg=self.cfg,
            play_clip_fn=lambda c: played_clips.append(c),
            play_sfx_fn=lambda s: played_sfx.append(s),
            listen_fn=listen_fn,
            set_eye_fn=lambda e: eye_states.append(e),
            show_quiz_fn=lambda q, c, r: None,
            show_score_fn=lambda s: score_views.append(s),
            sleep_fn=lambda _s: None,
            rng=random.Random(42),
        )
        return ctrl, pending, played_clips, eye_states, score_views

    def test_pick_round_questions_always_has_drawn_and_picture(self):
        rng = random.Random(123)
        for _ in range(100):
            picked = pick_round_questions(self.script["questions"], 3, rng=rng)
            self.assertEqual(len(picked), 3)
            self.assertEqual(len({q["id"] for q in picked}), 3)
            self.assertEqual(len({q["kind"] for q in picked}), 3)
            self.assertTrue(any(q.get("draw") for q in picked))
            self.assertTrue(any(q.get("image") for q in picked))

    def test_full_voice_round_completion(self):
        inputs = [
            ("voice", "ভালো আছি", None),   # GREET reply
            ("voice", "হ্যাঁ খেলবো", None), # ASK_QUIZ -> yes
            ("voice", "দুই", None),          # Q1
            ("voice", "এক", None),          # Q2
            ("voice", "তিন", None),          # Q3
        ]
        ctrl, clips, sfx, _, scores = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertTrue(res["completed"])
        self.assertTrue(res["accepted_quiz"])
        self.assertEqual(res["questions_asked"], 3)
        self.assertEqual(ctrl.state, "IDLE")
        self.assertTrue(clips[-1].startswith("bye"))
        self.assertTrue(any(c.startswith("score_") for c in clips))
        self.assertTrue(any(isinstance(s, int) for s in scores))
        self.assertIsNone(scores[-1])

    def test_every_runtime_line_key_resolves_to_a_variant(self):
        ctrl, _, _, _, _ = self._make_controller([])
        keys = [
            "attract", "greet", "intro", "ask_quiz", "countdown",
            "correct", "wrong", "streak", "repeat", "score_0", "score_1",
            "score_2", "score_3", "again", "bye",
        ]
        for key in keys:
            clip = ctrl._pick_variant(key)
            self.assertRegex(clip, rf"^{key}(_[0-9]+)?$")
            self.assertIn(key, ctrl.script["lines"])

    def test_keypad_only_full_round(self):
        inputs = [
            ("keypad", None, ("yes", None)),    # GREET
            ("keypad", None, ("yes", None)),    # ASK_QUIZ (4/Y)
            ("keypad", None, ("answer", 1)),    # Q1 (key 2)
            ("keypad", None, ("answer", 1)),    # Q2 (key 2)
            ("keypad", None, ("answer", 2)),    # Q3 (key 3)
        ]
        ctrl, clips, _, _, _ = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertTrue(res["completed"])
        self.assertEqual(res["questions_asked"], 3)
        self.assertTrue(clips[-1].startswith("bye"))

    def test_decline_quiz_goes_politely_to_bye(self):
        inputs = [
            ("voice", "ভালো", None),
            ("voice", "না থাক", None),
        ]
        ctrl, clips, _, _, _ = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertFalse(res["completed"])
        self.assertEqual(res["exit_reason"], "declined_quiz")
        self.assertTrue(clips[-1].startswith("bye"))
        self.assertEqual(ctrl.state, "IDLE")

    def test_silence_repeats_once_then_ends_politely(self):
        inputs = [
            ("voice", "হ্যালো", None),
            ("voice", "হ্যাঁ", None),
            ("timeout", None, None),  # Q1 silence 1 -> plays repeat
            ("timeout", None, None),  # Q1 silence 2 -> polite BYE
        ]
        ctrl, clips, _, _, _ = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertFalse(res["completed"])
        self.assertIn("question_silence_2x", res["exit_reason"])
        self.assertTrue(any(c.startswith("repeat") for c in clips))
        self.assertTrue(clips[-1].startswith("bye"))

    def test_keypad_zero_resets_immediately_to_idle(self):
        inputs = [
            ("voice", "হ্যালো", None),
            ("voice", "হ্যাঁ", None),
            ("keypad", None, ("reset", None)),
        ]
        ctrl, _, _, _, _ = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertEqual(res["exit_reason"], "keypad_reset")
        self.assertEqual(ctrl.state, "IDLE")

    def test_idle_attract_uses_lively_eyes_and_configured_interval(self):
        ctrl, clips, _, eyes, _ = self._make_controller([])
        self.assertGreaterEqual(ctrl.attract_min_sec, 45.0)
        self.assertLessEqual(ctrl.attract_max_sec, 60.0)
        for _ in range(30):
            delay = ctrl.next_attract_delay()
            self.assertGreaterEqual(delay, ctrl.attract_min_sec)
            self.assertLessEqual(delay, ctrl.attract_max_sec)
        ctrl.idle_attract()
        self.assertTrue(clips[-1].startswith("attract"))
        self.assertIn("attract", eyes)
        self.assertEqual(eyes[-1], "idle")

    def test_questions_from_distinct_kinds_never_repeat_in_last_five_rounds(self):
        ctrl, _, _, _, _ = self._make_controller([])
        rounds = []
        for _ in range(10):
            picked = ctrl._pick_round()
            ids = [q["id"] for q in picked]
            rounds.append(ids)
            self.assertEqual(len(set(ids)), 3)
            self.assertEqual(len({q["kind"] for q in picked}), 3)
            self.assertTrue(any(q.get("draw") for q in picked))
            self.assertTrue(any(q.get("image") for q in picked))
            previous_five = {qid for prev in rounds[-6:-1] for qid in prev}
            self.assertFalse(set(ids) & previous_five)
        self.assertLessEqual(len(ctrl.recent_rounds), 5)

    def test_streak_praise_after_two_correct_in_a_row(self):
        clips = []
        eyes = []
        state = {"q": 0}
        ctrl = None

        def listen_fn(_timeout):
            if ctrl.state == "GREET":
                return ("voice", "হ্যালো", None)
            if ctrl.state == "ASK_QUIZ":
                return ("voice", "হ্যাঁ", None)
            if ctrl.state == "LISTEN":
                q = ctrl.current_question
                idx = int(q["answer"]) if state["q"] < 2 else (int(q["answer"]) + 1) % 3
                state["q"] += 1
                return ("keypad", None, ("answer", idx))
            if ctrl.state == "AGAIN":
                return ("voice", "না", None)
            return ("timeout", None, None)

        ctrl = MituController(
            script=self.script,
            cfg=self.cfg,
            play_clip_fn=lambda c: clips.append(c),
            play_sfx_fn=lambda s: None,
            listen_fn=listen_fn,
            set_eye_fn=lambda e: eyes.append(e),
            show_quiz_fn=lambda q, c, r: None,
            show_score_fn=lambda s: None,
            sleep_fn=lambda _s: None,
            rng=random.Random(7),
        )
        res = ctrl.run_single_round()
        self.assertEqual(res["round_scores"], [2])
        self.assertEqual(sum(c.startswith("correct") for c in clips), 1)
        self.assertEqual(sum(c.startswith("streak") for c in clips), 1)
        # Two correct reveals plus the score screen's happy state.
        self.assertEqual(eyes.count("correct"), 3)

    def test_again_yes_starts_new_quiz_then_no_says_bye(self):
        clips = []
        state = {"q": 0, "again": 0}
        ctrl = None

        def listen_fn(_timeout):
            if ctrl.state == "GREET":
                return ("voice", "হ্যালো", None)
            if ctrl.state == "ASK_QUIZ":
                return ("voice", "হ্যাঁ", None)
            if ctrl.state == "LISTEN":
                state["q"] += 1
                return ("keypad", None, ("answer", 0))
            if ctrl.state == "AGAIN":
                state["again"] += 1
                return ("voice", "হ্যাঁ" if state["again"] == 1 else "না", None)
            return ("timeout", None, None)

        ctrl = MituController(
            script=self.script,
            cfg=self.cfg,
            play_clip_fn=lambda c: clips.append(c),
            play_sfx_fn=lambda s: None,
            listen_fn=listen_fn,
            set_eye_fn=lambda e: None,
            show_quiz_fn=lambda q, c, r: None,
            show_score_fn=lambda s: None,
            sleep_fn=lambda _s: None,
            rng=random.Random(11),
        )
        res = ctrl.run_single_round()
        self.assertTrue(res["completed"])
        self.assertEqual(res["replays"], 1)
        self.assertEqual(res["questions_asked"], 6)
        self.assertEqual(len(res["question_ids"]), 6)
        self.assertEqual(len(res["round_scores"]), 2)
        self.assertEqual(res["again_answer"], "no")
        self.assertEqual(ctrl.state, "IDLE")
        self.assertTrue(any(c.startswith("again") for c in clips))
        self.assertTrue(clips[-1].startswith("bye"))

    def test_again_silence_goes_politely_to_bye(self):
        inputs = [
            ("voice", "হ্যালো", None),
            ("voice", "হ্যাঁ", None),
            ("keypad", None, ("answer", 0)),
            ("keypad", None, ("answer", 0)),
            ("keypad", None, ("answer", 0)),
            ("timeout", None, None),
        ]
        ctrl, clips, _, _, _ = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertTrue(res["completed"])
        self.assertEqual(res["again_answer"], "silence")
        self.assertTrue(clips[-1].startswith("bye"))
        self.assertEqual(ctrl.state, "IDLE")

    def test_visitor_leaves_mid_round_returns_to_idle_without_bye(self):
        inputs = [
            ("voice", "হ্যালো", None),
            ("voice", "হ্যাঁ", None),
            ("face_left", None, None),
        ]
        ctrl, clips, _, eyes, scores = self._make_controller(inputs)
        res = ctrl.run_single_round()
        self.assertFalse(res["completed"])
        self.assertEqual(res["exit_reason"], "visitor_left")
        self.assertEqual(ctrl.state, "IDLE")
        self.assertFalse(any(c.startswith("bye") for c in clips))
        self.assertIsNone(scores[-1])
        self.assertEqual(eyes[-1], "idle")

    def test_ten_full_rounds_with_no_dead_end(self):
        ctrl, pending, clips, eyes, scores = self._make_live_controller()
        rounds = []
        for round_no in range(10):
            pending.extend([
                ("voice", "হ্যালো", None),
                ("voice", "হ্যাঁ", None),
                ("keypad", None, ("answer", 0)),
                ("keypad", None, ("answer", 0)),
                ("keypad", None, ("answer", 0)),
                ("voice", "না", None),
            ])
            res = ctrl.run_single_round()
            self.assertTrue(res["completed"], f"round {round_no + 1} dead end: {res}")
            self.assertTrue(res["accepted_quiz"])
            self.assertEqual(res["questions_asked"], 3)
            self.assertEqual(res["exit_reason"], "completed")
            self.assertEqual(ctrl.state, "IDLE")
            self.assertEqual(len(res["question_ids"]), 3)
            self.assertEqual(len({self.kind_by_id[qid] for qid in res["question_ids"]}), 3)
            rounds.append(res["question_ids"])
            previous_five = {qid for prev in rounds[-6:-1] for qid in prev}
            self.assertFalse(set(res["question_ids"]) & previous_five)
            self.assertEqual(eyes[-1], "idle")
            self.assertIsNone(scores[-1])
        self.assertEqual(len(rounds), 10)
        self.assertTrue(clips[-1].startswith("bye"))


if __name__ == "__main__":
    unittest.main()
