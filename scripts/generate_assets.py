"""Generate CAPRI's icon (PNG + multi-size ICO) and installer splash from code.

Run: python scripts/generate_assets.py  (needs Pillow). Outputs are committed.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "capri" / "assets"
CYAN = (56, 225, 255)
BLUE = (59, 139, 255)
NAVY = (9, 13, 19)


def orb(size: int) -> Image.Image:
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(s * 0.04)
    draw.ellipse((pad, pad, s - pad, s - pad), fill=NAVY + (255,))
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    for i in range(40):
        t = i / 40
        r = int(s * (0.30 - 0.22 * t))
        alpha = int(10 + 110 * t)
        color = tuple(int(BLUE[k] + (CYAN[k] - BLUE[k]) * t) for k in range(3))
        gdraw.ellipse((s / 2 - r, s / 2 - r, s / 2 + r, s / 2 + r), fill=color + (alpha,))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(s * 0.02)))
    draw = ImageDraw.Draw(img)
    ring = int(s * 0.055)
    inset = int(s * 0.13)
    # Open "C" ring: an arc with a gap on the right, the CAPRI mark.
    draw.arc((inset, inset, s - inset, s - inset), start=40, end=320, fill=CYAN + (255,), width=ring)
    for angle in (40, 320):
        rad = math.radians(angle)
        cx = s / 2 + (s / 2 - inset - ring / 2) * math.cos(rad)
        cy = s / 2 + (s / 2 - inset - ring / 2) * math.sin(rad)
        draw.ellipse((cx - ring / 2, cy - ring / 2, cx + ring / 2, cy + ring / 2), fill=CYAN + (255,))
    core = int(s * 0.085)
    draw.ellipse((s / 2 - core, s / 2 - core, s / 2 + core, s / 2 + core), fill=(230, 250, 255, 255))
    return img.resize((size, size), Image.LANCZOS)


def splash() -> Image.Image:
    width, height = 560, 300
    img = Image.new("RGBA", (width, height), NAVY + (255,))
    mark = orb(150)
    img.alpha_composite(mark, (40, (height - 150) // 2))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 64)
        small = ImageFont.truetype("DejaVuSans.ttf", 18)
    except OSError:
        font = small = ImageFont.load_default()
    draw.text((215, 92), "CAPRI", font=font, fill=CYAN + (255,))
    draw.text((218, 172), "Setting things up…", font=small, fill=(135, 150, 170, 255))
    return img


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    big = orb(512)
    big.save(ASSETS / "capri.png")
    orb(256).save(ASSETS / "capri.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128),
                                                 (256, 256)])
    splash().convert("RGB").save(ASSETS / "splash.png")
    print("Wrote", ", ".join(p.name for p in sorted(ASSETS.iterdir())))


if __name__ == "__main__":
    main()
