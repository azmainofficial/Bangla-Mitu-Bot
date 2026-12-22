import tempfile
import unittest
from pathlib import Path
import yaml

from learner import MituAutoLearner, sanitize_entry
from skills import check_skills
from storage import MituStorage


class TestAutoLearnerAndQueue(unittest.TestCase):
    def test_glued_quiz_transcript_uijkhili(self):
        r = check_skills("উইজখিলি")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "mode_quiz")

    def test_sanitize_blocks_forbidden_brands_and_deduplicates_id(self):
        entry = sanitize_entry(
            {
                "id": "quantum_bits",
                "category": "science",
                "questions": ["কোয়ান্টাম কম্পিউটার কী?"],
                "keywords": ["কোয়ান্টাম", "কম্পিউটার"],
                "answer": "কোয়ান্টাম কম্পিউটার কিউবিট ব্যবহার করে অসাধারণ দ্রুত হিসাব করে!",
            },
            "কোয়ান্টাম কম্পিউটার কী?",
            {"learned_quantum_bits"},
        )
        self.assertEqual(entry["id"], "learned_quantum_bits_2")

        with self.assertRaises(ValueError):
            sanitize_entry(
                {"id": "bad", "answer": "আমি Gemini দিয়ে উত্তর দিচ্ছি।", "questions": ["x"], "keywords": ["x"]},
                "x",
                set(),
            )

    def test_offline_queue_sync_appends_kb_synths_wav_and_reloads_brain(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            st = MituStorage(tdir / "stats.db")
            kb = tdir / "knowledge.yaml"
            kb.write_text(yaml.safe_dump({"entries": [], "fallbacks": ["fb"]}, allow_unicode=True), encoding="utf-8")
            envf = tdir / "api.env"
            envf.write_text("GEMINI_API_KEY=test-key-123\n", encoding="utf-8")
            aud = tdir / "audio"
            aud.mkdir()

            # Noise ignored, real question queued & deduplicated
            self.assertIsNone(st.enqueue_unknown("হুম"))
            q1 = st.enqueue_unknown("কোয়ান্টাম কম্পিউটার কীভাবে কাজ করে?")
            self.assertIsNotNone(q1)
            self.assertIsNone(st.enqueue_unknown("কোয়ান্টাম কম্পিউটার কীভাবে কাজ করে?"))
            self.assertEqual(st.get_queue_stats()["pending"], 1)

            reloaded = []
            class _FakeBrain:
                def reload(self):
                    reloaded.append(True)
                    return 1

            def _fake_fetch(question, api_key):
                self.assertEqual(api_key, "test-key-123")
                return {
                    "id": "quantum_computer",
                    "category": "science",
                    "questions": ["কোয়ান্টাম কম্পিউটার কী?", "কিউবিট কী?"],
                    "keywords": ["কোয়ান্টাম", "কিউবিট"],
                    "answer": "কোয়ান্টাম কম্পিউটার কিউবিট দিয়ে একসাথে অনেক হিসাব করতে পারে!",
                }

            synths = []
            def _fake_synth(cid, ans, wav_path):
                wav_path.write_bytes(b"RIFF" + b"0" * 5000)
                synths.append(cid)

            learner = MituAutoLearner(
                storage=st,
                brain=_FakeBrain(),
                kb_path=kb,
                audio_dir=aud,
                env_path=envf,
                fetch_fn=_fake_fetch,
                synth_fn=_fake_synth,
                online_fn=lambda: True,
            )
            res = learner.sync_now()
            self.assertTrue(res["ok"])
            self.assertEqual(res["learned"], 1)
            self.assertEqual(synths, ["kb_learned_quantum_computer"])
            self.assertTrue((aud / "kb_learned_quantum_computer.wav").exists())
            self.assertEqual(len(reloaded), 1)
            self.assertEqual(st.get_queue_stats()["pending"], 0)
            self.assertEqual(st.get_queue_stats()["learned"], 1)
            saved = yaml.safe_load(kb.read_text(encoding="utf-8"))
            self.assertEqual(saved["entries"][0]["id"], "learned_quantum_computer")
            st.close()


if __name__ == "__main__":
    unittest.main()
