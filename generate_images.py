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


def draw_ilish() -> None:
    img = Image.new("RGB", (300, 200), (14, 82, 120))
    d = ImageDraw.Draw(img)
    for y, col in [(0, (16, 90, 132)), (118, (22, 112, 158)), (162, (14, 72, 110))]:
        d.rectangle([0, y, 300, 200], fill=col)
    for rx, ry, rw in [(12, 28, 72), (205, 18, 62), (46, 154, 92), (185, 168, 84)]:
        d.arc([rx, ry, rx + rw, ry + 12], 0, 180, fill=(120, 205, 235), width=2)
    # Silver hilsa body
    d.ellipse([66, 62, 232, 146], fill=(212, 224, 230), outline=(18, 48, 70), width=3)
    d.chord([66, 62, 232, 146], 180, 360, fill=(74, 132, 158))
    # Forked tail
    d.polygon([(222, 103), (286, 64), (274, 102), (286, 142), (222, 106)], fill=(196, 212, 222), outline=(18, 48, 70))
    # Dorsal and belly fins
    d.polygon([(128, 70), (152, 36), (178, 70)], fill=(76, 138, 164), outline=(18, 48, 70))
    d.polygon([(118, 140), (150, 174), (184, 140)], fill=(86, 146, 170), outline=(18, 48, 70))
    # Gill and eye
    d.arc([78, 70, 132, 138], 300, 60, fill=(18, 48, 70), width=3)
    d.ellipse([174, 84, 198, 108], fill=(255, 255, 255), outline=(18, 48, 70), width=2)
    d.ellipse([181, 91, 193, 103], fill=(20, 20, 25))
    d.ellipse([184, 92, 189, 97], fill=(255, 255, 255))
    # Scales
    for x in range(96, 210, 22):
        d.arc([x, 84, x + 24, 126], 205, 335, fill=(150, 178, 192), width=1)
    # Shine
    d.line([(92, 88), (150, 80)], fill=(255, 255, 255), width=4)
    img.save(OUT / "ilish.png")


def draw_jackfruit() -> None:
    img = Image.new("RGB", (300, 200), (30, 95, 55))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 150, 300, 200], fill=(66, 120, 62))
    # Branch and leaves
    d.line([(30, 40), (210, 66)], fill=(105, 72, 38), width=12)
    for lx, ly, ang in [(45, 62, 20), (75, 80, -20), (230, 55, 30), (250, 84, -30)]:
        d.ellipse([lx - 26, ly - 10, lx + 26, ly + 10], fill=(48, 150, 66))
    # Big spiky jackfruit
    cx, cy, rx, ry = 150, 118, 66, 62
    for i in range(20):
        a = math.radians(i * 18)
        bx0, by0 = cx + rx * 0.78 * math.cos(a), cy + ry * 0.78 * math.sin(a)
        bx1, by1 = cx + rx * 1.08 * math.cos(a + 0.09), cy + ry * 1.08 * math.sin(a + 0.09)
        bx2, by2 = cx + rx * 0.78 * math.cos(a + 0.18), cy + ry * 0.78 * math.sin(a + 0.18)
        d.polygon([(bx0, by0), (bx1, by1), (bx2, by2)], fill=(150, 170, 40), outline=(80, 110, 25))
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(165, 185, 45), outline=(90, 120, 25), width=3)
    # Spikes on the visible face
    for i in range(18):
        a = math.radians(i * 20)
        x, y = cx + rx * 0.72 * math.cos(a), cy + ry * 0.72 * math.sin(a)
        d.polygon([(x - 5, y + 3), (x, y - 7), (x + 5, y + 3)], fill=(145, 165, 35))
    # Stem and shine
    d.line([(150, 56), (160, 30)], fill=(95, 65, 30), width=7)
    d.arc([110, 78, 185, 150], 200, 280, fill=(205, 215, 90), width=4)
    img.save(OUT / "jackfruit.png")


