#!/usr/bin/env python3
"""
Mitu Bot — Production Offline Bangla Quiz Robot for Creative Juniors.

State machine:
IDLE -> face near 1s -> GREET -> INTRO -> ASK_QUIZ
  -> yes -> 3 x (QUESTION -> LISTEN -> REVEAL) -> SCORE -> AGAIN -> BYE -> IDLE
  -> no or silence -> BYE -> IDLE
"""

import logging
import random
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import yaml

from audio import AudioEngine
from boot_screen import load_logo, render_status
from face import EyeFace
from fb import Framebuffer
from intents import match_answer, match_yes_no
from keypad import StaffKeypad
from quiz_screen import QuizScreen
from vision import VisionTracker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [MITU] %(levelname)s: %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("mitu.main")

ROOT = Path(__file__).resolve().parent
AUDIO_DIR = ROOT / "assets" / "audio"
SFX_DIR = ROOT / "assets" / "sfx"


def pick_round_questions(all_questions: Sequence[Dict[str, Any]], k: int = 3, rng=None) -> List[Dict[str, Any]]:
    """Pick k random questions with at least one drawn and at least one picture question."""
    r = rng or random
    drawn = [q for q in all_questions if q.get("draw")]
    pics = [q for q in all_questions if q.get("image")]
    if not drawn or not pics or len(all_questions) < k:
        return r.sample(list(all_questions), min(k, len(all_questions)))

    q1 = r.choice(drawn)
    q2 = r.choice(pics)
    remaining = [q for q in all_questions if q["id"] not in {q1["id"], q2["id"]}]
    picked = [q1, q2] + r.sample(remaining, max(0, k - 2))
    r.shuffle(picked)
    return picked


