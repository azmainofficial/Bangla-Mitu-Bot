"""3D Sculpted Sclera Cartoon Eye Renderer for Mitu Bot v3 (480x320, 3D purple iris + sclera, eyebrows, blush, waveform & subtitles)."""

import math
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

EYES_DIR = Path(__file__).resolve().parent / "assets" / "eyes"

CYAN = (148, 62, 232)         # Purple primary iris color
CYAN_OUTLINE = (92, 28, 162)
IRIS_LIGHT = (192, 128, 255)
PUPIL_DARK = (32, 10, 62)
SCLERA_SHADOW = (218, 210, 238)
SCLERA_RIM = (234, 228, 248)
SCLERA_MID = (248, 246, 255)
BG = (255, 255, 255)
CYAN_DIM = (115, 45, 185)
TEAL = (0, 178, 196)
TEAL_LIGHT = (120, 235, 246)
BLUSH_PINK = (255, 162, 202)
BLUSH_SOFT = (255, 206, 228)
PILL_BG = (246, 240, 255)
PILL_SHADOW = (218, 206, 240)
PILL_BORDER = (162, 92, 236)
TEXT_DARK = (26, 20, 44)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
STAR_YELLOW = (255, 215, 45)
CONFETTI_COLORS = [
    (148, 62, 232),
    (0, 198, 224),
    (255, 210, 40),
    (255, 90, 150),
    (60, 215, 120),
    (255, 145, 40),
]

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
    top_lid_l: float = 0.0
    top_lid_r: float = 0.0
    bot_lid_l: float = 0.0
    bot_lid_r: float = 0.0
    droop_angle: float = 0.0
    brow_lift_l: float = 0.0
    brow_lift_r: float = 0.0
    brow_tilt: float = 0.0
    blush: float = 0.0