def draw_mango() -> None:
    img = Image.new("RGB", (300, 200), (140, 208, 250))
    d = ImageDraw.Draw(img)
    d.ellipse([230, 12, 280, 62], fill=(255, 225, 90))
    d.rectangle([0, 160, 300, 200], fill=(66, 160, 75))
    # Trunk and branches
    d.polygon([(142, 170), (158, 170), (154, 92), (146, 92)], fill=(112, 74, 38))
    d.line([(150, 105), (108, 78)], fill=(112, 74, 38), width=8)
    d.line([(150, 100), (196, 72)], fill=(112, 74, 38), width=8)
    # Canopy
    for cx, cy, r in [(112, 62, 46), (150, 48, 54), (196, 64, 44), (132, 84, 42), (176, 86, 40)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(42, 145, 64), outline=(25, 105, 45), width=2)
    # Hanging mangoes
    for mx, my in [(104, 112), (144, 118), (186, 110)]:
        d.ellipse([mx - 16, my - 20, mx + 16, my + 20], fill=(255, 190, 35), outline=(200, 120, 15), width=2)
        d.ellipse([mx - 10, my - 14, mx - 2, my - 5], fill=(255, 225, 110))
        d.line([(mx, my - 20), (mx + 2, my - 30)], fill=(95, 65, 30), width=3)
    img.save(OUT / "mango.png")


def draw_beach() -> None:
    img = Image.new("RGB", (300, 200), (135, 205, 250))
    d = ImageDraw.Draw(img)
    # Sky, sun and clouds
    d.ellipse([228, 14, 278, 64], fill=(255, 228, 95))
    for cx, cy in [(50, 40), (90, 36), (72, 52)]:
        d.ellipse([cx - 24, cy - 10, cx + 24, cy + 10], fill=(255, 255, 255))
    # Sea
    d.rectangle([0, 88, 300, 140], fill=(30, 150, 205))
    d.rectangle([0, 112, 300, 140], fill=(20, 125, 185))
    for y, col in [(120, (130, 220, 245)), (132, (170, 235, 250))]:
        for x in range(0, 300, 34):
            d.arc([x, y, x + 34, y + 14], 0, 180, fill=col, width=2)
    # Long sandy beach
    d.rectangle([0, 140, 300, 200], fill=(245, 215, 145))
    d.polygon([(0, 140), (300, 140), (300, 156), (0, 168)], fill=(238, 200, 125))
    # Palm tree
    d.line([(246, 186), (250, 112)], fill=(120, 80, 40), width=8)
    for ang in (-70, -35, 0, 35, 70):
        a = math.radians(ang - 90)
        d.line([(250, 112), (250 + 46 * math.cos(a), 112 + 24 * math.sin(a))], fill=(45, 155, 70), width=6)
    d.ellipse([238, 100, 262, 118], fill=(55, 170, 80))
    img.save(OUT / "beach.png")


def draw_forest() -> None:
    img = Image.new("RGB", (300, 200), (18, 60, 42))
    d = ImageDraw.Draw(img)
    # Sun rays
    for i in range(6):
        d.line([(150, 0), (40 + i * 44, 110)], fill=(38, 92, 58), width=3)
    # Water
    d.rectangle([0, 140, 300, 200], fill=(22, 82, 82))
    for x in range(0, 300, 40):
        d.arc([x, 154, x + 40, 168], 0, 180, fill=(70, 145, 130), width=2)
    # Mangrove trunks and prop roots
    for bx, top in [(60, 38), (145, 24), (232, 42)]:
        d.line([(bx, top), (bx + 4, 160)], fill=(95, 65, 38), width=10)
        d.line([(bx + 4, 160), (bx - 26, 178)], fill=(95, 65, 38), width=5)
        d.line([(bx + 4, 160), (bx + 32, 178)], fill=(95, 65, 38), width=5)
        d.line([(bx + 4, 150), (bx - 20, 166)], fill=(95, 65, 38), width=4)
        d.line([(bx + 4, 150), (bx + 26, 166)], fill=(95, 65, 38), width=4)
    # Foliage
    for cx, cy, r in [(60, 30, 42), (145, 16, 46), (232, 34, 40), (98, 54, 34), (190, 56, 34)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(32, 125, 62), outline=(18, 88, 45), width=2)
    # A hidden tiger pair of eyes
    for ex in (138, 158):
        d.ellipse([ex - 7, 96, ex + 7, 110], fill=(255, 220, 80))
        d.ellipse([ex - 3, 100, ex + 3, 106], fill=(20, 20, 20))
    img.save(OUT / "forest.png")


