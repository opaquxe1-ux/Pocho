"""The `P profile` picture, drawn with Pillow only (no Discord code).

`render(card, look)` returns PNG bytes.
    card = {"name", "title", "badges": [kind, ...], "stats": [{"game", "value", "detail", "accent"}, ... up to 8, four per side],
            "coins": number or None}
    look = {"background": a built-in key or picture bytes, "icon": picture bytes or None, "own_icon": bool,
            "colors": {part: 0xRRGGBB}, "opacity": 0-100, "box": bool}
`render_animated(card, look)` does the same for a moving background or icon and returns a GIF.
`prepare_background` and `prepare_icon` turn an uploaded file into the small picture that is kept.
"""
import io
import json
import math
import random
import unicodedata
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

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
EXTRA_BACKGROUNDS: dict = {}    # the ones from the shop, filled in by shopart.py: same shape as BACKGROUNDS...
EXTRA_DRAWINGS: dict = {}       # ...and key: function that draws it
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


# A moving picture is kept as our own little file: MAGIC, a line of JSON with the length of each frame, then the frames.
# Every frame is shown for TICK milliseconds, so two moving pictures always line up.
MAGIC = b"POCHOANIM1\n"
TICK, MAX_FRAMES = 100, 40      # 10 a second, up to 4 seconds
ANIM_W, ANIM_H, ANIM_ICON = 800, 450, 300
MAX_ANIM_PIXELS = 4_200_000


def is_animated(data) -> bool:
    return isinstance(data, bytes) and data.startswith(MAGIC)


def _pack(frames: list[bytes]) -> bytes:
    return MAGIC + json.dumps([len(f) for f in frames]).encode() + b"\n" + b"".join(frames)


def _unpack(data: bytes) -> list[bytes]:
    head, _, body = data[len(MAGIC):].partition(b"\n")
    out, at = [], 0
    for size in json.loads(head):
        out.append(body[at:at + size])
        at += size
    return out


def first_frame(data):
    """A still picture from a moving one (anything else is returned as it is)."""
    return _unpack(data)[0] if is_animated(data) else data


def _moving(data: bytes, size: tuple[int, int], keep_alpha: bool):
    """The packed frames of a GIF, WEBP or PNG that moves, or None when it's a still picture."""
    try:
        img = Image.open(io.BytesIO(data))
        if getattr(img, "n_frames", 1) < 2:
            return None
        if img.size[0] * img.size[1] > MAX_ANIM_PIXELS:
            raise PictureError("That moving picture is too large. Try one under 2000 by 2000 pixels.")
        if min(img.size) < 32:
            raise PictureError("That picture is too small.")
        frames, clock, last = [], 0, None
        for n in range(min(img.n_frames, 600)):
            img.seek(n)
            length = img.info.get("duration") or 100
            clock += length if length > 10 else 100         # browsers show such frames for 100 ms too
            if clock <= len(frames) * TICK and n < img.n_frames - 1:
                img.load()                                  # skipped, but later frames may build on it
                continue
            frame = ImageOps.fit(img.convert("RGBA"), size, Image.BILINEAR)
            out = io.BytesIO()
            if keep_alpha and frame.getchannel("A").getextrema()[0] < 250:
                frame.save(out, "PNG")
            else:
                flat = Image.new("RGB", size, (16, 18, 30))
                flat.paste(frame, (0, 0), frame)
                flat.save(out, "JPEG", quality=86)
            last = out.getvalue()
            while len(frames) * TICK < clock and len(frames) < MAX_FRAMES:
                frames.append(last)
            if len(frames) >= MAX_FRAMES:
                break
        return _pack(frames) if len(set(frames)) > 1 else None
    except PictureError:
        raise
    except Exception:
        raise PictureError("I can't read that file. Send a PNG, JPG, WEBP or GIF picture.") from None


def prepare_background(data: bytes) -> bytes:
    """Any picture -> a 1024x576 JPEG, cropped around the middle. A moving one stays moving."""
    moving = _moving(data, (ANIM_W, ANIM_H), False)
    if moving:
        return moving
    img = ImageOps.fit(_open(data, (W, H)), (W, H), Image.LANCZOS)
    if img.mode == "RGBA":
        flat = Image.new("RGB", img.size, (16, 18, 30))
        flat.paste(img, (0, 0), img)
        img = flat
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def prepare_icon(data: bytes) -> bytes:
    """Any picture -> a 512x512 square, cropped around the middle. See-through parts are kept, and so is movement."""
    moving = _moving(data, (ANIM_ICON, ANIM_ICON), True)
    if moving:
        return moving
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


