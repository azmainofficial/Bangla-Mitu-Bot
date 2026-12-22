import random
import unittest
import numpy as np

from minigames import MituMiniGames
from skills import check_skills, extract_bangla_number
from vision import VisionTracker


class TestMod2Features(unittest.TestCase):
    def test_minigame_voice_triggers(self):
        self.assertEqual(check_skills("দ্রুত অঙ্ক খেলি").kind, "mode_math")
        self.assertEqual(check_skills("ধাঁধা চ্যালেঞ্জ শুরু করো").kind, "mode_riddle")
        self.assertEqual(check_skills("একটা মজার গল্প বলো").kind, "mode_story")
        self.assertEqual(extract_bangla_number("উত্তর পঁচিশ"), 25)
        self.assertEqual(extract_bangla_number("১৭"), 17)

    def test_wave_to_wake_motion_burst(self):
        vt = VisionTracker({"vision": {"wave_to_wake": True}})
        base = np.full((240, 320, 3), 100, dtype=np.uint8)
        wave1 = base.copy()
        wave1[40:180, 40:160] = 220
        wave2 = base.copy()
        wave2[40:180, 120:240] = 220
        vt._update_wave(base, 10.0)
        self.assertFalse(vt.consume_wave())
        vt._update_wave(wave1, 10.2)
        vt._update_wave(wave2, 10.4)
        self.assertTrue(vt.consume_wave(max_age_sec=99999999.0))
        self.assertFalse(vt.consume_wave(max_age_sec=99999999.0))

    def test_minigames_math_riddle_story_and_promo(self):
        played = []
        mg = MituMiniGames(
            play_clip=lambda c: played.append(c),
            play_number_clips=lambda cs: played.extend(cs),
            play_sfx=lambda s: played.append(f"sfx:{s}"),
            set_eye=lambda e: None,
            set_subtitle=lambda t, d=4.0: None,
            listen=lambda to: ("voice", "চিরুনি দুই", None),
            show_quiz=lambda q, c, r: None,
            show_score=lambda s: None,
            sleep_fn=lambda s: None,
            rng=random.Random(42),
        )
        promo = mg.play_promo()
        self.assertTrue(promo.startswith("mg_promo_"))

        res_math = mg.run_rapid_math(n_questions=2)
        self.assertTrue(res_math["completed"])
        self.assertEqual(res_math["total"], 2)

        res_rid = mg.run_riddle_battle(n_riddles=2)
        self.assertTrue(res_rid["completed"])
        self.assertEqual(res_rid["total"], 2)

        res_st = mg.run_story_mode()
        self.assertTrue(res_st["completed"])
        self.assertEqual(res_st["choice"], 2)


if __name__ == "__main__":
    unittest.main()
