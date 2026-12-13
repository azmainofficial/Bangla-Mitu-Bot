#!/usr/bin/env python3
"""Generate crisp 300x200 cartoon illustrations for quiz reveal cards."""

import math
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "assets" / "images"
OUT.mkdir(parents=True, exist_ok=True)


def draw_tiger() -> None:
    img = Image.new("RGB", (300, 200), (20, 65, 45))
    d = ImageDraw.Draw(img)
    # Soft jungle sun glow
    d.ellipse([215, 12, 275, 72], fill=(255, 225, 90))
    # Ears
    for ex in (92, 208):
        d.ellipse([ex - 26, 22, ex + 26, 74], fill=(245, 145, 30), outline=(40, 20, 10), width=4)
        d.ellipse([ex - 13, 35, ex + 13, 61], fill=(255, 200, 170))
    # Head
    d.ellipse([75, 34, 225, 178], fill=(250, 150, 30), outline=(40, 20, 10), width=4)
    # White cheeks & chin
    d.ellipse([88, 106, 156, 166], fill=(255, 248, 235))
    d.ellipse([144, 106, 212, 166], fill=(255, 248, 235))
    d.ellipse([122, 134, 178, 176], fill=(255, 248, 235))
    # Black stripes on forehead and cheeks
    d.polygon([(150, 38), (140, 68), (160, 68)], fill=(30, 22, 18))
    d.polygon([(126, 44), (118, 66), (132, 66)], fill=(30, 22, 18))
    d.polygon([(174, 44), (168, 66), (182, 66)], fill=(30, 22, 18))
    for y in (92, 112):
        d.polygon([(77, y), (105, y + 6), (79, y + 14)], fill=(30, 22, 18))
        d.polygon([(223, y), (195, y + 6), (221, y + 14)], fill=(30, 22, 18))
    # Eyes
    for ex in (122, 178):
        d.ellipse([ex - 14, 78, ex + 14, 106], fill=(255, 255, 255), outline=(30, 20, 10), width=3)
        d.ellipse([ex - 7, 85, ex + 7, 99], fill=(25, 20, 15))
        d.ellipse([ex + 1, 86, ex + 6, 91], fill=(255, 255, 255))
    # Pink nose & happy smile
    d.polygon([(150, 132), (136, 114), (164, 114)], fill=(235, 110, 130), outline=(40, 20, 10))
    d.arc([124, 124, 152, 148], start=10, end=170, fill=(40, 20, 10), width=4)
    d.arc([148, 124, 176, 148], start=10, end=170, fill=(40, 20, 10), width=4)
    # Whiskers
    for dy in (-6, 4, 14):
        d.line([(62, 128 + dy), (106, 130 + dy // 2)], fill=(30, 20, 15), width=2)
        d.line([(238, 128 + dy), (194, 130 + dy // 2)], fill=(30, 20, 15), width=2)
    img.save(OUT / "tiger.png")


def draw_shapla() -> None:
    img = Image.new("RGB", (300, 200), (15, 50, 95))
    d = ImageDraw.Draw(img)
    # Water ripples
    d.rectangle([0, 125, 300, 200], fill=(20, 95, 155))
    for rx, ry, rw in [(45, 165, 65), (185, 176, 80), (120, 150, 50)]:
        d.arc([rx, ry, rx + rw, ry + 14], 0, 180, fill=(120, 210, 255), width=2)
    # Green lily pad
    d.pieslice([48, 112, 252, 176], start=18, end=342, fill=(40, 165, 75), outline=(20, 100, 45), width=3)
    # Back petals (soft pink-white)
    cx, cy = 150, 124
    for ang_deg, length, wid, col in [
        (-70, 74, 24, (255, 205, 225)),
        (70, 74, 24, (255, 205, 225)),
        (-45, 86, 26, (255, 230, 240)),
        (45, 86, 26, (255, 230, 240)),
        (-22, 92, 26, (255, 248, 252)),
        (22, 92, 26, (255, 248, 252)),
        (0, 96, 28, (255, 255, 255)),
    ]:
        ang = math.radians(ang_deg - 90)
        tx = cx + length * math.cos(ang)
        ty = cy + length * math.sin(ang)
        px = -math.sin(ang) * wid
        py = math.cos(ang) * wid
        mx = cx + length * 0.45 * math.cos(ang)
        my = cy + length * 0.45 * math.sin(ang)
        poly = [(cx, cy), (mx + px, my + py), (tx, ty), (mx - px, my - py)]
        d.polygon(poly, fill=col, outline=(220, 150, 180))
    # Golden center
    d.ellipse([cx - 18, cy - 26, cx + 18, cy + 4], fill=(255, 210, 40), outline=(210, 150, 10), width=2)
    img.save(OUT / "shapla.png")


def draw_doel() -> None:
    img = Image.new("RGB", (300, 200), (130, 205, 250))
    d = ImageDraw.Draw(img)
    # Tree branch
    d.line([(15, 168), (285, 148)], fill=(105, 68, 35), width=12)
    d.ellipse([215, 118, 265, 148], fill=(50, 165, 65))
    d.ellipse([30, 134, 78, 162], fill=(50, 165, 65))
    # Doel (Oriental Magpie-Robin: black & white body, raised tail!)
    # Raised black & white tail
    d.polygon([(178, 118), (242, 48), (255, 62), (190, 132)], fill=(25, 28, 35))
    d.polygon([(185, 126), (244, 62), (250, 68), (192, 132)], fill=(250, 250, 252))
    # Legs
    d.line([(135, 136), (132, 160)], fill=(40, 35, 35), width=4)
    d.line([(156, 136), (160, 158)], fill=(40, 35, 35), width=4)
    # White belly
    d.ellipse([96, 86, 198, 146], fill=(250, 250, 252), outline=(25, 28, 35), width=3)
    # Black back & wing with iconic white stripe
    d.chord([96, 78, 198, 140], start=175, end=355, fill=(25, 28, 35))
    d.polygon([(126, 98), (186, 104), (182, 114), (124, 108)], fill=(255, 255, 255))
    # Black head
    d.ellipse([84, 52, 142, 106], fill=(25, 28, 35))
    # Bright eye
    d.ellipse([99, 68, 113, 82], fill=(255, 255, 255))
    d.ellipse([102, 71, 110, 79], fill=(20, 20, 25))
    # Beak
    d.polygon([(86, 76), (62, 82), (86, 88)], fill=(55, 55, 65))
    img.save(OUT / "doel.png")


if __name__ == "__main__":
    draw_tiger()
    draw_shapla()
    draw_doel()
    print("IMAGES_GENERATED_OK")
