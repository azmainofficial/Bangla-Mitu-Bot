"""Logo status screens (boot / loading / hardware error). Runs fine without logo.png."""

import logging
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("mitu.boot")
EN_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _drop_white_background(im: Image.Image) -> Image.Image:
    """Make an opaque white-backed logo usable on the black idle screen.

    Keeps coloured pixels and dark/grey text, feathers light anti-aliased edges,
    and leaves a real transparent logo untouched.
    """
    rgb = im.convert("RGB")
    out = Image.new("RGBA", im.size)
    src = rgb.load()
    dst = out.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b = src[x, y]
            mx, mn = max(r, g, b), min(r, g, b)
            sat = mx - mn
            if sat > 28 or mx < 200:
                a = 255
            else:
                a = int(max(0, min(255, (248 - mx) * 255 / 48)))
            dst[x, y] = (r, g, b, a)
    return out


def load_logo(path: Path, max_wh: Tuple[int, int]) -> Optional[Image.Image]:
    """Load transparent PNG and scale it keeping its aspect ratio. Returns None if missing/broken."""
    try:
        if not Path(path).exists():
            log.info("Logo not found at %s -> running without logo", path)
            return None
        im = Image.open(path).convert("RGBA")
        if im.getchannel("A").getextrema() == (255, 255):
            # The owner-supplied file may be a logo flattened onto white.
            im = _drop_white_background(im)
            log.info("Logo %s was opaque -> removed white background", path)
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        im.thumbnail(max_wh, Image.Resampling.LANCZOS)
        return im
    except Exception as e:
        log.warning("Logo load failed (%s) -> running without logo", e)
        return None


def render_status(
    logo: Optional[Image.Image],
    title: str,
    subtitle: str,
    color: Tuple[int, int, int],
    font_bold: str,
    size: Tuple[int, int] = (480, 320),
) -> Image.Image:
    W, H = size
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    y = 22
    if logo is not None:
        img.paste(logo, ((W - logo.width) // 2, y), logo)
        y += logo.height + 12
    else:
        y = 110
    f_title = ImageFont.truetype(font_bold, 26)
    f_sub = ImageFont.truetype(EN_FONT, 15)
    tw = d.textlength(title, font=f_title)
    d.text(((W - tw) / 2, y), title, fill=color, font=f_title)
    y += 42
    sw = d.textlength(subtitle, font=f_sub)
    d.text(((W - sw) / 2, y), subtitle, fill=(90, 100, 115), font=f_sub)
    return img