@lru_cache(maxsize=8)
def _builtin(key: str) -> bytes:
    """Drawn once, then kept as a small PNG."""
    out = io.BytesIO()
    {"midnight": _midnight, "meadow": _meadow, "neon": _neon, **EXTRA_DRAWINGS}[key]().resize((W, H), Image.LANCZOS).save(out, "PNG")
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
    x0, y0, side = PICTURE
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
    base = (BACKGROUNDS.get(look["background"]) or EXTRA_BACKGROUNDS.get(look["background"])) if isinstance(look.get("background"), str) else None
    colors, opacity = (base[1], base[2]) if base else (CUSTOM_COLORS, CUSTOM_OPACITY)
    chosen = look.get("opacity")
    return {**colors, **{k: v for k, v in (look.get("colors") or {}).items() if k in PARTS}}, opacity if chosen is None else chosen


def render(card: dict, look: dict) -> bytes:
    """The still card, as a PNG."""
    look = {**look, "background": first_frame(look.get("background")), "icon": first_frame(look.get("icon"))}
    out = io.BytesIO()
    _compose(card, look).save(out, "PNG")
    return out.getvalue()


def moves(look: dict) -> bool:
    return is_animated(look.get("background")) or is_animated(look.get("icon"))


def _flat_picture(color) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(out, "PNG")
    return out.getvalue()


def render_animated(card: dict, look: dict, max_bytes: int = 7_500_000) -> bytes:
    """The moving card, as a GIF under `max_bytes` (smaller and with fewer frames when it has to be).

    The card is drawn only twice, over black and over white. That tells how much of the background shows through each
    pixel, so every frame is just: black version + background x (white - black). Fast enough for a small host."""
    colors, opacity = colors_of(look)
    back, icon = look.get("background"), look.get("icon")
    try:
        backs = _unpack(back) if is_animated(back) else [_builtin(back) if isinstance(back, str) else back]
    except Exception:           # a shop background whose picture is missing
        backs = [_builtin("midnight")]
    icons = _unpack(icon) if is_animated(icon) else []
    both = math.lcm(len(backs), len(icons) or 1)
    count = both if both <= MAX_FRAMES else max(len(backs), len(icons))
    fixed = {**look, "colors": colors, "opacity": opacity}
    layers = [_compose(card, {**fixed, "background": _flat_picture(c), "icon": _flat_picture(c) if icons else icon}) for c in ((0, 0, 0), (255, 255, 255))]
    fixed_colors = [colors[p] for p in PARTS] + [0xFFFFFF, 0x000000]
    fixed_colors = [rgb(c) for c in fixed_colors] + [tuple(row["accent"]) for row in card.get("stats", [])]
    for kind in card.get("badges") or []:
        if kind in BADGES:
            fixed_colors += [BADGES[kind][1], _mix(BADGES[kind][1], (0, 0, 0), 0.35)]
    gif, allowed = b"", None
    for size, step in (((800, 450), 1), ((640, 360), 1), ((640, 360), 2), ((480, 270), 2), ((400, 225), 3), ((320, 180), 4)):
        work = size[0] * size[1] / step
        if allowed is not None and work > allowed and size[0] > 320:
            continue                            # the last try says this one would be too big as well
        gif = _animate(layers, backs, icons, look, colors, fixed_colors, size, range(0, count, step), TICK * step, card.get("coins"))
        if len(gif) <= max_bytes:
            break
        allowed = work * max_bytes / len(gif) * 1.1
    return gif


