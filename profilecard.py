"""The `P profile` picture, drawn with Pillow only (no Discord code).

`render(card)` takes a plain dict:
    {"name": str, "subtitle": str, "badge": str,
     "tiles": [{"title": str, "accent": (r, g, b), "lines": [str, ...]}, ...],   # up to 6, drawn 3 per row
     "footer": str}
and returns PNG bytes.
"""
import io

from PIL import Image, ImageDraw

import chess_render as cr

W, H = 760, 490
SS = 2                          # drawn twice as big, then shrunk, for smooth edges
BG = (22, 25, 36)
PANEL = (32, 37, 53)
TILE = (42, 48, 68)
TEXT = (236, 240, 250)
DIM = (140, 150, 176)
GOLD = (255, 207, 80)


def _fit(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    """Cut text with an ellipsis so it fits in `width` pixels."""
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def clean(text: str) -> str:
    """Emoji have no glyphs in the card font (they'd show as boxes), so leave them out."""
    return "".join(ch for ch in text if ord(ch) <= 0xFFFF and ch not in "\ufe0f\u200d").strip()


def render(card: dict) -> bytes:
    img = Image.new("RGB", (W * SS, H * SS), BG)
    d = ImageDraw.Draw(img)
    s = SS
    d.rounded_rectangle((8 * s, 8 * s, (W - 8) * s, (H - 8) * s), radius=26 * s, fill=PANEL)
    big, mid, small, tiny = cr._font(34 * s, True), cr._font(18 * s, True), cr._font(14 * s), cr._font(13 * s)

    badge = card.get("badge")
    name_w = 692 * s
    if badge:
        bw = min(int(d.textlength(badge, font=mid)) + 36 * s, 320 * s)
        x1 = (W - 30) * s
        d.rounded_rectangle((x1 - bw, 30 * s, x1, 66 * s), radius=18 * s, fill=(70, 58, 24))
        d.text((x1 - bw // 2, 48 * s), _fit(d, badge, mid, bw - 24 * s), font=mid, fill=GOLD, anchor="mm")
        name_w = x1 - bw - 50 * s
    d.text((34 * s, 30 * s), _fit(d, clean(card.get("name") or "Player"), big, name_w), font=big, fill=TEXT)
    if card.get("subtitle"):
        d.text((36 * s, 78 * s), _fit(d, clean(card["subtitle"]), small, 640 * s), font=small, fill=DIM)

    tiles = card.get("tiles", [])[:6]
    tw, th, gap = 228, 142, 14
    x0, y0 = 34, 118
    for i, tile in enumerate(tiles):
        r, c = divmod(i, 3)
        x, y = (x0 + c * (tw + gap)) * s, (y0 + r * (th + gap)) * s
        d.rounded_rectangle((x, y, x + tw * s, y + th * s), radius=16 * s, fill=TILE)
        d.rounded_rectangle((x, y + 14 * s, x + 6 * s, y + th * s - 14 * s), radius=3 * s, fill=tuple(tile["accent"]))
        d.text((x + 22 * s, y + 14 * s), _fit(d, tile["title"], mid, (tw - 34) * s), font=mid, fill=TEXT)
        lines = tile.get("lines") or ["No games yet"]
        dim = not tile.get("lines")
        for k, line in enumerate(lines[:4]):
            d.text((x + 22 * s, y + (48 + k * 22) * s), _fit(d, line, small, (tw - 34) * s), font=small, fill=DIM if dim or k else TEXT)
    if card.get("footer"):
        d.text((36 * s, (H - 44) * s), _fit(d, card["footer"], tiny, (W - 72) * s), font=tiny, fill=DIM)

    out = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()
