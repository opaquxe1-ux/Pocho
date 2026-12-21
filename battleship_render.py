"""Battleship pictures, drawn with Pillow only (no Discord code).

`render_public` shows both seas side by side the way the opponent sees them: hits and misses, with a ship
revealed only once it is sunk. `render_fleet` shows one player's own sea with their ships (sent privately).
"""
import io

from PIL import Image, ImageDraw

import chess_render as cr
from battleship import SIZE, BattleshipGame

CELL = 32
MARGIN_L, MARGIN_T = 30, 44
SEA = (24, 64, 108)
SEA_ALT = (28, 72, 120)
GRID = (14, 40, 72)
HULL = (150, 158, 168)
HULL_SUNK = (78, 82, 90)
HIT = (232, 64, 52)
MISS = (236, 240, 248)
LAST = (255, 214, 64)
BG = (14, 22, 36)
TEXT = (220, 230, 245)


def _board(draw: ImageDraw.ImageDraw, ox: int, oy: int, title: str, game: BattleshipGame, idx: int, show_ships: bool,
           last_cell, font, small) -> None:
    """One sea (the fleet of player idx) with its top-left corner at (ox, oy)."""
    draw.text((ox + SIZE * CELL // 2, oy - 28), title, font=font, fill=TEXT, anchor="mm")
    for k in range(SIZE):
        draw.text((ox + k * CELL + CELL // 2, oy - 11), "ABCDEFGHIJ"[k], font=small, fill=TEXT, anchor="mm")
        draw.text((ox - 14, oy + k * CELL + CELL // 2), str(k + 1), font=small, fill=TEXT, anchor="mm")
    for cell in range(SIZE * SIZE):
        r, c = divmod(cell, SIZE)
        x, y = ox + c * CELL, oy + r * CELL
        draw.rectangle((x, y, x + CELL - 1, y + CELL - 1), fill=SEA if (r + c) % 2 == 0 else SEA_ALT, outline=GRID)
    sunk_names = {s["name"] for s in game.sunk_on(idx)}
    for ship in game.fleets[idx]:
        sunk = ship["name"] in sunk_names
        if not (show_ships or sunk):
            continue
        cells = sorted(ship["cells"])
        x0, y0 = ox + (cells[0] % SIZE) * CELL + 3, oy + (cells[0] // SIZE) * CELL + 3
        x1, y1 = ox + (cells[-1] % SIZE) * CELL + CELL - 4, oy + (cells[-1] // SIZE) * CELL + CELL - 4
        draw.rounded_rectangle((x0, y0, x1, y1), radius=9, fill=HULL_SUNK if sunk else HULL)
    hits, misses = game.hits_on(idx), game.misses_on(idx)
    for cell in misses:
        r, c = divmod(cell, SIZE)
        cx, cy = ox + c * CELL + CELL // 2, oy + r * CELL + CELL // 2
        draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=MISS)
    for cell in hits:
        r, c = divmod(cell, SIZE)
        cx, cy = ox + c * CELL + CELL // 2, oy + r * CELL + CELL // 2
        draw.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=HIT, outline=(120, 20, 16), width=2)
        draw.line((cx - 5, cy - 5, cx + 5, cy + 5), fill=(255, 235, 220), width=2)
        draw.line((cx - 5, cy + 5, cx + 5, cy - 5), fill=(255, 235, 220), width=2)
    if last_cell is not None and (last_cell in hits or last_cell in misses):
        r, c = divmod(last_cell, SIZE)
        x, y = ox + c * CELL, oy + r * CELL
        draw.rectangle((x + 1, y + 1, x + CELL - 2, y + CELL - 2), outline=LAST, width=3)


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def render_public(game: BattleshipGame, names: tuple[str, str], reveal: bool = False) -> bytes:
    """Both seas, ships hidden until sunk (all shown when `reveal`, for replays). `names` are short labels for the two players."""
    w = MARGIN_L * 2 + SIZE * CELL * 2 + 36
    h = MARGIN_T + SIZE * CELL + 18
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    font, small = cr._font(16, True), cr._font(12, True)
    last = game.moves[-1] if game.moves else None
    shooter = (len(game.moves) - 1) % 2 if game.moves else None   # who fired last (0 or 1): their shot is on the other sea
    for idx in (0, 1):
        ox = MARGIN_L + idx * (SIZE * CELL + 36)
        _board(d, ox, MARGIN_T, f"{names[idx]}'s waters", game, idx, reveal,
               last if shooter is not None and 1 - shooter == idx else None, font, small)
    return _png(img)


def render_fleet(game: BattleshipGame, idx: int, name: str) -> bytes:
    """One player's own sea with their ships, shown privately."""
    w = MARGIN_L * 2 + SIZE * CELL
    h = MARGIN_T + SIZE * CELL + 18
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    shooter = (len(game.moves) - 1) % 2 if game.moves else None
    last = game.moves[-1] if game.moves else None
    _board(d, MARGIN_L, MARGIN_T, f"Your fleet ({name})", game, idx, True, last if shooter is not None and 1 - shooter == idx else None,
           cr._font(16, True), cr._font(12, True))
    return _png(img)
