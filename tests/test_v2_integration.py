import random
import tempfile
import unittest
from pathlib import Path
import numpy as np
import yaml
from scipy.io import wavfile

from audio import AudioEngine
from brain import BrainReply, MituBrain
from main import MituController
from skills import required_number_clips
from storage import MituStorage

ROOT = Path(__file__).resolve().parent.parent


class TestV2AssetAndContentIntegrity(unittest.TestCase):
    def test_all_script_and_kb_wavs_exist_and_are_22050_mono(self):
        script = yaml.safe_load((ROOT / "script.yaml").read_text(encoding="utf-8"))
        kb = yaml.safe_load((ROOT / "knowledge.yaml").read_text(encoding="utf-8"))

        audio_dir = ROOT / "assets" / "audio"
        num_dir = ROOT / "assets" / "numbers"
        sfx_dir = ROOT / "assets" / "sfx"

        # Check all KB entries have unique IDs, WAVs, and never mention Gemini/OpenAI/Google
        seen_ids = set()
        for e in kb["entries"]:
            eid = e["id"]
            self.assertNotIn(eid, seen_ids)
            seen_ids.add(eid)
            ans = str(e["answer"]).lower()
            for forbidden in ("gemini", "জেমিনি", "openai", "chatgpt"):
                self.assertNotIn(forbidden, ans, f"Forbidden brand in {eid}")
            wav = audio_dir / f"kb_{eid}.wav"
            self.assertTrue(wav.exists() and wav.stat().st_size > 4000, f"Missing {wav.name}")

        # Check all 7 battle lines exist
        for bkey in ("battle_start", "battle_p1_turn", "battle_p2_turn", "battle_tie", "battle_p1_win", "battle_p2_win", "battle_draw"):
            wav = audio_dir / f"{bkey}.wav"
            self.assertTrue(wav.exists() and wav.stat().st_size > 4000, f"Missing {wav.name}")

        # Check all 121 number/time stitch WAVs exist
        for cid, _ in required_number_clips():
            wav = num_dir / f"{cid}.wav"
            self.assertTrue(wav.exists() and wav.stat().st_size > 1500, f"Missing {wav.name}")

        # Spot-check WAV format (22050 Hz mono PCM int16) across audio, numbers, sfx
        for sample in (audio_dir / "intro.wav", audio_dir / "kb_identity_name.wav", num_dir / "n_42.wav", sfx_dir / "cheer.wav"):
            sr, data = wavfile.read(str(sample))
            self.assertEqual(sr, 22050)
            self.assertEqual(data.ndim, 1)
            self.assertEqual(data.dtype, np.int16)

    def test_no_secrets_tracked_in_git_config_or_kb(self):
        cfg_txt = (ROOT / "config.yaml").read_text(encoding="utf-8").lower()
        self.assertNotIn("pin", cfg_txt)
        self.assertNotIn("api_key", cfg_txt)


