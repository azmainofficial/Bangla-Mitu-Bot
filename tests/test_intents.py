import unittest
import yaml
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intents import match_answer, match_yes_no, normalize_bn


class TestIntents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = yaml.safe_load((Path(__file__).resolve().parent.parent / "script.yaml").read_text(encoding="utf-8"))
        cls.intents = data["intents"]
        cls.questions = {q["id"]: q for q in data["questions"]}

    def test_no_before_yes(self):
        self.assertEqual(match_yes_no("হ্যাঁ না", self.intents), "no")
        self.assertEqual(match_yes_no("না খেলবো", self.intents), "no")
        self.assertEqual(match_yes_no("থাক পরে", self.intents), "no")

    def test_yes_whole_word(self):
        self.assertEqual(match_yes_no("হ্যাঁ খেলবো", self.intents), "yes")
        self.assertEqual(match_yes_no("জ্বি অবশ্যই", self.intents), "yes")
        # Substring inside another word must NOT trigger 'না' or 'হা'
        self.assertIsNone(match_yes_no("জানালা", self.intents))
        self.assertIsNone(match_yes_no("হাতি", self.intents))

    def test_answer_by_option_or_number(self):
        q_tiger = self.questions["tiger"]
        self.assertEqual(match_answer("রয়েল বেঙ্গল টাইগার", q_tiger["options"]), 1)
        self.assertEqual(match_answer("টাইগার", q_tiger["options"]), 1)
        self.assertEqual(match_answer("দুই", q_tiger["options"]), 1)
        self.assertEqual(match_answer("এক", q_tiger["options"]), 0)
        self.assertEqual(match_answer("তিন", q_tiger["options"]), 2)

        q_tri = self.questions["triangle"]
        self.assertEqual(match_answer("ত্রিভুজ", q_tri["options"]), q_tri["options"].index("ত্রিভুজ"))
        self.assertEqual(match_answer("তিন", q_tri["options"]), 2)

        q_app = self.questions["apples"]
        self.assertEqual(match_answer("সাত", q_app["options"]), q_app["options"].index("সাতটি"))
        self.assertEqual(match_answer("দুই", q_app["options"]), 1)


if __name__ == "__main__":
    unittest.main()
