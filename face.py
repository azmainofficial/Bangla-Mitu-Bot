"""Clean 2D expressive cartoon eye renderer for Mitu Bot (480x320, live themes, 17 expressions, smooth talking mouth, zero eyebrows)."""

import math
import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

CYAN = (148, 62, 232)         # Default Mitu Purple (kept as CYAN alias for compatibility)
CYAN_OUTLINE = (98, 32, 168)
BG = (255, 255, 255)
CYAN_DIM = (115, 45, 185)
TEAL = (0, 178, 196)
BLUSH_PINK = (255, 168, 204)
BLUSH_SOFT = (255, 205, 226)
HEART_RED = (238, 66, 134)
HEART_LIGHT = (255, 152, 194)
SHADE_DARK = (32, 24, 52)
SHADE_RIM = (56, 44, 88)
PILL_BG = (245, 238, 255)
PILL_BORDER = (162, 92, 236)
TEXT_DARK = (26, 20, 44)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
STAR_YELLOW = (255, 220, 45)
CONFETTI_COLORS = [
    (148, 62, 232),
    (0, 198, 224),
    (255, 210, 40),
    (255, 90, 150),
    (60, 215, 120),
    (255, 145, 40),
]

EYE_THEMES: Dict[str, Dict[str, object]] = {
    "purple": {
        "label": "Mitu Purple",
        "hex": "#943ee8",
        "primary": (148, 62, 232),
        "outline": (98, 32, 168),
        "accent": (0, 178, 196),
        "star_bg": (242, 228, 255),
        "pill_bg": (245, 238, 255),
        "pill_border": (162, 92, 236),
    },
    "cyan": {
        "label": "Cyber Cyan",
        "hex": "#00b2d6",
        "primary": (0, 178, 214),
        "outline": (0, 118, 148),
        "accent": (148, 62, 232),
        "star_bg": (224, 248, 255),
        "pill_bg": (232, 249, 255),
        "pill_border": (0, 178, 214),
    },
    "pink": {
        "label": "Bubblegum Pink",
        "hex": "#e84498",
        "primary": (232, 68, 152),
        "outline": (168, 28, 102),
        "accent": (255, 150, 200),
        "star_bg": (255, 232, 244),
        "pill_bg": (255, 238, 247),
        "pill_border": (232, 68, 152),
    },
    "orange": {
        "label": "CJ Orange",
        "hex": "#ec7218",
        "primary": (236, 114, 24),
        "outline": (172, 68, 8),
        "accent": (148, 62, 232),
        "star_bg": (255, 242, 224),
        "pill_bg": (255, 245, 232),
        "pill_border": (236, 114, 24),
    },
    "wro": {
        "label": "WRO Blue",
        "hex": "#206ceb",
        "primary": (32, 108, 235),
        "outline": (18, 62, 162),
        "accent": (245, 182, 24),
        "star_bg": (232, 242, 255),
        "pill_bg": (236, 244, 255),
        "pill_border": (32, 108, 235),
    },
}

VALID_STATES = (
    "idle",
    "attract",
    "greeting",
    "speaking",
    "listening",
    "thinking",
    "chat_thinking",
    "excited",
    "countdown",
    "battle",
    "correct",
    "wrong",
    "bye",
    "love",
    "sleepy",
    "cool",
    "confused",
)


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
    bot_lid_l: float = 0.0   # 0 = flat, >0 = happy "^ ^" curve up
    bot_lid_r: float = 0.0
    droop_angle: float = 0.0 # positive = gentle outer droop
    blush: float = 0.0       # 0..1 soft pink cheek blush


