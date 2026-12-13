#!/usr/bin/env python3
"""
Phase 6 visual & FPS check.
Run with --demo to cycle through all 8 eye states + drawn/picture quiz & reveal screens.
Or run interactively (keys 1-8 for eye states, q/r for quiz/reveal, x to quit).
"""

import sys
import time
import yaml

from fb import Framebuffer
from face import VALID_STATES, EyeFace
from quiz_screen import QuizScreen


def run_demo() -> None:
    with open("script.yaml", "r", encoding="utf-8") as f:
        script = yaml.safe_load(f)
    questions = {q["id"]: q for q in script["questions"]}

    fb = Framebuffer("/dev/fb0", "ROTATE_90")
    face = EyeFace()
    qs = QuizScreen(face)

    try:
        # 1. Measure real eye animation FPS across all 8 states
        total_frames = 0
        t_start = time.monotonic()
        for st in VALID_STATES:
            face.set_state(st)
            st_end = time.monotonic() + 1.4
            while time.monotonic() < st_end:
                fb.blit(face.render())
                total_frames += 1
                time.sleep(0.025)
        fps = total_frames / (time.monotonic() - t_start)
        print(f"ALL_8_STATES_FPS={fps:.1f}", flush=True)

        # 2. Show drawn polygon question + reveal (square with side label ৫)
        face.set_state("thinking")
        q_sq = questions["square"]
        for _ in range(30):
            fb.blit(qs.render_question(q_sq, reveal=False))
            time.sleep(0.04)
        face.set_state("correct")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 2.6:
            fb.blit(qs.render_question(q_sq, chosen_idx=1, reveal=True, reveal_elapsed=time.monotonic() - t0))
            time.sleep(0.04)

        # 3. Show drawn counting apples question + reveal (7 apples highlighted one by one)
        face.set_state("thinking")
        q_ap = questions["apples"]
        for _ in range(25):
            fb.blit(qs.render_question(q_ap, reveal=False))
            time.sleep(0.04)
        face.set_state("correct")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 2.6:
            fb.blit(qs.render_question(q_ap, chosen_idx=1, reveal=True, reveal_elapsed=time.monotonic() - t0))
            time.sleep(0.04)

        # 4. Show picture question + pop-in reveal (tiger.png)
        face.set_state("thinking")
        q_tg = questions["tiger"]
        for _ in range(25):
            fb.blit(qs.render_question(q_tg, reveal=False))
            time.sleep(0.04)
        face.set_state("correct")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 3.0:
            fb.blit(qs.render_question(q_tg, chosen_idx=1, reveal=True, reveal_elapsed=time.monotonic() - t0))
            time.sleep(0.04)

        # End on happy idle eyes
        face.set_state("idle")
        fb.blit(face.render(), force_full=True)
        print("PHASE6_DEMO_OK", flush=True)
    finally:
        fb.close()


if __name__ == "__main__":
    run_demo()
