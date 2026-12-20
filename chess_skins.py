"""Chess board skins. `render` returns (picture bytes, file extension).

Classic is the normal PNG. Galaxy is an animated GIF made with Pillow only (no extra libraries):
a nebula that slowly shifts, twinkling stars, glowing pieces, and the last move gliding into place.
Drawing a GIF takes a moment, so call `render` from a thread, and finished boards are remembered.
"""
import collections
import io
import math
import random
import threading

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

import chess_render as cr
import chessgame as cg

TILE = cr.TILE
LEFT, TOP, BOTTOM = cr.LEFT, cr.TOP, cr.BOTTOM
W = LEFT + 8 * TILE + 8
H = TOP + 8 * TILE + BOTTOM
BOARD = 8 * TILE
FRAMES = 18
SLIDE = 6                       # frames spent gliding the last move
GOLD = (255, 190, 70)
VIOLET = (150, 120, 255)

_cache: "collections.OrderedDict" = collections.OrderedDict()
_cache_lock = threading.Lock()
CACHE_SIZE = 4                  # a Galaxy GIF is ~1 MB; keep the memory small on a free host
_layers = None


def _noise_layer(seed: int):
    """A smooth blotchy grayscale picture: small random noise blown up."""
    rng = random.Random(seed)
    small = Image.new("L", (7, 7))
    small.putdata([rng.randint(0, 255) for _ in range(49)])
    big = small.resize((BOARD, BOARD), Image.BICUBIC)
    return ImageOps.autocontrast(big)


def _base_layers():
    """Three nebula pictures and the light-square mask; made once."""
    global _layers
    if _layers is None:
        nebulae = [ImageOps.colorize(_noise_layer(s), black=(18, 10, 50), white=(92, 50, 150)) for s in (11, 29, 47)]
        mask = Image.new("L", (BOARD, BOARD), 0)
        d = ImageDraw.Draw(mask)
        for rank in range(8):
            for file in range(8):
                if (file + rank) % 2 == 1:
                    x, y = file * TILE, (7 - rank) * TILE
                    d.rectangle((x, y, x + TILE - 1, y + TILE - 1), fill=255)
        _layers = (nebulae, mask)
    return _layers


def _background(t: float) -> Image.Image:
    nebulae, mask = _base_layers()
    ph = t * 2 * math.pi
    a = Image.blend(nebulae[0], nebulae[1], (1 + math.sin(ph)) / 2)
    b = Image.blend(a, nebulae[2], 0.55 * (1 + math.sin(2 * ph + 1)) / 2)
    lighter = ImageChops.add(b, Image.new("RGB", b.size, (52, 40, 86)))
    return Image.composite(lighter, b, mask)


def _stars():
    rng = random.Random(7)
    return [(rng.uniform(0, BOARD), rng.uniform(0, BOARD), rng.uniform(0, 6.28), rng.choice((1, 2, 2, 3)))
            for _ in range(80)]


def _glyph_layer(pieces, positions, font, extra=()):
    """Pieces with a soft coloured glow, drawn on a transparent picture."""
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    items = [(positions[sq], p) for sq, p in pieces] + list(extra)
    for pos, p in items:
        c = GOLD if p.color else VIOLET
        gd.text(pos, cr.GLYPHS[p.symbol().upper()], font=font, fill=c + (255,), anchor="mm",
                stroke_width=3, stroke_fill=c + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(5))
    glow.putalpha(glow.getchannel("A").point(lambda v: int(v * 0.55)))
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(top)
    for pos, p in items:
        g = cr.GLYPHS[p.symbol().upper()]
        if p.color:
            td.text(pos, g, font=font, fill=(255, 244, 214), anchor="mm", stroke_width=2, stroke_fill=(70, 40, 10))
        else:
            td.text(pos, g, font=font, fill=(30, 20, 60), anchor="mm", stroke_width=2, stroke_fill=(190, 170, 255))
    return Image.alpha_composite(glow, top)


