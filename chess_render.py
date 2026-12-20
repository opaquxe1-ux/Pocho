"""Draws a chess position as a PNG (White at the bottom, file letters under the board)."""
import functools
import io

from PIL import Image, ImageDraw, ImageFont

import chessgame as cg

TILE = 64
LEFT = 28
TOP = 8
BOTTOM = 30
LIGHT = (240, 217, 181)
DARK = (181, 136, 99)
LAST_LIGHT = (246, 236, 120)
LAST_DARK = (206, 190, 70)
CHECK = (226, 80, 70)
BG = (35, 39, 42)
GLYPHS = {"K": "\u265a", "Q": "\u265b", "R": "\u265c", "B": "\u265d", "N": "\u265e", "P": "\u265f"}


@functools.lru_cache(maxsize=None)
def _font(size: int, bold: bool = False):
    names = ["DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else [
        "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for name in names + ["arial.ttf"]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def board_png(game: "cg.ChessGame", flipped: bool = False, fill=None) -> bytes:
    """`fill` maps squares to small pictures (a winner's emoji) drawn on empty squares."""
    chess = cg.chess
    board = game.board
    w = LEFT + 8 * TILE + 8
    h = TOP + 8 * TILE + BOTTOM
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    last = chess.Move.from_uci(game.moves[-1]) if game.moves else None
    king_in_check = board.king(board.turn) if board.is_check() else None
    piece_font = _font(50)
    label = _font(18, True)
    for rank in range(8):          # rank 0 is the 1st rank, drawn at the bottom
        for file in range(8):
            sq = chess.square(file, rank)
            col, row = (7 - file, rank) if flipped else (file, 7 - rank)   # flipped: Black at the bottom
            x, y = LEFT + col * TILE, TOP + row * TILE
            light = (file + rank) % 2 == 1
            color = LIGHT if light else DARK
            if last is not None and sq in (last.from_square, last.to_square):
                color = LAST_LIGHT if light else LAST_DARK
            d.rectangle((x, y, x + TILE - 1, y + TILE - 1), fill=color)
            if sq == king_in_check:
                d.ellipse((x + 4, y + 4, x + TILE - 5, y + TILE - 5), fill=CHECK)
            if fill and sq in fill:
                pic = fill[sq]
                img.paste(pic, (x + (TILE - pic.width) // 2, y + (TILE - pic.height) // 2), pic)
            piece = board.piece_at(sq)
            if piece is not None:
                glyph = GLYPHS[piece.symbol().upper()]
                if piece.color == chess.WHITE:
                    d.text((x + TILE // 2, y + TILE // 2 + 2), glyph, font=piece_font, fill=(255, 255, 255),
                           anchor="mm", stroke_width=2, stroke_fill=(25, 25, 25))
                else:
                    d.text((x + TILE // 2, y + TILE // 2 + 2), glyph, font=piece_font, fill=(25, 25, 25), anchor="mm")
    for i in range(8):
        letter = "abcdefgh"[7 - i if flipped else i].upper()
        number = str(i + 1 if flipped else 8 - i)
        d.text((LEFT + i * TILE + TILE // 2, TOP + 8 * TILE + BOTTOM // 2), letter,
               font=label, fill=(200, 204, 214), anchor="mm")
        d.text((LEFT // 2, TOP + i * TILE + TILE // 2), number, font=label, fill=(200, 204, 214), anchor="mm")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
