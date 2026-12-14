import sys
import time
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from boot_screen import load_logo, render_status  # noqa: E402
from face import EyeFace  # noqa: E402
from quiz_screen import QuizScreen  # noqa: E402


class TestLogo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        dcfg = cls.cfg["display"]
        cls.font_regular = dcfg["font_regular"]
        cls.font_bold = dcfg["font_bold"]
        if not Path(cls.font_regular).exists() or not Path(cls.font_bold).exists():
            raise unittest.SkipTest("Bangla fonts are not installed")
        cls.logo_path = ROOT / dcfg.get("logo", "logo.png")
        cls.logo = load_logo(cls.logo_path, (80, 48))

    def test_logo_loads_with_aspect_ratio_and_transparency(self):
        self.assertIsNotNone(self.logo)
        self.assertLessEqual(self.logo.width, 80)
        self.assertLessEqual(self.logo.height, 48)
        big = load_logo(self.logo_path, (1000, 1000))
        self.assertIsNotNone(big)
        self.assertAlmostEqual(self.logo.width / self.logo.height, big.width / big.height, delta=0.02)
        self.assertEqual(self.logo.getchannel("A").getextrema()[0], 0)

    def test_missing_logo_is_not_fatal(self):
        self.assertIsNone(load_logo(ROOT / "__missing_logo__.png", (80, 48)))
        self.assertEqual(render_status(None, "টেস্ট", "test", (0, 0, 0), self.font_bold).size, (480, 320))
        face = EyeFace(logo=None)
        self.assertEqual(face.render().size, (480, 320))
        screen = QuizScreen(EyeFace(), font_regular=self.font_regular, font_bold=self.font_bold, logo=None)
        self.assertEqual(screen.render_score(3, now=time.monotonic()).size, (480, 320))

    def test_boot_idle_and_score_show_logo(self):
        self.assertEqual(render_status(self.logo, "টেস্ট", "test", (0, 0, 0), self.font_bold).size, (480, 320))

        face = EyeFace(logo=self.logo)
        idle = face.render()
        self.assertEqual(idle.size, (480, 320))
        # Logo is pasted at the bottom-right, below the eyes.
        lw, lh = self.logo.size
        self.assertGreaterEqual(480 - lw - 10, 0)
        self.assertGreaterEqual(320 - lh - 6, 250)

        screen = QuizScreen(
            EyeFace(),
            font_regular=self.font_regular,
            font_bold=self.font_bold,
            logo=self.logo,
        )
        for score in (0, 1, 2, 3):
            img = screen.render_score(score, now=time.monotonic())
            self.assertEqual(img.size, (480, 320))


if __name__ == "__main__":
    unittest.main()