def _animate(layers, backs, icons, look, colors, fixed_colors, size, ticks, duration, coins=None) -> bytes:
    k = size[0] / W
    dark, light = (x.resize(size, Image.LANCZOS) for x in layers)
    through = ImageChops.subtract(light, dark)
    frost = Image.new("L", size, 0)             # where the background is blurred
    d = ImageDraw.Draw(frost)
    for box in PANELS + ([NAME_BOX] if look.get("box") else []) + ([_coin_box(coins)] if coins is not None else []):
        d.rounded_rectangle([v * k for v in box], min(18, (box[3] - box[1]) / 2) * k, fill=255)
    x0, y0, side = PICTURE
    spot, wide = (round(x0 * k), round(y0 * k)), round(side * k)
    hole = Image.new("L", (wide * 2, wide * 2), 0)
    ImageDraw.Draw(hole).rounded_rectangle([0, 0, wide * 2 - 1, wide * 2 - 1], 52 * k, fill=255)
    hole = hole.resize((wide, wide), Image.LANCZOS)
    behind = _mix(rgb(colors["outline"]), rgb(colors["panels"]), 0.6)
    bases: dict[int, Image.Image] = {}

    def base(n: int) -> Image.Image:            # the background with its frosted parts
        if n not in bases:
            img = Image.open(io.BytesIO(backs[n])).convert("RGB").resize(size, Image.BILINEAR)
            soft = img.resize((size[0] // 4, size[1] // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3 * k)).resize(size, Image.BILINEAR)
            img.paste(soft, (0, 0), frost)
            if len(backs) > 1:
                return img
            bases[n] = img
        return bases[n].copy()

    def frame(n: int) -> Image.Image:
        img = base(n % len(backs))
        if icons:
            pic = Image.open(io.BytesIO(icons[n % len(icons)]))
            tile = Image.new("RGB", (wide, wide), behind)
            pic = pic.convert("RGBA" if "A" in pic.getbands() else "RGB").resize((wide, wide), Image.BILINEAR)
            tile.paste(pic, (0, 0), pic if pic.mode == "RGBA" else None)
            img.paste(tile, spot, hole)
        return ImageChops.add(dark, ImageChops.multiply(img, through))

    ticks = list(ticks)
    sample = ticks[::max(1, len(ticks) // 6)][:6]       # one palette for the whole loop, so still parts don't flicker
    sheet = Image.new("RGB", (size[0] // 2, size[1] // 2 * len(sample)))
    for n, tick in enumerate(sample):
        sheet.paste(frame(tick).resize((size[0] // 2, size[1] // 2), Image.BILINEAR), (0, n * (size[1] // 2)))
    fixed_colors = list(dict.fromkeys(fixed_colors))[:40]       # small things like the coloured bars keep their exact colours
    free = 255 - len(fixed_colors)
    found = sheet.quantize(free, method=Image.Quantize.MEDIANCUT).getpalette()[:free * 3]
    palette = Image.new("P", (1, 1))
    palette.putpalette(found + [0] * (free * 3 - len(found)) + [v for c in fixed_colors for v in c])
    frames = [frame(t).quantize(palette=palette, dither=DITHER) for t in ticks]
    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=duration, loop=0, optimize=False)
    return out.getvalue()


DITHER = Image.Dither.FLOYDSTEINBERG
PICTURE = (350, 106, 324)               # the square in the middle: left, top, side
NAME_BOX = (350, 446, 674, 530)
PANELS = [(28, 64, 326, 512), (698, 64, 996, 512), (350, 22, 674, 92)]


def _coin_box(coins: int) -> tuple:
    """The little coin bar under the title, as wide as its number needs."""
    half = (_width(f"{coins:,}", "bold", 15) + 58) / 2
    return (512 - half, 536, 512 + half, 568)


def _compose(card: dict, look: dict) -> Image.Image:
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
        _panel(img, soft, PANELS[side], colors, opacity, label="Stats")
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

    _panel(img, soft, PANELS[2], colors, opacity)
    d = _pen(img)
    badges = (list(card.get("badges") or []) + [None] * 5)[:5]
    for k, kind in enumerate(badges):
        _badge(d, 388 + k * 62, 57, 25, kind, rgb(colors["outline"]))
    _picture(img, card, look, colors)

    name, ns = _fit(card["name"], "bold", 33, 300, 18)
    title, ts = _fit(readable(card.get("title")), "bold", 18, 300, 12)
    if look.get("box"):
        _panel(img, soft, NAME_BOX, colors, opacity)
    else:
        _letter_shadow(img, name, 512, 474, ns, rgb(colors["panels"]))
        if title:
            _letter_shadow(img, title, 512, 509, ts, rgb(colors["panels"]))
    d = _pen(img)
    _text(d, 512, 474, name, ns, rgb(colors["name"]), align="mid")
    if title:
        _text(d, 512, 509, title, ts, rgb(colors["title"]), align="mid")
    if card.get("coins") is not None:
        box = _coin_box(card["coins"])
        _panel(img, soft, box, colors, opacity, radius=16)
        d, x, y = _pen(img), box[0] + 23, 552
        d.ellipse(_box(x - 11, y - 11, x + 11, y + 11), fill=(255, 200, 60), outline=(190, 130, 20), width=2 * S)
        _text(d, x, y, "P", 13, (130, 84, 8), align="mid", shadow=False)
        _text(d, x + 19, y, f"{card['coins']:,}", 15, rgb(colors["numbers"]))
    return img.resize((W, H), Image.LANCZOS)
