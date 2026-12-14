"""Quiz question and reveal screen renderer for Mitu Bot (480x320)."""

import math
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from face import BLACK, CONFETTI_COLORS, CYAN, WHITE, EyeFace

ROOT = Path(__file__).resolve().parent
IMAGES_DIR = ROOT / "assets" / "images"

BANGLA_DIGITS = ["১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯"]

BG = (255, 255, 255)
TEXT_DARK = (18, 28, 42)
CARD_BG = (232, 247, 252)
CARD_BORDER = (0, 170, 210)
GREEN_BG = (22, 165, 78)
GREEN_BORDER = (110, 255, 160)
RED_BG = (195, 45, 55)
RED_BORDER = (255, 130, 140)
YELLOW = (255, 225, 55)


class QuizScreen:
    WIDTH = 480
    HEIGHT = 320

    def __init__(
        self,
        face: EyeFace,
        font_regular: str = "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
        font_bold: str = "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
        logo: Optional[Image.Image] = None,
    ) -> None:
        self.face = face
        self.logo = logo
        self.font_q = ImageFont.truetype(font_bold, 21)
        self.font_opt = ImageFont.truetype(font_bold, 19)
        self.font_num = ImageFont.truetype(font_bold, 22)
        self.font_small = ImageFont.truetype(font_regular, 17)
        self._img_cache: Dict[str, Image.Image] = {}
        rng = random.Random(2026)
        self._score_confetti = [
            (
                rng.uniform(8, 472),
                rng.uniform(-50, 50),
                rng.uniform(35, 85),
                rng.choice(CONFETTI_COLORS),
                rng.randint(4, 7),
            )
            for _ in range(30)
        ]
        self._score_t0 = time.monotonic()
        self._last_score: Optional[int] = None

    def _load_picture(self, filename: str) -> Optional[Image.Image]:
        if filename in self._img_cache:
            return self._img_cache[filename]
        p = IMAGES_DIR / filename
        if not p.exists():
            return None
        try:
            im = Image.open(p).convert("RGB")
        except Exception:
            return None
        self._img_cache[filename] = im
        return im

    def _wrap_text(self, d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
        words = text.split()
        lines: List[str] = []
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip()
            bbox = d.textbbox((0, 0), cand, font=font)
            if (bbox[2] - bbox[0]) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    def _polygon_points(self, cx: float, cy: float, r: float, sides: int) -> List[Tuple[float, float]]:
        start_deg = -90 if sides == 3 else -45 if sides == 4 else -90
        pts = []
        for i in range(sides):
            ang = math.radians(start_deg + i * (360.0 / sides))
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        return pts

    def _draw_apple(self, d: ImageDraw.ImageDraw, cx: int, cy: int, r: int = 16, highlight: bool = False, num_label: str = "") -> None:
        if highlight:
            d.ellipse([cx - r - 5, cy - r - 5, cx + r + 5, cy + r + 5], outline=(255, 150, 0), width=3)
        # Stem + leaf
        d.line([(cx, cy - r - 5), (cx + 2, cy - r + 2)], fill=(135, 85, 40), width=3)
        d.ellipse([cx + 1, cy - r - 6, cx + 12, cy - r + 1], fill=(65, 200, 85))
        # Red apple body
        d.ellipse([cx - r, cy - r + 2, cx + r, cy + r + 2], fill=(235, 45, 55), outline=(140, 15, 25), width=2)
        d.ellipse([cx - r + 4, cy - r + 5, cx - r + 10, cy - r + 11], fill=(255, 175, 175))
        if num_label:
            d.text((cx - 5, cy - 10), num_label, fill=WHITE, font=self.font_small)

    def _draw_star(
        self,
        d: ImageDraw.ImageDraw,
        cx: int,
        cy: int,
        r: int = 16,
        highlight: bool = False,
        num_label: str = "",
        fill: Tuple[int, int, int] = (255, 205, 45),
        outline: Tuple[int, int, int] = (190, 120, 0),
        shine: bool = True,
    ) -> None:
        if highlight:
            d.ellipse([cx - r - 5, cy - r - 5, cx + r + 5, cy + r + 5], outline=(255, 150, 0), width=3)
        pts: List[Tuple[float, float]] = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            rr = r if i % 2 == 0 else r * 0.45
            pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        d.polygon(pts, fill=fill, outline=outline, width=2)
        if shine:
            d.ellipse([cx - 5, cy - 10, cx - 1, cy - 6], fill=(255, 245, 170))
        if num_label:
            d.text((cx - 5, cy - 8), num_label, fill=TEXT_DARK, font=self.font_small)

    def _draw_shape_panel(
        self,
        d: ImageDraw.ImageDraw,
        draw_spec: Dict[str, Any],
        box: Tuple[int, int, int, int],
        reveal_progress: float = -1.0,
    ) -> None:
        x0, y0, x1, y1 = box
        d.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=(240, 249, 255), outline=(0, 165, 205), width=2)
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        dtype = draw_spec.get("type")

        if dtype == "polygon":
            sides = int(draw_spec.get("sides", 3))
            r = min(x1 - x0, y1 - y0) * 0.34
            pts = self._polygon_points(cx, cy + 4, r, sides)
            d.polygon(pts, fill=(195, 240, 252), outline=CYAN, width=4)
            # Optional side label (e.g. "৫")
            lbl = draw_spec.get("label")
            if lbl:
                d.text((cx - 6, y0 + 6), str(lbl), fill=(210, 95, 0), font=self.font_opt)
            # Reveal: trace each side one by one in bright yellow/green
            if reveal_progress >= 0.0:
                traced = min(sides, int(reveal_progress * sides) + 1)
                for i in range(traced):
                    p1 = pts[i]
                    p2 = pts[(i + 1) % sides]
                    d.line([p1, p2], fill=(255, 145, 0), width=6)
                    mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
                    d.ellipse([mx - 10, my - 10, mx + 10, my + 10], fill=GREEN_BG)
                    d.text((mx - 5, my - 11), BANGLA_DIGITS[i], fill=WHITE, font=self.font_small)

        elif dtype == "count":
            n = int(draw_spec.get("n", 7))
            # Arrange cleanly in 2 rows (4 on top, 3 on bottom for 7)
            top_n = (n + 1) // 2
            bot_n = n - top_n
            positions: List[Tuple[int, int]] = []
            w_inner = (x1 - x0) - 24
            for i in range(top_n):
                ax = x0 + 12 + int((i + 0.5) * w_inner / max(1, top_n))
                positions.append((ax, y0 + 46))
            for i in range(bot_n):
                ax = x0 + 12 + int((i + 0.5) * w_inner / max(1, bot_n))
                positions.append((ax, y0 + 102))

            shape = str(draw_spec.get("shape", "apple")).lower()
            render_item = self._draw_star if shape == "star" else self._draw_apple
            highlighted = int(reveal_progress * n) + 1 if reveal_progress >= 0.0 else 0
            for idx, (ax, ay) in enumerate(positions):
                is_hi = idx < highlighted
                lbl = BANGLA_DIGITS[idx] if is_hi else ""
                render_item(d, ax, ay, r=15, highlight=is_hi, num_label=lbl)

    def _draw_answer_fallback(self, d: ImageDraw.ImageDraw, question: Dict[str, Any], correct_idx: int) -> None:
        """Shown when a picture file is missing or unreadable: never crash, show the answer."""
        options = question.get("options", [])
        answer = str(options[correct_idx]) if 0 <= correct_idx < len(options) else ""
        x0, y0, x1, y1 = 40, 100, 440, 292
        d.rounded_rectangle([x0, y0, x1, y1], radius=18, fill=(240, 249, 255), outline=GREEN_BG, width=4)
        d.text((x0 + 20, y0 + 14), "সঠিক উত্তর", fill=(0, 135, 70), font=self.font_small)
        if answer:
            lines = self._wrap_text(d, answer, self.font_q, x1 - x0 - 40)
            total_h = len(lines[:3]) * 30
            y = y0 + 50 + max(0, (y1 - y0 - 70 - total_h) // 2)
            for line in lines[:3]:
                bbox = d.textbbox((0, 0), line, font=self.font_q)
                d.text(((self.WIDTH - (bbox[2] - bbox[0])) // 2, y), line, fill=TEXT_DARK, font=self.font_q)
                y += 30
        else:
            d.text((x0 + 20, y0 + 56), question.get("q", ""), fill=TEXT_DARK, font=self.font_q)

    def render_question(
        self,
        question: Dict[str, Any],
        chosen_idx: Optional[int] = None,
        reveal: bool = False,
        reveal_elapsed: float = 0.0,
        now: Optional[float] = None,
    ) -> Image.Image:
        if now is None:
            now = time.monotonic()

        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), BG)
        d = ImageDraw.Draw(img)

        # 1. Top 80px eye strip
        self.face.draw_mini_strip(d, now)

        # 2. Question text wrapped cleanly
        q_lines = self._wrap_text(d, question["q"], self.font_q, self.WIDTH - 28)
        y_cursor = 84
        for line in q_lines[:2]:
            d.text((14, y_cursor), line, fill=TEXT_DARK, font=self.font_q)
            y_cursor += 28

        has_draw = "draw" in question and question["draw"] is not None
        correct_idx = int(question["answer"])

        # 3. Layout: if drawn shape exists, left side = shape panel, right side = 3 answer cards
        if has_draw:
            shape_box = (12, 144, 212, 308)
            rev_prog = min(1.0, reveal_elapsed / 2.0) if reveal else -1.0
            self._draw_shape_panel(d, question["draw"], shape_box, reveal_progress=rev_prog)
            card_x0, card_x1 = 224, 468
        else:
            card_x0, card_x1 = 20, 460

        # 4. Three large numbered answer cards (১, ২, ৩)
        options = question.get("options", [])
        card_h = 46
        card_gap = 10
        start_y = 148
        for idx, opt in enumerate(options[:3]):
            cy0 = start_y + idx * (card_h + card_gap)
            cy1 = cy0 + card_h

            # Chosen card squash animation during first 0.2s of reveal
            squash = 0
            if reveal and chosen_idx == idx and reveal_elapsed < 0.22:
                squash = int(4 * math.sin((reveal_elapsed / 0.22) * math.pi))

            bg, border = CARD_BG, CARD_BORDER
            if reveal:
                if idx == correct_idx:
                    bg, border = GREEN_BG, GREEN_BORDER
                elif chosen_idx == idx and idx != correct_idx:
                    bg, border = RED_BG, RED_BORDER

            d.rounded_rectangle(
                [card_x0 + squash, cy0 + squash, card_x1 - squash, cy1 - squash],
                radius=12,
                fill=bg,
                outline=border,
                width=3,
            )
            # Number badge
            bx0 = card_x0 + 10 + squash
            by0 = cy0 + 8 + squash
            is_colored = reveal and (idx == correct_idx or chosen_idx == idx)
            d.ellipse([bx0, by0, bx0 + 30, by0 + 30], fill=WHITE if is_colored else CYAN)
            d.text((bx0 + 9, by0 + 1), BANGLA_DIGITS[idx], fill=TEXT_DARK if is_colored else WHITE, font=self.font_num)
            d.text((bx0 + 40, cy0 + 9 + squash), str(opt), fill=WHITE if is_colored else TEXT_DARK, font=self.font_opt)

        # 5. Picture reveal pop-in with overshoot (after 0.65s so green/red card flash is seen first!)
        if reveal and question.get("image") and reveal_elapsed >= 0.65:
            pic = self._load_picture(question["image"])
            if pic is not None:
                t_pop = min(1.0, (reveal_elapsed - 0.65) / 0.28)
                # Overshoot ease: 0.5 -> 1.08 -> 1.0
                if t_pop < 0.7:
                    scale = 0.5 + (1.08 - 0.5) * (t_pop / 0.7)
                else:
                    scale = 1.08 - 0.08 * ((t_pop - 0.7) / 0.3)
                pw = max(10, int(300 * scale))
                ph = max(10, int(200 * scale))
                resized = pic.resize((pw, ph), Image.Resampling.BILINEAR)
                px = (self.WIDTH - pw) // 2
                py = 82 + (236 - ph) // 2
                # Dark backdrop + glowing frame
                d.rounded_rectangle([px - 6, py - 6, px + pw + 6, py + ph + 6], radius=14, fill=BG, outline=GREEN_BG, width=4)
                img.paste(resized, (px, py))
            else:
                self._draw_answer_fallback(d, question, correct_idx)

        return img

    def render_score(self, score: int, now: Optional[float] = None) -> Image.Image:
        """Score screen with logo, three stars and confetti for a perfect round."""
        if now is None:
            now = time.monotonic()
        score = max(0, min(3, int(score)))
        if score != self._last_score:
            self._last_score = score
            self._score_t0 = now

        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), (247, 251, 253))
        d = ImageDraw.Draw(img)
        self.face.draw_mini_strip(d, now)

        if self.logo is not None:
            img.paste(self.logo, (12, 8), self.logo)

        title = "তোমার স্কোর"
        bbox = d.textbbox((0, 0), title, font=self.font_q)
        d.text(((self.WIDTH - (bbox[2] - bbox[0])) // 2, 86), title, fill=TEXT_DARK, font=self.font_q)

        for idx in range(3):
            cx = self.WIDTH // 2 + (idx - 1) * 112
            if idx < score:
                self._draw_star(d, cx, 164, r=30)
            else:
                self._draw_star(d, cx, 164, r=30, fill=(228, 235, 241), outline=(155, 172, 184), shine=False)

        earned = BANGLA_DIGITS[score - 1] if score > 0 else "০"
        msg = f"তিনটি প্রশ্নের মধ্যে {earned}টি সঠিক"
        font = self.font_opt
        bbox = d.textbbox((0, 0), msg, font=font)
        if (bbox[2] - bbox[0]) > self.WIDTH - 30:
            font = self.font_small
            bbox = d.textbbox((0, 0), msg, font=font)
        d.text(((self.WIDTH - (bbox[2] - bbox[0])) // 2, 214), msg, fill=TEXT_DARK, font=font)

        if score == 3:
            dt = now - self._score_t0
            for idx, (x0, y0, vy, col, sz) in enumerate(self._score_confetti):
                cx = x0 + 10 * math.sin(dt * 1.5 + idx)
                cy = (y0 + vy * dt) % (self.HEIGHT + 24) - 12
                d.rectangle([cx - sz, cy - sz // 2, cx + sz, cy + sz // 2], fill=col)

        return img
