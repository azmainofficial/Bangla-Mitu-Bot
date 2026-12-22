import tempfile
import unittest
from pathlib import Path
import yaml

from brain import BrainReply
from trainer import MituConversationTrainer


class TestGeminiConversationTrainer(unittest.TestCase):
    def test_trainer_skips_known_and_teaches_native_bangla_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            kb = tdir / "knowledge.yaml"
            kb.write_text(yaml.safe_dump({"entries": [], "fallbacks": ["fb"]}, allow_unicode=True), encoding="utf-8")
            envf = tdir / "api.env"
            envf.write_text("GEMINI_API_KEY=fake-key\n", encoding="utf-8")
            aud = tdir / "audio"
            aud.mkdir()
            hist = tdir / "history.jsonl"

            reloaded = []
            class _FakeBrain:
                def answer(self, q, state=None):
                    if "নাম" in q:
                        return BrainReply(kind="kb", text="মিতু", entry_id="identity_name", score=0.92)
                    return BrainReply(kind="fallback", text="fb", entry_id="fallback_0", score=0.2)
                def reload(self):
                    reloaded.append(True)
                    return 1

            def _fake_gen(theme, existing_ids, api_key, count):
                return [
                    {
                        "id": "already_known_name",
                        "category": "identity",
                        "questions": ["তোমার নাম কী?"],
                        "keywords": ["নাম"],
                        "answer": "আমি মিতু!",
                    },
                    {
                        "id": "fuska_banter",
                        "category": "bangladesh",
                        "questions": ["তুমি কি ফুচকা খাও?", "ফুচকা পছন্দ করো?"],
                        "keywords": ["ফুচকা"],
                        "answer": "আরে ফুচকার নাম শুনে তো সবার জিভে জল আসে! আমি তো রোবট, তাই শুধু বিদ্যুৎ খাই—তোমার কি টক ঝাল ফুচকা পছন্দ?",
                    },
                ]

            synths = []
            def _fake_synth(cid, ans, wav_path):
                wav_path.write_bytes(b"RIFF" + b"0" * 5000)
                synths.append(cid)

            tr = MituConversationTrainer(
                brain=_FakeBrain(),
                kb_path=kb,
                audio_dir=aud,
                env_path=envf,
                history_path=hist,
                generate_fn=_fake_gen,
                synth_fn=_fake_synth,
                online_fn=lambda: True,
            )
            res = tr.train_cycle(count=2)
            self.assertTrue(res["ok"])
            self.assertEqual(res["skipped_known"], 1)
            self.assertEqual(res["added"], 1)
            self.assertEqual(synths, ["kb_learned_fuska_banter"])
            self.assertTrue((aud / "kb_learned_fuska_banter.wav").exists())
            self.assertEqual(len(reloaded), 1)
            self.assertTrue(hist.exists())
            saved = yaml.safe_load(kb.read_text(encoding="utf-8"))
            self.assertEqual(saved["entries"][0]["id"], "learned_fuska_banter")


if __name__ == "__main__":
    unittest.main()
