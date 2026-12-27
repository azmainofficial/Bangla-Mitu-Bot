"""
Offline Mini-Games & Booth Promo Broadcaster for Mitu Bot v2:
  1. Rapid Math Challenge (দ্রুত অঙ্ক — 5 random Bangla arithmetic problems, 10s timer)
  2. Riddle Battle (ধাঁধা চ্যালেঞ্জ — 3 Bangladeshi kids' riddles with keyword matching)
  3. Interactive Branching Story Mode (গল্প শোনো — choose-your-own-adventure Bangla stories)
  4. Booth Promo Broadcaster (periodic Creative Juniors exhibition announcements)
"""

from __future__ import annotations

import logging
import random
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from skills import extract_bangla_number, normalize_asr_bn, to_bn_digits

log = logging.getLogger("mitu.minigames")
ROOT = Path(__file__).resolve().parent


class MituMiniGames:
    def __init__(
        self,
        play_clip: Callable[[str], None],
        play_number_clips: Optional[Callable[[List[str]], None]],
        play_sfx: Callable[[str], None],
        set_eye: Callable[[str], None],
        set_subtitle: Callable[[str, float], None],
        listen: Callable[[float], Tuple[str, str, Optional[Tuple[str, Optional[int]]]]],
        show_quiz: Callable[[Optional[Dict[str, Any]], Optional[int], bool], None],
        show_score: Callable[[Optional[int]], None],
        sleep_fn: Callable[[float], None],
        yaml_path: Path = ROOT / "minigames.yaml",
        rng: Optional[random.Random] = None,
    ) -> None:
        self.play_clip = play_clip
        self.play_number_clips = play_number_clips
        self.play_sfx = play_sfx
        self.set_eye = set_eye
        self.set_subtitle = set_subtitle
        self.listen = listen
        self.show_quiz = show_quiz
        self.show_score = show_score
        self.sleep = sleep_fn
        self.rng = rng or random.Random()
        self.data = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8")) if Path(yaml_path).exists() else {}
        self._promo_idx = 0
        self._story_idx = 0

    def _finish_clean(self) -> None:
        self.show_quiz(None, None, False)
        self.show_score(None)
        self.set_eye("idle")

    def play_cit_19_speech(self) -> str:
        """Play the Creative IT Institute 19th Anniversary celebration speech."""
        self.play_sfx("correct")
        self.set_eye("excited")
        self.set_subtitle("ক্রিয়েটিভ আইটির ১৯ বছর পূর্তির শুভেচ্ছা!", 14.0)
        self.play_clip("mg_cit_19_speech")
        self.set_eye("love")
        self.sleep(1.5)
        self.set_eye("idle")
        return "mg_cit_19_speech"

    def play_cit_19_short(self) -> str:
        """Play the short Creative IT Institute 19th Anniversary wish."""
        self.play_sfx("correct")
        self.set_eye("excited")
        self.set_subtitle("শুভ ১৯তম জন্মদিন, ক্রিয়েটিভ আইটি!", 8.0)
        self.play_clip("mg_cit_19_short")
        self.set_eye("love")
        self.sleep(1.2)
        self.set_eye("idle")
        return "mg_cit_19_short"

    def play_promo(self) -> str:
        """Play one rotating Creative Juniors booth announcement."""
        keys = [k for k in self.data.get("lines", {}) if k.startswith("mg_promo_")]
        if not keys:
            return ""
        clip = keys[self._promo_idx % len(keys)]
        self._promo_idx += 1
        text = self.data["lines"][clip]
        self.set_eye("attract")
        self.set_subtitle(text, 6.0)
        self.play_clip(clip)
        self.set_eye("idle")
        return clip

    def run_rapid_math(self, n_questions: int = 5, timeout_sec: float = 10.0) -> Dict[str, Any]:
        """5-round offline Bangla Rapid Math Challenge."""
        score = 0
        try:
            self.set_eye("excited")
            self.set_subtitle("দ্রুত অঙ্ক চ্যালেঞ্জ!", 4.0)
            self.play_clip("mg_math_intro")
            for idx in range(n_questions):
                if self.rng.random() < 0.65:
                    a = self.rng.randint(3, 25)
                    b = self.rng.randint(2, 20)
                    ans = a + b
                    op_sym, op_clip = "+", "mg_math_plus"
                else:
                    a = self.rng.randint(10, 35)
                    b = self.rng.randint(2, a - 1)
                    ans = a - b
                    op_sym, op_clip = "-", "mg_math_minus"

                q_text = f"দ্রুত অঙ্ক ({to_bn_digits(idx + 1)}/{to_bn_digits(n_questions)}):  {to_bn_digits(a)} {op_sym} {to_bn_digits(b)} = ?"
                card = {
                    "id": f"math_{idx}",
                    "q": q_text,
                    "options": ["বাংলায় সংখ্যা বলুন", f"উত্তর: ?", "দ্রুত বলুন!"],
                    "answer": 0,
                }
                self.show_quiz(card, None, False)
                self.set_eye("speaking")
                if self.play_number_clips is not None:
                    self.play_number_clips([f"num_{a}"])
                    self.play_clip(op_clip)
                    self.play_number_clips([f"num_{b}"])
                    self.play_clip("mg_math_equals")
                else:
                    self.play_clip("mg_math_equals")

                self.set_eye("listening")
                src, text, kp = self.listen(timeout_sec)
                if src == "keypad" and kp is not None and kp[0] == "reset":
                    break
                got = extract_bangla_number(text) if (src == "voice" and text) else None
                if got == ans:
                    score += 1
                    self.play_sfx("correct")
                    self.set_eye("correct")
                    self.set_subtitle(f"সঠিক! {to_bn_digits(a)} {op_sym} {to_bn_digits(b)} = {to_bn_digits(ans)}", 3.5)
                    self.play_clip("mg_math_correct")
                else:
                    self.play_sfx("wrong")
                    self.set_eye("wrong")
                    self.set_subtitle(f"সঠিক উত্তর: {to_bn_digits(ans)}", 3.5)
                    self.play_clip("mg_math_wrong")
                    if self.play_number_clips is not None and 0 <= ans <= 100:
                        self.play_number_clips([f"num_{ans}"])

            self.show_quiz(None, None, False)
            stars = min(3, max(0, round((score / max(1, n_questions)) * 3)))
            self.show_score(stars)
            self.set_eye("excited" if score >= 3 else "greeting")
            self.set_subtitle(f"দ্রুত অঙ্ক স্কোর: {to_bn_digits(score)} / {to_bn_digits(n_questions)}", 5.0)
            self.play_clip("mg_math_done")
            self.sleep(2.0)
        finally:
            self._finish_clean()
        return {"game": "rapid_math", "score": score, "total": n_questions, "completed": True}

    def run_riddle_battle(self, n_riddles: int = 3, timeout_sec: float = 10.0) -> Dict[str, Any]:
        """3-round Bangladeshi kids' Riddle Battle."""
        riddles = list(self.data.get("riddles", []))
        if not riddles:
            return {"game": "riddle_battle", "score": 0, "total": 0, "completed": False}
        picked = self.rng.sample(riddles, min(n_riddles, len(riddles)))
        score = 0
        try:
            self.set_eye("excited")
            self.set_subtitle("বাংলা ধাঁধা চ্যালেঞ্জ!", 4.0)
            self.play_clip("mg_riddle_intro")
            for idx, r in enumerate(picked):
                card = {
                    "id": r["id"],
                    "q": f"ধাঁধা {to_bn_digits(idx + 1)}: {r['q']}",
                    "options": ["ভেবে উত্তর বলুন!", "বাংলায় বলুন", "১০ সেকেন্ড সময়"],
                    "answer": 0,
                }
                self.show_quiz(card, None, False)
                self.set_eye("speaking")
                self.play_clip(f"mg_{r['id']}_q")

                self.set_eye("listening")
                src, text, kp = self.listen(timeout_sec)
                if src == "keypad" and kp is not None and kp[0] == "reset":
                    break
                norm = normalize_asr_bn(text) if (src == "voice" and text) else ""
                hit = any(normalize_asr_bn(kw) in norm for kw in r.get("keywords", []) if kw)
                if hit:
                    score += 1
                    self.play_sfx("correct")
                    self.set_eye("correct")
                else:
                    self.play_sfx("wrong")
                    self.set_eye("wrong")
                self.set_subtitle(r["reveal"], 4.5)
                self.play_clip(f"mg_{r['id']}_a")

            self.show_quiz(None, None, False)
            self.show_score(min(3, score))
            self.set_eye("excited" if score >= 2 else "greeting")
            self.set_subtitle(f"ধাঁধা স্কোর: {to_bn_digits(score)} / {to_bn_digits(len(picked))}", 5.0)
            self.play_clip("mg_riddle_done")
            self.sleep(2.0)
        finally:
            self._finish_clean()
        return {"game": "riddle_battle", "score": score, "total": len(picked), "completed": True}

    def run_story_mode(self, timeout_sec: float = 10.0) -> Dict[str, Any]:
        """Interactive 2-choice Bangla adventure story."""
        stories = list(self.data.get("stories", []))
        if not stories:
            return {"game": "story_mode", "choice": 0, "completed": False}
        story = stories[self._story_idx % len(stories)]
        self._story_idx += 1
        choice = 1
        try:
            self.set_eye("greeting")
            self.set_subtitle(story["title"], 4.0)
            self.play_clip("mg_story_intro")

            card = {
                "id": f"story_{story['id']}",
                "q": story["title"],
                "options": [story["opt1_label"], story["opt2_label"], "এক বা দুই বলুন"],
                "answer": 0,
            }
            self.show_quiz(card, None, False)
            self.set_eye("speaking")
            self.play_clip(f"mg_story_{story['id']}_p1")
            self.play_clip("mg_story_ask")

            self.set_eye("listening")
            src, text, kp = self.listen(timeout_sec)
            if src == "keypad" and kp is not None:
                if kp[0] == "reset":
                    return {"game": "story_mode", "choice": 0, "completed": False}
                if kp[0] == "answer" and kp[1] == 1:
                    choice = 2
            elif src == "voice" and text:
                norm = normalize_asr_bn(text)
                if any(w in norm for w in ("দুই", "২", "2", "দ্বিতীয়", "নৌকা", "ড্রোন", "তুই")):
                    choice = 2
                else:
                    choice = 1

            self.show_quiz(None, None, False)
            self.set_eye("cool" if choice == 2 else "excited")
            end_key = f"mg_story_{story['id']}_e{choice}"
            self.set_subtitle(story[f"end{choice}"], 6.0)
            self.play_clip(end_key)
            self.sleep(1.0)
        finally:
            self._finish_clean()
        return {"game": "story_mode", "story_id": story["id"], "choice": choice, "completed": True}