def _galaxy_gif(game, flipped: bool, fill) -> bytes:
    chess = cg.chess
    board = game.board
    last = chess.Move.from_uci(game.moves[-1]) if game.moves else None
    animate = last is not None and not fill and len(board.move_stack) > 0
    before = None
    if animate:
        before = board.copy()
        before.pop()

    def sq_xy(sq):
        f, r = chess.square_file(sq), chess.square_rank(sq)
        col, row = (7 - f, r) if flipped else (f, 7 - r)
        return LEFT + col * TILE, TOP + row * TILE

    def centre(sq):
        x, y = sq_xy(sq)
        return x + TILE // 2, y + TILE // 2 + 2

    font = cr._font(46)
    label = cr._font(17, True)
    positions = {sq: centre(sq) for sq in chess.SQUARES}
    mover = before.piece_at(last.from_square) if animate else None

    final_layer = _glyph_layer(list(board.piece_map().items()), positions, font)
    slide_layer = None
    if animate:
        rest = [(sq, p) for sq, p in before.piece_map().items() if sq != last.from_square]
        slide_layer = _glyph_layer(rest, positions, font)

    frame_bg = Image.new("RGB", (W, H), (22, 20, 36))
    stars = _stars()
    king = board.king(board.turn) if board.is_check() else None
    frames = []
    n = FRAMES
    for i in range(n):
        t = i / n
        img = frame_bg.copy()
        img.paste(_background(t), (LEFT, TOP))
        img = img.convert("RGBA")
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        for sx, sy, p, sp in stars:
            a = (math.sin(t * 2 * math.pi * sp + p) + 1) / 2
            x, y = LEFT + sx, TOP + sy
            r = 0.6 + 1.3 * a
            od.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, int(70 + 185 * a)))
            if a > 0.85:
                od.line((x - 4, y, x + 4, y), fill=(220, 230, 255, 150))
                od.line((x, y - 4, x, y + 4), fill=(220, 230, 255, 150))
        pulse = (math.sin(t * 2 * math.pi * 2) + 1) / 2
        if last is not None:
            for sq in (last.from_square, last.to_square):
                x, y = sq_xy(sq)
                od.rectangle((x, y, x + TILE - 1, y + TILE - 1), fill=(255, 205, 80, int(55 + 80 * pulse)))
                od.rectangle((x, y, x + TILE - 1, y + TILE - 1), outline=(255, 225, 120, int(120 + 130 * pulse)), width=3)
        if king is not None:
            x, y = sq_xy(king)
            od.ellipse((x + 4, y + 4, x + TILE - 5, y + TILE - 5), fill=(226, 60, 60, 150 + int(70 * pulse)))
        if fill:
            for sq, pic in fill.items():
                x, y = sq_xy(sq)
                ov.paste(pic, (x + (TILE - pic.width) // 2, y + (TILE - pic.height) // 2), pic)
        img = Image.alpha_composite(img, ov)
        sliding = animate and i < SLIDE
        if sliding:
            k = (i + 1) / SLIDE
            k = 1 - (1 - k) ** 3
            x0, y0 = centre(last.from_square)
            x1, y1 = centre(last.to_square)
            pos = (x0 + (x1 - x0) * k, y0 + (y1 - y0) * k - 14 * math.sin(k * math.pi))
            img = Image.alpha_composite(img, slide_layer)
            img = Image.alpha_composite(img, _glyph_layer([], positions, font, extra=[(pos, mover)]))
        else:
            img = Image.alpha_composite(img, final_layer)
        d = ImageDraw.Draw(img)
        for j in range(8):
            letter = "ABCDEFGH"[7 - j if flipped else j]
            number = str(j + 1 if flipped else 8 - j)
            d.text((LEFT + j * TILE + TILE // 2, TOP + BOARD + BOTTOM // 2), letter, font=label,
                   fill=(190, 180, 230), anchor="mm")
            d.text((LEFT // 2, TOP + j * TILE + TILE // 2), number, font=label, fill=(190, 180, 230), anchor="mm")
        frames.append(img.convert("RGB"))

    # one shared colour table for every frame: smaller file, no flicker between frames
    sample = Image.new("RGB", (W * 3, H))
    for j, idx in enumerate((0, n // 3, 2 * n // 3)):
        sample.paste(frames[idx], (j * W, 0))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    out = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    durations = [60 if (animate and i < SLIDE) else 100 for i in range(n)]
    buf = io.BytesIO()
    out[0].save(buf, "GIF", save_all=True, append_images=out[1:], duration=durations, loop=0, disposal=1)
    return buf.getvalue()


def _key(skin: str, game, flipped: bool) -> tuple:
    return (skin, game.board.fen(), game.moves[-1] if game.moves else "", flipped)


def render(skin: str, game, flipped: bool = False, fill=None) -> tuple[bytes, str]:
    """The board picture for a skin: (bytes, 'png' or 'gif'). Unknown skins draw the classic board."""
    if skin != "galaxy":
        return cr.board_png(game, flipped=flipped, fill=fill), "png"
    key = _key(skin, game, flipped)
    if not fill:   # a board with a winner's emoji on it is shown once; only plain boards are remembered
        with _cache_lock:
            if key in _cache:
                _cache.move_to_end(key)
                return _cache[key], "gif"
    try:
        data = _galaxy_gif(game, flipped, fill)
    except Exception as err:   # never lose the game over a cosmetic: show the normal board
        print("Galaxy board failed:", type(err).__name__, err)
        return cr.board_png(game, flipped=flipped, fill=fill), "png"
    if not fill:
        with _cache_lock:
            _cache[key] = data
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    return data, "gif"