def draw_jupiter() -> None:
    img = Image.new("RGB", (300, 200), (8, 10, 30))
    d = ImageDraw.Draw(img)
    for x, y in [(30, 24), (70, 50), (250, 18), (275, 70), (22, 96), (268, 142), (45, 172), (228, 178)]:
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(230, 230, 210))
    planet = Image.new("RGB", (300, 200), (8, 10, 30))
    pd = ImageDraw.Draw(planet)
    bands = [
        (30, 48, (215, 190, 150)), (48, 64, (190, 150, 110)),
        (64, 82, (228, 205, 165)), (82, 98, (176, 130, 92)),
        (98, 116, (222, 190, 145)), (116, 132, (195, 155, 112)),
        (132, 150, (230, 210, 175)), (150, 170, (165, 120, 85)),
    ]
    for y0, y1, col in bands:
        pd.rectangle([0, y0, 300, y1], fill=col)
    mask = Image.new("L", (300, 200), 0)
    ImageDraw.Draw(mask).ellipse([55, 30, 245, 170], fill=255)
    img.paste(planet, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.ellipse([55, 30, 245, 170], outline=(240, 220, 190), width=3)
    # Great Red Spot
    d.ellipse([148, 96, 192, 126], fill=(190, 75, 55), outline=(140, 45, 35), width=2)
    d.arc([146, 92, 194, 122], 200, 340, fill=(235, 140, 110), width=3)
    img.save(OUT / "jupiter.png")


def draw_mars() -> None:
    img = Image.new("RGB", (300, 200), (8, 10, 30))
    d = ImageDraw.Draw(img)
    for x, y in [(28, 30), (74, 16), (248, 36), (272, 90), (36, 168), (222, 174), (160, 24)]:
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(240, 235, 210))
    d.ellipse([60, 28, 240, 172], fill=(200, 85, 55), outline=(120, 45, 30), width=3)
    # Dark regions and craters
    for cx, cy, r in [(105, 75, 24), (190, 120, 18), (135, 135, 14), (210, 65, 12)]:
        d.ellipse([cx - r, cy - r * 0.7, cx + r, cy + r * 0.7], fill=(165, 65, 45))
    for cx, cy, r in [(100, 78, 9), (188, 120, 7), (138, 134, 5)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(135, 50, 38), outline=(220, 130, 100), width=2)
    # Polar cap
    d.chord([105, 24, 195, 64], 180, 360, fill=(240, 235, 225))
    d.line([(92, 70), (135, 60)], fill=(235, 150, 115), width=4)
    img.save(OUT / "mars.png")


