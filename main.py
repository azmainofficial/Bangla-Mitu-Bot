#!/usr/bin/env python3
"""
Mitu Bot — Production Offline Bangla Quiz Robot for Creative Juniors.

State machine:
IDLE -> face near 1s -> GREET -> INTRO -> ASK_QUIZ
  -> yes -> 3 x (QUESTION -> LISTEN -> REVEAL) -> SCORE -> AGAIN -> BYE -> IDLE
  -> no or silence -> BYE -> IDLE
"""

import concurrent.futures
import logging
import os
import random
import signal
import socket
import sys
import threading
import time
from itertools import combinations
from pathlib import Path
from typing import Any, Collection, Callable, Dict, List, Optional, Sequence, Tuple

import yaml

from audio import AudioEngine
from brain import DialogueState, MituBrain
from dashboard import StaffDashboardServer
from boot_screen import load_logo, render_status
from face import EYE_THEMES, EyeFace, VALID_STATES
from minigames import MituMiniGames
from fb import Framebuffer
from intents import match_answer, match_yes_no
from keypad import StaffKeypad
from quiz_screen import QuizScreen
from learner import MituAutoLearner
from trainer import MituConversationTrainer
from storage import MituStorage
from vision import VisionTracker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [MITU] %(levelname)s: %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("mitu.main")


class _DashLogBuffer(logging.Handler):
    """Lightweight in-memory ring buffer for the offline Staff Dashboard Live Logs tab."""

    def __init__(self, maxlen: int = 45) -> None:
        super().__init__()
        self._buf: List[str] = []
        self._maxlen = maxlen
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = time.strftime("%H:%M:%S") + " " + self.format(record)
            with self._lock:
                self._buf.append(msg)
                if len(self._buf) > self._maxlen:
                    self._buf = self._buf[-self._maxlen:]
        except Exception:
            pass

    def snapshot(self) -> List[str]:
        with self._lock:
            return list(self._buf)

ROOT = Path(__file__).resolve().parent
AUDIO_DIR = ROOT / "assets" / "audio"
NUMBERS_DIR = ROOT / "assets" / "numbers"
SFX_DIR = ROOT / "assets" / "sfx"