class EyeFace:
    """Renders Mitu Bot's clean 2D cartoon eyes (no eyebrows, live themes) on 480x320 white canvas."""

    WIDTH = 480
    HEIGHT = 320
    EYE_W = 148
    EYE_H = 176
    LEFT_CX = 138
    RIGHT_CX = 342
    BASE_CY = 156

    def __init__(
        self,
        logo: Optional[Image.Image] = None,
        font_regular: Optional[str] = None,
        theme: str = "purple",
    ) -> None:
        self.state = "idle"
        self.logo = logo
        self.state_t0 = time.monotonic()
        self.transition_dur = 0.18

        self.theme_name = "purple"
        self._primary: Tuple[int, int, int] = CYAN
        self._outline: Tuple[int, int, int] = CYAN_OUTLINE
        self._accent: Tuple[int, int, int] = TEAL
        self._star_bg: Tuple[int, int, int] = (242, 228, 255)
        self._pill_bg: Tuple[int, int, int] = PILL_BG
        self._pill_border: Tuple[int, int, int] = PILL_BORDER
        self.set_theme(theme)

        self._font_sub: Optional[ImageFont.FreeTypeFont] = None
        self._font_fx: Optional[ImageFont.FreeTypeFont] = None
        if font_regular:
            try:
                self._font_sub = ImageFont.truetype(font_regular, 16)
                self._font_fx = ImageFont.truetype(font_regular, 28)
            except Exception:
                self._font_sub = None
                self._font_fx = None

        self._cur = _EyePose()
        self._start = _EyePose()
        self._target = _EyePose()

        # Smooth face-tracking gaze (-1..1)
        self.gaze_x = 0.0
        self.gaze_y = 0.0
        self._smooth_gx = 0.0
        self._smooth_gy = 0.0

        # Smoothed audio loudness (0..1) for talking mouth & listening waveform
        self.loudness = 0.0
        self._smooth_amp = 0.0

        # 1-line Bangla subtitle pill state
        self._subtitle_text = ""
        self._subtitle_until = 0.0

        now = time.monotonic()
        self._next_blink = now + random.uniform(2.5, 4.5)
        self._blink_end = 0.0
        self._next_glance = now + random.uniform(2.0, 4.0)
        self._idle_gx = 0.0
        self._idle_gy = 0.0
        self._sleepy_until = 0.0

        self._confetti: List[Tuple[float, float, float, float, Tuple[int, int, int], int]] = []

    def set_theme(self, theme: str) -> str:
        key = str(theme or "purple").strip().lower()
        if key not in EYE_THEMES:
            key = "purple"
        t = EYE_THEMES[key]
        self.theme_name = key
        self._primary = t["primary"]          # type: ignore[assignment]
        self._outline = t["outline"]          # type: ignore[assignment]
        self._accent = t["accent"]            # type: ignore[assignment]
        self._star_bg = t["star_bg"]          # type: ignore[assignment]
        self._pill_bg = t["pill_bg"]          # type: ignore[assignment]
        self._pill_border = t["pill_border"]  # type: ignore[assignment]
        return key

    def set_state(self, state: str) -> None:
        if state not in VALID_STATES:
            raise ValueError(f"Unknown eye state: {state}")
        now = time.monotonic()
        self.state = state
        self.state_t0 = now
        self._start = _EyePose(**self._cur.__dict__)
        if state in ("correct", "excited"):
            self._spawn_confetti()

    def set_gaze(self, gx: float, gy: float) -> None:
        self.gaze_x = max(-1.0, min(1.0, gx))
        self.gaze_y = max(-1.0, min(1.0, gy))

    def set_loudness(self, level: float) -> None:
        self.loudness = max(0.0, min(1.0, float(level)))

    def set_subtitle(self, text: str, ttl: float = 4.0) -> None:
        self._subtitle_text = (text or "").strip()
        self._subtitle_until = time.monotonic() + max(0.5, float(ttl))

    def clear_subtitle(self) -> None:
        self._subtitle_text = ""
        self._subtitle_until = 0.0

    def _spawn_confetti(self) -> None:
        self._confetti = []
        for _ in range(28):
            self._confetti.append((
                random.uniform(20, self.WIDTH - 20),
                random.uniform(-40, self.HEIGHT * 0.4),
                random.uniform(-55, 55),
                random.uniform(70, 150),
                random.choice(CONFETTI_COLORS),
                random.randint(6, 12),
            ))

    def _compute_target(self, now: float) -> _EyePose:
        p = _EyePose()
        dt = now - self.state_t0

        if self.state == "idle":
            if now >= self._next_blink:
                self._blink_end = now + 0.14
                self._next_blink = now + random.uniform(2.8, 5.2)
                if random.random() < 0.12:
                    self._sleepy_until = now + 1.4
            if now >= self._next_glance:
                self._idle_gx = random.uniform(-14, 14)
                self._idle_gy = random.uniform(-8, 8)
                self._next_glance = now + random.uniform(1.8, 3.8)
            p.offset_x = self._idle_gx
            p.offset_y = self._idle_gy
            if now < self._blink_end:
                p.top_lid_l = p.top_lid_r = 0.95
            elif now < self._sleepy_until:
                p.top_lid_l = p.top_lid_r = 0.38

        elif self.state == "greeting":
            p.blush = 1.0
            if dt < 0.22:
                p.scale_x = 1.08
                p.scale_y = 1.10
            else:
                p.scale_x = 1.06
                p.scale_y = 0.96
                p.bot_lid_l = p.bot_lid_r = 0.65

        elif self.state == "attract":
            bounce = abs(math.sin(dt * 4.2))
            p.scale_x = 1.06 + 0.05 * math.sin(dt * 5.0)
            p.scale_y = 1.04 + 0.09 * bounce
            p.offset_x = 22.0 * math.sin(dt * 2.0)
            p.offset_y = -10.0 * bounce
            p.blush = 0.85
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
            # Smooth, calm conversational eye motion with natural periodic blinks (no jitter)
            p.scale_x = 1.03
            p.scale_y = 1.01
            p.offset_x = 5.0 * math.sin(dt * 1.1)
            p.offset_y = -3.5 * math.sin(dt * 2.1)
            p.blush = 0.55
            if now >= self._next_blink:
                self._blink_end = now + 0.14
                self._next_blink = now + random.uniform(3.0, 5.2)
            if now < self._blink_end:
                p.top_lid_l = p.top_lid_r = 0.94

        elif self.state == "listening":
            p.scale_x = 1.07
            p.scale_y = 1.09
            p.offset_y = -4.0

        elif self.state in ("thinking", "chat_thinking"):
            p.offset_x = 20.0 * math.sin(dt * 2.2)
            p.offset_y = -16.0
            p.top_lid_l = 0.18
            p.top_lid_r = 0.06

        elif self.state in ("correct", "excited"):
            bounce = abs(math.sin(dt * 7.5))
            p.scale_x = 1.06
            p.scale_y = 1.04
            p.offset_y = -14.0 * bounce
            p.blush = 1.0

        elif self.state == "countdown":
            p.scale_x = 1.04
            p.scale_y = 0.98

        elif self.state == "battle":
            pulse = math.sin(dt * 6.0)
            p.scale_x = 1.07 + 0.03 * pulse
            p.scale_y = 0.96
            p.offset_y = -4.0

        elif self.state == "wrong":
            if dt < 1.0:
                p.top_lid_l = p.top_lid_r = 0.46
                p.offset_y = 10.0
                p.droop_angle = 1.0
            else:
                p.top_lid_l = 0.0
                p.top_lid_r = 0.92
                p.bot_lid_l = 0.45
                p.blush = 0.60

        elif self.state == "bye":
            p.blush = 0.9
            if dt < 0.55:
                p.top_lid_l = 0.0
                p.top_lid_r = 0.92
                p.bot_lid_l = 0.40
            else:
                p.bot_lid_l = p.bot_lid_r = 0.68
                p.scale_x = 1.05

        elif self.state == "love":
            beat = 0.5 + 0.5 * math.sin(dt * 6.5)
            p.scale_x = 1.04 + 0.06 * beat
            p.scale_y = 1.02 + 0.06 * beat
            p.offset_y = -4.0 * beat
            p.blush = 1.0

        elif self.state == "sleepy":
            breathe = math.sin(dt * 1.4)
            p.scale_x = 1.02
            p.scale_y = 0.92
            p.offset_y = 8.0 + 3.0 * breathe
            p.top_lid_l = p.top_lid_r = 0.60 + 0.08 * breathe
            p.droop_angle = 0.45

        elif self.state == "cool":
            p.scale_x = 1.04
            p.scale_y = 0.96
            p.offset_x = 6.0 * math.sin(dt * 1.6)
            p.offset_y = -4.0

        elif self.state == "confused":
            p.scale_x = 1.02
            p.scale_y = 1.04
            p.offset_x = 10.0 * math.sin(dt * 2.0)
            p.offset_y = -4.0
            p.top_lid_l = 0.24
            p.top_lid_r = 0.0
            p.droop_angle = 0.35

        return p

    def _draw_star(self, d: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float, color: Tuple[int, int, int]) -> None:
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = r_out if i % 2 == 0 else r_in
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        d.polygon(pts, fill=color)

    def _draw_heart(self, d: ImageDraw.ImageDraw, cx: float, cy: float, size: float, color: Tuple[int, int, int]) -> None:
        pts = []
        for i in range(28):
            t = (i / 28.0) * 2.0 * math.pi
            x = 16.0 * (math.sin(t) ** 3)
            y = -(13.0 * math.cos(t) - 5.0 * math.cos(2 * t) - 2.0 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + (x / 17.0) * size, cy + (y / 17.0) * size))
        d.polygon(pts, fill=color)

    def _draw_blush(self, d: ImageDraw.ImageDraw, cx: float, ey_bot: float, ew: float, blush: float, is_left: bool) -> None:
        if blush < 0.08:
            return
        bx = cx - ew * 0.34 if is_left else cx + ew * 0.34
        by = ey_bot + 4.0
        rw = int(18 * (0.7 + 0.3 * blush))
        rh = int(9 * (0.7 + 0.3 * blush))
        col = BLUSH_PINK if blush > 0.65 else BLUSH_SOFT
        d.ellipse([bx - rw, by - rh, bx + rw, by + rh], fill=col)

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
        love_mode: bool = False,
        twinkle: float = 0.0,
    ) -> None:
        x0, y0 = cx - ew / 2, cy - eh / 2
        x1, y1 = cx + ew / 2, cy + eh / 2
        rad = int(min(ew, eh) * 0.34)

        if love_mode:
            d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=(255, 236, 245), outline=HEART_RED, width=4)
            hs = min(ew, eh) * (0.37 + 0.03 * twinkle)
            self._draw_heart(d, cx, cy + 2, hs, HEART_RED)
            self._draw_heart(d, cx - hs * 0.16, cy - hs * 0.12, hs * 0.30, HEART_LIGHT)
            return

        if star_mode:
            d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=self._star_bg, outline=self._primary, width=5)
            self._draw_star(d, cx, cy, min(ew, eh) * (0.40 + 0.02 * twinkle), min(ew, eh) * 0.19, self._primary)
            self._draw_star(d, cx, cy, min(ew, eh) * 0.20, min(ew, eh) * 0.09, WHITE)
            return

        # Clean 2D rounded cartoon eye
        d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=self._primary, outline=self._outline, width=3)

        # Crisp 2D white sparkle highlights
        sp_r1 = max(6, int(ew * (0.118 + 0.008 * twinkle)))
        sp_r2 = max(3, int(ew * (0.052 + 0.005 * twinkle)))
        s1x, s1y = cx + ew * 0.19, cy - eh * 0.22
        s2x, s2y = cx + ew * 0.06, cy - eh * 0.06
        d.ellipse([s1x - sp_r1, s1y - sp_r1, s1x + sp_r1, s1y + sp_r1], fill=WHITE)
        d.ellipse([s2x - sp_r2, s2y - sp_r2, s2x + sp_r2, s2y + sp_r2], fill=WHITE)

        # Clean 2D top eyelid mask
        if top_lid > 0.02:
            lid_h = eh * min(0.96, top_lid)
            if droop > 0.1:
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

    def _draw_cool_shades(self, d: ImageDraw.ImageDraw, lcx: float, rcx: float, cy: float, ew: float, eh: float, now: float) -> None:
        """Crisp 2D glossy dark sunglasses over the eyes."""
        lw = ew * 1.14
        lh = eh * 0.56
        y0 = cy - lh * 0.58
        y1 = y0 + lh
        lx0, lx1 = lcx - lw / 2, lcx + lw / 2
        rx0, rx1 = rcx - lw / 2, rcx + lw / 2

        # Bridge & side arms
        d.rectangle([lx1 - 4, y0 + 14, rx0 + 4, y0 + 28], fill=SHADE_DARK)
        d.line([(lx0 - 18, y0 + 18), (lx0 + 4, y0 + 22)], fill=SHADE_DARK, width=8)
        d.line([(rx1 - 4, y0 + 22), (rx1 + 18, y0 + 18)], fill=SHADE_DARK, width=8)

        # Left & right lenses
        for x0, x1 in ((lx0, lx1), (rx0, rx1)):
            d.rounded_rectangle([x0, y0, x1, y1], radius=24, fill=SHADE_DARK, outline=self._primary, width=4)
            # Animated glossy 2D diagonal sheen
            shift = 12.0 * math.sin(now * 2.4)
            sx = x0 + 28 + shift
            d.polygon(
                [(sx, y0 + 10), (sx + 20, y0 + 10), (sx - 4, y1 - 10), (sx - 24, y1 - 10)],
                fill=SHADE_RIM,
            )
            d.polygon(
                [(sx + 28, y0 + 10), (sx + 38, y0 + 10), (sx + 14, y1 - 10), (sx + 4, y1 - 10)],
                fill=WHITE,
            )
        # Cool little smirk below
        cx = self.WIDTH // 2
        d.arc([cx - 32, 246, cx + 32, 282], start=15, end=155, fill=self._outline, width=5)

    def _draw_talking_mouth(self, d: ImageDraw.ImageDraw, y_center: int) -> None:
        """Smooth 2D cartoon smiling mouth that opens gently in sync with voice."""
        cx = self.WIDTH // 2
        amp = max(0.0, min(1.0, self._smooth_amp))
        mw = int(52 + 12 * amp)
        mh = int(6 + 26 * amp)

        if mh <= 10:
            d.arc([cx - mw // 2, y_center - 16, cx + mw // 2, y_center + 14], start=15, end=165, fill=self._outline, width=5)
            return

        x0, x1 = cx - mw // 2, cx + mw // 2
        y0, y1 = y_center - mh // 3, y_center + (2 * mh) // 3
        rad = min(mh // 2, 16)
        d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=self._outline, outline=self._outline, width=2)
        if mh >= 16:
            tw = int(mw * 0.54)
            th = max(6, int(mh * 0.40))
            d.ellipse([cx - tw // 2, y1 - th - 2, cx + tw // 2, y1 - 2], fill=BLUSH_PINK)

    def _draw_waveform(self, d: ImageDraw.ImageDraw, now: float, y_center: int) -> None:
        bars = 9
        bar_w = 10
        gap = 8
        total_w = bars * bar_w + (bars - 1) * gap
        x_start = (self.WIDTH - total_w) // 2
        amp = max(0.18, self._smooth_amp)
        for i in range(bars):
            dist = abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
            env = max(0.28, 1.0 - 0.68 * dist * dist)
            wave = 0.55 + 0.45 * math.sin(now * 6.5 + i * 0.75)
            h = max(6, int(22 * amp * env * wave))
            x0 = x_start + i * (bar_w + gap)
            col = self._accent if (i % 2 == 0) else self._primary
            d.rounded_rectangle([x0, y_center - h // 2, x0 + bar_w, y_center + h // 2], radius=4, fill=col)

    def _draw_subtitle_pill(self, d: ImageDraw.ImageDraw, text: str) -> None:
        if not text or self._font_sub is None:
            return
        max_w = self.WIDTH - 48
        disp = text
        bbox = d.textbbox((0, 0), disp, font=self._font_sub)
        if (bbox[2] - bbox[0]) > max_w:
            while len(disp) > 4:
                disp = disp[:-1]
                bbox = d.textbbox((0, 0), disp + "…", font=self._font_sub)
                if (bbox[2] - bbox[0]) <= max_w:
                    disp = disp + "…"
                    break
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pw = min(self.WIDTH - 24, tw + 28)
        px0 = (self.WIDTH - pw) // 2
        py0 = self.HEIGHT - 38
        py1 = self.HEIGHT - 8
        d.rounded_rectangle([px0, py0, px0 + pw, py1], radius=14, fill=self._pill_bg, outline=self._pill_border, width=2)
        d.text(((self.WIDTH - tw) // 2, py0 + max(2, (py1 - py0 - th) // 2 - 2)), disp, fill=TEXT_DARK, font=self._font_sub)

    def render(self, now: float | None = None) -> Image.Image:
        if now is None:
            now = time.monotonic()

        # Smooth amplitude first (gentle attack/decay so mouth never jitters)
        if self.state == "speaking":
            raw_amp = self.loudness if self.loudness > 0.03 else (0.14 + 0.16 * (0.5 + 0.5 * math.sin(now * 4.8)))
        else:
            raw_amp = self.loudness
        amp_k = 0.26 if raw_amp > self._smooth_amp else 0.14
        self._smooth_amp = _lerp(self._smooth_amp, min(1.0, raw_amp), amp_k)

        target = self._compute_target(now)
        alpha = _ease_out_cubic((now - self.state_t0) / self.transition_dur)
        k = 0.28 if self.state == "speaking" else max(0.30, min(0.65, alpha))
        for field in self._cur.__dict__:
            v0 = getattr(self._cur, field)
            vt = getattr(target, field)
            setattr(self._cur, field, _lerp(v0, vt, k))

        self._smooth_gx = _lerp(self._smooth_gx, self.gaze_x * 16.0, 0.22)
        self._smooth_gy = _lerp(self._smooth_gy, self.gaze_y * 10.0, 0.22)

        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), BG)
        d = ImageDraw.Draw(img)

        ew = self.EYE_W * self._cur.scale_x
        eh = self.EYE_H * self._cur.scale_y
        ox = self._cur.offset_x + self._smooth_gx
        oy = self._cur.offset_y + self._smooth_gy
        star_mode = self.state in ("correct", "excited")
        love_mode = self.state == "love"
        twinkle = 0.5 + 0.5 * math.sin(now * 3.5)

        lcx, rcx = self.LEFT_CX + ox, self.RIGHT_CX + ox
        cy = self.BASE_CY + oy

        self._draw_blush(d, lcx, cy + eh / 2, ew, self._cur.blush, True)
        self._draw_blush(d, rcx, cy + eh / 2, ew, self._cur.blush, False)

        # Slightly asymmetric eye size for cute confused tilt
        r_ew = ew * 1.07 if self.state == "confused" else ew
        r_eh = eh * 1.07 if self.state == "confused" else eh

        self._draw_single_eye(
            d, lcx, cy, ew, eh,
            self._cur.top_lid_l, self._cur.bot_lid_l, self._cur.droop_angle, True, star_mode, love_mode, twinkle,
        )
        self._draw_single_eye(
            d, rcx, cy, r_ew, r_eh,
            self._cur.top_lid_r, self._cur.bot_lid_r, self._cur.droop_angle, False, star_mode, love_mode, twinkle,
        )

        if self.state == "cool":
            self._draw_cool_shades(d, lcx, rcx, cy, ew, eh, now)
        elif self.state == "love":
            dt_l = now - self.state_t0
            for idx, (bx, phase) in enumerate(((46, 0.0), (432, 1.4), (240, 2.7))):
                fy = 74 - ((dt_l * 24 + phase * 18) % 44)
                self._draw_heart(d, bx + 5 * math.sin(now * 3 + idx), fy, 11 + (idx % 2) * 3, HEART_LIGHT)
        elif self.state == "sleepy":
            dt_s = now - self.state_t0
            for idx, ch in enumerate(("z", "Z")):
                prog = (dt_s * 0.55 + idx * 0.5) % 1.0
                zx = 398 + int(22 * prog)
                zy = int(94 - 58 * prog)
                if self._font_fx is not None:
                    d.text((zx, zy), ch, fill=self._primary, font=self._font_fx)
                else:
                    d.text((zx, zy), ch, fill=self._primary)
        elif self.state == "confused":
            bob = int(6 * math.sin(now * 4.0))
            bx, by = 418, 42 + bob
            d.ellipse([bx - 20, by - 20, bx + 20, by + 20], fill=self._pill_bg, outline=self._primary, width=3)
            if self._font_fx is not None:
                d.text((bx - 8, by - 18), "?", fill=self._outline, font=self._font_fx)
            else:
                d.text((bx - 4, by - 6), "?", fill=self._outline)

        if self.state == "listening":
            pulse = 0.5 + 0.5 * math.sin((now - self.state_t0) * 6.5)
            w_ring = int(4 + 5 * pulse)
            d.rounded_rectangle([3, 3, self.WIDTH - 4, self.HEIGHT - 4], radius=16, outline=self._primary, width=w_ring)
        elif self.state == "battle":
            d.rounded_rectangle([3, 3, self.WIDTH // 2, self.HEIGHT - 4], radius=16, outline=self._primary, width=5)
            d.rounded_rectangle([self.WIDTH // 2, 3, self.WIDTH - 4, self.HEIGHT - 4], radius=16, outline=self._accent, width=5)
        elif self.state == "attract":
            pulse = 0.5 + 0.5 * math.sin((now - self.state_t0) * 7.0)
            col = (255, int(175 + 55 * pulse), int(30 + 45 * pulse))
            d.rounded_rectangle([3, 3, self.WIDTH - 4, self.HEIGHT - 4], radius=18, outline=col, width=3 + int(2 * pulse))

        if self.state == "chat_thinking":
            for i in range(3):
                phase = 0.5 + 0.5 * math.sin(now * 6.0 - i * 1.1)
                r = int(5 + 4 * phase)
                dx = self.WIDTH // 2 + (i - 1) * 26
                dy = 278 - int(4 * phase)
                d.ellipse([dx - r, dy - r, dx + r, dy + r], fill=self._primary if i != 1 else self._accent)

        if self.state in ("correct", "excited") and self._confetti:
            dt_c = now - self.state_t0
            for x0, y0, vx, vy, col, sz in self._confetti:
                cx_p = (x0 + vx * dt_c) % self.WIDTH
                cy_p = (y0 + vy * dt_c) % (self.HEIGHT + 20)
                d.rectangle([cx_p - sz, cy_p - sz // 2, cx_p + sz, cy_p + sz // 2], fill=col)

        has_sub = bool(self._subtitle_text and now < self._subtitle_until and self._font_sub is not None)
        if self.state == "speaking":
            self._draw_talking_mouth(d, y_center=258 if has_sub else 274)
        elif self.state == "listening":
            self._draw_waveform(d, now, y_center=264 if has_sub else 292)
        if has_sub:
            self._draw_subtitle_pill(d, self._subtitle_text)

        if self.state == "idle" and self.logo is not None and not has_sub:
            lw, lh = self.logo.size
            img.paste(self.logo, (self.WIDTH - lw - 10, self.HEIGHT - lh - 6), self.logo)

        return img

    def draw_mini_strip(self, d: ImageDraw.ImageDraw, now: float | None = None, img: Optional[Image.Image] = None) -> None:
        """Draw compact 78px-tall 2D eye strip at top of quiz screen."""
        if now is None:
            now = time.monotonic()
        d.rectangle([0, 0, self.WIDTH, 78], fill=BG)
        d.line([(0, 77), (self.WIDTH, 77)], fill=(230, 224, 242), width=2)
        ew, eh = 54, 48
        cy = 39
        lcx, rcx = 195, 285
        gx = self._smooth_gx * 0.35
        gy = self._smooth_gy * 0.25
        star_mode = self.state in ("correct", "excited")
        love_mode = self.state == "love"
        twinkle = 0.5 + 0.5 * math.sin(now * 3.5)
        self._draw_single_eye(
            d, lcx + gx, cy + gy, ew, eh,
            self._cur.top_lid_l, self._cur.bot_lid_l, self._cur.droop_angle, True, star_mode, love_mode, twinkle,
        )
        self._draw_single_eye(
            d, rcx + gx, cy + gy, ew, eh,
            self._cur.top_lid_r, self._cur.bot_lid_r, self._cur.droop_angle, False, star_mode, love_mode, twinkle,
        )
