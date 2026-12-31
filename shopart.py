"""What the P shop sells, and the drawings for it (Pillow only, no Discord code).

Backgrounds are drawn at 1024x576 (twice as big, then shrunk) and icons at 512x512. Importing this file adds the
backgrounds to profilecard, so a card can use them like the built-in ones.
"""
import io
import math
import random
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

import profilecard as pc

W, H, S = pc.W, pc.H, pc.S

# key: (name, price). Change a price here and it changes everywhere. Never rename a key: it's what people own.
ITEMS = {
    "background": {
        "desert": ("Desert Dusk", 1500), "ocean": ("Deep Ocean", 1500), "sakura": ("Cherry Blossom", 2000),
        "aurora": ("Northern Lights", 2500), "volcano": ("Volcano", 3000), "royal": ("Royal Gold", 5000),
    },
    "icon": {
        "slime": ("Slime", 500), "ghost": ("Ghost", 750), "cat": ("Cat", 1000),
        "panda": ("Panda", 1000), "octopus": ("Octopus", 1250), "robot": ("Robot", 1500),
    },
    "title": {
        "nightowl": ("Night Owl", 300), "luckyone": ("Lucky One", 300), "cardshark": ("Card Shark", 500),
        "sharpshooter": ("Sharpshooter", 500), "mastermind": ("Mastermind", 800), "troublemaker": ("Troublemaker", 800),
        "themenace": ("The Menace", 1500), "unbeatable": ("Unbeatable", 3000), "pochoroyalty": ("Pocho Royalty", 10000),
    },
}
HIDDEN: set[str] = set()         # "icon:ghost": not for sale any more, but people who own it keep it (set by the panel)
CUSTOM_ICONS: dict = {}          # the owner's own icons, key: function that gives the picture
KINDS = {"background": "Backgrounds", "icon": "Icons", "title": "Titles"}


def on_sale(kind: str) -> dict:
    return {key: item for key, item in ITEMS[kind].items() if f"{kind}:{key}" not in HIDDEN}


def find(text: str):
    """("icon", "ghost") from what someone typed ("Ghost", "night owl"), or None."""
    want = "".join(c for c in text.lower() if c.isalnum())
    for kind, items in ITEMS.items():
        for key, (name, _price) in items.items():
            if want and want in (key, "".join(c for c in name.lower() if c.isalnum())):
                return kind, key
    return None


