"""The `P profile` picture, drawn with Pillow only (no Discord code).

`render(card, look)` returns PNG bytes.
    card = {"name", "title", "badges": [kind, ...], "stats": [{"game", "value", "detail", "accent"}, ... up to 8, four per side]}
    look = {"background": a built-in key or picture bytes, "icon": picture bytes or None, "own_icon": bool,
            "colors": {part: 0xRRGGBB}, "opacity": 0-100, "box": bool}
`prepare_background` and `prepare_icon` turn an uploaded file into the small picture that is kept.
"""
import io
import math
import random
import unicodedata
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

import profile_fonts as pf

W, H = 1024, 576
S = 2                           # drawn twice as big, then shrunk, for smooth edges
ICON = 512
PARTS = ("outline", "name", "title", "text", "numbers", "panels")
BACKGROUNDS = {                 # key: (label, default colours, panel strength)
    "midnight": ("Midnight", {"outline": 0x8FA2FF, "name": 0xFFFFFF, "title": 0xFFCF50, "text": 0xFFFFFF, "numbers": 0xFFCF50, "panels": 0x10142A}, 55),
    "meadow": ("Moonlit Meadow", {"outline": 0xE2BAFF, "name": 0xFFFFFF, "title": 0xFFD68C, "text": 0xFFFFFF, "numbers": 0xFFD68C, "panels": 0x28184E}, 50),
    "neon": ("Neon City", {"outline": 0x5CE8FF, "name": 0xFFFFFF, "title": 0xFF82D6, "text": 0xFFFFFF, "numbers": 0xFF82D6, "panels": 0x0C0822}, 60),
}
CUSTOM_COLORS = {"outline": 0xFFFFFF, "name": 0xFFFFFF, "title": 0xFFD86B, "text": 0xFFFFFF, "numbers": 0xFFD86B, "panels": 0x101018}
CUSTOM_OPACITY = 55
BADGES = {                      # kind: (what it's for, colour, drawing)
    "tester": ("Pocho tester", (64, 190, 150), "check"),
    "legend": ("200 wins", (240, 180, 50), "crown"),
    "winner": ("25 wins", (120, 110, 240), "star"),
    "grandmaster": ("25 chess wins", (90, 150, 240), "tower"),
    "godfather": ("10 Mafia wins", (200, 60, 90), "hat"),
    "minesweeper": ("25 Minesweeper wins", (150, 150, 170), "bomb"),
    "solver": ("25 puzzles solved", (60, 190, 210), "diamond"),
    "streak": ("7-day puzzle streak", (240, 100, 70), "flame"),
}
MAX_PIXELS = 9_000_000          # bigger than this eats too much memory (JPEGs are shrunk while loading, so they may be larger)
MAX_JPEG_PIXELS = 60_000_000


class PictureError(Exception):
    """A refusal with a message that is safe to show to people."""


# ---------------- uploads
def _open(data: bytes, size: tuple[int, int]) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(data))
        pixels = img.size[0] * img.size[1]
        if pixels > (MAX_JPEG_PIXELS if img.format == "JPEG" else MAX_PIXELS):
            raise PictureError("That picture is too large. Try one under 3000 by 3000 pixels.")
        if min(img.size) < 32:
            raise PictureError("That picture is too small.")
        if img.format == "JPEG":
            img.draft("RGB", (size[0] * 2, size[1] * 2))
        img = ImageOps.exif_transpose(img)
        return img.convert("RGBA" if "A" in img.getbands() or "transparency" in img.info else "RGB")
    except PictureError:
        raise
    except Exception:       # Pillow raises many different errors for broken files
        raise PictureError("I can't read that file. Send a PNG, JPG, WEBP or GIF picture.") from None


def prepare_background(data: bytes) -> bytes:
    """Any picture -> a 1024x576 JPEG, cropped around the middle."""
    img = ImageOps.fit(_open(data, (W, H)), (W, H), Image.LANCZOS)
    if img.mode == "RGBA":
        flat = Image.new("RGB", img.size, (16, 18, 30))
        flat.paste(img, (0, 0), img)
        img = flat
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def prepare_icon(data: bytes) -> bytes:
    """Any picture -> a 512x512 square, cropped around the middle. See-through parts are kept."""
    img = ImageOps.fit(_open(data, (ICON, ICON)), (ICON, ICON), Image.LANCZOS)
    out = io.BytesIO()
    if img.mode == "RGBA" and img.getchannel("A").getextrema()[0] < 250:
        img.save(out, "PNG")
    else:
        img.convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


