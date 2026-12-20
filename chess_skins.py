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

# Each animated skin: nebula colours, the lift on light squares, glow and piece colours, last-move colour, effect.
THEMES = {
    "galaxy": dict(noise=((18, 10, 50), (92, 50, 150)), lift=(52, 40, 86), glow=((255, 190, 70), (150, 120, 255)),
                   white=((255, 244, 214), (70, 40, 10)), black=((30, 20, 60), (190, 170, 255)),
                   hl=(255, 205, 80), hl_edge=(255, 225, 120), label=(190, 180, 230), fx="stars"),
    "binary": dict(noise=((4, 22, 24), (16, 96, 84)), lift=(18, 52, 46), glow=((90, 255, 160), (60, 220, 255)),
                   white=((236, 255, 240), (8, 70, 40)), black=((6, 28, 34), (110, 245, 235)),
                   hl=(70, 255, 150), hl_edge=(150, 255, 190), label=(120, 240, 190), fx="rain"),
    "tester": dict(noise=((5, 22, 50), (22, 76, 140)), lift=(14, 42, 74), glow=((150, 240, 255), (255, 170, 60)),
                   white=((240, 252, 255), (10, 60, 110)), black=((12, 22, 44), (255, 184, 80)),
                   hl=(70, 230, 140), hl_edge=(130, 255, 180), label=(130, 225, 255), fx="qa"),
}

_cache: "collections.OrderedDict" = collections.OrderedDict()
_cache_lock = threading.Lock()
CACHE_SIZE = 4                  # a Galaxy GIF is ~1 MB; keep the memory small on a free host
_layers: dict = {}


def _noise_layer(seed: int):
    """A smooth blotchy grayscale picture: small random noise blown up."""
    rng = random.Random(seed)
    small = Image.new("L", (7, 7))
    small.putdata([rng.randint(0, 255) for _ in range(49)])
    big = small.resize((BOARD, BOARD), Image.BICUBIC)
    return ImageOps.autocontrast(big)


def _base_layers(skin: str):
    """Three nebula pictures and the light-square mask for a skin; made once."""
    if skin not in _layers:
        lo, hi = THEMES[skin]["noise"]
        nebulae = [ImageOps.colorize(_noise_layer(s), black=lo, white=hi) for s in (11, 29, 47)]
        mask = Image.new("L", (BOARD, BOARD), 0)
        d = ImageDraw.Draw(mask)
        for rank in range(8):
            for file in range(8):
                if (file + rank) % 2 == 1:
                    x, y = file * TILE, (7 - rank) * TILE
                    d.rectangle((x, y, x + TILE - 1, y + TILE - 1), fill=255)
        _layers[skin] = (nebulae, mask)
    return _layers[skin]


def _background(t: float, skin: str) -> Image.Image:
    nebulae, mask = _base_layers(skin)
    ph = t * 2 * math.pi
    a = Image.blend(nebulae[0], nebulae[1], (1 + math.sin(ph)) / 2)
    b = Image.blend(a, nebulae[2], 0.55 * (1 + math.sin(2 * ph + 1)) / 2)
    lighter = ImageChops.add(b, Image.new("RGB", b.size, THEMES[skin]["lift"]))
    return Image.composite(lighter, b, mask)


def _stars():
    rng = random.Random(7)
    return [(rng.uniform(0, BOARD), rng.uniform(0, BOARD), rng.uniform(0, 6.28), rng.choice((1, 2, 2, 3)))
            for _ in range(80)]


def _glyph_layer(pieces, positions, font, skin, extra=()):
    """Pieces with a soft coloured glow, drawn on a transparent picture."""
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    items = [(positions[sq], p) for sq, p in pieces] + list(extra)
    for pos, p in items:
        c = THEMES[skin]["glow"][0 if p.color else 1]
        gd.text(pos, cr.GLYPHS[p.symbol().upper()], font=font, fill=c + (255,), anchor="mm",
                stroke_width=3, stroke_fill=c + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(5))
    glow.putalpha(glow.getchannel("A").point(lambda v: int(v * 0.55)))
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(top)
    for pos, p in items:
        g = cr.GLYPHS[p.symbol().upper()]
        fill_c, edge_c = THEMES[skin]["white" if p.color else "black"]
        td.text(pos, g, font=font, fill=fill_c, anchor="mm", stroke_width=2, stroke_fill=edge_c)
    return Image.alpha_composite(glow, top)