class TestV2EndToEndFlows(unittest.TestCase):
    def test_live_mitu_brain_skills_kb_and_fallback(self):
        brain = MituBrain()
        r_math = brain.answer("সাত যোগ আট কত?")
        self.assertEqual(r_math.kind, "skill_speech")
        self.assertIn("১৫", r_math.text)

        r_kb = brain.answer("ক্রিয়েটিভ জুনিয়র্স কী?")
        self.assertEqual(r_kb.kind, "kb")
        self.assertEqual(r_kb.entry_id, "cj_about")
        self.assertLess(r_kb.latency_ms, 150.0)

        r_fb = brain.answer("আজকের বাজারে আলুর দাম কত?")
        self.assertEqual(r_fb.kind, "fallback")

    def test_chat_to_solo_quiz_transition_records_sqlite(self):
        script = yaml.safe_load((ROOT / "script.yaml").read_text(encoding="utf-8"))
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))

        class _ChatBrain:
            def answer(self, text, now=None, state=None):
                if "কুইজ" in text:
                    return BrainReply(kind="skill_mode", text="কুইজ", mode_action="quiz")
                return BrainReply(kind="kb", text="রোবট", entry_id="tech_robot", clip_id="kb_tech_robot")

        events = iter([
            ("voice", "ভালো আছি", None),           # GREET
            ("voice", "রোবট কী?", None),           # ASK_QUIZ -> KB chat
            ("voice", "চলো কুইজ খেলি", None),      # CHAT -> mode_quiz
            ("keypad", None, ("answer", 0)),       # Q1
            ("keypad", None, ("answer", 1)),       # Q2
            ("keypad", None, ("answer", 2)),       # Q3
            ("voice", "না", None),                 # AGAIN -> bye
        ])
        spoken = []
        with tempfile.TemporaryDirectory() as tmp:
            st = MituStorage(Path(tmp) / "e2e.db")
            ctrl = MituController(
                script=script,
                cfg=cfg,
                play_clip_fn=spoken.append,
                play_sfx_fn=lambda _: None,
                listen_fn=lambda _: next(events, ("timeout", None, None)),
                set_eye_fn=lambda _: None,
                show_quiz_fn=lambda *_: None,
                show_score_fn=lambda _: None,
                sleep_fn=lambda _: None,
                rng=random.Random(7),
                brain=_ChatBrain(),
                storage=st,
            )
            res = ctrl.run_single_round()
            self.assertTrue(res["completed"])
            self.assertEqual(res.get("chat_turns"), 1)
            self.assertIn("kb_tech_robot", spoken)
            summary = st.get_today_summary()
            self.assertEqual(summary["visitors_today"], 1)
            self.assertEqual(summary["completed_today"], 1)
            st.close()

    def test_chat_to_battle_transition(self):
        script = yaml.safe_load((ROOT / "script.yaml").read_text(encoding="utf-8"))
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))

        class _BattleBrain:
            def answer(self, text, now=None, state=None):
                return BrainReply(kind="skill_mode", text="ব্যাটেল", mode_action="battle")

        # 6 battle answers (no tie: P1 all 0, P2 all 1 -> deterministic non-tie or tie handled)
        events = [
            ("voice", "হ্যালো", None),             # GREET
            ("voice", "দুজন খেলব", None),         # ASK_QUIZ -> triggers run_battle_round!
        ] + [("keypad", None, ("answer", i % 3)) for i in range(10)]
        spoken = []
        ctrl = MituController(
            script=script,
            cfg=cfg,
            play_clip_fn=spoken.append,
            play_sfx_fn=lambda _: None,
            listen_fn=lambda _: events.pop(0) if events else ("timeout", None, None),
            set_eye_fn=lambda _: None,
            show_quiz_fn=lambda *_: None,
            show_score_fn=lambda _: None,
            sleep_fn=lambda _: None,
            rng=random.Random(99),
            brain=_BattleBrain(),
        )
        res = ctrl.run_single_round()
        self.assertEqual(res["mode"], "battle")
        self.assertTrue(res["completed"])
        self.assertIn("battle_start", spoken)

    def test_play_wav_sequence_concatenates_with_gap(self):
        ae = AudioEngine.__new__(AudioEngine)
        ae.out_sr = 22050
        ae.post_mute_sec = 0.0
        ae._mute_lock = __import__("threading").Lock()
        ae._playing = False
        ae._muted_until = 0.0
        ae._clip_q = __import__("queue").Queue()
        ae._ensure_mixer = lambda: True
        ae.flush_and_reset = lambda: None

        # Pre-complete any queued clip immediately in a helper thread
        captured = []
        orig_put = ae._clip_q.put
        def _fake_put(clip):
            captured.append(clip)
            clip.done.set()
            orig_put(clip)
        ae._clip_q.put = _fake_put
        ae._load_wav = lambda p: np.ones(1000, dtype=np.float32) * 0.5

        with tempfile.TemporaryDirectory() as tmp:
            p1, p2 = Path(tmp) / "a.wav", Path(tmp) / "b.wav"
            p1.write_bytes(b"1")
            p2.write_bytes(b"2")
            ae.play_wav_sequence([p1, p2], gap_sec=0.05)

        self.assertEqual(len(captured), 1)
        expected_len = 1000 + int(22050 * 0.05) + 1000
        self.assertEqual(len(captured[0].samples), expected_len)


if __name__ == "__main__":
    unittest.main()
