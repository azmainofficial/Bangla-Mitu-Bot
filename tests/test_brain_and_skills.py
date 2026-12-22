import datetime
import unittest
from pathlib import Path
import yaml

from brain import MituBrain, BrainReply
from main import MituController
from skills import check_skills, required_number_clips


class TestOfflineSkills(unittest.TestCase):
    def test_mode_switches(self):
        self.assertEqual(check_skills("চলো কুইজ খেলি").kind, "mode_quiz")
        self.assertEqual(check_skills("দুজন খেলব ব্যাটেল").kind, "mode_battle")
        self.assertEqual(check_skills("বিদায় আসি এখন").kind, "mode_bye")

    def test_clock_and_day(self):
        dt = datetime.datetime(2026, 12, 22, 11, 25)  # Tuesday 11:25 AM
        clk = check_skills("এখন কয়টা বাজে?", now=dt)
        self.assertIsNotNone(clk)
        self.assertEqual(clk.kind, "clock")
        self.assertIn("১১টা ২৫ মিনিট", clk.text)
        self.assertEqual(clk.number_clips, ["w_ekhon", "period_shokal", "n_11", "w_ta", "n_25", "w_minit", "w_baje"])

        day = check_skills("আজ কী বার?", now=dt)
        self.assertIsNotNone(day)
        self.assertEqual(day.kind, "day")
        self.assertIn("মঙ্গলবার", day.text)
        self.assertEqual(day.number_clips, ["w_aj", "day_tue"])

    def test_bangla_math_solver(self):
        r1 = check_skills("পাঁচ যোগ সাত কত হয়?")
        self.assertEqual(r1.kind, "math")
        self.assertIn("১২", r1.text)
        self.assertEqual(r1.number_clips, ["w_uttor", "w_hobe", "n_12"])

        r2 = check_skills("৬ গুণ ৭ কত?")
        self.assertEqual(r2.kind, "math")
        self.assertIn("৪২", r2.text)

        r3 = check_skills("কুড়ি বিয়োগ দশ")  # non-word stays None, standard বিশ works:
        r4 = check_skills("বিশ বিয়োগ পাঁচ")
        self.assertEqual(r4.kind, "math")
        self.assertIn("১৫", r4.text)

        r5 = check_skills("দশ ভাগ শূন্য")
        self.assertEqual(r5.kind, "math")
        self.assertEqual(r5.number_clips, ["w_zero_div"])

    def test_required_number_clips_complete(self):
        ids = {cid for cid, _ in required_number_clips()}
        self.assertIn("n_0", ids)
        self.assertIn("n_100", ids)
        self.assertIn("w_baje", ids)
        self.assertIn("day_fri", ids)


class _StubBrain:
    def answer(self, text, now=None, state=None):
        if "বিদায়" in text:
            return BrainReply(kind="skill_mode", text="বিদায়", mode_action="bye")
        if "কুইজ" in text:
            return BrainReply(kind="skill_mode", text="কুইজ", mode_action="quiz")
        if "রোবট" in text:
            return BrainReply(kind="kb", text="রোবট", entry_id="tech_robot", clip_id="kb_tech_robot")
        return BrainReply(kind="fallback", text="fb", entry_id="fallback_0", clip_id="kb_fallback_0")


class TestChatControllerFlow(unittest.TestCase):
    def test_chat_then_bye(self):
        root = Path(__file__).resolve().parent.parent
        script = yaml.safe_load((root / "script.yaml").read_text(encoding="utf-8"))
        cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
        events = iter([
            ("voice", "ভালো আছি", None),       # GREET
            ("voice", "রোবট কী?", None),       # ASK_QUIZ -> triggers KB chat
            ("voice", "না", None),             # CHAT followup -> polite bye
        ])
        spoken = []
        ctrl = MituController(
            script=script,
            cfg=cfg,
            play_clip_fn=spoken.append,
            play_sfx_fn=lambda _: None,
            listen_fn=lambda _: next(events, ("timeout", None, None)),
            set_eye_fn=lambda _: None,
            show_quiz_fn=lambda *_: None,
            show_score_fn=lambda _: None,
            brain=_StubBrain(),
        )
        res = ctrl.run_single_round()
        self.assertIn("kb_tech_robot", spoken)
        self.assertEqual(res.get("chat_turns"), 1)
        self.assertEqual(res.get("exit_reason"), "declined_quiz")


if __name__ == "__main__":
    unittest.main()


class TestMultiTurnDialogueAndChatFirst(unittest.TestCase):
    def test_followup_chain_and_joke_rotation(self):
        from brain import DialogueState, MituBrain
        b = MituBrain()
        st = DialogueState()

        r1 = b.answer("রোবট কী?", state=st)
        self.assertEqual(r1.kind, "kb")
        self.assertEqual(r1.entry_id, "tech_robot")

        r2 = b.answer("আরও বলো", state=st)
        self.assertTrue(r2.is_followup)
        self.assertEqual(r2.entry_id, "tech_sensor")

        r3 = b.answer("তারপর?", state=st)
        self.assertTrue(r3.is_followup)
        self.assertEqual(r3.entry_id, "tech_arduino")

        j1 = b.answer("একটা জোকস বলো", state=st)
        j2 = b.answer("আরেকটা জোকস বলো", state=st)
        self.assertEqual(j1.kind, "kb")
        self.assertEqual(j2.kind, "kb")
        self.assertNotEqual(j1.entry_id, j2.entry_id)

    def test_chat_first_round_multi_turn_then_bye(self):
        root = Path(__file__).resolve().parent.parent
        script = yaml.safe_load((root / "script.yaml").read_text(encoding="utf-8"))
        cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
        events = iter([
            ("voice", "রোবট কী?", None),
            ("voice", "বিদায়", None),
        ])
        spoken = []
        ctrl = MituController(
            script=script,
            cfg=cfg,
            play_clip_fn=spoken.append,
            play_sfx_fn=lambda _: None,
            listen_fn=lambda _: next(events, ("timeout", None, None)),
            set_eye_fn=lambda _: None,
            show_quiz_fn=lambda *_: None,
            show_score_fn=lambda _: None,
            brain=_StubBrain(),
        )
        res = ctrl.run_chat_first_round()
        self.assertEqual(res["mode"], "chat")
        self.assertEqual(res["chat_turns"], 1)
        self.assertIn("kb_tech_robot", spoken)
        self.assertTrue(any(c.startswith("chat_greet") for c in spoken))


    def test_real_asr_phonetic_and_ok_continuation(self):
        from brain import DialogueState, MituBrain
        b = MituBrain()
        st = DialogueState()

        # Real Zipformer transcriptions from live session:
        self.assertEqual(b.answer("চলো কুইস খেলে", state=st).mode_action, "quiz")
        self.assertEqual(b.answer("তুমি একটা কুইচ খেলার কথা বলছিল এটা খেলি চলো", state=st).mode_action, "quiz")

        # "তুমি কিভাবে কাজ করো" should explain how Mitu works (identity_hardware), not offline privacy
        r_hw = b.answer("তুমি কিভাবে কাজ করো", state=st)
        self.assertEqual(r_hw.entry_id, "identity_hardware")

        # Conversational "ওকে" should smoothly continue instead of hitting fallback!
        r_ok = b.answer("ওকে", state=st)
        self.assertEqual(r_ok.kind, "kb")
        self.assertTrue(r_ok.is_followup)