class ResetToIdle(Exception):
    """Raised when staff presses keypad '0' to reset immediately to IDLE."""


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

        ccfg = cfg.get("conversation", {})
        self.q_per_round = int(ccfg.get("questions_per_round", 3))
        self.silence_sec = float(ccfg.get("silence_timeout_sec", 6.0))
        self.cooldown_sec = float(ccfg.get("cooldown_sec", 30.0))

        self.state = "IDLE"
        self.last_score = 0

    def _pick_variant(self, base_key: str) -> str:
        val = self.script.get("lines", {}).get(base_key)
        if isinstance(val, list):
            idx = self.rng.randrange(len(val))
            return f"{base_key}_{idx}"
        return base_key

    def _check_reset(self, src: str, kp: Optional[Tuple[str, Optional[int]]]) -> None:
        if src == "keypad" and kp is not None and kp[0] == "reset":
            log.info("Staff keypad RESET (0) pressed -> returning to IDLE")
            raise ResetToIdle()

    def run_single_round(self) -> Dict[str, Any]:
        """Run one complete visitor session starting from GREET through BYE. Returns round summary."""
        summary: Dict[str, Any] = {
            "completed": False,
            "accepted_quiz": False,
            "questions_asked": 0,
            "score": 0,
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
                self.set_eye("listening")
                src, text, kp = self.listen(self.silence_sec)
                self._check_reset(src, kp)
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
                self.set_eye("listening")
                src, text, kp = self.listen(self.silence_sec)
                self._check_reset(src, kp)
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
                    decision = match_yes_no(text, self.script["intents"])
                    if decision in ("yes", "no"):
                        break

                if attempt == 0:
                    log.info("ASK_QUIZ unclear/silence -> repeating ask_quiz once")
                    self.set_eye("speaking")
                    self.play_clip(self._pick_variant("ask_quiz"))

            if decision != "yes":
                summary["exit_reason"] = "declined_quiz" if decision == "no" else "ask_quiz_silence_2x"
                self._do_bye()
                return summary

            summary["accepted_quiz"] = True
            questions = pick_round_questions(self.script["questions"], self.q_per_round, rng=self.rng)
            score = 0

            # 4. 3 x (QUESTION -> LISTEN -> REVEAL)
            for q in questions:
                qid = q["id"]
                summary["questions_asked"] += 1
                self.state = "QUESTION"
                self.set_eye("speaking")
                self.show_quiz(q, None, False)
                self.play_clip(f"q_{qid}")

                self.state = "LISTEN"
                chosen: Optional[int] = None
                for attempt in range(2):
                    self.set_eye("listening")
                    src, text, kp = self.listen(self.silence_sec)
                    self._check_reset(src, kp)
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
                    self.show_quiz(None, None, False)
                    self._do_bye()
                    return summary

                # REVEAL
                self.state = "REVEAL"
                is_right = (chosen == int(q["answer"]))
                if is_right:
                    score += 1
                    summary['score'] = score
                    self.set_eye("correct")
                    self.show_quiz(q, chosen, True)
                    self.play_sfx("correct")
                    self.play_clip(self._pick_variant("correct"))
                else:
                    self.set_eye("wrong")
                    self.show_quiz(q, chosen, True)
                    self.play_sfx("miss")
                    self.play_clip(self._pick_variant("wrong"))

                if q.get("image"):
                    self.play_sfx("pop")
                self.play_clip(f"q_{qid}_reveal")
                # Ensure visitor gets full 3s to enjoy the reveal picture/animation
                self.sleep(2.2)

            # 5. SCORE
            self.state = "SCORE"
            self.last_score = score
            summary["score"] = score
            self.show_quiz(None, None, False)
            self.show_score(score)
            self.set_eye("correct" if score >= 2 else "greeting")
            if score >= 1:
                self.play_sfx("cheer")
            self.play_clip(self._pick_variant(f"score_{min(3, max(0, score))}"))

            # 6. BYE -> IDLE
            summary["completed"] = True
            summary["exit_reason"] = "completed"
            self._do_bye()
            return summary

        except ResetToIdle:
            self.show_quiz(None, None, False)
            self.show_score(None)
            self.state = "IDLE"
            self.set_eye("idle")
            summary["exit_reason"] = "keypad_reset"
            return summary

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
        self.fb = Framebuffer(dcfg.get("framebuffer", "/dev/fb0"), dcfg.get("rotation", "ROTATE_90"))
        self.font_bold_path = dcfg.get("font_bold", "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf")
        logo_path = ROOT / dcfg.get("logo", "logo.png")
        self.logo_boot = load_logo(logo_path, (220, 190))
        self.logo_small = load_logo(logo_path, (80, 48))

        # Show logo immediately while the speech and vision models load
        t_boot = time.monotonic()
        self._show_status("লোড হচ্ছে…", "Loading, please wait")
        log.info("Boot screen shown")

        self.face = EyeFace(logo=self.logo_small)
        self.quiz_screen = QuizScreen(
            self.face,
            font_regular=dcfg.get("font_regular", "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf"),
            font_bold=self.font_bold_path,
            logo=self.logo_small,
        )
        self.fps_target = float(dcfg.get("fps_target", 24))

        self.audio = AudioEngine(self.cfg)
        self.vision = VisionTracker(self.cfg)
        self.keypad = StaffKeypad(enabled=bool(self.cfg.get("keypad", {}).get("enabled", True)))
        log.info("Models loaded in %.1fs", time.monotonic() - t_boot)

        self._ui_lock = threading.Lock()
        self._active_q: Optional[Dict[str, Any]] = None
        self._chosen_idx: Optional[int] = None
        self._reveal = False
        self._reveal_t0 = 0.0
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
            self._active_q = q
            self._chosen_idx = chosen
            self._reveal = reveal
            if reveal:
                self._reveal_t0 = time.monotonic()

    def _set_score_view(self, score: Optional[int]) -> None:
        with self._ui_lock:
            self._score_view = score

    def _play_clip(self, clip_id: str) -> None:
        p = AUDIO_DIR / f"{clip_id}.wav"
        if not p.exists():
            log.error("Missing audio clip: %s", p)
            return
        log.info("Speaking clip: %s", clip_id)
        self.audio.play_wav(p, on_amplitude=self.face.set_loudness)

    def _play_sfx(self, sfx_id: str) -> None:
        p = SFX_DIR / f"{sfx_id}.wav"
        if p.exists():
            self.audio.play_wav(p)

    def _listen(self, timeout_sec: float):
        max_age = 6.0 if self.controller.state == "GREET" else 25.0
        return self.audio.listen_utterance(
            timeout_sec=timeout_sec,
            face_visible_fn=lambda: self.vision.has_face_recently(max_age=max_age),
            keypad=self.keypad,
        )

    # ---------- loops ----------
    def _render_loop(self) -> None:
        interval = 1.0 / max(10.0, self.fps_target)
        while not self._stop.is_set():
            t0 = time.monotonic()
            gx, gy = self.vision.get_gaze()
            self.face.set_gaze(gx, gy)
            with self._ui_lock:
                q = self._active_q
                chosen = self._chosen_idx
                rev = self._reveal
                rev_el = (t0 - self._reveal_t0) if rev else 0.0
                err_img = self._error_img
                score = self._score_view
            if q is not None:
                img = self.quiz_screen.render_question(q, chosen_idx=chosen, reveal=rev, reveal_elapsed=rev_el, now=t0)
            elif err_img is not None:
                img = err_img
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
        ui_thread = threading.Thread(target=self._render_loop, name="MituUI", daemon=True)
        ui_thread.start()

        near_hold = float(self.cfg.get("vision", {}).get("near_hold_sec", 1.0))
        cooldown_sec = float(self.cfg.get("conversation", {}).get("cooldown_sec", 30.0))
        cooldown_until = 0.0
        last_health = 0.0
        results: List[Dict[str, Any]] = []

        # Give the camera a moment to open before the first health check
        t_wait = time.monotonic() + 4.0
        while not self.vision.camera_ok and time.monotonic() < t_wait:
            time.sleep(0.2)

        log.info("Entering IDLE loop (near_hold=%.1fs)", near_hold)
        try:
            while not self._stop.is_set():
                if max_rounds is not None and len(results) >= max_rounds:
                    break
                now = time.monotonic()
                if now - last_health >= 2.0:
                    healthy = self._health_check()
                    last_health = now
                    if healthy and not self._ready_chime_done:
                        self._ready_chime_done = True
                        self._play_sfx("pop")
                        log.info("READY: idle, camera+mic+speaker OK (ready chime played)")
                if self._error_msg is not None:
                    time.sleep(0.2)
                    continue

                kp = self.keypad.poll()
                force_start = kp is not None and kp[0] in ("yes", "answer")
                if not force_start:
                    if now < cooldown_until or self.vision.near_duration() < near_hold:
                        time.sleep(0.1)
                        continue

                log.info("Visitor detected! Starting round %d...", len(results) + 1)
                self.keypad.clear()
                res = self.controller.run_single_round()
                results.append(res)
                log.info("Round %d finished: %s", len(results), res)
                self.vision.reset_near()
                cooldown_until = time.monotonic() + (2.0 if max_rounds is not None else cooldown_sec)
        finally:
            self._stop.set()
            ui_thread.join(timeout=1.5)
            self.audio.stop_mic()
            self.vision.stop()
            self.keypad.close()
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