class EyeFace:
    """Renders Mitu Bot's 3D sculpted sclera + glowing purple iris cartoon eyes on 480x320 white canvas."""

    WIDTH = 480
    HEIGHT = 320
    EYE_W = 152
    EYE_H = 168
    LEFT_CX = 136
    RIGHT_CX = 344
    BASE_CY = 152

    def __init__(
        self,
        logo: Optional[Image.Image] = None,
        font_regular: Optional[str] = None,
    ) -> None:
        self.state = "idle"
        self.logo = logo
        self.state_t0 = time.monotonic()
        self.transition_dur = 0.18

        self._font_sub: Optional[ImageFont.FreeTypeFont] = None
        if font_regular:
            try:
                self._font_sub = ImageFont.truetype(font_regular, 16)
            except Exception:
                self._font_sub = None

        self._cur = _EyePose()
        self._start = _EyePose()
        self._target = _EyePose()

        self.gaze_x = 0.0
        self.gaze_y = 0.0
        self._smooth_gx = 0.0
        self._smooth_gy = 0.0

        self.loudness = 0.0
        self._smooth_amp = 0.0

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

        # Load Nano Banana 3D RGBA sprites (with graceful fallback to vector renderer)
        self._spr_purple = self._load_sprite("eye_purple.png")
        self._spr_star = self._load_sprite("eye_star.png")
        self._spr_sparkle = self._load_sprite("fx_sparkle.png")
        self._spr_cache: Dict[Tuple[str, int, int], Image.Image] = {}
        self._sparkle_sizes: List[Image.Image] = []
        if self._spr_sparkle is not None:
            for sz in (14, 20, 26, 32):
                self._sparkle_sizes.append(self._spr_sparkle.resize((sz, sz), Image.Resampling.BILINEAR))

    @staticmethod
    def _load_sprite(name: str) -> Optional[Image.Image]:
        p = EYES_DIR / name
        if not p.exists():
            return None
        try:
            return Image.open(p).convert("RGBA")
        except Exception:
            return None

    def _get_scaled_eye(self, key: str, ew: float, eh: float) -> Optional[Image.Image]:
        base = self._spr_star if key == "star" else self._spr_purple
        if base is None:
            return None
        # Quantize dimensions to 4px increments for fast >35fps cached blits
        qw = max(24, int(round(ew / 4.0) * 4))
        qh = max(24, int(round(eh / 4.0) * 4))
        ck = (key, qw, qh)
        cached = self._spr_cache.get(ck)
        if cached is not None:
            return cached
        if len(self._spr_cache) > 48:
            self._spr_cache.clear()
        scaled = base.resize((qw, qh), Image.Resampling.BILINEAR)
        self._spr_cache[ck] = scaled
        return scaled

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

    def set_loudness(self, amp: float) -> None:
        self.loudness = max(0.0, min(1.0, amp))

    def set_subtitle(self, text: str, ttl: float = 4.0) -> None:
        clean = " ".join((text or "").split()).strip()
        self._subtitle_text = clean
        self._subtitle_until = (time.monotonic() + ttl) if clean else 0.0

    def clear_subtitle(self) -> None:
        self._subtitle_text = ""
        self._subtitle_until = 0.0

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
            p.blush = 1.0
            p.brow_lift_l = p.brow_lift_r = 8.0
            if dt < 0.22:
                p.scale_x = 1.07
                p.scale_y = 1.09
            else:
                p.scale_x = 1.05
                p.scale_y = 0.96
                p.bot_lid_l = p.bot_lid_r = 0.62

        elif self.state == "attract":
            bounce = abs(math.sin(dt * 4.2))
            p.scale_x = 1.05 + 0.05 * math.sin(dt * 5.0)
            p.scale_y = 1.03 + 0.09 * bounce
            p.offset_x = 22.0 * math.sin(dt * 2.0)
            p.offset_y = -10.0 * bounce
            p.brow_lift_l = p.brow_lift_r = 6.0 + 4.0 * bounce
            p.blush = 0.85
            wink = int(dt / 0.65) % 3
            if wink == 0:
                p.bot_lid_l = p.bot_lid_r = 0.60
            elif wink == 1:
                p.top_lid_l = 0.86
                p.bot_lid_r = 0.52
            else:
                p.top_lid_r = 0.86
                p.bot_lid_l = 0.52

        elif self.state == "speaking":
            amp = self.loudness if self.loudness > 0.02 else (0.35 + 0.35 * abs(math.sin(dt * 9.0)))
            p.scale_x = 1.0 + 0.06 * amp
            p.scale_y = 1.0 - 0.07 * amp
            p.offset_y = -6.0 * amp
            p.bot_lid_l = p.bot_lid_r = 0.20 * amp
            p.brow_lift_l = p.brow_lift_r = 5.0 * amp
            p.blush = 0.48

        elif self.state == "listening":
            p.scale_x = 1.06
            p.scale_y = 1.08
            p.offset_y = -5.0
            p.brow_lift_l = p.brow_lift_r = 7.0

        elif self.state in ("thinking", "chat_thinking"):
            p.offset_x = 20.0 * math.sin(dt * 2.4)
            p.offset_y = -14.0
            p.top_lid_l = 0.18
            p.top_lid_r = 0.06
            p.brow_lift_l = 2.0
            p.brow_lift_r = 10.0
            p.brow_tilt = -0.35

        elif self.state in ("correct", "excited"):
            bounce = abs(math.sin(dt * 7.5))
            p.scale_x = 1.06
            p.scale_y = 1.05
            p.offset_y = -13.0 * bounce
            p.brow_lift_l = p.brow_lift_r = 10.0
            p.blush = 1.0

        elif self.state == "countdown":
            p.scale_x = 1.04
            p.scale_y = 0.96
            p.brow_tilt = 0.55
            p.brow_lift_l = p.brow_lift_r = -2.0

        elif self.state == "battle":
            pulse = math.sin(dt * 6.0)
            p.scale_x = 1.07 + 0.03 * pulse
            p.scale_y = 0.94
            p.offset_y = -4.0
            p.brow_tilt = 0.85
            p.brow_lift_l = p.brow_lift_r = -3.0

        elif self.state == "wrong":
            if dt < 1.0:
                p.top_lid_l = p.top_lid_r = 0.48
                p.offset_y = 10.0
                p.droop_angle = 1.0
                p.brow_tilt = -0.75
            else:
                p.top_lid_l = 0.0
                p.top_lid_r = 0.92
                p.bot_lid_l = 0.45
                p.blush = 0.6

        elif self.state == "bye":
            p.blush = 0.9
            p.brow_lift_l = p.brow_lift_r = 6.0
            if dt < 0.55:
                p.top_lid_l = 0.0
                p.top_lid_r = 0.92
                p.bot_lid_l = 0.40
            else:
                p.bot_lid_l = p.bot_lid_r = 0.65
                p.scale_x = 1.04

        return p

    def _draw_star(self, d: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float, color: Tuple[int, int, int]) -> None:
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = r_out if i % 2 == 0 else r_in
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        d.polygon(pts, fill=color)

    def _draw_eyebrow(
        self,
        d: ImageDraw.ImageDraw,
        cx: float,
        ey_top: float,
        ew: float,
        lift: float,
        tilt: float,
        is_left: bool,
    ) -> None:
        half = ew * 0.32
        y_mid = ey_top - 13.0 - lift
        tilt_dy = tilt * 9.0
        if is_left:
            p0 = (cx - half, y_mid - tilt_dy * 0.6)
            p1 = (cx + half, y_mid + tilt_dy)
        else:
            p0 = (cx - half, y_mid + tilt_dy)
            p1 = (cx + half, y_mid - tilt_dy * 0.6)
        # Soft 3D drop shadow under eyebrow
        d.line([(p0[0] + 2, p0[1] + 3), (p1[0] + 2, p1[1] + 3)], fill=SCLERA_SHADOW, width=7)
        d.line([p0, p1], fill=CYAN_OUTLINE, width=6)
        for px, py in (p0, p1):
            d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=CYAN_OUTLINE)
        # Subtle top specular ridge
        d.line([(p0[0], p0[1] - 1.5), (p1[0], p1[1] - 1.5)], fill=IRIS_LIGHT, width=2)

    def _draw_blush(self, d: ImageDraw.ImageDraw, cx: float, ey_bot: float, ew: float, blush: float, is_left: bool) -> None:
        if blush < 0.08:
            return
        bx = cx - ew * 0.34 if is_left else cx + ew * 0.34
        by = ey_bot + 5.0
        rw = int(20 * (0.7 + 0.3 * blush))
        rh = int(10 * (0.7 + 0.3 * blush))
        d.ellipse([bx - rw, by - rh, bx + rw, by + rh], fill=BLUSH_SOFT)
        if blush > 0.55:
            d.ellipse([bx - rw * 0.65, by - rh * 0.65, bx + rw * 0.65, by + rh * 0.65], fill=BLUSH_PINK)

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
        twinkle: float = 0.0,
        iris_dx: float = 0.0,
        iris_dy: float = 0.0,
        img: Optional[Image.Image] = None,
    ) -> None:
        """Render a 3D sculpted eyeball with shaded white sclera + parallax glossy purple iris & pupil."""
        x0, y0 = cx - ew / 2, cy - eh / 2
        x1, y1 = cx + ew / 2, cy + eh / 2
        rad = int(min(ew, eh) * 0.42)

        # If Nano Banana 3D eye sprite is available and canvas img is provided, composite it!
        spr = self._get_scaled_eye("star" if star_mode else "purple", ew, eh) if img is not None else None
        if spr is not None and img is not None:
            sw, sh = spr.size
            # Subtle 3D parallax offset for gaze tracking
            px = int(cx - sw / 2 + max(-ew * 0.06, min(ew * 0.06, iris_dx * 0.35)))
            py = int(cy - sh / 2 + max(-eh * 0.05, min(eh * 0.05, iris_dy * 0.35)))
            # Soft 3D ambient drop shadow under eyeball
            d.ellipse([px + 5, py + 8, px + sw + 3, py + sh + 6], fill=SCLERA_SHADOW)
            img.paste(spr, (px, py), spr)
        else:
            # 1. Soft 3D ambient drop shadow under eye socket
            d.rounded_rectangle([x0 + 4, y0 + 6, x1 + 4, y1 + 6], radius=rad, fill=SCLERA_SHADOW)
            # 2. 3D Sculpted Sclera (vector fallback)
            d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=SCLERA_RIM, outline=CYAN_OUTLINE, width=3)
            pad1 = max(3, int(ew * 0.045))
            d.rounded_rectangle([x0 + pad1, y0 + pad1, x1 - pad1, y1 - pad1 - 2], radius=max(6, rad - pad1), fill=SCLERA_MID)
            pad2 = max(6, int(ew * 0.09))
            d.rounded_rectangle([x0 + pad2, y0 + pad2, x1 - pad2 - 2, y1 - pad2 - 6], radius=max(4, rad - pad2), fill=WHITE)
            icx = cx + max(-ew * 0.14, min(ew * 0.14, iris_dx))
            icy = cy + max(-eh * 0.12, min(eh * 0.12, iris_dy))
            if star_mode:
                r_outer = min(ew, eh) * (0.37 + 0.025 * twinkle)
                self._draw_star(d, icx, icy, r_outer, r_outer * 0.46, CYAN)
                self._draw_star(d, icx, icy, r_outer * 0.28, r_outer * 0.13, WHITE)
            else:
                ir_x, ir_y = ew * 0.34, eh * 0.36
                d.ellipse([icx - ir_x, icy - ir_y, icx + ir_x, icy + ir_y], fill=CYAN, outline=CYAN_OUTLINE, width=3)
                pr_x, pr_y = ir_x * 0.44, ir_y * 0.44
                d.ellipse([icx - pr_x, icy - pr_y, icx + pr_x, icy + pr_y], fill=PUPIL_DARK)

        # Jump straight to eyelids mask below
        if False:
            pass

        # 5. Top eyelid mask (with subtle eyelid crease line)
        if top_lid > 0.02:
            lid_h = eh * min(0.96, top_lid)
            if droop > 0.1:
                inner_y = y0 + lid_h * 0.45
                outer_y = y0 + lid_h * 1.15
                if is_left:
                    poly = [(x0 - 6, y0 - 6), (x1 + 6, y0 - 6), (x1 + 6, inner_y), (x0 - 6, outer_y)]
                    d.polygon(poly, fill=BG)
                    d.line([(x0, outer_y), (x1, inner_y)], fill=CYAN_OUTLINE, width=3)
                else:
                    poly = [(x0 - 6, y0 - 6), (x1 + 6, y0 - 6), (x1 + 6, outer_y), (x0 - 6, inner_y)]
                    d.polygon(poly, fill=BG)
                    d.line([(x0, inner_y), (x1, outer_y)], fill=CYAN_OUTLINE, width=3)
            else:
                d.rectangle([x0 - 6, y0 - 6, x1 + 8, y0 + lid_h], fill=BG)
                d.line([(x0 + 4, y0 + lid_h), (x1 - 4, y0 + lid_h)], fill=CYAN_OUTLINE, width=3)

        # 6. Happy curved bottom eyelid ("^ ^" arch)
        if bot_lid > 0.05:
            arch_top = y1 - eh * (0.58 * bot_lid)
            d.ellipse([x0 - ew * 0.14, arch_top, x1 + ew * 0.14, y1 + eh * 0.58], fill=BG)
            d.rectangle([x0 - 8, y1 - 2, x1 + 8, y1 + eh * 0.6], fill=BG)

    def _draw_waveform(self, d: ImageDraw.ImageDraw, now: float, y_center: int) -> None:
        bars = 13
        bar_w = 8
        gap = 6
        total_w = bars * bar_w + (bars - 1) * gap
        x_start = (self.WIDTH - total_w) // 2
        amp = max(0.14, self._smooth_amp)
        is_listen = self.state == "listening"
        for i in range(bars):
            dist = abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
            env = max(0.25, 1.0 - 0.72 * dist * dist)
            wave = 0.55 + 0.45 * math.sin(now * (10.0 if is_listen else 13.0) + i * 0.85)
            h = max(4, int(24 * amp * env * wave))
            x0 = x_start + i * (bar_w + gap)
            col = TEAL if (is_listen and i % 2 == 0) else CYAN
            # 3D bar drop shadow
            d.rounded_rectangle([x0 + 2, y_center - h // 2 + 2, x0 + bar_w + 2, y_center + h // 2 + 2], radius=3, fill=SCLERA_SHADOW)
            d.rounded_rectangle([x0, y_center - h // 2, x0 + bar_w, y_center + h // 2], radius=3, fill=col)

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
        # 3D floating pill shadow
        d.rounded_rectangle([px0 + 2, py0 + 3, px0 + pw + 2, py1 + 3], radius=14, fill=PILL_SHADOW)
        d.rounded_rectangle([px0, py0, px0 + pw, py1], radius=14, fill=PILL_BG, outline=PILL_BORDER, width=2)
        d.text(((self.WIDTH - tw) // 2, py0 + max(2, (py1 - py0 - th) // 2 - 2)), disp, fill=TEXT_DARK, font=self._font_sub)

    def render(self, now: float | None = None) -> Image.Image:
        if now is None:
            now = time.monotonic()

        target = self._compute_target(now)
        alpha = _ease_out_cubic((now - self.state_t0) / self.transition_dur)
        k = max(0.30, alpha)
        for field in self._cur.__dict__:
            v0 = getattr(self._cur, field)
            vt = getattr(target, field)
            setattr(self._cur, field, _lerp(v0, vt, k))

        self._smooth_gx = _lerp(self._smooth_gx, self.gaze_x * 16.0, 0.25)
        self._smooth_gy = _lerp(self._smooth_gy, self.gaze_y * 10.0, 0.25)
        self._smooth_amp = _lerp(self._smooth_amp, self.loudness, 0.35)

        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), BG)
        d = ImageDraw.Draw(img)

        # Gentle 3D breathing float animation
        float_y = 2.5 * math.sin(now * 2.2)
        breath_s = 1.0 + 0.012 * math.sin(now * 2.2)

        ew = self.EYE_W * self._cur.scale_x * breath_s
        eh = self.EYE_H * self._cur.scale_y * breath_s
        # Socket shifts slightly, while iris shifts MORE for true 3D spherical parallax!
        ox = self._cur.offset_x * 0.45 + self._smooth_gx * 0.45
        oy = self._cur.offset_y * 0.55 + self._smooth_gy * 0.45 + float_y
        iris_dx = self._cur.offset_x * 0.85 + self._smooth_gx * 1.15
        iris_dy = self._cur.offset_y * 0.55 + self._smooth_gy * 0.95

        star_mode = self.state in ("correct", "excited")
        twinkle = 0.5 + 0.5 * math.sin(now * 3.8)

        lcx, rcx = self.LEFT_CX + ox, self.RIGHT_CX + ox
        cy = self.BASE_CY + oy

        self._draw_blush(d, lcx, cy + eh / 2, ew, self._cur.blush, True)
        self._draw_blush(d, rcx, cy + eh / 2, ew, self._cur.blush, False)

        self._draw_single_eye(
            d, lcx, cy, ew, eh,
            self._cur.top_lid_l, self._cur.bot_lid_l, self._cur.droop_angle,
            True, star_mode, twinkle, iris_dx, iris_dy, img=img,
        )
        self._draw_single_eye(
            d, rcx, cy, ew, eh,
            self._cur.top_lid_r, self._cur.bot_lid_r, self._cur.droop_angle,
            False, star_mode, twinkle, iris_dx, iris_dy, img=img,
        )

        self._draw_eyebrow(d, lcx, cy - eh / 2, ew, self._cur.brow_lift_l, self._cur.brow_tilt, True)
        self._draw_eyebrow(d, rcx, cy - eh / 2, ew, self._cur.brow_lift_r, self._cur.brow_tilt, False)

        if self.state == "listening":
            pulse = 0.5 + 0.5 * math.sin((now - self.state_t0) * 6.5)
            w_ring = int(4 + 5 * pulse)
            col = (int(90 + 60 * pulse), int(60 + 80 * pulse), int(215 + 40 * pulse))
            d.rounded_rectangle([3, 3, self.WIDTH - 4, self.HEIGHT - 4], radius=16, outline=col, width=w_ring)
        elif self.state == "battle":
            d.rounded_rectangle([3, 3, self.WIDTH // 2, self.HEIGHT - 4], radius=16, outline=CYAN, width=5)
            d.rounded_rectangle([self.WIDTH // 2, 3, self.WIDTH - 4, self.HEIGHT - 4], radius=16, outline=TEAL, width=5)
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
                d.ellipse([dx - r + 2, dy - r + 2, dx + r + 2, dy + r + 2], fill=SCLERA_SHADOW)
                d.ellipse([dx - r, dy - r, dx + r, dy + r], fill=CYAN if i != 1 else TEAL)

        # Floating 3D Nano Banana magic sparkle crystal effects
        if self._sparkle_sizes and self.state in ("greeting", "attract", "correct", "excited", "listening", "chat_thinking"):
            n_sp = 6 if self.state in ("correct", "excited", "attract") else 3
            for i in range(n_sp):
                ang = now * (1.8 if self.state in ("correct", "excited") else 1.1) + i * (2.0 * math.pi / n_sp)
                sx = int(self.WIDTH * 0.5 + (205 if i % 2 == 0 else 175) * math.cos(ang))
                sy = int(145 + 95 * math.sin(ang * 1.3))
                sp_im = self._sparkle_sizes[int((now * 4 + i) % len(self._sparkle_sizes))]
                sw, sh = sp_im.size
                if 0 <= sx - sw // 2 and sx + sw // 2 <= self.WIDTH and 0 <= sy - sh // 2 and sy + sh // 2 <= self.HEIGHT - 30:
                    img.paste(sp_im, (sx - sw // 2, sy - sh // 2), sp_im)

        if self.state in ("correct", "excited") and self._confetti:
            dt_c = now - self.state_t0
            for x0, y0, vx, vy, col, sz in self._confetti:
                cx_p = (x0 + vx * dt_c) % self.WIDTH
                cy_p = (y0 + vy * dt_c) % (self.HEIGHT + 20)
                d.rectangle([cx_p - sz, cy_p - sz // 2, cx_p + sz, cy_p + sz // 2], fill=col)

        has_sub = bool(self._subtitle_text and now < self._subtitle_until and self._font_sub is not None)
        if self.state in ("listening", "speaking"):
            self._draw_waveform(d, now, y_center=264 if has_sub else 292)
        if has_sub:
            self._draw_subtitle_pill(d, self._subtitle_text)

        if self.state == "idle" and self.logo is not None and not has_sub:
            lw, lh = self.logo.size
            img.paste(self.logo, (self.WIDTH - lw - 10, self.HEIGHT - lh - 6), self.logo)

        return img

    def draw_mini_strip(self, d: ImageDraw.ImageDraw, now: float | None = None, img: Optional[Image.Image] = None) -> None:
        """Draw compact 78px-tall 3D sclera eye strip at top of quiz screen."""
        if now is None:
            now = time.monotonic()
        d.rectangle([0, 0, self.WIDTH, 78], fill=BG)
        mini_w, mini_h = 56, 52
        cy = 39
        blink = (int(now * 2) % 9 == 0) and ((now * 2) % 1.0 < 0.18)
        top_lid = 0.9 if blink else 0.0
        bot_lid = 0.55 if self.state in ("greeting", "correct", "excited", "bye") else 0.0
        star = self.state in ("correct", "excited")
        self._draw_single_eye(d, 190 + self._smooth_gx * 0.3, cy, mini_w, mini_h, top_lid, bot_lid, 0.0, True, star, 0.5, self._smooth_gx * 0.4, self._smooth_gy * 0.3, img=img)
        self._draw_single_eye(d, 290 + self._smooth_gx * 0.3, cy, mini_w, mini_h, top_lid, bot_lid, 0.0, False, star, 0.5, self._smooth_gx * 0.4, self._smooth_gy * 0.3, img=img)
        d.line([(12, 78), (self.WIDTH - 12, 78)], fill=(215, 192, 245), width=2)