# ---------------- backgrounds
def _blob(img, box, color, blur):
    """A soft shape, drawn small and blurred."""
    m = Image.new("L", (W // 2, H // 2), 0)
    ImageDraw.Draw(m).ellipse([v / 2 for v in box], fill=color[3])
    img.paste(Image.new("RGB", img.size, color[:3]), (0, 0), m.filter(ImageFilter.GaussianBlur(blur / 2)).resize(img.size, Image.BILINEAR))


def _desert():
    img = pc._sky([(0, (52, 32, 92)), (0.4, (190, 78, 110)), (0.68, (255, 150, 92)), (1, (255, 210, 130))])
    pc._stars(img, 21, 90, 190)
    pc._glow(img, 512, 330, 130, (255, 226, 150), 170)
    pc._pen(img).ellipse(pc._box(412, 230, 612, 430), fill=(255, 232, 170))
    for base, amp, color, seed in ((385, 34, (206, 100, 92), 5), (440, 38, (160, 68, 82), 8), (505, 26, (98, 40, 68), 12)):
        pc._hills(img, base, amp, color, seed)
    d = pc._pen(img)
    for x, y, k in ((92, 520, 1.25), (930, 530, 1.05), (740, 556, 0.7), (250, 560, 0.6)):
        c = (52, 22, 48)
        for a in ((-9, -120, 9, 20), (-42, -72, -28, -34), (-42, -46, 0, -34), (28, -92, 42, -50), (0, -62, 42, -50)):
            d.rounded_rectangle(pc._box(x + a[0] * k, y + a[1] * k, x + a[2] * k, y + a[3] * k), 7 * k * S, fill=c)
    return img


def _ocean():
    img = pc._sky([(0, (40, 170, 200)), (0.35, (14, 104, 164)), (1, (6, 22, 64))])
    rays = Image.new("L", (W // 2, H // 2), 0)
    d = ImageDraw.Draw(rays)
    for x, w, a in ((60, 34, 70), (150, 22, 60), (230, 46, 85), (330, 26, 60), (420, 38, 70)):
        d.polygon([(x, -5), (x + w, -5), (x + w * 2.6 - 60, 250), (x - 90, 250)], fill=a)
    fade = Image.linear_gradient("L").resize(rays.size).point(lambda v: 255 - v)
    rays = Image.composite(rays, Image.new("L", rays.size, 0), fade).filter(ImageFilter.GaussianBlur(5))
    img.paste(Image.new("RGB", img.size, (190, 250, 255)), (0, 0), rays.resize(img.size, Image.BILINEAR))
    r, d = random.Random(3), pc._pen(img)
    for _ in range(26):                                             # fish, swimming in two groups
        side = r.random() < 0.5
        x, y, k, c = r.gauss(330 if side else 760, 90), r.gauss(150 if side else 330, 50), r.uniform(5, 9), r.choice([(255, 190, 90), (255, 130, 110), (150, 235, 240)])
        d.ellipse(pc._box(x - k * 1.7, y - k * 0.8, x + k * 1.7, y + k * 0.8), fill=c)
        d.polygon([(v[0] * S, v[1] * S) for v in ((x - k * 1.3, y), (x - k * 2.6, y - k), (x - k * 2.6, y + k))], fill=c)
        d.ellipse(pc._box(x + k * 0.8, y - k * 0.35, x + k * 1.15, y), fill=(20, 30, 50))
    for _ in range(46):
        x, y, q = r.random() * W, r.random() * H, r.uniform(2, 8)
        d.ellipse(pc._box(x - q, y - q, x + q, y + q), outline=(220, 250, 255, 130), width=S)
        d.ellipse(pc._box(x - q * 0.5, y - q * 0.5, x - q * 0.1, y - q * 0.1), fill=(255, 255, 255, 160))
    pc._hills(img, 520, 20, (10, 40, 78), 7)
    d = pc._pen(img)
    for n in range(34):                                             # weed and coral
        x, tall, c = r.random() * W, r.uniform(36, 110), r.choice([(26, 130, 120), (18, 104, 110), (214, 84, 120), (240, 130, 90)])
        pts = [((x + math.sin(k / 3 + n) * 6 * k / 8) * S, (578 - tall * k / 12) * S) for k in range(13)]
        d.line(pts, fill=c, width=7 * S, joint="curve")
        d.ellipse([pts[-1][0] - 7, pts[-1][1] - 7, pts[-1][0] + 7, pts[-1][1] + 7], fill=c)
    pc._hills(img, 558, 9, (6, 26, 56), 9)
    return img


def _sakura():
    img = pc._sky([(0, (142, 190, 238)), (0.55, (246, 206, 230)), (1, (255, 230, 226))])
    d = pc._pen(img)
    d.polygon([(v[0] * S, v[1] * S) for v in ((250, 470), (512, 205), (774, 470))], fill=(136, 146, 200))
    d.polygon([(v[0] * S, v[1] * S) for v in ((432, 286), (512, 205), (592, 286), (566, 304), (540, 284), (512, 308), (484, 282), (458, 304))], fill=(255, 255, 255))
    pc._hills(img, 440, 16, (178, 160, 212), 3)
    pc._hills(img, 486, 16, (206, 140, 186), 6)
    pc._hills(img, 535, 12, (150, 92, 150), 2)
    r, d = random.Random(8), pc._pen(img)
    for flip in (0, 1):
        def at(x, y):
            return ((W - x if flip else x) * S, y * S)
        for pts, w in ((((-10, 600), (30, 400), (24, 200), (90, 60)), 34), (((26, 300), (120, 200), (220, 150)), 16), (((40, 130), (150, 60), (300, 40)), 14)):
            d.line([at(*p) for p in pts], fill=(92, 58, 78), width=w * S, joint="curve")
        for _ in range(230):
            cx, cy, spread = r.choice(((70, 50, 62), (170, 60, 52), (285, 40, 42), (150, 175, 42), (225, 150, 34), (20, 210, 44)))
            x, y, q = r.gauss(cx, spread * 0.7), r.gauss(cy, spread * 0.55), r.uniform(7, 17)
            px, py = at(x, y)
            d.ellipse([px - q * S, py - q * S, px + q * S, py + q * S], fill=r.choice([(255, 184, 212), (255, 204, 224), (246, 158, 196), (255, 226, 238)]))
    for _ in range(70):
        x, y, q, a = r.random() * W, r.random() * H, r.uniform(4, 8), r.random() * 6.28
        dx, dy = math.cos(a) * q, math.sin(a) * q
        d.polygon([(v[0] * S, v[1] * S) for v in ((x + dx, y + dy), (x - dy * 0.5, y + dx * 0.5), (x - dx, y - dy), (x + dy * 0.5, y - dx * 0.5))], fill=r.choice([(255, 176, 208), (255, 214, 230)]))
    return img


def _aurora():
    img = pc._sky([(0, (6, 10, 34)), (0.7, (14, 40, 78)), (1, (30, 74, 104))])
    pc._stars(img, 15, 200, 420)
    glow = Image.new("RGB", (W // 2, H // 2), (0, 0, 0))
    for color, base, amp, phase, tall in (((40, 230, 150), 190, 30, 0.4, 125), ((60, 190, 230), 150, 26, 2.1, 105), ((170, 90, 230), 110, 24, 4.0, 90)):
        layer = Image.new("L", glow.size, 0)
        d = ImageDraw.Draw(layer)
        for x in range(0, W // 2, 2):
            y = base + amp * math.sin(x / 62 + phase) + amp * 0.5 * math.sin(x / 23 + phase * 2)
            h, power = tall * (0.7 + 0.3 * math.sin(x / 14 + phase)), 150 + 60 * math.sin(x / 9 + phase)
            for k in range(8):
                d.line([(x, y - h * (k + 1) / 8), (x, y - h * k / 8)], fill=int(power * (1 - k / 8) ** 1.4), width=2)
        layer = layer.filter(ImageFilter.GaussianBlur(4))
        glow = Image.composite(Image.blend(glow, Image.new("RGB", glow.size, color), 0.85), glow, layer)
    from PIL import ImageChops
    img = ImageChops.screen(img, glow.resize(img.size, Image.BICUBIC))
    d, r = pc._pen(img), random.Random(5)
    for color, base, up, seed in (((26, 48, 86), 440, 120, 2), ((16, 30, 60), 490, 90, 7)):
        q, x, pts = random.Random(seed), -20, [(-20, H)]
        while x < W + 60:
            pts += [(x, base - q.uniform(0, 26)), (x + 55, base - q.uniform(up * 0.5, up))]
            x += 110
        d.polygon([(a * S, b * S) for a, b in pts + [(W + 60, H)]], fill=color)
    for _ in range(60):
        x, y, k = r.random() * W, r.uniform(552, 590), r.uniform(0.6, 1.25)
        for n in range(3):
            top, wide = y - (78 - n * 20) * k, (12 + n * 6) * k
            d.polygon([(x * S, top * S), ((x - wide) * S, (top + 34 * k) * S), ((x + wide) * S, (top + 34 * k) * S)], fill=(8, 18, 36))
    return img


def _volcano():
    img = pc._sky([(0, (22, 10, 26)), (0.5, (84, 22, 34)), (0.8, (176, 54, 32)), (1, (240, 110, 40))])
    pc._glow(img, 512, 210, 170, (255, 120, 40), 190)
    r = random.Random(6)
    for _ in range(22):
        x, y, q = 512 + r.gauss(0, 150), r.uniform(-10, 110), r.uniform(40, 90)
        _blob(img, (x - q * 1.4, y - q * 0.6, x + q * 1.4, y + q * 0.6), (40, 18, 34, 120), 16)
    d = pc._pen(img)

    def poly(*pts, fill):
        d.polygon([(a * S, b * S) for a, b in pts], fill=fill)
    poly((110, 580), (400, 262), (440, 232), (584, 232), (624, 262), (914, 580), fill=(40, 16, 28))
    poly((440, 232), (584, 232), (566, 250), (530, 244), (500, 254), (460, 246), fill=(255, 190, 70))
    for path in (((480, 240), (470, 300), (430, 350), (440, 410), (380, 480), (370, 580)), ((540, 240), (548, 320), (600, 380), (590, 440), (660, 520), (670, 580)), ((512, 240), (516, 330), (500, 420), (530, 500), (520, 580))):
        pts = [(a * S, b * S) for a, b in path]
        for w, c in ((22, (170, 40, 24)), (13, (255, 110, 30)), (5, (255, 214, 100))):
            d.line(pts, fill=c, width=w * S, joint="curve")
    for _ in range(120):
        a, far = r.uniform(-2.7, -0.45), abs(r.gauss(0, 170))
        x, y, q = 512 + math.cos(a) * far * 1.6, 232 + math.sin(a) * far, r.uniform(1.2, 4)
        d.ellipse(pc._box(x - q, y - q, x + q, y + q), fill=r.choice([(255, 200, 90), (255, 140, 50), (255, 90, 40)]))
    pc._hills(img, 530, 26, (24, 10, 20), 4)
    return img


def _royal():
    img = pc._sky([(0, (34, 10, 48)), (0.5, (66, 18, 78)), (1, (28, 8, 42))])
    pc._glow(img, 512, 288, 210, (190, 90, 190), 90)
    d = pc._pen(img)
    for gy in range(-1, 9):                                         # a damask pattern
        for gx in range(-1, 15):
            x, y = gx * 76 + (38 if gy % 2 else 0), gy * 72
            c = (226, 178, 84, 70)
            d.polygon([(a * S, b * S) for a, b in ((x, y - 26), (x + 16, y), (x, y + 26), (x - 16, y))], outline=c, width=2 * S)
            d.ellipse(pc._box(x - 4, y - 4, x + 4, y + 4), fill=c)
            for sx in (-1, 1):
                d.arc(pc._box(x + sx * 22 - 13, y - 13, x + sx * 22 + 13, y + 13), 90 if sx < 0 else -90, 270 if sx < 0 else 90, fill=c, width=2 * S)
    gold, light = (214, 160, 58), (255, 226, 140)
    for inset, w, c in ((9, 5, gold), (17, 2, light)):
        d.rounded_rectangle(pc._box(inset, inset, W - inset, H - inset), 16 * S, outline=c, width=w * S)
    for cx, cy, a, b in ((14, 14, 1, 1), (W - 14, 14, -1, 1), (14, H - 14, 1, -1), (W - 14, H - 14, -1, -1)):
        for far, q in ((0, 13), (30, 8), (54, 5)):
            for x, y in {(cx + a * far, cy), (cx, cy + b * far)}:
                d.polygon([(p * S, k * S) for p, k in ((x, y - q), (x + q, y), (x, y + q), (x - q, y))], fill=light, outline=gold)
    r = random.Random(12)
    for _ in range(90):
        x, y, q = r.random() * W, r.random() * H, r.uniform(1, 3.4)
        d.polygon([(a * S, b * S) for a, b in ((x, y - q * 2.2), (x + q * 0.6, y), (x, y + q * 2.2), (x - q * 0.6, y))], fill=(255, 232, 160, r.randint(110, 230)))
    return img


def _colors(outline, title, panels, name=0xFFFFFF):
    return {"outline": outline, "name": name, "title": title, "text": 0xFFFFFF, "numbers": title, "panels": panels}


pc.EXTRA_BACKGROUNDS.update({
    "desert": ("Desert Dusk", _colors(0xFFC890, 0xFFDC8C, 0x3C1838), 58),
    "ocean": ("Deep Ocean", _colors(0x8CEBFF, 0xA0F5E6, 0x06244A), 55),
    "sakura": ("Cherry Blossom", _colors(0xFFC4DE, 0xFFD9EA, 0x5A2C58), 66),
    "aurora": ("Northern Lights", _colors(0x7DF5C0, 0x9CF5D2, 0x081A34), 55),
    "volcano": ("Volcano", _colors(0xFF9A50, 0xFFC65A, 0x240A14), 60),
    "royal": ("Royal Gold", _colors(0xF0C364, 0xFFDC82, 0x240A34), 58),
})
pc.EXTRA_DRAWINGS.update(desert=_desert, ocean=_ocean, sakura=_sakura, aurora=_aurora, volcano=_volcano, royal=_royal)


# ---------------- icons, on a 100x100 grid
class _Pad:
    def __init__(self, top, bottom):
        self.k = 1024 / 100
        g = Image.linear_gradient("L").resize((1024, 1024))
        self.img = Image.composite(Image.new("RGB", (1024, 1024), bottom), Image.new("RGB", (1024, 1024), top), g)
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self.oval(50, 52, 44, 44, (255, 255, 255, 26))

    def oval(self, x, y, rx, ry, fill):
        self.d.ellipse([v * self.k for v in (x - rx, y - ry, x + rx, y + ry)], fill=fill)

    def poly(self, *pts, fill):
        self.d.polygon([(a * self.k, b * self.k) for a, b in pts], fill=fill)

    def rect(self, x0, y0, x1, y1, r, fill):
        self.d.rounded_rectangle([v * self.k for v in (x0, y0, x1, y1)], r * self.k, fill=fill)

    def line(self, pts, fill, w):
        self.d.line([(a * self.k, b * self.k) for a, b in pts], fill=fill, width=round(w * self.k), joint="curve")
        for x, y in (pts[0], pts[-1]):
            self.oval(x, y, w / 2, w / 2, fill)

    def smile(self, x, y, r, fill, w=2.2, start=20, end=160):
        self.line([(x + math.cos(math.radians(a)) * r, y + math.sin(math.radians(a)) * r) for a in range(start, end + 1, 10)], fill, w)

    def eyes(self, xs, y, rx, ry, dark=(34, 28, 48)):
        for x in xs:
            self.oval(x, y, rx, ry, dark)
            self.oval(x + rx * 0.3, y - ry * 0.4, rx * 0.36, rx * 0.36, (255, 255, 255))


def _slime(p):
    p.oval(50, 84, 38, 6, (0, 0, 0, 60))
    edge, body = (30, 130, 84), (92, 226, 140)
    for grow, c in ((2.4, edge), (0, body)):
        p.oval(50, 62, 34 + grow, 26 + grow, c)
        p.rect(16 - grow, 60, 84 + grow, 84 + grow, 12, c)
        p.poly((50, 16 - grow * 2), (70 + grow, 48), (30 - grow, 48), fill=c)
        p.oval(50, 22, 5 + grow, 7 + grow, c)
    p.oval(34, 50, 6, 9, (255, 255, 255, 120))
    p.oval(30, 66, 3, 4, (255, 255, 255, 100))
    p.eyes((39, 61), 62, 4.6, 6.4)
    p.oval(31, 71, 4.5, 2.8, (255, 140, 160, 170)), p.oval(69, 71, 4.5, 2.8, (255, 140, 160, 170))
    p.smile(50, 67, 6, (30, 70, 60))


def _ghost(p):
    p.oval(50, 90, 26, 4, (0, 0, 0, 70))
    for grow, c in ((2.4, (120, 112, 190)), (0, (246, 246, 255))):
        p.oval(50, 44, 28 + grow, 30 + grow, c)
        p.poly((22 - grow, 44), (78 + grow, 44), (78 + grow, 78), (22 - grow, 78), fill=c)
        for n in range(4):
            p.oval(29 + n * 14, 78, 7 + grow, 7 + grow, c)
        p.oval(17, 58, 7 + grow, 5 + grow, c), p.oval(83, 58, 7 + grow, 5 + grow, c)
    p.oval(36, 28, 5, 8, (255, 255, 255))
    p.eyes((40, 60), 44, 5, 7)
    p.oval(32, 55, 5, 3, (255, 160, 190, 180)), p.oval(68, 55, 5, 3, (255, 160, 190, 180))
    p.oval(50, 58, 4.4, 5.6, (60, 44, 84)), p.oval(50, 61, 2.8, 2.4, (255, 120, 140))


def _cat(p):
    dark, fur, inner = (120, 62, 24), (255, 170, 84), (255, 196, 196)
    for grow, c in ((2.4, dark), (0, fur)):
        p.poly((17 - grow, 12 - grow * 2), (46 + grow, 34), (18 - grow, 56), fill=c)
        p.poly((83 + grow, 12 - grow * 2), (54 - grow, 34), (82 + grow, 56), fill=c)
        p.oval(50, 56, 36 + grow, 31 + grow, c)
    p.poly((23, 22), (38, 34), (24, 44), fill=inner), p.poly((77, 22), (62, 34), (76, 44), fill=inner)
    for x0, x1, y in ((44, 45, 38), (50, 50, 40), (56, 55, 38)):
        p.line([(x0, 27), (x1, y)], (214, 112, 44), 3)
    p.oval(50, 70, 17, 12, (255, 240, 224))
    p.eyes((35, 65), 54, 5.4, 7)
    p.poly((46, 62), (54, 62), (50, 67), fill=(240, 100, 120))
    p.smile(45.5, 68, 4.5, dark, 1.8), p.smile(54.5, 68, 4.5, dark, 1.8)
    for s in (-1, 1):
        for y0, y1 in ((66, 62), (71, 72)):
            p.line([(50 + s * 22, y0 + 1), (50 + s * 41, y1)], (255, 250, 240), 1.3)


def _panda(p):
    ink, white = (38, 36, 52), (252, 252, 255)
    for x in (22, 78):
        p.oval(x, 26, 14, 14, ink), p.oval(x, 27, 7, 7, (80, 76, 100))
    p.oval(50, 56, 39.5, 34.5, (150, 156, 180)), p.oval(50, 55.5, 37.5, 32.5, white)
    for s in (-1, 1):
        p.oval(50 + s * 16.5, 52, 10, 11, ink), p.oval(50 + s * 19, 57, 8, 8, ink)
        p.oval(50 + s * 15.5, 52, 4.4, 5, (255, 255, 255)), p.oval(50 + s * 15, 52.5, 3, 3.6, (24, 20, 34)), p.oval(50 + s * 15 + 1, 51, 1.2, 1.2, (255, 255, 255))
        p.oval(50 + s * 27, 69, 5, 3, (255, 150, 170, 170))
    p.oval(50, 65, 5, 3.6, ink)
    p.smile(46, 69, 4, ink, 1.8), p.smile(54, 69, 4, ink, 1.8)


def _octopus(p):
    dark, body, light = (120, 26, 78), (246, 96, 140), (255, 176, 200)
    for grow, c in ((2.2, dark), (0, body)):
        for x, bend in ((20, -9), (33, -5), (45, -1), (57, 2), (69, 6), (81, 10)):
            p.line([(50 + (x - 50) * 0.55, 62), (x, 74), (x + bend * 0.4, 84), (x + bend, 88)], c, 10 + grow * 2)
        p.oval(50, 42, 32 + grow, 31 + grow, c)
    for x, y in ((20, 80), (33, 82), (45, 82), (57.5, 82), (70, 82), (83, 80)):
        p.oval(x, y, 2.2, 2.2, light)
    p.oval(36, 24, 7, 5, (255, 255, 255, 110)), p.oval(66, 20, 3, 2.4, dark + (120,)), p.oval(73, 28, 2.2, 2, dark + (120,))
    for x in (38, 62):
        p.oval(x, 46, 8.6, 9.6, (255, 255, 255))
    p.eyes((39.5, 60.5), 47, 5, 6.4)
    p.smile(50, 57, 5, dark, 2)


def _robot(p):
    dark, steel, light = (46, 58, 88), (168, 188, 214), (216, 230, 246)
    p.line([(50, 24), (50, 12)], dark, 3.4), p.oval(50, 10, 5.6, 5.6, dark), p.oval(50, 10, 3.8, 3.8, (255, 92, 92))
    for x in (12, 88):
        p.rect(x - 6, 44, x + 6, 66, 4, dark), p.rect(x - 3.6, 46.4, x + 3.6, 63.6, 2.6, (255, 178, 70))
    p.rect(15, 22, 85, 86, 15, dark), p.rect(17.6, 24.6, 82.4, 83.4, 12.6, steel), p.rect(17.6, 24.6, 82.4, 50, 12.6, light), p.rect(17.6, 40, 82.4, 56, 0, light)
    p.rect(24, 34, 76, 60, 9, dark)
    for x in (38, 62):
        p.oval(x, 47, 7.6, 7.6, (24, 160, 190)), p.oval(x, 47, 5.6, 5.6, (110, 245, 255)), p.oval(x + 1.8, 45, 1.8, 1.8, (255, 255, 255))
    p.rect(32, 67, 68, 77, 4, dark)
    for n in range(5):
        p.rect(34.5 + n * 6.5, 69, 39 + n * 6.5, 75, 1, (110, 245, 255) if n % 2 == 0 else (255, 178, 70))
    for x in (23.5, 76.5):
        p.oval(x, 78, 1.8, 1.8, dark)


_ICONS = {"slime": (_slime, (44, 92, 160), (20, 44, 98)), "ghost": (_ghost, (92, 78, 176), (40, 30, 92)), "cat": (_cat, (92, 200, 206), (36, 116, 150)),
          "panda": (_panda, (150, 214, 120), (62, 140, 84)), "octopus": (_octopus, (70, 176, 230), (24, 84, 160)), "robot": (_robot, (255, 172, 92), (206, 84, 70))}


def icon(key: str):
    """The picture of an icon, or None if one of the owner's is missing."""
    if key not in CUSTOM_ICONS:
        return _drawn_icon(key)
    try:
        return CUSTOM_ICONS[key]()
    except pc.PictureError:
        return None


@lru_cache(maxsize=8)
def _drawn_icon(key: str) -> bytes:
    draw, top, bottom = _ICONS[key]
    p = _Pad(top, bottom)
    draw(p)
    out = io.BytesIO()
    p.img.resize((pc.ICON, pc.ICON), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


@lru_cache(maxsize=2)
def sheet(kind: str) -> bytes:
    """One picture with everything of a kind ("background" or "icon"), with names and prices. Drawn once."""
    tw, th = (300, 169) if kind == "background" else (220, 220)
    gap, foot = 20, 58
    items = list(on_sale(kind).items())
    rows = max(1, math.ceil(len(items) / 3))
    img = Image.new("RGB", ((gap + 3 * (tw + gap)) * S, (gap + rows * (th + foot + gap)) * S), (24, 24, 36))
    d = ImageDraw.Draw(img, "RGBA")
    for n, (key, (name, price)) in enumerate(items):
        x, y = gap + n % 3 * (tw + gap), gap + n // 3 * (th + foot + gap)
        d.rounded_rectangle(pc._box(x - 4, y - 4, x + tw + 4, y + th + foot), 16 * S, fill=(42, 42, 62))
        try:
            pic = Image.open(io.BytesIO(pc._builtin(key) if kind == "background" else icon(key))).convert("RGBA")
        except Exception:               # one of the owner's pictures is missing
            pic = Image.new("RGBA", (tw, th), (70, 70, 96))
        pic = pic.resize((tw * S, th * S), Image.LANCZOS)
        flat = Image.new("RGB", pic.size, (70, 70, 96))
        flat.paste(pic, (0, 0), pic)
        pic = flat
        img.paste(pic, (x * S, y * S), pc._round_mask(pic.size, 13))
        pc._text(d, x + 8, y + th + 17, name, 17, (255, 255, 255), shadow=False)
        d.ellipse(pc._box(x + 8, y + th + 31, x + 26, y + th + 49), fill=(255, 200, 60), outline=(190, 130, 20), width=2 * S)
        pc._text(d, x + 17, y + th + 40, "P", 11, (130, 84, 8), align="mid", shadow=False)
        pc._text(d, x + 32, y + th + 40, f"{price:,}", 16, (255, 216, 107), shadow=False)
    out = io.BytesIO()
    img.resize((img.width // S, img.height // S), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()
