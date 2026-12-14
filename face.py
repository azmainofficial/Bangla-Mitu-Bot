"""Expressive cartoon eye renderer for Mitu Bot (480x320, cyan on black, no mouth/nose)."""

import math
import random
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw

CYAN = (148, 62, 232)  # Purple primary eye color
CYAN_OUTLINE = (98, 32, 168)
BG = (255, 255, 255)
CYAN_DIM = (115, 45, 185)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
STAR_YELLOW = (255, 230, 60)
CONFETTI_COLORS = [
    (0, 232, 255),
    (255, 220, 40),
    (255, 90, 150),
    (80, 255, 130),
    (255, 145, 40),
]

VALID_STATES = ("idle", "attract", "greeting", "speaking", "listening", "thinking", "correct", "wrong", "bye")


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


@dataclass
class _EyePose:
    scale_x: float = 1.0
    scale_y: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    top_lid_l: float = 0.0   # 0 = open, 1 = fully closed
    top_lid_r: float = 0.0
    bot_lid_l: float = 0.0   # 0 = flat, >0 = happy curve up
    bot_lid_r: float = 0.0
    droop_angle: float = 0.0 # positive = sad outer droop


class EyeFace:
    """Renders Mitu Bot's two large cyan cartoon eyes (~150x180 each) on 480x320 black canvas."""

    WIDTH = 480
    HEIGHT = 320
    EYE_W = 148
    EYE_H = 178
    LEFT_CX = 138
    RIGHT_CX = 342
    BASE_CY = 160

    def __init__(self, logo: Optional[Image.Image] = None) -> None:
        self.state = "idle"
        self.logo = logo
        self.state_t0 = time.monotonic()
        self.transition_dur = 0.20  # 200ms smooth easing

        self._cur = _EyePose()
        self._start = _EyePose()
        self._target = _EyePose()

        # Face-tracking pupil/eye shift (-1..1)
        self.gaze_x = 0.0
        self.gaze_y = 0.0
        self._smooth_gx = 0.0
        self._smooth_gy = 0.0

        # Audio loudness (0..1) for speaking bounce
        self.loudness = 0.0

        # Idle timers
        now = time.monotonic()
        self._next_blink = now + random.uniform(2.5, 4.5)
        self._blink_end = 0.0
        self._next_glance = now + random.uniform(2.0, 4.0)
        self._idle_gx = 0.0
        self._idle_gy = 0.0
        self._sleepy_until = 0.0

        # Confetti particles for 'correct' state
        self._confetti: List[Tuple[float, float, float, float, Tuple[int, int, int], int]] = []

    def set_state(self, state: str) -> None:
        if state not in VALID_STATES:
            raise ValueError(f"Unknown eye state: {state}")
        now = time.monotonic()
        self.state = state
        self.state_t0 = now
        self._start = _EyePose(**self._cur.__dict__)
        if state == "correct":
            self._spawn_confetti()

    def set_gaze(self, gx: float, gy: float) -> None:
        self.gaze_x = max(-1.0, min(1.0, gx))
        self.gaze_y = max(-1.0, min(1.0, gy))

    def set_loudness(self, amp: float) -> None:
        self.loudness = max(0.0, min(1.0, amp))

    def _spawn_confetti(self) -> None:
        self._confetti = []
        for _ in range(28):
            self._confetti.append((
                random.uniform(20, 460),
                random.uniform(-30, 80),
                random.uniform(-35, 35),
                random.uniform(70, 155),
                random.choice(CONFETTI_COLORS),
                random.randint(4, 7),
            ))

    def _compute_target(self, now: float) -> _EyePose:
        dt = now - self.state_t0
        p = _EyePose()

        if self.state == "idle":
            if now >= self._next_blink:
                self._blink_end = now + 0.16
                self._next_blink = now + random.uniform(2.8, 5.2)
                if random.random() < 0.18:
                    self._sleepy_until = now + 2.2
            if now >= self._next_glance:
                self._idle_gx = random.choice([-16, -8, 0, 0, 8, 16])
                self._idle_gy = random.choice([-8, 0, 0, 6])
                self._next_glance = now + random.uniform(1.8, 3.8)
            p.offset_x = self._idle_gx
            p.offset_y = self._idle_gy
            if now < self._blink_end:
                p.top_lid_l = p.top_lid_r = 0.95
            elif now < self._sleepy_until:
                p.top_lid_l = p.top_lid_r = 0.42

        elif self.state == "greeting":
            # Pop open briefly then happy curved "^ ^"
            if dt < 0.22:
                p.scale_x = 1.08
                p.scale_y = 1.10
            else:
                p.scale_x = 1.06
                p.scale_y = 0.96
                p.bot_lid_l = p.bot_lid_r = 0.65

        elif self.state == "attract":
            # Lively welcome: bounce, sway and alternate winks.
            bounce = abs(math.sin(dt * 4.2))
            p.scale_x = 1.06 + 0.06 * math.sin(dt * 5.0)
            p.scale_y = 1.04 + 0.10 * bounce
            p.offset_x = 26.0 * math.sin(dt * 2.0)
            p.offset_y = -10.0 * bounce
            wink = int(dt / 0.65) % 3
            if wink == 0:
                p.bot_lid_l = p.bot_lid_r = 0.62
            elif wink == 1:
                p.top_lid_l = 0.86
                p.bot_lid_r = 0.55
            else:
                p.top_lid_r = 0.86
                p.bot_lid_l = 0.55

        elif self.state == "speaking":
            amp = self.loudness if self.loudness > 0.02 else (0.35 + 0.35 * abs(math.sin(dt * 9.0)))
            p.scale_x = 1.0 + 0.07 * amp
            p.scale_y = 1.0 - 0.08 * amp
            p.offset_y = -6.0 * amp
            p.bot_lid_l = p.bot_lid_r = 0.22 * amp

        elif self.state == "listening":
            p.scale_x = 1.07
            p.scale_y = 1.09
            p.offset_y = -4.0

        elif self.state == "thinking":
            p.offset_x = 22.0 * math.sin(dt * 2.2)
            p.offset_y = -18.0
            p.top_lid_l = 0.20
            p.top_lid_r = 0.08

        elif self.state == "correct":
            bounce = abs(math.sin(dt * 7.5))
            p.scale_x = 1.06
            p.scale_y = 1.04
            p.offset_y = -14.0 * bounce

        elif self.state == "wrong":
            if dt < 1.0:
                # Droopy for 1s
                p.top_lid_l = p.top_lid_r = 0.48
                p.offset_y = 10.0
                p.droop_angle = 1.0
            else:
                # Encouraging wink
                p.top_lid_l = 0.0
                p.top_lid_r = 0.92
                p.bot_lid_l = 0.45

        elif self.state == "bye":
            if dt < 0.55:
                p.top_lid_l = 0.0
                p.top_lid_r = 0.92
                p.bot_lid_l = 0.40
            else:
                p.bot_lid_l = p.bot_lid_r = 0.68
                p.scale_x = 1.05

        return p

    def _draw_star(self, d: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float, color: Tuple[int, int, int]) -> None:
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = r_out if i % 2 == 0 else r_in
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        d.polygon(pts, fill=color)

    def _draw_single_eye(
        self,
        d: ImageDraw.ImageDraw,
        cx: float,
        cy: float,
        ew: float,
        eh: float,
        top_lid: float,
        bot_lid: float,
        droop: float,
        is_left: bool,
        star_mode: bool,
    ) -> None:
        x0, y0 = cx - ew / 2, cy - eh / 2
        x1, y1 = cx + ew / 2, cy + eh / 2
        rad = int(min(ew, eh) * 0.34)

        if star_mode:
            # Big glowing cyan outer shape + bright star eyes
            d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=(242, 228, 255), outline=CYAN, width=5)
            self._draw_star(d, cx, cy, min(ew, eh) * 0.42, min(ew, eh) * 0.19, CYAN)
            self._draw_star(d, cx, cy, min(ew, eh) * 0.20, min(ew, eh) * 0.09, WHITE)
            return

        # Main big rounded cyan eye
        d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=CYAN, outline=CYAN_OUTLINE, width=3)

        # White sparkle highlights (upper-right primary + smaller secondary)
        sp_r1 = max(7, int(ew * 0.12))
        sp_r2 = max(4, int(ew * 0.055))
        s1x, s1y = cx + ew * 0.19, cy - eh * 0.22
        s2x, s2y = cx + ew * 0.06, cy - eh * 0.06
        d.ellipse([s1x - sp_r1, s1y - sp_r1, s1x + sp_r1, s1y + sp_r1], fill=WHITE)
        d.ellipse([s2x - sp_r2, s2y - sp_r2, s2x + sp_r2, s2y + sp_r2], fill=WHITE)

        # Thick top eyelid (black mask)
        if top_lid > 0.02:
            lid_h = eh * min(0.96, top_lid)
            if droop > 0.1:
                # Slanted sad eyelid drooping outward
                inner_y = y0 + lid_h * 0.45
                outer_y = y0 + lid_h * 1.15
                if is_left:
                    poly = [(x0 - 4, y0 - 4), (x1 + 4, y0 - 4), (x1 + 4, inner_y), (x0 - 4, outer_y)]
                else:
                    poly = [(x0 - 4, y0 - 4), (x1 + 4, y0 - 4), (x1 + 4, outer_y), (x0 - 4, inner_y)]
                d.polygon(poly, fill=BG)
            else:
                d.rectangle([x0 - 4, y0 - 4, x1 + 4, y0 + lid_h], fill=BG)

        # Happy curved bottom eyelid ("^ ^" arch)
        if bot_lid > 0.05:
            arch_top = y1 - eh * (0.58 * bot_lid)
            d.ellipse([x0 - ew * 0.14, arch_top, x1 + ew * 0.14, y1 + eh * 0.55], fill=BG)
            d.rectangle([x0 - 6, y1 - 2, x1 + 6, y1 + eh * 0.6], fill=BG)

    def render(self, now: float | None = None) -> Image.Image:
        if now is None:
            now = time.monotonic()

        target = self._compute_target(now)
        alpha = _ease_out_cubic((now - self.state_t0) / self.transition_dur)
        # Smoothly approach target every frame
        k = max(0.28, alpha)
        for field in self._cur.__dict__:
            v0 = getattr(self._cur, field)
            vt = getattr(target, field)
            setattr(self._cur, field, _lerp(v0, vt, k))

        self._smooth_gx = _lerp(self._smooth_gx, self.gaze_x * 16.0, 0.25)
        self._smooth_gy = _lerp(self._smooth_gy, self.gaze_y * 10.0, 0.25)

        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), BG)
        d = ImageDraw.Draw(img)

        ew = self.EYE_W * self._cur.scale_x
        eh = self.EYE_H * self._cur.scale_y
        ox = self._cur.offset_x + self._smooth_gx
        oy = self._cur.offset_y + self._smooth_gy
        star_mode = self.state == "correct"

        self._draw_single_eye(
            d, self.LEFT_CX + ox, self.BASE_CY + oy, ew, eh,
            self._cur.top_lid_l, self._cur.bot_lid_l, self._cur.droop_angle, True, star_mode,
        )
        self._draw_single_eye(
            d, self.RIGHT_CX + ox, self.BASE_CY + oy, ew, eh,
            self._cur.top_lid_r, self._cur.bot_lid_r, self._cur.droop_angle, False, star_mode,
        )

        # Listening: pulsing cyan ring around the screen edge
        if self.state == "listening":
            pulse = 0.5 + 0.5 * math.sin((now - self.state_t0) * 6.5)
            w_ring = int(4 + 6 * pulse)
            col = (int(120 + 60 * pulse), int(40 + 35 * pulse), int(200 + 55 * pulse))
            d.rounded_rectangle([3, 3, self.WIDTH - 4, self.HEIGHT - 4], radius=16, outline=col, width=w_ring)

        # Attract: warm pulsing ring to pull visitors in.
        if self.state == "attract":
            pulse = 0.5 + 0.5 * math.sin((now - self.state_t0) * 7.0)
            col = (255, int(175 + 55 * pulse), int(30 + 45 * pulse))
            d.rounded_rectangle(
                [3, 3, self.WIDTH - 4, self.HEIGHT - 4],
                radius=18,
                outline=col,
                width=3 + int(2 * pulse),
            )

        # Correct: falling confetti
        if self.state == "correct" and self._confetti:
            dt_c = now - self.state_t0
            for x0, y0, vx, vy, col, sz in self._confetti:
                cx = (x0 + vx * dt_c) % self.WIDTH
                cy = (y0 + vy * dt_c) % (self.HEIGHT + 20)
                d.rectangle([cx - sz, cy - sz // 2, cx + sz, cy + sz // 2], fill=col)

        # Small transparent logo in the bottom-right corner while idle.
        # Kept below the eyes (eyes end near y=250) so it never covers them.
        if self.state == "idle" and self.logo is not None:
            lw, lh = self.logo.size
            img.paste(self.logo, (self.WIDTH - lw - 10, self.HEIGHT - lh - 6), self.logo)

        return img

    def draw_mini_strip(self, d: ImageDraw.ImageDraw, now: float | None = None) -> None:
        """Draw compact 80px-tall eye strip at top of quiz screen."""
        if now is None:
            now = time.monotonic()
        d.rectangle([0, 0, self.WIDTH, 78], fill=BG)
        mini_w, mini_h = 56, 52
        cy = 40
        blink = (int(now * 2) % 9 == 0) and ((now * 2) % 1.0 < 0.18)
        top_lid = 0.9 if blink else 0.0
        bot_lid = 0.55 if self.state in ("greeting", "correct", "bye") else 0.0
        star = self.state == "correct"
        self._draw_single_eye(d, 190 + self._smooth_gx * 0.4, cy, mini_w, mini_h, top_lid, bot_lid, 0.0, True, star)
        self._draw_single_eye(d, 290 + self._smooth_gx * 0.4, cy, mini_w, mini_h, top_lid, bot_lid, 0.0, False, star)
        d.line([(12, 78), (self.WIDTH - 12, 78)], fill=(215, 192, 245), width=2)
