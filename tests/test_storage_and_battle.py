import datetime
import random
import tempfile
import unittest
from pathlib import Path
import yaml

from main import MituController
from storage import MituStorage


class TestMituStorage(unittest.TestCase):
    def test_persistence_across_restarts_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "mitu_stats.db"
            day = datetime.datetime(2026, 12, 22, 12, 0)

            st1 = MituStorage(db)
            st1.record_session("solo", 3, 3, 42.5, "completed", True, now=day)
            st1.record_session("battle", 2, 6, 88.0, "completed", True, p2_score=3, now=day)
            st1.record_question_result("tiger", True)
            st1.record_question_result("tiger", True)
            st1.record_question_result("mars", False)
            st1.add_leaderboard_entry("খেলোয়াড় #1", 3, mode="solo", now=day)
            st1.add_leaderboard_entry("দল ২ (#2)", 2, mode="battle", now=day)
            st1.close()

            # Reopen DB to prove persistence across service restarts
            st2 = MituStorage(db)
            summary = st2.get_today_summary(now=day)
            self.assertEqual(summary["visitors_today"], 2)
            self.assertEqual(summary["completed_today"], 2)
            self.assertEqual(summary["easiest_question"], "tiger")
            self.assertEqual(summary["hardest_question"], "mars")
            self.assertEqual(summary["leaderboard"], [("খেলোয়াড় #1", 3), ("দল ২ (#2)", 2)])

            st2.clear_today_leaderboard(now=day)
            self.assertEqual(st2.get_today_leaderboard(now=day), [])
            st2.close()


class TestTwoPlayerBattle(unittest.TestCase):
    def _make_controller(self, script, cfg, events, storage, spoken, battle_updates):
        return MituController(
            script=script,
            cfg=cfg,
            play_clip_fn=spoken.append,
            play_sfx_fn=lambda _: None,
            listen_fn=lambda _: next(events, ("timeout", None, None)),
            set_eye_fn=lambda _: None,
            show_quiz_fn=lambda *_: None,
            show_score_fn=lambda _: None,
            sleep_fn=lambda _: None,
            rng=random.Random(42),
            storage=storage,
            set_battle_scores_fn=battle_updates.append,
        )

    def test_battle_tie_breaker_and_winner_recorded(self):
        root = Path(__file__).resolve().parent.parent
        script = yaml.safe_load((root / "script.yaml").read_text(encoding="utf-8"))
        cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))

        # Determine exact shuffled questions for Random(42) so we can force a 3-3 tie, then P1 wins tie-breaker!
        qs = list(script["questions"])
        random.Random(42).shuffle(qs)
        answers = []
        # 6 main questions: both players answer all 3 correctly -> 3-3 tie
        for q in qs[:6]:
            answers.append(("keypad", None, ("answer", int(q["answer"]))))
        # Tie-breaker: P1 right, P2 wrong -> P1 wins 4-3!
        answers.append(("keypad", None, ("answer", int(qs[6]["answer"]))))
        answers.append(("keypad", None, ("answer", (int(qs[7]["answer"]) + 1) % 3)))

        with tempfile.TemporaryDirectory() as tmp:
            st = MituStorage(Path(tmp) / "battle.db")
            spoken = []
            b_updates = []
            ctrl = self._make_controller(script, cfg, iter(answers), st, spoken, b_updates)
            res = ctrl.run_battle_round()

            self.assertTrue(res["completed"])
            self.assertTrue(res["tie_breaker"])
            self.assertEqual(res["p1_score"], 4)
            self.assertEqual(res["p2_score"], 3)
            self.assertEqual(res["winner"], "p1")
            self.assertIn("battle_start", spoken)
            self.assertIn("battle_tie", spoken)
            self.assertIn("battle_p1_win", spoken)
            self.assertEqual(len(st.get_today_leaderboard()), 1)
            st.close()


if __name__ == "__main__":
    unittest.main()
