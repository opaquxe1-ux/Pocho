"""Draws a Minesweeper board as a PNG."""
import io

from PIL import Image, ImageDraw

from cards import _font
from minesweeper import COLS, Board

TILE = 42
MARGIN = 32   # room for the row numbers (left) and the column letters (bottom)
TOP = 8
BG = (35, 39, 42)
HIDDEN = (88, 101, 242)
HIDDEN_LIGHT = (122, 134, 255)
HIDDEN_DARK = (58, 69, 180)
OPEN = (222, 226, 234)
OPEN_LINE = (190, 196, 208)
NUMBER = {
    1: (30, 80, 220), 2: (30, 140, 60), 3: (220, 40, 40), 4: (20, 30, 140),
    5: (140, 30, 30), 6: (20, 130, 130), 7: (20, 20, 20), 8: (110, 110, 110),
}
RED = (230, 50, 50)


def _mine(d, x, y):
    cx, cy, r = x + TILE // 2, y + TILE // 2, TILE // 4
    for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
        d.line((cx - dx * (r + 5), cy - dy * (r + 5), cx + dx * (r + 5), cy + dy * (r + 5)), fill=(20, 20, 20), width=3)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(20, 20, 20))
    d.ellipse((cx - r // 2, cy - r // 2, cx - r // 6, cy - r // 6), fill=(255, 255, 255))


def _flag(d, x, y):
    px = x + TILE // 2
    d.line((px, y + 9, px, y + TILE - 9), fill=(25, 25, 25), width=3)
    d.polygon([(px, y + 9), (px, y + 23), (px - 14, y + 16)], fill=RED)
    d.rectangle((px - 9, y + TILE - 11, px + 9, y + TILE - 8), fill=(25, 25, 25))


def board_png(board: Board, fill=None) -> bytes:
    """`fill` maps tiles to small pictures (a winner's emoji) drawn on top of opened blank tiles."""
    over = board.status != "playing"
    w = MARGIN + board.cols * TILE + 8
    h = TOP + board.rows * TILE + MARGIN
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    label = _font(18)
    for c in range(board.cols):
        d.text((MARGIN + c * TILE + TILE // 2, TOP + board.rows * TILE + MARGIN // 2), COLS[c].upper(),
               font=label, fill=(200, 204, 214), anchor="mm")
    for r in range(board.rows):
        d.text((MARGIN // 2, TOP + r * TILE + TILE // 2), str(r + 1), font=label, fill=(200, 204, 214), anchor="mm")
    num_font = _font(26)
    for r in range(board.rows):
        for c in range(board.cols):
            x, y = MARGIN + c * TILE, TOP + r * TILE
            cell = (r, c)
            mine = board.mines is not None and cell in board.mines
            if cell in board.revealed:
                d.rectangle((x + 1, y + 1, x + TILE - 2, y + TILE - 2), fill=OPEN, outline=OPEN_LINE)
                n = board.count(r, c)
                if n:
                    d.text((x + TILE // 2, y + TILE // 2), str(n), font=num_font, fill=NUMBER[n], anchor="mm")
                if fill and cell in fill:
                    pic = fill[cell]
                    img.paste(pic, (x + (TILE - pic.width) // 2, y + (TILE - pic.height) // 2), pic)
            elif over and mine and cell != board.hit and cell not in board.flags:
                d.rectangle((x + 1, y + 1, x + TILE - 2, y + TILE - 2), fill=OPEN, outline=OPEN_LINE)
                _mine(d, x, y)
            elif over and cell == board.hit:
                d.rectangle((x + 1, y + 1, x + TILE - 2, y + TILE - 2), fill=RED)
                _mine(d, x, y)
            elif over and cell in board.flags and not mine:
                d.rectangle((x + 1, y + 1, x + TILE - 2, y + TILE - 2), fill=OPEN, outline=OPEN_LINE)
                _mine(d, x, y)
                d.line((x + 6, y + 6, x + TILE - 7, y + TILE - 7), fill=RED, width=4)
                d.line((x + TILE - 7, y + 6, x + 6, y + TILE - 7), fill=RED, width=4)
            else:
                d.rectangle((x + 1, y + 1, x + TILE - 2, y + TILE - 2), fill=HIDDEN)
                d.line((x + 1, y + 1, x + TILE - 2, y + 1), fill=HIDDEN_LIGHT, width=3)
                d.line((x + 1, y + 1, x + 1, y + TILE - 2), fill=HIDDEN_LIGHT, width=3)
                d.line((x + 1, y + TILE - 2, x + TILE - 2, y + TILE - 2), fill=HIDDEN_DARK, width=3)
                d.line((x + TILE - 2, y + 1, x + TILE - 2, y + TILE - 2), fill=HIDDEN_DARK, width=3)
                if cell in board.flags:
                    _flag(d, x, y)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
