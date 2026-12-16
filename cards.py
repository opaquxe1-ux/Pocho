"""Draws Pocho cards as pictures with Pillow. No image files are needed.

The artwork is original: plain colored cards with big symbols.
"""
from __future__ import annotations

import io
from functools import lru_cache
from math import ceil

from PIL import Image, ImageDraw, ImageFont

from game import Card

W, H = 120, 180  # card size inside a hand picture
BASE_W, BASE_H = 240, 360  # cards are drawn at 2x, then shrunk for smooth edges

FILL = {
    "R": (214, 48, 58),
    "Y": (240, 175, 0),
    "G": (38, 153, 76),
    "B": (36, 102, 214),
}
DARK = (28, 28, 34)
WHITE = (255, 255, 255)
QUADRANTS = [("R", 180, 270), ("Y", 270, 360), ("G", 0, 90), ("B", 90, 180)]

CARDS_PER_ROW = 6
GAP = 10
PAD = 8


@lru_cache(maxsize=None)
def _font(size: int):
    for name in (
        "DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "arialbd.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _text(d, xy, s, size, fill, stroke=0, stroke_fill=None):
    d.text(
        xy, s, font=_font(size), fill=fill, anchor="mm",
        stroke_width=stroke, stroke_fill=stroke_fill,
    )


def _arrows(d, cx, cy, fill):
    # upper arrow points right, lower arrow points left
    d.rectangle((cx - 55, cy - 38, cx + 15, cy - 20), fill=fill)
    d.polygon([(cx + 10, cy - 58), (cx + 58, cy - 29), (cx + 10, cy)], fill=fill)
    d.rectangle((cx - 15, cy + 20, cx + 55, cy + 38), fill=fill)
    d.polygon([(cx - 10, cy), (cx - 58, cy + 29), (cx - 10, cy + 58)], fill=fill)


@lru_cache(maxsize=None)
def _base(code: str) -> Image.Image:
    card = Card.from_code(code)
    w, h = BASE_W, BASE_H
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=30, fill=WHITE)
    body = FILL.get(card.color, DARK)
    d.rounded_rectangle((12, 12, w - 13, h - 13), radius=22, fill=body)

    cx, cy = w // 2, h // 2
    oval = (28, 70, w - 29, h - 71)
    kind = card.kind

    if card.color is None:
        for color, start, end in QUADRANTS:
            d.pieslice(oval, start, end, fill=FILL[color])
        if kind == "+4":
            _text(d, (cx, cy), "+4", 120, WHITE, 8, DARK)
    else:
        d.ellipse(oval, fill=WHITE)
        if kind.isdigit():
            _text(d, (cx, cy), kind, 170, body)
        elif kind == "+2":
            _text(d, (cx, cy), "+2", 120, body)
        elif kind == "skip":
            r = 62
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=body, width=20)
            off = int(r * 0.707)
            d.line((cx - off, cy - off, cx + off, cy + off), fill=body, width=20)
        elif kind == "rev":
            _arrows(d, cx, cy, body)

    if kind.isdigit() or kind in ("+2", "+4"):
        _text(d, (44, 46), kind, 46, WHITE)
        _text(d, (w - 44, h - 46), kind, 46, WHITE)
    return img


@lru_cache(maxsize=None)
def _back_base() -> Image.Image:
    w, h = BASE_W, BASE_H
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=30, fill=WHITE)
    d.rounded_rectangle((12, 12, w - 13, h - 13), radius=22, fill=(35, 40, 62))
    d.ellipse((34, 84, w - 35, h - 85), outline=(240, 175, 0), width=14)
    _text(d, (w // 2, h // 2), "P", 130, (240, 175, 0))
    return img


def _scaled(base: Image.Image, width: int) -> Image.Image:
    height = round(width * BASE_H / BASE_W)
    return base.resize((width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def card_image(code: str, width: int = W) -> Image.Image:
    return _scaled(_base(code), width)


@lru_cache(maxsize=None)
def _back(width: int) -> Image.Image:
    return _scaled(_back_base(), width)


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _dim(img: Image.Image) -> Image.Image:
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    shade.paste((0, 0, 0, 150), (0, 0), img.getchannel("A"))
    return Image.alpha_composite(img, shade)


def hand_png(cards: list[Card], playable: set[Card] | None = None) -> bytes:
    """A picture of a hand. Cards not in `playable` are dimmed (if `playable` is given)."""
    n = max(len(cards), 1)
    cols = min(n, CARDS_PER_ROW)
    rows = ceil(n / CARDS_PER_ROW)
    width = PAD * 2 + cols * W + (cols - 1) * GAP
    height = PAD * 2 + rows * H + (rows - 1) * GAP
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for i, card in enumerate(cards):
        row, col = divmod(i, CARDS_PER_ROW)
        pic = card_image(card.code)
        if playable is not None and card not in playable:
            pic = _dim(pic)
        img.alpha_composite(pic, (PAD + col * (W + GAP), PAD + row * (H + GAP)))
    return _png(img)


def table_png(top: Card, color: str, pending: int = 0) -> bytes:
    """Banner with the draw pile and the top card, ringed in the current color."""
    bw, bh = 520, 260
    cw, ch = 150, 225
    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=28, fill=(30, 87, 58))
    y = (bh - ch) // 2

    pile_x = 80
    back = _back(cw)
    for k in (2, 1, 0):
        img.alpha_composite(back, (pile_x - k * 5, y - k * 3))

    top_x = 285
    d.rounded_rectangle(
        (top_x - 9, y - 9, top_x + cw + 8, y + ch + 8), radius=24, fill=FILL[color]
    )
    img.alpha_composite(card_image(top.code, cw), (top_x, y))

    if pending:
        bx, by = pile_x + cw - 8, y + 18
        d.ellipse((bx - 32, by - 32, bx + 32, by + 32), fill=(200, 30, 30), outline=WHITE, width=4)
        _text(d, (bx, by), f"+{pending}", 30, WHITE)
    return _png(img)