def sd_notify(state: str) -> bool:
    """Send a systemd sd_notify datagram using stdlib only. No-op outside systemd."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return False
    if addr.startswith("@"):
        addr = chr(0) + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(state.encode("utf-8"), addr)
        return True
    except OSError:
        return False


def read_health_metrics() -> Tuple[Optional[float], Optional[float]]:
    """Return (cpu_temp_c, rss_mb) from Linux sysfs/procfs, or (None, None) if unavailable."""
    temp_c: Optional[float] = None
    rss_mb: Optional[float] = None
    try:
        raw = Path("/sys/class/thermal/thermal_zone0/temp").read_text(encoding="utf-8").strip()
        temp_c = int(raw) / 1000.0
    except Exception:
        pass
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split()
                if len(parts) >= 2:
                    rss_mb = int(parts[1]) / 1024.0
                break
    except Exception:
        pass
    return temp_c, rss_mb


def _question_kind(q: Dict[str, Any]) -> str:
    kind = q.get("kind")
    if kind:
        return str(kind)
    # Backwards-compatible fallback for old script files.
    if q.get("draw"):
        return "visual"
    return "other"


def _group_by_kind(questions: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for q in questions:
        groups.setdefault(_question_kind(q), []).append(q)
    return groups


def pick_round_questions(
    all_questions: Sequence[Dict[str, Any]],
    k: int = 3,
    rng=None,
    recent_ids: Optional[Collection[str]] = None,
) -> List[Dict[str, Any]]:
    """Pick k questions from distinct kinds, avoiding the last five rounds.

    A round still includes at least one picture question and one drawn question
    whenever the available kinds make that possible.
    """
    r = rng or random
    if len(all_questions) <= k:
        return list(all_questions)

    recent = set(recent_ids or ())
    pool = [q for q in all_questions if q.get("id") not in recent]
    groups = _group_by_kind(pool)
    if len(groups) < k:
        # Never dead-end because history temporarily exhausted the pool.
        groups = _group_by_kind(all_questions)
    kinds = list(groups)

    if len(kinds) >= k:
        plans: List[Tuple[Tuple[str, ...], str, str]] = []
        for combo in combinations(kinds, k):
            for draw_kind in combo:
                if not any(q.get("draw") for q in groups[draw_kind]):
                    continue
                for image_kind in combo:
                    if image_kind == draw_kind:
                        continue
                    if any(q.get("image") for q in groups[image_kind]):
                        plans.append((combo, draw_kind, image_kind))
        if plans:
            combo, draw_kind, image_kind = r.choice(plans)
            picked = [
                r.choice([q for q in groups[draw_kind] if q.get("draw")]),
                r.choice([q for q in groups[image_kind] if q.get("image")]),
            ]
            picked.extend(r.choice(groups[kk]) for kk in combo if kk not in (draw_kind, image_kind))
            r.shuffle(picked)
            return picked

        # No draw+picture plan available: still use distinct kinds.
        combo = r.sample(kinds, k)
        return [r.choice(groups[kk]) for kk in combo]

    return r.sample(list(all_questions), min(k, len(all_questions)))


class ResetToIdle(Exception):
    """Raised when staff presses keypad '0' to reset immediately to IDLE."""


class VisitorLeft(Exception):
    """Raised when the visitor walks away from the camera during a round."""


class MituController:
    """Testable conversation state machine separated from hardware loops via callbacks."""

    def __init__(
        self,
        script: Dict[str, Any],
        cfg: Dict[str, Any],
        play_clip_fn: Callable[[str], None],
        play_sfx_fn: Callable[[str], None],
        listen_fn: Callable[[float], Tuple[str, Optional[str], Optional[Tuple[str, Optional[int]]]]],
        set_eye_fn: Callable[[str], None],
        show_quiz_fn: Callable[[Optional[Dict[str, Any]], Optional[int], bool], None],
        show_score_fn: Optional[Callable[[Optional[int]], None]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        rng=None,
        brain: Optional[Any] = None,
        play_number_clips_fn: Optional[Callable[[Sequence[str]], None]] = None,
        set_subtitle_fn: Optional[Callable[[str, float], None]] = None,
        storage: Optional[Any] = None,
        set_battle_scores_fn: Optional[Callable[[Optional[Tuple[int, int, int]]], None]] = None,
    ) -> None:
        self.script = script
        self.cfg = cfg
        self.play_clip = play_clip_fn
        self.play_sfx = play_sfx_fn
        self.listen = listen_fn
        self.set_eye = set_eye_fn
        self.show_quiz = show_quiz_fn
        self.show_score = show_score_fn or (lambda _score: None)
        self.sleep = sleep_fn
        self.rng = rng or random
        self.brain = brain
        self.play_number_clips = play_number_clips_fn
        self.set_subtitle = set_subtitle_fn or (lambda _t, _ttl=4.0: None)
        self.storage = storage
        self.set_battle_scores = set_battle_scores_fn or (lambda _b: None)

        ccfg = cfg.get("conversation", {})
        self.q_per_round = int(ccfg.get("questions_per_round", 3))
        self.silence_sec = float(ccfg.get("silence_timeout_sec", 6.0))
        self.cooldown_sec = float(ccfg.get("cooldown_sec", 30.0))
        self.attract_min_sec = float(ccfg.get("attract_min_sec", 45.0))
        self.attract_max_sec = max(self.attract_min_sec, float(ccfg.get("attract_max_sec", 60.0)))

        self.mode = str(ccfg.get("mode", "chat_first"))
        self.dialogue = DialogueState()
        self.state = "IDLE"
        self.last_score = 0
        self.current_question: Optional[Dict[str, Any]] = None
        self.recent_rounds: List[List[str]] = []
        self._last_variant: Dict[str, int] = {}

    def _pick_variant(self, base_key: str) -> str:
        val = self.script.get("lines", {}).get(base_key)
        if isinstance(val, list) and val:
            if len(val) > 1 and base_key in self._last_variant:
                choices = [i for i in range(len(val)) if i != self._last_variant[base_key]]
                idx = self.rng.choice(choices)
            else:
                idx = self.rng.randrange(len(val))
            self._last_variant[base_key] = idx
            return f"{base_key}_{idx}"
        return base_key

    def idle_attract(self) -> None:
        """Play one attraction line. audio.play_wav mutes the mic for its duration."""
        self.state = "IDLE"
        self.set_eye("attract")
        self.play_clip(self._pick_variant("attract"))
        self.set_eye("idle")

    def next_attract_delay(self) -> float:
        return self.rng.uniform(self.attract_min_sec, self.attract_max_sec)

    def _pick_round(self) -> List[Dict[str, Any]]:
        recent = {qid for round_ids in self.recent_rounds for qid in round_ids}
        picked = pick_round_questions(
            self.script["questions"], self.q_per_round, rng=self.rng, recent_ids=recent
        )
        self.recent_rounds.append([q["id"] for q in picked])
        self.recent_rounds = self.recent_rounds[-5:]
        return picked

    def _check_reset(self, src: str, kp: Optional[Tuple[str, Optional[int]]]) -> None:
        if src == "keypad" and kp is not None and kp[0] == "reset":
            log.info("Staff keypad RESET (0) pressed -> returning to IDLE")
            raise ResetToIdle()

    def _listen_event(self, label: str, summary: Dict[str, Any]):
        self.set_eye("listening")
        src, text, kp = self.listen(self.silence_sec)
        self._check_reset(src, kp)
        if src == "face_left":
            log.info("Visitor left during %s -> returning to IDLE", label)
            raise VisitorLeft()
        return src, text, kp

    def _play_countdown(self) -> None:
        self.state = "COUNTDOWN"
        self.set_eye("speaking")
        self.play_clip(self._pick_variant("countdown"))

    def _return_idle(self) -> None:
        self.current_question = None
        self.show_quiz(None, None, False)
        self.show_score(None)
        self.state = "IDLE"
        self.set_eye("idle")

    def run_single_round(self) -> Dict[str, Any]:
        """Run one visitor session (greeting through the final bye). Returns a summary."""
        summary: Dict[str, Any] = {
            "completed": False,
            "accepted_quiz": False,
            "questions_asked": 0,
            "question_ids": [],
            "score": 0,
            "round_scores": [],
            "replays": 0,
            "again_answer": None,
            "exit_reason": "",
            "transcripts": [],
        }
        try:
            # 1. GREET -> any reply (silence 6s: repeat once; twice: BYE)
            self.state = "GREET"
            self.show_score(None)
            self.show_quiz(None, None, False)
            self.set_eye("greeting")
            greet_clip = self._pick_variant("greet")
            self.sleep(0.25)
            self.set_eye("speaking")
            self.play_clip(greet_clip)

            replied = False
            for attempt in range(2):
                src, text, kp = self._listen_event("GREET", summary)
                if src == "voice" and text:
                    summary["transcripts"].append(("GREET", text))
                    replied = True
                    break
                if src == "keypad" and kp is not None:
                    summary["transcripts"].append(("GREET", f"keypad:{kp[0]}"))
                    replied = True
                    break
                if attempt == 0:
                    log.info("GREET silence -> repeating greeting once")
                    self.set_eye("speaking")
                    self.play_clip(greet_clip)

            if not replied:
                summary["exit_reason"] = "greet_silence_2x"
                self._do_bye()
                return summary

            # 2. INTRO
            self.state = "INTRO"
            self.set_eye("speaking")
            self.play_clip(self._pick_variant("intro"))

            # 3. ASK_QUIZ -> yes / no / silence (repeat once, twice -> BYE)
            self.state = "ASK_QUIZ"
            self.set_eye("speaking")
            self.play_clip(self._pick_variant("ask_quiz"))

            decision: Optional[str] = None
            for attempt in range(2):
                src, text, kp = self._listen_event("ASK_QUIZ", summary)
                if src == "keypad" and kp is not None:
                    if kp[0] in ("yes", "answer"):
                        decision = "yes"
                        summary["transcripts"].append(("ASK_QUIZ", f"keypad:{kp}"))
                        break
                    if kp[0] == "no":
                        decision = "no"
                        summary["transcripts"].append(("ASK_QUIZ", "keypad:no"))
                        break
                elif src == "voice" and text:
                    summary["transcripts"].append(("ASK_QUIZ", text))
                    if self.brain is not None:
                        pre = self.brain.answer(text, state=self.dialogue)
                        if pre.kind == "skill_mode" and pre.mode_action == "battle":
                            return self.run_battle_round()
                    decision = match_yes_no(text, self.script["intents"])
                    if decision in ("yes", "no"):
                        break
                    if self.brain is not None:
                        chat_action = self._try_chat_reply(text, summary, allow_fallback=False)
                        if chat_action == "battle":
                            return self.run_battle_round()
                        if chat_action in ("yes", "no"):
                            decision = chat_action
                            break
                        if chat_action == "chatted":
                            decision = self._run_chat_followup(summary)
                            break

                if attempt == 0:
                    log.info("ASK_QUIZ unclear/silence -> repeating ask_quiz once")
                    self.set_eye("speaking")
                    self.play_clip(self._pick_variant("ask_quiz"))

            if decision == "battle":
                return self.run_battle_round()
            if decision != "yes":
                summary["exit_reason"] = "declined_quiz" if decision == "no" else "ask_quiz_silence_2x"
                self._do_bye()
                return summary

            summary["accepted_quiz"] = True
            self._play_countdown()

            while True:
                questions = self._pick_round()
                score = self._run_quiz_set(questions, summary)
                if score is None:
                    return summary

                # 5. SCORE: stars, logo and confetti for 3/3
                self.state = "SCORE"
                self.last_score = score
                summary["score"] = score
                summary["round_scores"].append(score)
                self.show_quiz(None, None, False)
                self.show_score(score)
                self.set_eye("correct" if score >= 2 else "greeting")
                if score >= 1:
                    self.play_sfx("cheer")
                self.play_clip(self._pick_variant(f"score_{min(3, max(0, score))}"))

                # 6. AGAIN -> asked once. No or silence -> BYE.
                self.state = "AGAIN"
                self.set_eye("speaking")
                self.play_clip(self._pick_variant("again"))
                src, text, kp = self._listen_event("AGAIN", summary)
                answer = "silence"
                if src == "keypad" and kp is not None:
                    if kp[0] in ("yes", "answer"):
                        answer = "yes"
                    elif kp[0] == "no":
                        answer = "no"
                    summary["transcripts"].append(("AGAIN", f"keypad:{kp[0]}"))
                elif src == "voice" and text:
                    summary["transcripts"].append(("AGAIN", text))
                    answer = match_yes_no(text, self.script["intents"]) or "unclear"
                summary["again_answer"] = answer

                if answer == "yes":
                    log.info("Visitor wants another quiz -> starting new question set")
                    summary["replays"] += 1
                    self.show_score(None)
                    self._play_countdown()
                    continue

                summary["completed"] = True
                summary["exit_reason"] = "completed"
                if self.storage is not None:
                    sid = self.storage.record_session(
                        mode="solo",
                        score=summary["score"],
                        questions_answered=summary["questions_asked"],
                        duration_sec=0.0,
                        exit_reason="completed",
                        completed=True,
                    )
                    if summary["score"] > 0:
                        self.storage.add_leaderboard_entry(f"খেলোয়াড় #{sid}", summary["score"], mode="solo")
                self._do_bye()
                return summary

        except ResetToIdle:
            self._return_idle()
            summary["exit_reason"] = "keypad_reset"
            return summary
        except VisitorLeft:
            self._return_idle()
            summary["exit_reason"] = "visitor_left"
            return summary

    def _run_quiz_set(self, questions: Sequence[Dict[str, Any]], summary: Dict[str, Any]) -> Optional[int]:
        """Ask one set of questions. Returns the score, or None when the round ended politely."""
        score = 0
        streak = 0
        for q in questions:
            qid = q["id"]
            self.current_question = q
            summary["questions_asked"] += 1
            summary["question_ids"].append(qid)
            self.state = "QUESTION"
            self.set_eye("speaking")
            self.show_quiz(q, None, False)
            self.play_clip(f"q_{qid}")

            self.state = "LISTEN"
            chosen: Optional[int] = None
            for attempt in range(2):
                src, text, kp = self._listen_event(f"Q:{qid}", summary)
                if src == "keypad" and kp is not None and kp[0] == "answer":
                    chosen = int(kp[1])
                    summary["transcripts"].append((f"Q:{qid}", f"keypad:{chosen+1}"))
                    break
                if src == "voice" and text:
                    summary["transcripts"].append((f"Q:{qid}", text))
                    chosen = match_answer(text, q["options"])
                    if chosen is not None:
                        break

                if attempt == 0:
                    log.info("Q:%s silence/unmatched -> playing repeat once", qid)
                    self.set_eye("speaking")
                    self.play_clip(self._pick_variant("repeat"))

            if chosen is None:
                summary["exit_reason"] = f"question_silence_2x:{qid}"
                self.current_question = None
                self.show_quiz(None, None, False)
                self._do_bye()
                return None

            # REVEAL
            self.state = "REVEAL"
            is_right = (chosen == int(q["answer"]))
            if self.storage is not None:
                self.storage.record_question_result(qid, is_right)
            if is_right:
                score += 1
                streak += 1
                summary["score"] = score
                self.set_eye("correct")
                self.show_quiz(q, chosen, True)
                self.play_sfx("correct")
                praise = "streak" if streak >= 2 else "correct"
                if streak >= 2:
                    log.info("Streak: %d correct in a row -> special praise", streak)
                self.play_clip(self._pick_variant(praise))
            else:
                streak = 0
                self.set_eye("wrong")
                self.show_quiz(q, chosen, True)
                self.play_sfx("miss")
                self.play_clip(self._pick_variant("wrong"))

            if q.get("image"):
                self.play_sfx("pop")
            self.play_clip(f"q_{qid}_reveal")
            # Ensure visitor gets full 3s to enjoy the reveal picture/animation
            self.sleep(2.2)

        self.current_question = None
        return score

    def _ask_battle_question(self, q: Dict[str, Any], summary: Dict[str, Any]) -> Optional[bool]:
        """Ask one battle question; returns True if correct, False if wrong, None on 2x silence."""
        qid = q["id"]
        self.current_question = q
        summary["questions_asked"] += 1
        summary["question_ids"].append(qid)
        self.state = "QUESTION"
        self.set_eye("battle")
        self.show_quiz(q, None, False)
        self.play_clip(f"q_{qid}")

        self.state = "LISTEN"
        chosen: Optional[int] = None
        for attempt in range(2):
            src, text, kp = self._listen_event(f"B:{qid}", summary)
            if src == "keypad" and kp is not None and kp[0] == "answer":
                chosen = int(kp[1])
                summary["transcripts"].append((f"B:{qid}", f"keypad:{chosen+1}"))
                break
            if src == "voice" and text:
                summary["transcripts"].append((f"B:{qid}", text))
                chosen = match_answer(text, q["options"])
                if chosen is not None:
                    break
            if attempt == 0:
                self.set_eye("speaking")
                self.play_clip(self._pick_variant("repeat"))

        if chosen is None:
            self.current_question = None
            self.show_quiz(None, None, False)
            return None

        self.state = "REVEAL"
        is_right = (chosen == int(q["answer"]))
        if self.storage is not None:
            self.storage.record_question_result(qid, is_right)
        self.set_eye("correct" if is_right else "wrong")
        self.show_quiz(q, chosen, True)
        self.play_sfx("correct" if is_right else "miss")
        self.play_clip(self._pick_variant("correct" if is_right else "wrong"))
        self.play_clip(f"q_{qid}_reveal")
        self.sleep(0.6)
        self.current_question = None
        return is_right

    def run_chat_first_round(self, max_turns: int = 15) -> Dict[str, Any]:
        """Chat-First dynamic robot conversation: ask anything freely, switch to Quiz or 2P Battle anytime."""
        t0 = time.monotonic()
        self.dialogue.reset()
        summary: Dict[str, Any] = {
            "mode": "chat",
            "chat_turns": 0,
            "score": 0,
            "questions_asked": 0,
            "question_ids": [],
            "transcripts": [],
            "completed": False,
            "exit_reason": "unknown",
        }
        try:
            self.state = "CHAT"
            self.show_quiz(None, None, False)
            self.show_score(None)
            self.set_eye("greeting")
            greet_key = "chat_greet" if "chat_greet" in self.script.get("lines", {}) else "greet"
            self.play_clip(self._pick_variant(greet_key))

            consecutive_silence = 0
            for _ in range(max_turns):
                src, text, kp = self._listen_event("CHAT", summary)
                if src == "keypad" and kp is not None:
                    if kp[0] == "battle":
                        return self.run_battle_round()
                    if kp[0] in ("yes", "answer"):
                        return self._run_quiz_from_chat(summary)
                    if kp[0] == "no":
                        summary["exit_reason"] = "keypad_bye"
                        break
                    continue

                if src == "voice" and text:
                    consecutive_silence = 0
                    summary["transcripts"].append(("CHAT", text))
                    if self.brain is not None:
                        self.set_eye("chat_thinking")
                        act = self._try_chat_reply(text, summary, allow_fallback=True)
                        if act == "battle":
                            return self.run_battle_round()
                        if act == "math" and getattr(self, "minigames", None) is not None:
                            return self.minigames.run_rapid_math()
                        if act == "riddle" and getattr(self, "minigames", None) is not None:
                            return self.minigames.run_riddle_battle()
                        if act == "story" and getattr(self, "minigames", None) is not None:
                            return self.minigames.run_story_mode()
                        if act == "yes":
                            return self._run_quiz_from_chat(summary)
                        if act == "no":
                            summary["exit_reason"] = "visitor_bye"
                            break
                    continue

                consecutive_silence += 1
                if consecutive_silence >= 2:
                    summary["exit_reason"] = "chat_silence_2x"
                    break

            summary["completed"] = summary["chat_turns"] > 0
            if summary["exit_reason"] == "unknown":
                summary["exit_reason"] = "chat_max_turns"
            if self.storage is not None:
                self.storage.record_session(
                    mode="chat",
                    score=summary["chat_turns"],
                    questions_answered=0,
                    duration_sec=round(time.monotonic() - t0, 1),
                    exit_reason=summary["exit_reason"],
                    completed=summary["completed"],
                )
            self._do_bye()
            return summary
        except ResetToIdle:
            self._return_idle()
            summary["exit_reason"] = "keypad_reset"
            return summary
        except VisitorLeft:
            self._return_idle()
            summary["exit_reason"] = "visitor_left"
            return summary

    def _run_quiz_from_chat(self, summary: Dict[str, Any]) -> Dict[str, Any]:
        """Jump straight into Solo Quiz when visitor asks for a quiz during open chat."""
        summary["mode"] = "solo"
        summary["accepted_quiz"] = True
        self._play_countdown()
        questions = self._pick_round()
        score = self._run_quiz_set(questions, summary)
        if score is None:
            return summary
        self.state = "SCORE"
        self.last_score = score
        summary["score"] = score
        self.show_quiz(None, None, False)
        self.show_score(score)
        self.set_eye("correct" if score >= 2 else "greeting")
        if score >= 1:
            self.play_sfx("cheer")
        self.play_clip(self._pick_variant(f"score_{min(3, max(0, score))}"))
        summary["completed"] = True
        summary["exit_reason"] = "completed"
        if self.storage is not None:
            sid = self.storage.record_session(
                mode="solo",
                score=score,
                questions_answered=summary["questions_asked"],
                duration_sec=0.0,
                exit_reason="completed",
                completed=True,
            )
            if score > 0:
                self.storage.add_leaderboard_entry(f"খেলোয়াড় #{sid}", score, mode="solo")
        self._do_bye()
        return summary

    def run_battle_round(self) -> Dict[str, Any]:
        """2-Player Battle Mode: 3 questions each (6 total) + sudden-death tie-breaker."""
        t0 = time.monotonic()
        summary: Dict[str, Any] = {
            "mode": "battle",
            "p1_score": 0,
            "p2_score": 0,
            "score": 0,
            "tie_breaker": False,
            "winner": None,
            "questions_asked": 0,
            "question_ids": [],
            "transcripts": [],
            "completed": False,
            "exit_reason": "unknown",
        }
        try:
            self.state = "BATTLE"
            self.set_eye("battle")
            self.show_score(None)
            self.play_clip("battle_start")

            all_qs = list(self.script["questions"])
            self.rng.shuffle(all_qs)
            main_qs = all_qs[:6]
            spare_qs = all_qs[6:8]

            p1 = 0
            p2 = 0
            for idx, q in enumerate(main_qs):
                player = 1 if (idx % 2 == 0) else 2
                self.set_battle_scores((p1, p2, player))
                self.set_eye("battle")
                self.play_clip("battle_p1_turn" if player == 1 else "battle_p2_turn")
                res = self._ask_battle_question(q, summary)
                if res is None:
                    summary["exit_reason"] = "battle_silence_2x"
                    break
                if res:
                    if player == 1:
                        p1 += 1
                    else:
                        p2 += 1
                self.set_battle_scores((p1, p2, player))

            # Sudden-death tie-breaker if scores are equal after full 6 questions
            if summary["exit_reason"] == "unknown" and p1 == p2 and len(spare_qs) >= 2:
                summary["tie_breaker"] = True
                self.set_eye("excited")
                self.play_clip("battle_tie")
                for player, q in ((1, spare_qs[0]), (2, spare_qs[1])):
                    self.set_battle_scores((p1, p2, player))
                    self.play_clip("battle_p1_turn" if player == 1 else "battle_p2_turn")
                    res = self._ask_battle_question(q, summary)
                    if res:
                        if player == 1:
                            p1 += 1
                        else:
                            p2 += 1
                    self.set_battle_scores((p1, p2, player))

            summary["p1_score"] = p1
            summary["p2_score"] = p2
            summary["score"] = max(p1, p2)
            self.show_quiz(None, None, False)
            self.set_battle_scores(None)

            if summary["exit_reason"] == "unknown":
                summary["completed"] = True
                summary["exit_reason"] = "completed"
                self.set_eye("excited")
                self.play_sfx("cheer")
                if p1 > p2:
                    summary["winner"] = "p1"
                    self.play_clip("battle_p1_win")
                elif p2 > p1:
                    summary["winner"] = "p2"
                    self.play_clip("battle_p2_win")
                else:
                    summary["winner"] = "draw"
                    self.play_clip("battle_draw")

            if self.storage is not None:
                sid = self.storage.record_session(
                    mode="battle",
                    score=p1,
                    p2_score=p2,
                    questions_answered=summary["questions_asked"],
                    duration_sec=round(time.monotonic() - t0, 1),
                    exit_reason=summary["exit_reason"],
                    completed=summary["completed"],
                )
                if summary["completed"] and max(p1, p2) > 0:
                    w_lbl = f"দল ১ (#{sid})" if p1 >= p2 else f"দল ২ (#{sid})"
                    self.storage.add_leaderboard_entry(w_lbl, min(3, max(p1, p2)), mode="battle")

            self._do_bye()
            return summary
        except ResetToIdle:
            self.set_battle_scores(None)
            self._return_idle()
            summary["exit_reason"] = "keypad_reset"
            return summary
        except VisitorLeft:
            self.set_battle_scores(None)
            self._return_idle()
            summary["exit_reason"] = "visitor_left"
            return summary

    def _try_chat_reply(
        self,
        text: str,
        summary: Dict[str, Any],
        allow_fallback: bool = False,
    ) -> Optional[str]:
        if self.brain is None:
            return None
        reply = self.brain.answer(text, state=self.dialogue)
        log.info(
            "CHAT: q='%s' -> %s (%s, score=%.2f, %.1fms)",
            text,
            reply.kind,
            reply.entry_id,
            reply.score,
            reply.latency_ms,
        )
        summary.setdefault("chat_turns", 0)
        if reply.kind == "skill_mode":
            if reply.mode_action in ("battle", "math", "riddle", "story"):
                return reply.mode_action
            if reply.mode_action == "quiz":
                return "yes"
            if reply.mode_action == "bye":
                return "no"
            return None
        if reply.kind == "skill_speech" and reply.number_clips and self.play_number_clips is not None:
            self.state = "CHAT"
            self.set_eye("speaking")
            self.set_subtitle(reply.text, 5.0)
            self.play_number_clips(reply.number_clips)
            summary["chat_turns"] += 1
            return "chatted"
        if reply.kind == "kb" and reply.clip_id:
            self.state = "CHAT"
            if any(w in text for w in ("কিউট", "সুন্দর", "ভালোবাসি", "ভালো লাগে", "অসাধারণ", "দারুণ")):
                self.set_eye("love")
                self.sleep(0.45)
            elif (reply.entry_id or "").startswith(("wro_", "tech_robot", "cj_robotics")) or "wro" in text.lower():
                self.set_eye("cool")
                self.sleep(0.45)
            self.set_eye("speaking")
            self.set_subtitle(reply.text, 5.0)
            self.play_clip(reply.clip_id)
            summary["chat_turns"] += 1
            return "chatted"
        if allow_fallback and reply.clip_id:
            if self.storage is not None and hasattr(self.storage, "enqueue_unknown"):
                q_id = self.storage.enqueue_unknown(text)
                if q_id is not None:
                    log.info("Queued unknown question #%d for Gemini sync: '%s'", q_id, text)
            self.state = "CHAT"
            self.set_eye("confused")
            self.sleep(0.45)
            self.set_eye("speaking")
            self.set_subtitle(reply.text, 5.0)
            self.play_clip(reply.clip_id)
            summary["chat_turns"] += 1
            return "chatted"
        return None

    def _run_chat_followup(self, summary: Dict[str, Any], max_turns: int = 4) -> Optional[str]:
        """Allow up to max_turns free-form Bangla Q&A turns before offering quiz or saying bye."""
        for _ in range(max_turns):
            src, text, kp = self._listen_event("CHAT", summary)
            if src == "keypad" and kp is not None:
                if kp[0] in ("yes", "answer"):
                    return "yes"
                if kp[0] == "no":
                    return "no"
            elif src == "voice" and text:
                summary["transcripts"].append(("CHAT", text))
                yn = match_yes_no(text, self.script["intents"])
                if yn in ("yes", "no"):
                    return yn
                act = self._try_chat_reply(text, summary, allow_fallback=True)
                if act in ("yes", "no", "battle"):
                    return act
            else:
                return "no"
        return "no"

    def _do_bye(self) -> None:
        self.state = "BYE"
        self.show_quiz(None, None, False)
        self.show_score(None)
        self.set_eye("bye")
        self.play_clip(self._pick_variant("bye"))
        self.state = "IDLE"
        self.set_eye("idle")


class MituRuntime:
    """Hardware runtime: boot logo, device health checks with on-screen errors, UI loop, rounds."""

    def __init__(self) -> None:
        self.cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        self.script = yaml.safe_load((ROOT / "script.yaml").read_text(encoding="utf-8"))

        dcfg = self.cfg.get("display", {})
        self.fb = Framebuffer(dcfg.get("framebuffer", "/dev/fb0"), dcfg.get("rotation", "ROTATE_90"), int(dcfg.get("padding_left", 0)))
        self.font_bold_path = dcfg.get("font_bold", "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf")
        logo_path = ROOT / dcfg.get("logo", "logo.png")
        self.logo_boot = load_logo(logo_path, (220, 190))
        self.logo_small = load_logo(logo_path, (80, 48))

        # Show logo immediately while the speech and vision models load
        t_boot = time.monotonic()
        self._show_status("লোড হচ্ছে…", "Loading, please wait")
        log.info("Boot screen shown")

        font_reg = dcfg.get("font_regular", "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf")
        eye_theme = str(self.cfg.get("display", {}).get("theme", "purple"))
        self.face = EyeFace(logo=self.logo_small, font_regular=font_reg, theme=eye_theme)
        self._log_ring = _DashLogBuffer(maxlen=45)
        self._log_ring.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
        logging.getLogger().addHandler(self._log_ring)
        self.quiz_screen = QuizScreen(
            self.face,
            font_regular=dcfg.get("font_regular", "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf"),
            font_bold=self.font_bold_path,
            logo=self.logo_small,
        )
        self.fps_target = float(dcfg.get("fps_target", 24))

        def _load_brain():
            try:
                return MituBrain()
            except Exception as e:
                log.warning("MituBrain unavailable (%s) -> running quiz-only mode", e)
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="MituBoot") as pool:
            fut_audio = pool.submit(AudioEngine, self.cfg)
            fut_vision = pool.submit(VisionTracker, self.cfg)
            fut_brain = pool.submit(_load_brain)
            self.keypad = StaffKeypad(enabled=bool(self.cfg.get("keypad", {}).get("enabled", True)))
            self.audio = fut_audio.result()
            self.vision = fut_vision.result()
            self.brain = fut_brain.result()
        self._boot_monotonic = t_boot
        self._main_heartbeat = time.monotonic()
        self._rounds_done = 0
        self._completed_rounds = 0
        self._last_transcript = ""
        self._paused = False

        self._promo_enabled = bool(self.cfg.get("booth", {}).get("promo_enabled", False))
        self._promo_interval_sec = float(self.cfg.get("booth", {}).get("promo_interval_sec", 600.0))
        self._force_promo = False
        self._force_cit19 = False
        self._force_cit19_short = False
        self._force_attract = False
        self._attract_count = 0
        self._battle_scores: Optional[Tuple[int, int, int]] = None
        self._leaderboard_view: Optional[List[Tuple[str, int]]] = None
        self.storage = MituStorage()
        self.learner = MituAutoLearner(storage=self.storage, brain=self.brain)
        self.trainer = MituConversationTrainer(
            brain=self.brain,
            is_idle_fn=lambda: self.controller.state == "IDLE",
        )
        log.info("Models loaded in %.1fs (parallel boot)", time.monotonic() - t_boot)

        self._ui_lock = threading.Lock()
        self._active_q: Optional[Dict[str, Any]] = None
        self._chosen_idx: Optional[int] = None
        self._reveal = False
        self._reveal_t0 = 0.0
        self._question_t0 = 0.0
        self._listen_t0: Optional[float] = None
        self._listen_timeout = float(self.cfg.get("conversation", {}).get("silence_timeout_sec", 10.0))
        self._error_msg: Optional[Tuple[str, str]] = None
        self._error_img = None
        self._score_view: Optional[int] = None
        self._ready_chime_done = False
        self._stop = threading.Event()

        self.controller = MituController(
            script=self.script,
            cfg=self.cfg,
            play_clip_fn=self._play_clip,
            play_sfx_fn=self._play_sfx,
            listen_fn=self._listen,
            set_eye_fn=self.face.set_state,
            show_quiz_fn=self._set_quiz_view,
            show_score_fn=self._set_score_view,
            brain=self.brain,
            play_number_clips_fn=self._play_number_clips,
            set_subtitle_fn=self.face.set_subtitle,
            storage=self.storage,
            set_battle_scores_fn=self._set_battle_scores,
        )
        self.minigames = MituMiniGames(
            play_clip=self._play_clip,
            play_number_clips=self._play_number_clips,
            play_sfx=self._play_sfx,
            set_eye=self.face.set_state,
            set_subtitle=self.face.set_subtitle,
            listen=self._listen,
            show_quiz=self._set_quiz_view,
            show_score=self._set_score_view,
            sleep_fn=time.sleep,
        )
        self.controller.minigames = self.minigames

        dash_cfg = self.cfg.get("dashboard", {})
        self.dashboard: Optional[StaffDashboardServer] = None
        if bool(dash_cfg.get("enabled", True)):
            self.dashboard = StaffDashboardServer(
                get_status_fn=self._dashboard_status,
                on_control_fn=self._dashboard_control,
                on_tuning_fn=self._dashboard_tuning,
                kb_path=ROOT / "knowledge.yaml",
                host=str(dash_cfg.get("host", "0.0.0.0")),
                port=int(dash_cfg.get("port", 8080)),
            )

    # ---------- status / error screens ----------
    def _status_img(self, title: str, sub: str, color=(0, 150, 200)):
        return render_status(self.logo_boot, title, sub, color, self.font_bold_path)

    def _show_status(self, title: str, sub: str, color=(0, 150, 200)) -> None:
        self.fb.blit(self._status_img(title, sub, color), force_full=True)

    def _set_error(self, msg: Optional[Tuple[str, str]]) -> None:
        with self._ui_lock:
            if msg == self._error_msg:
                return
            self._error_msg = msg
            self._error_img = self._status_img(msg[0], msg[1], (200, 45, 55)) if msg else None
        if msg:
            log.warning("HARDWARE ERROR on screen: %s", msg[1])
        else:
            log.info("Hardware OK: camera, mic and speaker ready")

    def _health_check(self) -> bool:
        mic_ok = self.audio.check_and_recover()
        cam_ok = self.vision.camera_ok
        spk_ok = self.audio.output_ok()
        bn, en = [], []
        if not cam_ok:
            bn.append("ক্যামেরা"); en.append("camera")
        if not mic_ok:
            bn.append("মাইক্রোফোন"); en.append("microphone")
        if not spk_ok:
            bn.append("স্পিকার"); en.append("speaker")
        if bn:
            self._set_error((" ও ".join(bn) + " পাওয়া যায়নি", "No " + ", ".join(en) + " - retrying..."))
            return False
        self._set_error(None)
        return True

    # ---------- callbacks used by the controller ----------
    def _set_quiz_view(self, q: Optional[Dict[str, Any]], chosen: Optional[int], reveal: bool) -> None:
        with self._ui_lock:
            if q is not None and q is not self._active_q:
                self._question_t0 = time.monotonic()
            self._active_q = q
            self._chosen_idx = chosen
            self._reveal = reveal
            if reveal:
                self._reveal_t0 = time.monotonic()
                self._listen_t0 = None

    def _set_score_view(self, score: Optional[int]) -> None:
        with self._ui_lock:
            self._score_view = score

    def _set_battle_scores(self, scores: Optional[Tuple[int, int, int]]) -> None:
        with self._ui_lock:
            self._battle_scores = scores

    def _touch_heartbeat(self) -> None:
        self._main_heartbeat = time.monotonic()

    def _play_clip(self, clip_id: str) -> None:
        self._touch_heartbeat()
        p = AUDIO_DIR / f"{clip_id}.wav"
        if not p.exists():
            log.error("Missing audio clip: %s", p)
            return
        log.info("Speaking clip: %s", clip_id)
        self.audio.play_wav(p, on_amplitude=self.face.set_loudness)
        self._touch_heartbeat()

    def _play_sfx(self, sfx_id: str) -> None:
        self._touch_heartbeat()
        p = SFX_DIR / f"{sfx_id}.wav"
        if p.exists():
            self.audio.play_wav(p)
        self._touch_heartbeat()

    def _play_number_clips(self, clip_ids: Sequence[str]) -> None:
        self._touch_heartbeat()
        paths = [NUMBERS_DIR / f"{cid}.wav" for cid in clip_ids]
        self.audio.play_wav_sequence(paths, on_amplitude=self.face.set_loudness)
        self._touch_heartbeat()

    def _listen(self, timeout_sec: float):
        self._touch_heartbeat()
        with self._ui_lock:
            self._listen_t0 = time.monotonic()
            self._listen_timeout = float(timeout_sec)
        try:
            res = self.audio.listen_utterance(
                timeout_sec=timeout_sec,
                face_visible_fn=lambda: self.vision.has_face_recently(max_age=2.0),
                keypad=self.keypad,
                on_partial=lambda txt: self.face.set_subtitle(f"শুনলাম: {txt}", ttl=3.0),
                on_mic_level=self.face.set_loudness,
            )
            if res[0] == "voice" and res[1]:
                self._last_transcript = res[1]
            return res
        finally:
            with self._ui_lock:
                self._listen_t0 = None
            self.face.set_loudness(0.0)
            self._touch_heartbeat()

    # ---------- offline staff dashboard callbacks ----------
    def _dashboard_status(self) -> Dict[str, Any]:
        temp_c, rss_mb = read_health_metrics()
        return {
            "state": self.controller.state,
            "mode": self.controller.mode,
            "paused": self._paused,
            "music_enabled": bool(self.audio.music_runtime_enabled),
            "last_transcript": self._last_transcript,
            "hardware": {
                "camera_ok": bool(self.vision.camera_ok),
                "mic_ok": bool(self.audio._in_stream is not None and self.audio._in_stream.active),
                "speaker_ok": bool(self.audio.output_ok()),
            },
            "health": {
                "cpu_temp_c": temp_c,
                "rss_mb": rss_mb,
                "uptime_sec": round(time.monotonic() - self._boot_monotonic, 1),
                "rounds_done": self._rounds_done,
            },
            "tuning": {
                "voice_gain": round(float(self.audio.voice_gain), 2),
                "music_volume": round(float(self.audio.music_volume), 2),
                "padding_left": int(self.fb.padding_left),
                "silence_timeout_sec": round(float(self.controller.silence_sec), 1),
            },
            "stats": self.storage.get_today_summary(),
            "learning": {**self.storage.get_queue_stats(), "status": self.learner.last_sync_status},
            "trainer": {
                "enabled": self.trainer.enabled,
                "trained_today": self.trainer.trained_today,
                "daily_cap": self.trainer.daily_cap,
                "status": self.trainer.last_status,
            },
            "theme": self.face.theme_name,
            "eye_state": self.face.state,
            "themes": [{"id": k, "label": v["label"], "hex": v["hex"]} for k, v in EYE_THEMES.items()],
            "brain": {
                "entries": len(self.brain.entries) if getattr(self, "brain", None) else 0,
                "phrasings": sum(len(e.get("questions", [])) for e in self.brain.entries) if getattr(self, "brain", None) else 0,
            },
            "pending_questions": [q for _, q in self.storage.get_pending_unknowns(limit=12)],
            "recent_logs": self._log_ring.snapshot() if hasattr(self, "_log_ring") else [],
            "booth": {
                "promo_enabled": bool(getattr(self, "_promo_enabled", False)),
                "promo_interval_sec": int(getattr(self, "_promo_interval_sec", 600)),
                "wave_enabled": bool(getattr(self.vision, "wave_enabled", True)),
            },
        }

    def _dashboard_control(self, action: str) -> Dict[str, Any]:
        if action == "start_solo":
            self._paused = False
            self.keypad.push("solo", None)
            return {"ok": True, "message": "Starting Solo Quiz"}
        if action == "start_chat":
            self._paused = False
            self.keypad.push("chat", None)
            return {"ok": True, "message": "Starting Open Chat"}
        if action in ("mode_chat_first", "mode_quiz_first"):
            new_mode = "chat_first" if action == "mode_chat_first" else "quiz_first"
            self.controller.mode = new_mode
            self.cfg.setdefault("conversation", {})["mode"] = new_mode
            (ROOT / "config.yaml").write_text(yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
            return {"ok": True, "message": f"Switched to {new_mode}"}
        if action == "start_battle":
            self._paused = False
            self.keypad.push("battle", None)
            return {"ok": True, "message": "Starting 2P Battle Mode"}
        if action == "attract":
            self._force_attract = True
            return {"ok": True, "message": "Attract queued"}
        if action in ("answer_1", "answer_2", "answer_3"):
            idx = int(action[-1]) - 1
            self.keypad.push("answer", idx)
            return {"ok": True, "message": f"Option {idx + 1} sent"}
        if action in ("yes", "no", "reset"):
            self.keypad.push(action, None)
            return {"ok": True, "message": f"Action '{action}' sent"}
        if action == "toggle_pause":
            self._paused = not self._paused
            return {"ok": True, "message": "Auto-Speak PAUSED (Manual/Video Mode ON)" if self._paused else "Auto-Speak RESUMED (Normal Mode)"}
        if action == "toggle_music":
            self.audio.music_runtime_enabled = not self.audio.music_runtime_enabled
            return {"ok": True, "message": "Music ON" if self.audio.music_runtime_enabled else "Music OFF"}
        if action == "reset_leaderboard":
            self.storage.clear_today_leaderboard()
            return {"ok": True, "message": "Today's leaderboard cleared"}
        if action == "sync_learn":
            threading.Thread(target=self.learner.sync_now, kwargs={"max_items": 5}, daemon=True).start()
            return {"ok": True, "message": "Syncing unknown queue with Gemini..."}
        if action == "train_now":
            threading.Thread(target=self.trainer.train_cycle, kwargs={"count": 3, "force": True}, daemon=True).start()
            return {"ok": True, "message": "Gemini Trainer coaching Mitu in Bangla..."}
        if action == "toggle_trainer":
            self.trainer.enabled = not self.trainer.enabled
            return {"ok": True, "message": "Auto-Trainer ON" if self.trainer.enabled else "Auto-Trainer OFF"}
        if action.startswith("set_theme:"):
            key = self.face.set_theme(action.split(":", 1)[1])
            self.cfg.setdefault("display", {})["theme"] = key
            (ROOT / "config.yaml").write_text(yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
            return {"ok": True, "message": f"Eye theme: {key}", "theme": key}
        if action == "start_math":
            self._paused = False
            self.keypad.push("math", None)
            return {"ok": True, "message": "Starting Rapid Math Challenge"}
        if action == "start_riddle":
            self._paused = False
            self.keypad.push("riddle", None)
            return {"ok": True, "message": "Starting Riddle Battle"}
        if action == "start_story":
            self._paused = False
            self.keypad.push("story", None)
            return {"ok": True, "message": "Starting Interactive Story Mode"}
        if action == "cit_19_short":
            self._force_cit19_short = True
            return {"ok": True, "message": "Playing Short CIT 19th Anniversary Wish!"}
        if action == "cit_19_speech":
            self._force_cit19 = True
            return {"ok": True, "message": "Playing Creative IT 19th Anniversary Speech!"}
        if action == "promo_now":
            self._force_promo = True
            return {"ok": True, "message": "Booth Promo queued"}
        if action == "toggle_promo":
            self._promo_enabled = not self._promo_enabled
            self.cfg.setdefault("booth", {})["promo_enabled"] = self._promo_enabled
            (ROOT / "config.yaml").write_text(yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
            return {"ok": True, "message": "Booth Promo ON" if self._promo_enabled else "Booth Promo OFF"}
        if action == "toggle_wave":
            self.vision.wave_enabled = not self.vision.wave_enabled
            self.cfg.setdefault("vision", {})["wave_to_wake"] = self.vision.wave_enabled
            (ROOT / "config.yaml").write_text(yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
            return {"ok": True, "message": "Wave-to-Wake ON" if self.vision.wave_enabled else "Wave-to-Wake OFF"}
        if action == "poweroff_pi":
            log.warning("Staff Dashboard requested safe Raspberry Pi poweroff!")
            try:
                self.face.set_state("bye")
                self.face.set_subtitle("পাওয়ার অফ হচ্ছে...", ttl=10.0)
            except Exception:
                pass
            def _do_poweroff():
                time.sleep(1.2)
                import subprocess
                for cmd in (
                    ["sudo", "-n", "/usr/sbin/shutdown", "-h", "now"],
                    ["sudo", "-n", "/usr/sbin/poweroff"],
                    ["sudo", "-n", "/usr/bin/systemctl", "poweroff"],
                ):
                    try:
                        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
                        if r.returncode == 0:
                            return
                        log.error("Poweroff cmd %s failed (%d): %s", cmd, r.returncode, (r.stderr or r.stdout).strip())
                    except Exception as e:
                        log.error("Poweroff cmd %s error: %s", cmd, e)
            threading.Thread(target=_do_poweroff, name="MituPoweroff", daemon=True).start()
            return {"ok": True, "message": "Powering off Raspberry Pi safely..."}
        if action.startswith("expr:"):
            st = action.split(":", 1)[1].strip()
            if st in VALID_STATES:
                self.face.set_state(st)
                return {"ok": True, "message": f"Expression: {st}"}
            return {"ok": False, "error": f"Unknown expression: {st}"}
        return {"ok": False, "error": f"Unknown action: {action}"}

    def _dashboard_tuning(self, body: Dict[str, Any]) -> Dict[str, Any]:
        if "voice_gain" in body:
            vg = max(0.60, min(1.45, float(body["voice_gain"])))
            self.audio.voice_gain = vg
            self.cfg.setdefault("audio", {})["voice_gain"] = round(vg, 2)
        if "music_volume" in body:
            mv = max(0.0, min(0.35, float(body["music_volume"])))
            self.audio.music_volume = mv
            self.cfg.setdefault("music", {})["volume"] = round(mv, 2)
        if "padding_left" in body:
            pl = max(0, min(36, int(body["padding_left"])))
            self.fb.padding_left = pl
            self.fb._prev = None
            self.cfg.setdefault("display", {})["padding_left"] = pl
        if "silence_timeout_sec" in body:
            to = max(5.0, min(15.0, float(body["silence_timeout_sec"])))
            self.controller.silence_sec = to
            self.cfg.setdefault("conversation", {})["silence_timeout_sec"] = round(to, 1)
        (ROOT / "config.yaml").write_text(yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return {"ok": True, "tuning": self._dashboard_status()["tuning"]}

    # ---------- loops ----------
    def _render_loop(self) -> None:
        interval = 1.0 / max(10.0, self.fps_target)
        last_wd = 0.0
        last_metrics = time.monotonic()
        while not self._stop.is_set():
            t0 = time.monotonic()
            if t0 - last_wd >= 10.0:
                if t0 - self._main_heartbeat < 25.0:
                    sd_notify("WATCHDOG=1")
                last_wd = t0
            if t0 - last_metrics >= 300.0:
                temp_c, rss_mb = read_health_metrics()
                uptime_m = (t0 - self._boot_monotonic) / 60.0
                log.info(
                    "HEALTH: temp=%s rss=%s uptime=%.1fm rounds=%d",
                    f"{temp_c:.1f}C" if temp_c is not None else "n/a",
                    f"{rss_mb:.1f}MB" if rss_mb is not None else "n/a",
                    uptime_m,
                    self._rounds_done,
                )
                last_metrics = t0
            gx, gy = self.vision.get_gaze()
            self.face.set_gaze(gx, gy)
            with self._ui_lock:
                q = self._active_q
                chosen = self._chosen_idx
                rev = self._reveal
                rev_el = (t0 - self._reveal_t0) if rev else 0.0
                q_el = (t0 - self._question_t0) if q is not None else 1.0
                l_el = (t0 - self._listen_t0) if (self._listen_t0 is not None and not rev) else None
                l_to = self._listen_timeout
                err_img = self._error_img
                score = self._score_view
                b_scores = self._battle_scores
                lb_view = self._leaderboard_view
            if q is not None:
                img = self.quiz_screen.render_question(
                    q,
                    chosen_idx=chosen,
                    reveal=rev,
                    reveal_elapsed=rev_el,
                    now=t0,
                    listen_elapsed=l_el,
                    listen_timeout=l_to,
                    question_elapsed=q_el,
                    battle_scores=b_scores,
                )
            elif err_img is not None:
                img = err_img
            elif lb_view is not None:
                img = self.quiz_screen.render_leaderboard(lb_view, now=t0)
            elif score is not None:
                img = self.quiz_screen.render_score(score, now=t0)
            else:
                img = self.face.render(now=t0)
            self.fb.blit(img)
            dt = time.monotonic() - t0
            if dt < interval:
                time.sleep(interval - dt)

    def run_forever(self, max_rounds: Optional[int] = None) -> List[Dict[str, Any]]:
        self.keypad.start()
        self.vision.start()
        if self.dashboard is not None:
            self.dashboard.start()
        self.learner.start()
        self.trainer.start()
        ui_thread = threading.Thread(target=self._render_loop, name="MituUI", daemon=True)
        ui_thread.start()
        sd_notify("READY=1")

        near_hold = float(self.cfg.get("vision", {}).get("near_hold_sec", 1.0))
        cooldown_sec = float(self.cfg.get("conversation", {}).get("cooldown_sec", 30.0))
        cooldown_until = 0.0
        last_health = 0.0
        next_attract = time.monotonic() + self.controller.next_attract_delay()
        next_promo = time.monotonic() + self._promo_interval_sec
        results: List[Dict[str, Any]] = []

        # Give the camera a moment to open before the first health check
        t_wait = time.monotonic() + 4.0
        while not self.vision.camera_ok and time.monotonic() < t_wait:
            time.sleep(0.2)

        log.info(
            "Entering IDLE loop (near_hold=%.1fs, attract every %.0f-%.0fs)",
            near_hold, self.controller.attract_min_sec, self.controller.attract_max_sec,
        )
        try:
            while not self._stop.is_set():
                if max_rounds is not None and len(results) >= max_rounds:
                    break
                now = time.monotonic()
                self._main_heartbeat = now
                if now - last_health >= 2.0:
                    healthy = self._health_check()
                    last_health = now
                    if healthy and not self._ready_chime_done:
                        self._ready_chime_done = True
                        self._play_sfx("pop")
                        if self.audio.start_music():
                            log.info(
                                "Background music on at %.0f%% (ducks while speaking, silent while listening)",
                                self.audio.music_volume * 100,
                            )
                        log.info("READY: idle, camera+mic+speaker OK (ready chime played)")
                if self._error_msg is not None:
                    time.sleep(0.2)
                    continue

                now = time.monotonic()
                kp = self.keypad.poll()
                force_battle = kp is not None and kp[0] == "battle"
                force_solo = kp is not None and kp[0] == "solo"
                force_chat = kp is not None and kp[0] == "chat"
                force_math = kp is not None and kp[0] == "math"
                force_riddle = kp is not None and kp[0] == "riddle"
                force_story = kp is not None and kp[0] == "story"
                force_start = force_battle or force_solo or force_chat or force_math or force_riddle or force_story or (kp is not None and kp[0] in ("yes", "answer"))
                # Manual dashboard speech/promo triggers ALWAYS run on staff cue (even in Video/Manual-Only Mode)
                if self._force_cit19_short:
                    self._force_cit19_short = False
                    log.info("Playing Short Creative IT 19th Anniversary Wish...")
                    self.minigames.play_cit_19_short()
                    next_attract = time.monotonic() + self.controller.next_attract_delay()
                    continue
                if self._force_cit19:
                    self._force_cit19 = False
                    log.info("Playing Creative IT 19th Anniversary Celebration Speech...")
                    self.minigames.play_cit_19_speech()
                    next_attract = time.monotonic() + self.controller.next_attract_delay()
                    continue
                if self._force_promo:
                    self._force_promo = False
                    log.info("Playing Creative Juniors Booth Promo (manual trigger)...")
                    self.minigames.play_promo()
                    next_promo = time.monotonic() + self._promo_interval_sec
                    next_attract = time.monotonic() + self.controller.next_attract_delay()
                    continue
                if self._force_attract:
                    self._force_attract = False
                    log.info("Playing Attract (manual trigger)...")
                    self.controller.idle_attract()
                    next_attract = time.monotonic() + self.controller.next_attract_delay()
                    continue

                if self._paused and not force_start:
                    # Drain stale wave/face triggers while auto-speak is paused for filming
                    self.vision.consume_wave()
                    self.vision.reset_near()
                    time.sleep(0.15)
                    continue
                if not force_start:
                    if self._promo_enabled and now >= next_promo and not self.vision.has_face_recently(max_age=2.0):
                        log.info("Playing Creative Juniors Booth Promo broadcast...")
                        self.minigames.play_promo()
                        next_promo = time.monotonic() + self._promo_interval_sec
                        next_attract = time.monotonic() + self.controller.next_attract_delay()
                        continue
                    if now >= next_attract and not self.vision.has_face_recently(max_age=2.0):
                        self._force_attract = False
                        self._attract_count += 1
                        show_lb = (self._attract_count % 2 == 0)
                        if show_lb:
                            lb = self.storage.get_today_leaderboard(limit=5)
                            with self._ui_lock:
                                self._leaderboard_view = lb
                            log.info("IDLE attract #%d -> showing Top-5 Leaderboard (%d entries)", self._attract_count, len(lb))
                        else:
                            log.info("IDLE attract #%d -> lively eyes, mic muted during playback", self._attract_count)
                        try:
                            self.controller.idle_attract()
                            if show_lb:
                                time.sleep(2.5)
                        finally:
                            if show_lb:
                                with self._ui_lock:
                                    self._leaderboard_view = None
                        log.info("Attract finished -> back to idle")
                        next_attract = time.monotonic() + self.controller.next_attract_delay()
                        continue
                    waved = (now >= cooldown_until) and self.vision.consume_wave()
                    if waved:
                        log.info("Wave-to-Wake triggered -> excited wave greeting!")
                        self.face.set_state("excited")
                        self._play_clip("mg_wave_greet")
                    elif now < cooldown_until or self.vision.near_duration() < near_hold:
                        time.sleep(0.1)
                        continue

                use_chat = force_chat or (not force_battle and not force_solo and self.controller.mode == "chat_first")
                mode_lbl = "2P BATTLE" if force_battle else ("CHAT-FIRST" if use_chat else "SOLO QUIZ")
                log.info("Starting %s round %d...", mode_lbl, len(results) + 1)
                self.keypad.clear()
                if force_math:
                    res = self.minigames.run_rapid_math()
                elif force_riddle:
                    res = self.minigames.run_riddle_battle()
                elif force_story:
                    res = self.minigames.run_story_mode()
                elif force_battle:
                    res = self.controller.run_battle_round()
                elif use_chat:
                    res = self.controller.run_chat_first_round()
                else:
                    res = self.controller.run_single_round()
                results.append(res)
                self._rounds_done += 1
                if res.get('completed'):
                    self._completed_rounds += 1
                log.info("Round %d finished: %s", len(results), res)
                self.vision.reset_near()
                cooldown_until = time.monotonic() + (2.0 if max_rounds is not None else cooldown_sec)
                next_attract = time.monotonic() + self.controller.next_attract_delay()
        finally:
            sd_notify("STOPPING=1")
            self._stop.set()
            ui_thread.join(timeout=1.5)
            if self.dashboard is not None:
                self.dashboard.stop()
            self.audio.close()
            self.vision.stop()
            self.keypad.close()
            self.trainer.stop()
            self.learner.stop()
            self.storage.close()
            self.fb.close()
        return results


def main() -> None:
    rt = MituRuntime()

    def _sig_handler(signum, frame):
        log.info("Signal %d received -> stopping Mitu Bot", signum)
        rt._stop.set()

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)
    rt.run_forever()


if __name__ == "__main__":
    main()
