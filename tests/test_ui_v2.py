import time
import unittest
from pathlib import Path
from PIL import Image

from face import VALID_STATES, EyeFace
from quiz_screen import QuizScreen

FONT_REG = "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf"


class TestPhaseV23UI(unittest.TestCase):
    def test_all_eye_states_including_v2_render_cleanly(self):
        face = EyeFace(font_regular=FONT_REG)
        for st in ("chat_thinking", "excited", "countdown", "battle", "listening", "speaking", "greeting", "correct", "wrong", "idle"):
            self.assertIn(st, VALID_STATES)
            face.set_state(st)
            face.set_loudness(0.65)
            face.set_subtitle("শুনলাম: রোবট কী?", ttl=5.0)
            im = face.render(now=time.monotonic() + 0.1)
            self.assertEqual(im.size, (480, 320))
            self.assertEqual(im.mode, "RGB")

    def test_quiz_10s_countdown_ring_and_battle_header(self):
        face = EyeFace(font_regular=FONT_REG)
        qs = QuizScreen(face, font_regular=FONT_REG, font_bold=FONT_BOLD)
        q = {
            "id": "test_q",
            "q": "বাংলাদেশের জাতীয় পাখি কোনটি?",
            "options": ["দোয়েল", "ময়না", "টিয়া"],
            "answer": 0,
        }
        now = time.monotonic()
        # 10s countdown at 2s elapsed (8s left) and 8.5s elapsed (red urgent)
        im1 = qs.render_question(q, listen_elapsed=2.0, listen_timeout=10.0, question_elapsed=0.1, now=now)
        im2 = qs.render_question(q, listen_elapsed=8.5, listen_timeout=10.0, question_elapsed=0.5, now=now)
        self.assertEqual(im1.size, (480, 320))
        self.assertEqual(im2.size, (480, 320))
        self.assertNotEqual(im1.tobytes(), im2.tobytes())

        # 2P battle split header
        im_b = qs.render_question(q, battle_scores=(2, 1, 1), now=now)
        self.assertEqual(im_b.size, (480, 320))

    def test_score_trophy_and_leaderboard_screens(self):
        face = EyeFace(font_regular=FONT_REG)
        qs = QuizScreen(face, font_regular=FONT_REG, font_bold=FONT_BOLD)
        im_s = qs.render_score(3)
        self.assertEqual(im_s.size, (480, 320))

        im_lb_empty = qs.render_leaderboard([])
        im_lb_full = qs.render_leaderboard([("খেলোয়াড় ১", 3), ("খেলোয়াড় ২", 3), ("খেলোয়াড় ৩", 2)])
        self.assertEqual(im_lb_empty.size, (480, 320))
        self.assertEqual(im_lb_full.size, (480, 320))
        self.assertNotEqual(im_lb_empty.tobytes(), im_lb_full.tobytes())


if __name__ == "__main__":
    unittest.main()