def draw_spider() -> None:
    img = Image.new("RGB", (300, 200), (238, 246, 235))
    d = ImageDraw.Draw(img)
    # Corner web
    for ang in (10, 30, 50, 70, 90):
        a = math.radians(ang)
        d.line([(0, 0), (220 * math.cos(a), 220 * math.sin(a))], fill=(150, 160, 160), width=1)
    for r in (40, 75, 110, 145):
        d.arc([-r, -r, r, r], 0, 90, fill=(150, 160, 160), width=1)
    # Legs (8)
    for i, (dx, dy) in enumerate([(-70, -55), (-80, -20), (-78, 18), (-62, 52), (70, -55), (80, -20), (78, 18), (62, 52)]):
        knee_x = 150 + dx * 0.55 + (10 if dx > 0 else -10)
        knee_y = 112 + dy * 0.55 + (-12 if dy < 0 else 12)
        d.line([(150, 112), (knee_x, knee_y), (150 + dx, 112 + dy)], fill=(45, 35, 60), width=5)
    # Body
    d.ellipse([104, 84, 196, 150], fill=(80, 55, 115), outline=(35, 25, 55), width=3)
    d.ellipse([126, 64, 174, 104], fill=(95, 65, 135), outline=(35, 25, 55), width=3)
    # Eyes and smile
    for ex in (138, 148, 158):
        d.ellipse([ex - 5, 78, ex + 5, 88], fill=(255, 255, 255))
        d.ellipse([ex - 2, 81, ex + 2, 85], fill=(20, 20, 25))
    d.arc([138, 88, 162, 100], 10, 170, fill=(255, 255, 255), width=2)
    # Spots
    for cx, cy in [(128, 118), (148, 130), (172, 112)]:
        d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=(130, 95, 170))
    img.save(OUT / "spider.png")


def draw_whale() -> None:
    img = Image.new("RGB", (300, 200), (18, 105, 160))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 300, 80], fill=(80, 180, 225))
    for y in range(80, 200, 22):
        d.rectangle([0, y, 300, y + 22], fill=(16 + (y - 80) // 6, 95 - (y - 80) // 5, 150 - (y - 80) // 4))
    # Whale body
    d.ellipse([45, 68, 245, 158], fill=(40, 105, 170), outline=(15, 55, 100), width=3)
    d.ellipse([65, 112, 228, 162], fill=(210, 235, 245))
    # Tail
    d.polygon([(232, 112), (285, 72), (275, 112), (288, 152), (232, 120)], fill=(40, 105, 170), outline=(15, 55, 100))
    # Fin and eye
    d.polygon([(118, 138), (158, 176), (184, 140)], fill=(55, 125, 190), outline=(15, 55, 100))
    d.ellipse([92, 96, 112, 116], fill=(255, 255, 255), outline=(15, 55, 100), width=2)
    d.ellipse([98, 102, 108, 112], fill=(20, 20, 25))
    # Spout and bubbles
    d.line([(110, 70), (100, 34)], fill=(220, 250, 255), width=4)
    d.line([(110, 70), (122, 32)], fill=(220, 250, 255), width=4)
    for cx, cy, r in [(96, 28, 6), (124, 26, 5), (110, 20, 7)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(235, 252, 255))
    for cx, cy, r in [(230, 50, 4), (250, 62, 3), (212, 40, 3)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(220, 245, 255), width=2)
    img.save(OUT / "whale.png")


def draw_rainbow() -> None:
    img = Image.new("RGB", (300, 200), (150, 212, 250))
    d = ImageDraw.Draw(img)
    d.ellipse([244, 10, 286, 52], fill=(255, 225, 90))
    colors = [(230, 40, 45), (245, 130, 35), (250, 210, 50), (55, 180, 80), (40, 120, 220), (70, 70, 180), (150, 70, 190)]
    for i, col in enumerate(colors):
        pad = i * 11
        d.arc([24 + pad, 42 + pad, 276 - pad, 260 - pad], 180, 360, fill=col, width=11)
    # Clouds at the ends
    for cx in (40, 260):
        for dx, dy, r in [(-24, 0, 20), (0, -8, 24), (24, 0, 18), (0, 8, 20)]:
            d.ellipse([cx + dx - r, 128 + dy - r, cx + dx + r, 128 + dy + r], fill=(255, 255, 255))
    d.rectangle([0, 178, 300, 200], fill=(90, 180, 105))
    img.save(OUT / "rainbow.png")


if __name__ == "__main__":
    draw_tiger()
    draw_shapla()
    draw_doel()
    draw_ilish()
    draw_jackfruit()
    draw_mango()
    draw_beach()
    draw_forest()
    draw_jupiter()
    draw_mars()
    draw_spider()
    draw_whale()
    draw_rainbow()
    print("IMAGES_GENERATED_OK")