def _skin_gif(skin: str, game, flipped: bool, fill) -> bytes:
    theme = THEMES[skin]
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

    final_layer = _glyph_layer(list(board.piece_map().items()), positions, font, skin)
    slide_layer = None
    if animate:
        rest = [(sq, p) for sq, p in before.piece_map().items() if sq != last.from_square]
        slide_layer = _glyph_layer(rest, positions, font, skin)

    frame_bg = Image.new("RGB", (W, H), (22, 20, 36))
    stars = _stars()
    rain_rng = random.Random(5)
    rain = [(8 + c * 16.5 + rain_rng.uniform(-3, 3), rain_rng.random(), rain_rng.choice((1, 1, 2)),
             [rain_rng.choice("01") for _ in range(5)]) for c in range(BOARD // 16)]
    bit_font = cr._font(13, True)
    bug_rng = random.Random(21)
    bugs = [(r, bug_rng.choice((-1, 1)), bug_rng.random(), bug_rng.uniform(0, 6.28)) for r in (0, 2, 3, 5, 6, 7)]
    king = board.king(board.turn) if board.is_check() else None
    frames = []
    n = FRAMES
    for i in range(n):
        t = i / n
        beam_y = TOP - 40 + t * (BOARD + 230)          # the scanner's line (the qa skin)
        img = frame_bg.copy()
        img.paste(_background(t, skin), (LEFT, TOP))
        img = img.convert("RGBA")
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        if theme["fx"] == "stars":
            for sx, sy, p, sp in stars:
                a = (math.sin(t * 2 * math.pi * sp + p) + 1) / 2
                x, y = LEFT + sx, TOP + sy
                r = 0.6 + 1.3 * a
                od.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, int(70 + 185 * a)))
                if a > 0.85:
                    od.line((x - 4, y, x + 4, y), fill=(220, 230, 255, 150))
                    od.line((x, y - 4, x, y + 4), fill=(220, 230, 255, 150))
        elif theme["fx"] == "qa":   # blueprint grid, bugs crawling along, and a scanner that checks every square
            for gx in range(0, BOARD + 1, 16):
                od.line((LEFT + gx, TOP, LEFT + gx, TOP + BOARD), fill=(120, 190, 255, 22))
                od.line((LEFT, TOP + gx, LEFT + BOARD, TOP + gx), fill=(120, 190, 255, 22))
            for sq in chess.SQUARES:
                x, y = sq_xy(sq)
                d_ = beam_y - (y + TILE / 2)
                a_ = max(0.0, 1 - d_ / 150) if d_ > 0 else 0.0
                if a_ > 0:
                    od.line([(x + TILE - 19, y + 13), (x + TILE - 14, y + 19), (x + TILE - 6, y + 7)],
                            fill=(90, 255, 150, int(235 * a_)), width=3)
            for row, direction, off, phase in bugs:
                bx = ((off + direction * t) % 1.0) * BOARD
                by = row * TILE + TILE / 2
                d_ = beam_y - (TOP + by)
                if d_ < 0:
                    col, sc, al = (140, 255, 150), 1.0, 235
                elif d_ < 90:                                  # caught by the scanner: flashes red and shrinks
                    col, sc, al = (255, 90, 80), 1 - d_ / 130, 255
                else:
                    col, sc, al = (255, 90, 80), 0.3, max(0, int(200 * (1 - (d_ - 90) / 100)))
                al = int(al * min(1, bx / 30, (BOARD - bx) / 30))
                if al > 8:
                    cx, cy = LEFT + bx, TOP + by
                    c = col + (al,)
                    for i, ly in enumerate((-5, 0, 5)):
                        sw = 3 * math.sin(t * 2 * math.pi * 6 + phase + i)
                        for side in (-1, 1):
                            od.line((cx + (i - 1) * 4 * sc, cy, cx + (i - 1) * 4 * sc + sw, cy + side * 8 * sc), fill=c, width=1)
                    od.ellipse((cx - 9 * sc, cy - 5 * sc, cx + 7 * sc, cy + 5 * sc), fill=c)
                    od.ellipse((cx + direction * 7 * sc - 3 * sc, cy - 3 * sc, cx + direction * 7 * sc + 3 * sc, cy + 3 * sc), fill=c)
        else:   # "rain": columns of 0s and 1s falling, like a terminal
            for col, off, sp, bits in rain:
                for row in range(5):
                    k = (t * sp + off - row * 0.045) % 1.0
                    y = TOP + k * (BOARD + 30) - 10
                    a = int(210 * (1 - row / 5) * (1 - abs(k - 0.5) * 0.6))
                    if TOP + 6 <= y <= TOP + BOARD - 6 and col < BOARD - 6:
                        od.text((LEFT + col, y), bits[row], font=bit_font, fill=(110, 255, 170, max(a, 20)), anchor="mm")
        pulse = (math.sin(t * 2 * math.pi * 2) + 1) / 2
        if last is not None:
            for sq in (last.from_square, last.to_square):
                x, y = sq_xy(sq)
                od.rectangle((x, y, x + TILE - 1, y + TILE - 1), fill=theme["hl"] + (int(55 + 80 * pulse),))
                od.rectangle((x, y, x + TILE - 1, y + TILE - 1), outline=theme["hl_edge"] + (int(120 + 130 * pulse),), width=3)
        if last is not None and theme["fx"] == "qa":
            x, y = sq_xy(last.to_square)
            od.ellipse((x + 3, y + 3, x + 25, y + 25), fill=(50, 200, 110, 200 + int(55 * pulse)), outline=(220, 255, 230, 255))
            od.line([(x + 8, y + 14), (x + 13, y + 19), (x + 21, y + 8)], fill=(255, 255, 255, 255), width=3)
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
            img = Image.alpha_composite(img, _glyph_layer([], positions, font, skin, extra=[(pos, mover)]))
        else:
            img = Image.alpha_composite(img, final_layer)
        if theme["fx"] == "qa":
            band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            bd = ImageDraw.Draw(band)
            for k in range(-54, 55, 3):
                yy_ = beam_y + k
                if TOP <= yy_ <= TOP + BOARD:
                    bd.rectangle((LEFT, yy_, LEFT + BOARD, yy_ + 3), fill=(120, 255, 210, int(85 * (1 - abs(k) / 54) ** 2)))
            if TOP <= beam_y <= TOP + BOARD:
                bd.rectangle((LEFT, beam_y - 1, LEFT + BOARD, beam_y + 1), fill=(220, 255, 245, 235))
            img = Image.alpha_composite(img, band)
        d = ImageDraw.Draw(img)
        for j in range(8):
            letter = "ABCDEFGH"[7 - j if flipped else j]
            number = str(j + 1 if flipped else 8 - j)
            d.text((LEFT + j * TILE + TILE // 2, TOP + BOARD + BOTTOM // 2), letter, font=label,
                   fill=theme["label"], anchor="mm")
            d.text((LEFT // 2, TOP + j * TILE + TILE // 2), number, font=label, fill=theme["label"], anchor="mm")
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
    if skin not in THEMES:
        return cr.board_png(game, flipped=flipped, fill=fill), "png"
    key = _key(skin, game, flipped)
    if not fill:   # a board with a winner's emoji on it is shown once; only plain boards are remembered
        with _cache_lock:
            if key in _cache:
                _cache.move_to_end(key)
                return _cache[key], "gif"
    try:
        data = _skin_gif(skin, game, flipped, fill)
    except Exception as err:   # never lose the game over a cosmetic: show the normal board
        print(f"{skin} board failed:", type(err).__name__, err)
        return cr.board_png(game, flipped=flipped, fill=fill), "png"
    if not fill:
        with _cache_lock:
            _cache[key] = data
            while len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    return data, "gif"