# ---------------- small drawing helpers (all take normal pixels; S is applied here)
def rgb(n: int) -> tuple[int, int, int]:
    return (n >> 16 & 255, n >> 8 & 255, n & 255)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _box(*v):
    return [round(x * S) for x in v]


def _pen(img):
    return ImageDraw.Draw(img, "RGBA")      # see-through colours blend straight onto the picture


def _glow(img, x, y, r, color, strength):
    """A soft light, blurred small and pasted only where it reaches."""
    q, reach = 4, int(r * 1.9)
    size = 2 * reach * S // q
    m = Image.new("L", (size, size), 0)
    c, k = size / 2, r * S / q
    ImageDraw.Draw(m).ellipse([c - k, c - k, c + k, c + k], fill=strength)
    m = m.filter(ImageFilter.GaussianBlur(k * 0.42)).resize((size * q, size * q), Image.BILINEAR)
    img.paste(Image.new("RGB", m.size, color), (round((x - reach) * S), round((y - reach) * S)), m)


# ---------------- built-in backgrounds
def _sky(stops):
    g = Image.new("RGB", (1, H * S))
    for y in range(H * S):
        t = y / (H * S - 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                g.putpixel((0, y), _mix(c0, c1, (t - t0) / (t1 - t0)))
                break
    return g.resize((W * S, H * S))


def _stars(img, seed, n, bottom):
    r, d = random.Random(seed), _pen(img)
    for _ in range(n):
        x, y, z = r.random() * W, r.random() * bottom, r.choice([0.8, 1, 1.6])
        d.ellipse(_box(x - z, y - z, x + z, y + z), fill=(255, 255, 255, r.randint(90, 230)))


def _hills(img, base, amp, color, seed):
    r = random.Random(seed)
    a, b, c = (r.random() * 6.28 for _ in range(3))
    pts = [(x * S, (base + amp * (math.sin(x / 170 + a) * 0.6 + math.sin(x / 75 + b) * 0.3 + math.sin(x / 310 + c) * 0.6)) * S) for x in range(0, W + 9, 8)]
    _pen(img).polygon(pts + [(W * S, H * S), (0, H * S)], fill=color)


def _midnight():
    img = _sky([(0, (14, 18, 46)), (0.6, (34, 38, 92)), (1, (66, 56, 128))])
    _glow(img, 512, 300, 190, (110, 120, 240), 70)
    _stars(img, 11, 170, H)
    return img


def _meadow():
    img = _sky([(0, (38, 30, 92)), (0.45, (116, 72, 158)), (0.75, (238, 142, 150)), (1, (255, 196, 140))])
    _stars(img, 4, 120, 260)
    _glow(img, 905, 120, 95, (255, 232, 190), 130)
    _pen(img).ellipse(_box(865, 80, 945, 160), fill=(255, 244, 214))
    _hills(img, 400, 34, (122, 76, 150), 1)
    _hills(img, 455, 28, (84, 54, 124), 2)
    _hills(img, 515, 20, (48, 36, 88), 3)
    r, d = random.Random(4), _pen(img)
    for _ in range(60):
        x, y, stem, q = r.random() * W, r.uniform(505, 574), r.uniform(14, 34), r.uniform(4, 7)
        color = r.choice([(255, 170, 200), (255, 214, 130), (190, 170, 255), (160, 235, 220)])
        d.line(_box(x, y + stem, x, y), fill=(70, 120, 110), width=5)
        for k in range(5):
            cx, cy = x + math.cos(k * 1.2566) * q, y + math.sin(k * 1.2566) * q
            d.ellipse(_box(cx - q * 0.7, cy - q * 0.7, cx + q * 0.7, cy + q * 0.7), fill=color)
        d.ellipse(_box(x - q * 0.5, y - q * 0.5, x + q * 0.5, y + q * 0.5), fill=(255, 240, 180))
    return img


def _neon():
    img = _sky([(0, (8, 8, 28)), (0.55, (40, 14, 78)), (0.8, (150, 30, 120)), (1, (255, 96, 120))])
    _glow(img, 512, 470, 200, (255, 80, 150), 130)
    r, d = random.Random(9), _pen(img)
    for color, top, lit in (((44, 22, 84), 250, 0.15), ((22, 14, 50), 330, 0.24)):
        x = -10
        while x < W:
            w, y = r.randint(42, 86), top + r.randint(0, 120)
            d.rectangle(_box(x, y, x + w, H), fill=color)
            for yy in range(y + 10, H - 6, 15):
                for xx in range(x + 7, x + w - 8, 13):
                    if r.random() < lit:
                        d.rectangle(_box(xx, yy, xx + 6, yy + 7), fill=r.choice([(255, 220, 130, 215), (120, 230, 255, 215), (255, 120, 210, 215)]))
            x += w + r.randint(2, 8)
    return img


@lru_cache(maxsize=len(BACKGROUNDS))
def _builtin(key: str) -> bytes:
    """Drawn once, then kept as a small PNG."""
    out = io.BytesIO()
    {"midnight": _midnight, "meadow": _meadow, "neon": _neon}[key]().resize((W, H), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


# ---------------- text
def readable(text: str) -> str:
    """Fancy letters become plain ones; anything the fonts can't draw (emoji, some scripts) is left out."""
    keep = []
    for ch in unicodedata.normalize("NFC", text or ""):
        if pf.has("bold", ch) or pf.has("symbols", ch):
            keep.append(ch)
            continue
        keep += [c for c in unicodedata.normalize("NFKD", ch) if pf.has("bold", c) or pf.has("symbols", c)]
    return " ".join("".join(keep).split())


def _runs(text, weight, size):
    """[(font, piece)]: each piece in a font that has its letters."""
    out = []
    for ch in text:
        name = weight if pf.has("bold", ch) else "symbols"
        if out and out[-1][0] == name:
            out[-1][1] += ch
        else:
            out.append([name, ch])
    return [(pf.font(n, round(size * S)), piece) for n, piece in out]


def _width(text, weight, size) -> float:
    return sum(f.getlength(p) for f, p in _runs(text, weight, size)) / S


def _fit(text, weight, size, room, smallest):
    """(text, size) that fits in `room`: smaller letters first, then an ellipsis."""
    while size > smallest and _width(text, weight, size) > room:
        size -= 1
    if _width(text, weight, size) > room:
        while text and _width(text + "…", weight, size) > room:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, size


def _text(d, x, y, text, size, color, weight="bold", align="left", shadow=True, stroke=0):
    """Text around the line y. align: left, right or mid."""
    runs = _runs(text, weight, size)
    x0 = x * S - {"left": 0, "right": 1, "mid": 0.5}[align] * sum(f.getlength(p) for f, p in runs)
    y0 = y * S + size * S * 0.35            # the baseline, so pieces in different fonts line up
    for dx, dy, fill in (((S, 1.6 * S, (0, 0, 0, 110)), (0, 0, color)) if shadow else ((0, 0, color),)):
        cx = x0
        for f, piece in runs:
            d.text((cx + dx, y0 + dy), piece, font=f, fill=fill, anchor="ls", stroke_width=stroke)
            cx += f.getlength(piece)


# ---------------- parts of the card
def _badge(d, cx, cy, r, kind, outline):
    if kind not in BADGES:
        d.ellipse(_box(cx - r, cy - r, cx + r, cy + r), fill=(0, 0, 0, 60), outline=outline + (120,), width=2 * S)
        return
    _about, color, shape = BADGES[kind]
    d.polygon([((cx + math.cos(a * math.pi / 12) * r * (1 if a % 2 else 0.88)) * S, (cy + math.sin(a * math.pi / 12) * r * (1 if a % 2 else 0.88)) * S) for a in range(24)], fill=color)
    q = r * 0.68
    dark, white = _mix(color, (0, 0, 0), 0.35), (255, 255, 255)
    d.ellipse(_box(cx - q, cy - q, cx + q, cy + q), fill=dark)

    def poly(*pts, fill=white):
        d.polygon([((cx + x * q) * S, (cy + y * q) * S) for x, y in pts], fill=fill)

    def disc(x, y, rad, fill=white):
        d.ellipse(_box(cx + (x - rad) * q, cy + (y - rad) * q, cx + (x + rad) * q, cy + (y + rad) * q), fill=fill)
    if shape == "star":
        poly(*[(math.sin(i * math.pi / 5) * (0.8 if i % 2 == 0 else 0.34), -math.cos(i * math.pi / 5) * (0.8 if i % 2 == 0 else 0.34)) for i in range(10)])
    elif shape == "crown":
        poly((-0.6, 0.4), (-0.68, -0.3), (-0.28, 0.02), (0, -0.5), (0.28, 0.02), (0.68, -0.3), (0.6, 0.4))
    elif shape == "flame":
        poly((0.05, -0.8), (0.32, -0.3), (0.5, 0.1), (0.42, 0.5), (0, 0.72), (-0.42, 0.5), (-0.5, 0.1), (-0.3, -0.2), (-0.14, -0.08))
        poly((0.02, 0.0), (0.2, 0.32), (0, 0.58), (-0.2, 0.32), fill=dark)
    elif shape == "check":
        d.line([((cx + x * q) * S, (cy + y * q) * S) for x, y in ((-0.45, 0.02), (-0.12, 0.38), (0.48, -0.36))], fill=white, width=round(q * 0.26 * S), joint="curve")
    elif shape == "tower":
        poly((-0.5, 0.6), (-0.36, 0.3), (-0.3, -0.12), (-0.5, -0.24), (-0.5, -0.62), (-0.28, -0.62), (-0.28, -0.44), (-0.11, -0.44), (-0.11, -0.62),
             (0.11, -0.62), (0.11, -0.44), (0.28, -0.44), (0.28, -0.62), (0.5, -0.62), (0.5, -0.24), (0.3, -0.12), (0.36, 0.3), (0.5, 0.6))
    elif shape == "hat":
        poly((-0.42, 0.14), (-0.36, -0.5), (0, -0.38), (0.36, -0.5), (0.42, 0.14))
        d.ellipse(_box(cx - 0.8 * q, cy + 0.1 * q, cx + 0.8 * q, cy + 0.46 * q), fill=white)
        d.rectangle(_box(cx - 0.4 * q, cy - 0.04 * q, cx + 0.4 * q, cy + 0.12 * q), fill=dark)
    elif shape == "bomb":
        disc(-0.08, 0.14, 0.5)
        d.line([((cx + x * q) * S, (cy + y * q) * S) for x, y in ((0.24, -0.24), (0.42, -0.46), (0.62, -0.5))], fill=white, width=round(q * 0.16 * S))
        disc(-0.26, -0.02, 0.1, dark)
    elif shape == "diamond":
        poly((0, 0.66), (-0.66, -0.12), (-0.36, -0.5), (0.36, -0.5), (0.66, -0.12))
        d.line([((cx + x * q) * S, (cy + y * q) * S) for x, y in ((-0.6, -0.12), (0.6, -0.12))], fill=dark, width=S)


def _round_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius * S, fill=255)
    return m


def _panel(img, soft, box, colors, opacity, radius=18, label=None):
    """A frosted panel: the blurred background, tinted, with an outline."""
    b = _box(*box)
    piece = Image.blend(soft.crop([v // (2 * S) for v in b]).resize((b[2] - b[0], b[3] - b[1]), Image.BILINEAR),
                        Image.new("RGB", (b[2] - b[0], b[3] - b[1]), rgb(colors["panels"])), opacity / 100)
    img.paste(piece, b[:2], _round_mask(piece.size, radius))
    d, line = _pen(img), rgb(colors["outline"])
    d.rounded_rectangle(b, radius * S, outline=line, width=2 * S)
    if label:
        w, x, y = _width(label, "bold", 15), box[0] + 16, box[1] - 13
        d.rounded_rectangle(_box(x, y, x + w + 24, y + 26), 13 * S, fill=line)
        light = line[0] * 0.299 + line[1] * 0.587 + line[2] * 0.114 > 130
        _text(d, x + 12, y + 13, label, 15, (24, 18, 44) if light else (255, 255, 255), shadow=False)


def _letter_shadow(img, text, x, y, size, color):
    """Darkness in the shape of the letters, for a name that isn't in a box."""
    w, h = round((_width(text, "bold", size) + 60) * S), round((size + 50) * S)
    m = Image.new("L", (w, h), 0)
    _text(ImageDraw.Draw(m), w / 2 / S, h / 2 / S, text, size, 255, align="mid", shadow=False, stroke=5 * S)
    m = m.filter(ImageFilter.GaussianBlur(4 * S)).point(lambda v: min(225, int(v * 1.5)))
    img.paste(Image.new("RGB", (w, h), _mix(color, (0, 0, 0), 0.35)), (round(x * S - w / 2), round(y * S - h / 2)), m)


def _picture(img, card, look, colors):
    """The square in the middle: an uploaded icon, the Discord avatar, or the first letter of the name."""
    x0, y0, side = 350, 106, 324
    size, line = side * S, rgb(colors["outline"])
    tile = img.crop(_box(x0, y0, x0 + side, y0 + side))
    pic = None
    if look.get("icon"):
        try:
            pic = Image.open(io.BytesIO(look["icon"]))
            pic = pic.convert("RGBA" if "A" in pic.getbands() or "transparency" in pic.info else "RGB")
        except Exception:
            pic = None
    if pic is None or pic.mode == "RGBA":       # something nice behind a see-through picture
        r = size // 2
        m = Image.new("L", (size // 8, size // 8), 0)
        ImageDraw.Draw(m).ellipse([0, 0, size // 8 - 1, size // 8 - 1], fill=200)
        tile.paste(Image.new("RGB", tile.size, _mix(line, rgb(colors["panels"]), 0.45)), (0, 0), m.filter(ImageFilter.GaussianBlur(r // 28)).resize(tile.size, Image.BILINEAR))
    if pic is not None:
        pic = ImageOps.fit(pic, (size, size), Image.BICUBIC)
        tile.paste(pic, (0, 0), pic if pic.mode == "RGBA" else None)
    else:
        _text(_pen(tile), side / 2, side / 2, (card["name"][:1] or "P").upper(), 170, (255, 255, 255), align="mid")
    img.paste(tile, tuple(_box(x0, y0)), _round_mask((size, size), 26))
    _pen(img).rounded_rectangle(_box(x0, y0, x0 + side, y0 + side), 26 * S, outline=line, width=4 * S)


def colors_of(look: dict) -> tuple[dict, int]:
    """(every colour, panel strength): the background's own, with the player's choices on top."""
    base = BACKGROUNDS.get(look.get("background")) if isinstance(look.get("background"), str) else None
    colors, opacity = (base[1], base[2]) if base else (CUSTOM_COLORS, CUSTOM_OPACITY)
    chosen = look.get("opacity")
    return {**colors, **{k: v for k, v in (look.get("colors") or {}).items() if k in PARTS}}, opacity if chosen is None else chosen


def render(card: dict, look: dict) -> bytes:
    colors, opacity = colors_of(look)
    back = look.get("background")
    try:
        img = Image.open(io.BytesIO(_builtin(back) if isinstance(back, str) else back)).convert("RGB")
    except Exception:           # a lost or damaged upload
        img = Image.open(io.BytesIO(_builtin("midnight"))).convert("RGB")
    soft = img.resize((W // 2, H // 2), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
    img = img.resize((W * S, H * S), Image.BICUBIC)
    card = {**card, "name": readable(card.get("name")) or readable(card.get("fallback")) or "Player"}

    for side, x0 in ((0, 28), (1, 698)):
        rows = card.get("stats", [])[side * 4:side * 4 + 4]
        _panel(img, soft, (x0, 64, x0 + 298, 512), colors, opacity, label="Stats")
        d = _pen(img)
        for k, row in enumerate(rows):
            x, y = x0 + 20, 118 + k * 106
            d.rounded_rectangle(_box(x, y - 20, x + 5, y + 42), 3 * S, fill=tuple(row["accent"]))
            value, vs = _fit(row["value"], "bold", 18, 130, 12)
            game, gs = _fit(row["game"], "bold", 19, 232 - _width(value, "bold", vs), 12)
            detail, ds = _fit(row["detail"], "medium", 14.5, 242, 11)
            _text(d, x + 18, y - 6, game, gs, rgb(colors["text"]))
            _text(d, x + 260, y - 6, value, vs, rgb(colors["numbers"]), align="right")
            _text(d, x + 18, y + 25, detail, ds, rgb(colors["text"]) + (215,), "medium")
            if k < len(rows) - 1:
                d.line(_box(x, y + 63, x + 260, y + 63), fill=rgb(colors["outline"]) + (60,), width=S)

    _panel(img, soft, (350, 22, 674, 92), colors, opacity)
    d = _pen(img)
    badges = (list(card.get("badges") or []) + [None] * 5)[:5]
    for k, kind in enumerate(badges):
        _badge(d, 388 + k * 62, 57, 25, kind, rgb(colors["outline"]))
    _picture(img, card, look, colors)

    name, ns = _fit(card["name"], "bold", 33, 300, 18)
    title, ts = _fit(readable(card.get("title")), "bold", 18, 300, 12)
    if look.get("box"):
        _panel(img, soft, (350, 446, 674, 530), colors, opacity)
    else:
        _letter_shadow(img, name, 512, 474, ns, rgb(colors["panels"]))
        if title:
            _letter_shadow(img, title, 512, 509, ts, rgb(colors["panels"]))
    d = _pen(img)
    _text(d, 512, 474, name, ns, rgb(colors["name"]), align="mid")
    if title:
        _text(d, 512, 509, title, ts, rgb(colors["title"]), align="mid")
    out = io.BytesIO()
    img.resize((W, H), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()
