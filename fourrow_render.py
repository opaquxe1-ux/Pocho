"""Draws a 4 in a Row board as a PNG with Pillow."""
import io
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

import fourrow as fr
import minescomp as mc

CELL = 80
PAD = 18
HEAD = 34                      # strip with the column numbers
W = fr.COLS * CELL + PAD * 2
H = fr.ROWS * CELL + PAD * 2 + HEAD

BG = (24, 26, 34)
BOARD = (28, 74, 196)
BOARD_EDGE = (18, 50, 140)
HOLE = (16, 20, 38)
RED = (226, 54, 62)
RED_RIM = (150, 28, 36)
YELLOW = (250, 204, 40)
YELLOW_RIM = (176, 138, 10)
WHITE = (245, 245, 250)

_FONT_PATHS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
               "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf")


def _font(size: int):
    for path in _FONT_PATHS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _center(row: int, col: int) -> tuple[int, int]:
    """Pixel centre of a cell (row 0 is the bottom row)."""
    return PAD + col * CELL + CELL // 2, HEAD + PAD + (fr.ROWS - 1 - row) * CELL + CELL // 2


def render(game: "fr.FourRowGame", fill: Optional[dict] = None) -> bytes:
    """The board as PNG bytes. `fill` maps (row, col) of empty holes to the winner's emoji."""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    font = _font(22)
    for c in range(fr.COLS):
        x = PAD + c * CELL + CELL // 2
        d.text((x, HEAD // 2 + 2), str(c + 1), font=font, fill=WHITE, anchor="mm")
    d.rounded_rectangle((PAD - 8, HEAD + PAD - 8, W - PAD + 8, H - PAD + 8), 18, fill=BOARD, outline=BOARD_EDGE, width=4)
    r_disc = CELL // 2 - 9
    tiles: dict = {}
    wins = set(game.win_cells)
    last = game.last_cell
    for r in range(fr.ROWS):
        for c in range(fr.COLS):
            x, y = _center(r, c)
            v = game.cells[r][c]
            if not v:
                d.ellipse((x - r_disc, y - r_disc, x + r_disc, y + r_disc), fill=HOLE)
                emoji = (fill or {}).get((r, c))
                if emoji:
                    tile = tiles.get(emoji)
                    if tile is None:
                        tile = tiles[emoji] = mc.tile_image(emoji, int(r_disc * 1.7)).convert("RGBA")
                    img.paste(tile, (x - tile.width // 2, y - tile.height // 2), tile)
                continue
            fillc, rim = (RED, RED_RIM) if v == fr.RED else (YELLOW, YELLOW_RIM)
            d.ellipse((x - r_disc, y - r_disc, x + r_disc, y + r_disc), fill=rim)
            d.ellipse((x - r_disc + 4, y - r_disc + 4, x + r_disc - 4, y + r_disc - 4), fill=fillc)
            d.ellipse((x - r_disc + 14, y - r_disc + 14, x + r_disc - 14, y + r_disc - 14), outline=rim, width=3)
            if (r, c) in wins:
                d.ellipse((x - r_disc - 4, y - r_disc - 4, x + r_disc + 4, y + r_disc + 4), outline=WHITE, width=5)
            elif last == (r, c) and not game.over:
                d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=WHITE)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
