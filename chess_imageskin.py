"""Chess boards with a picture behind them (static). The picture shows through the light squares;
the dark squares are a dark wash over it. Each picture is stored as text in its own .py module
(base64 JPEG in DATA) so that `P update` delivers it with the code."""
import base64
import functools
import importlib
import io

from PIL import Image, ImageDraw

import chess_render as cr
import chessgame as cg

# skin id -> module holding the picture
IMAGE_SKINS = {"near": "near_art"}

DARK_WASH = (55, 55, 55)
DARK_ALPHA = 0.95
PAPER = (247, 247, 234)   # the picture is faded toward this, so it sits softly behind the pieces
ART_OPACITY = 0.62
LAST_TINT = (250, 220, 60)
LAST_ALPHA = 0.42


@functools.lru_cache(maxsize=8)
def _art(skin: str) -> Image.Image:
    size = 8 * cr.TILE
    data = importlib.import_module(IMAGE_SKINS[skin]).DATA
    img = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    art = img.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)
    return Image.blend(Image.new("RGB", art.size, PAPER), art, ART_OPACITY)


def render(skin: str, game: "cg.ChessGame", flipped: bool = False, fill=None) -> bytes:
    chess = cg.chess
    T = cr.TILE
    board = game.board
    w, h = cr.LEFT + 8 * T + 8, cr.TOP + 8 * T + cr.BOTTOM
    img = Image.new("RGB", (w, h), cr.BG)
    img.paste(_art(skin), (cr.LEFT, cr.TOP))
    d = ImageDraw.Draw(img, "RGBA")
    last = chess.Move.from_uci(game.moves[-1]) if game.moves else None
    king_in_check = board.king(board.turn) if board.is_check() else None
    piece_font, label = cr._font(50), cr._font(18, True)
    for rank in range(8):
        for file in range(8):
            sq = chess.square(file, rank)
            col, row = (7 - file, rank) if flipped else (file, 7 - rank)
            x, y = cr.LEFT + col * T, cr.TOP + row * T
            if (file + rank) % 2 == 0:   # dark square: a wash over the picture
                d.rectangle((x, y, x + T - 1, y + T - 1), fill=DARK_WASH + (int(255 * DARK_ALPHA),))
            if last is not None and sq in (last.from_square, last.to_square):
                d.rectangle((x, y, x + T - 1, y + T - 1), fill=LAST_TINT + (int(255 * LAST_ALPHA),))
            if sq == king_in_check:
                d.ellipse((x + 4, y + 4, x + T - 5, y + T - 5), fill=cr.CHECK + (235,))
            if fill and sq in fill:
                pic = fill[sq]
                img.paste(pic, (x + (T - pic.width) // 2, y + (T - pic.height) // 2), pic)
            piece = board.piece_at(sq)
            if piece is not None:
                glyph = cr.GLYPHS[piece.symbol().upper()]
                at = (x + T // 2, y + T // 2 + 2)
                if piece.color == chess.WHITE:
                    d.text(at, glyph, font=piece_font, fill=(255, 255, 255, 255), anchor="mm", stroke_width=2, stroke_fill=(25, 25, 25, 255))
                else:
                    d.text(at, glyph, font=piece_font, fill=(28, 28, 28, 255), anchor="mm", stroke_width=1, stroke_fill=(215, 215, 215, 255))
    for i in range(8):
        letter = "abcdefgh"[7 - i if flipped else i].upper()
        number = str(i + 1 if flipped else 8 - i)
        d.text((cr.LEFT + i * T + T // 2, cr.TOP + 8 * T + cr.BOTTOM // 2), letter, font=label, fill=(200, 204, 214), anchor="mm")
        d.text((cr.LEFT // 2, cr.TOP + i * T + T // 2), number, font=label, fill=(200, 204, 214), anchor="mm")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
