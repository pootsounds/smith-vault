"""Draws the app icons (a gold SV monogram in a ring on charcoal). Needs Pillow.
Run:  python3 tools/make_icons.py   (writes into smith_vault/static)"""
import os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "smith_vault", "static")
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSerif-Bold.ttf"]
BG, GOLD1, GOLD2 = (20, 19, 24), (243, 215, 122), (154, 115, 32)


def gold_gradient(size):
    g = Image.new("RGB", (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            px[x, y] = tuple(int(GOLD1[i] + (GOLD2[i] - GOLD1[i]) * t) for i in range(3))
    return g


def icon(size, margin):
    S = 4 * size                                    # draw large, shrink for smooth edges
    img = Image.new("RGB", (S, S), BG)
    mask = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(mask)
    m = int(S * margin)
    ring = max(2, S // 60)
    d.ellipse([m, m, S - m, S - m], outline=255, width=ring)
    d.ellipse([m + 3 * ring, m + 3 * ring, S - m - 3 * ring, S - m - 3 * ring], outline=255, width=max(1, ring // 3))
    font = next((ImageFont.truetype(f, int((S - 2 * m) * 0.46)) for f in FONTS if os.path.exists(f)), ImageFont.load_default())
    d.text((S / 2, S / 2), "SV", font=font, fill=255, anchor="mm")
    img.paste(gold_gradient(S), (0, 0), mask)
    return img.resize((size, size), Image.LANCZOS)


for name, size, margin in (("icon-192.png", 192, .08), ("icon-512.png", 512, .08),
                           ("icon-maskable-512.png", 512, .2), ("apple-touch-icon.png", 180, .1)):
    icon(size, margin).save(os.path.join(OUT, name), optimize=True)
    print("wrote", name)
