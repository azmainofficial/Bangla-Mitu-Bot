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

    def test_pick_round_questions_always_has_drawn_and_picture(self):
        rng = random.Random(123)
        for _ in range(100):
            picked = pick_round_questions(self.script["questions"], 3, rng=rng)
            self.assertEqual(len(picked), 3)
            self.assertEqual(len({q["id"] for q in picked}), 3)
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


if __name__ == "__main__":
    unittest.main()
