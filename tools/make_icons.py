"""Draws the app icons (a gold bank-vault door with a hand wheel on charcoal, no letters). Needs Pillow.
Run:  python3 tools/make_icons.py   (writes PNG, SVG and ICO into smith_vault/static, and a copy of
every format plus a 1024 px PNG into branding/)"""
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
        a = k * 15 + 7.5                                      # between the spokes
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


def svg(margin=.08, size=512):
    """The same drawing as vector shapes (one gold gradient), for sharp use at any size."""
    c = size / 2
    R = (size - 2 * size * margin) / 2
    pt = lambda r, a: (c + r * math.cos(math.radians(a)), c + r * math.sin(math.radians(a)))
    f = lambda v: ("%.2f" % v).rstrip("0").rstrip(".")
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">' % ((size,) * 4),
         '<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="%d" y2="%d"><stop offset="0" stop-color="#f3d77a"/>' % (size, size) +
         '<stop offset="1" stop-color="#9a7320"/></linearGradient></defs>',
         '<rect width="%d" height="%d" fill="#141318"/>' % (size, size), '<g fill="none" stroke="url(#g)">',
         '<circle cx="%s" cy="%s" r="%s" stroke-width="%s"/>' % (f(c), f(c), f(R - .0375 * R), f(.075 * R)),
         '<circle cx="%s" cy="%s" r="%s" stroke-width="%s"/>' % (f(c), f(c), f(.80 * R), f(.022 * R)),
         '<circle cx="%s" cy="%s" r="%s" stroke-width="%s"/>' % (f(c), f(c), f(.50 * R), f(.04 * R))]
    for k in range(24):
        long = k % 2 == 0
        (x1, y1), (x2, y2) = pt(.655 * R, k * 15 + 7.5), pt((.735 if long else .70) * R, k * 15 + 7.5)
        o.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke-width="%s"/>' % (f(x1), f(y1), f(x2), f(y2), f((.034 if long else .02) * R)))
    for k in range(6):
        (x1, y1), (x2, y2) = pt(.1 * R, k * 60 + 30), pt(.56 * R, k * 60 + 30)
        o.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke-width="%s"/>' % (f(x1), f(y1), f(x2), f(y2), f(.058 * R)))
    o.append('</g><g fill="url(#g)">')
    for k in range(12):
        x, y = pt(.865 * R, k * 30 + 15)
        o.append('<circle cx="%s" cy="%s" r="%s"/>' % (f(x), f(y), f(.028 * R)))
    for k in range(6):
        x, y = pt(.62 * R, k * 60 + 30)
        o.append('<circle cx="%s" cy="%s" r="%s"/>' % (f(x), f(y), f(.06 * R)))
    o.append('<circle cx="%s" cy="%s" r="%s"/>' % (f(c), f(c), f(.19 * R)))
    o.append('<circle cx="%s" cy="%s" r="%s" fill="#141318"/>' % (f(c), f(c), f(.075 * R)))
    o.append('<circle cx="%s" cy="%s" r="%s"/></g></svg>' % (f(c), f(c), f(.035 * R)))
    return "\n".join(o) + "\n"


for name, size, margin in (("icon-192.png", 192, .08), ("icon-512.png", 512, .08),
                           ("icon-maskable-512.png", 512, .2), ("apple-touch-icon.png", 180, .1)):
    icon(size, margin).save(os.path.join(OUT, name), optimize=True)
    print("wrote", name)

BRAND = os.path.join(os.path.dirname(OUT).rsplit("smith_vault", 1)[0], "branding")
os.makedirs(BRAND, exist_ok=True)
for folder in (OUT, BRAND):
    with open(os.path.join(folder, "icon.svg"), "w") as f:
        f.write(svg())
    icon(256, .08).save(os.path.join(folder, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
icon(1024, .08).save(os.path.join(BRAND, "icon-1024.png"), optimize=True)
icon(512, .08).save(os.path.join(BRAND, "icon-512.png"), optimize=True)
print("wrote icon.svg and favicon.ico (static and branding/), branding/icon-1024.png")
