"""Draws the app icons (a gold bank-vault door with a hand wheel on charcoal, no letters). Needs Pillow.
Run:  python3 tools/make_icons.py   (writes into smith_vault/static)"""
import math, os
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
    c = S / 2
    R = (S - 2 * S * margin) / 2

    def circle(r, fill=None, width=0):
        box = [c - r, c - r, c + r, c + r]
        d.ellipse(box, fill=fill, outline=255 if width else None, width=max(1, int(width)))

    def at(r, deg):
        a = math.radians(deg)
        return c + r * math.cos(a), c + r * math.sin(a)

    circle(R, width=.075 * R)                               # door bezel
    for k in range(12):                                      # bolts around the bezel
        x, y = at(.865 * R, k * 30 + 15)
        d.ellipse([x - .028 * R, y - .028 * R, x + .028 * R, y + .028 * R], fill=255)
    circle(.80 * R, width=.022 * R)                          # inner ring
    for k in range(24):                                      # dial marks
        a = k * 15
        long = k % 2 == 0
        d.line([at(.655 * R, a), at((.735 if long else .70) * R, a)], fill=255, width=max(1, int((.034 if long else .02) * R)))
    circle(.50 * R, width=.04 * R)                           # hand wheel rim
    for k in range(6):                                       # spokes and knobs
        a = k * 60 + 30
        d.line([at(.1 * R, a), at(.56 * R, a)], fill=255, width=int(.058 * R))
        x, y = at(.62 * R, a)
        d.ellipse([x - .06 * R, y - .06 * R, x + .06 * R, y + .06 * R], fill=255)
    circle(.19 * R, fill=255)                                # hub
    circle(.075 * R, fill=0)
    circle(.035 * R, fill=255)
    img.paste(gold_gradient(S), (0, 0), mask)
    return img.resize((size, size), Image.LANCZOS)


for name, size, margin in (("icon-192.png", 192, .08), ("icon-512.png", 512, .08),
                           ("icon-maskable-512.png", 512, .2), ("apple-touch-icon.png", 180, .1)):
    icon(size, margin).save(os.path.join(OUT, name), optimize=True)
    print("wrote", name)
