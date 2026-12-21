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

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

import chess_render as cr
import chess_imageskin as ims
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
    "tester": dict(noise=((6, 10, 18), (16, 26, 40)), lift=(16, 22, 34), glow=((90, 255, 170), (255, 110, 200)),
                   white=((226, 255, 238), (8, 56, 40)), black=((24, 10, 34), (255, 128, 214)),
                   hl=(80, 200, 255), hl_edge=(130, 225, 255), label=(110, 200, 160), fx="console"),
    "lava": dict(noise=((28, 5, 2), (150, 38, 6)), lift=(70, 24, 6), glow=((255, 170, 60), (255, 84, 30)),
                 white=((255, 240, 200), (96, 22, 0)), black=((40, 8, 4), (255, 150, 70)),
                 hl=(255, 120, 30), hl_edge=(255, 185, 90), label=(255, 165, 95), fx="embers"),
    "neon": dict(noise=((8, 4, 26), (44, 10, 86)), lift=(34, 14, 66), glow=((255, 70, 200), (70, 230, 255)),
                 white=((255, 232, 250), (96, 0, 74)), black=((14, 6, 38), (96, 240, 255)),
                 hl=(255, 60, 200), hl_edge=(255, 150, 232), label=(232, 126, 244), fx="grid"),
    "sakura": dict(noise=((62, 22, 38), (192, 102, 132)), lift=(74, 44, 54), glow=((255, 205, 224), (255, 140, 182)),
                   white=((255, 247, 249), (150, 52, 92)), black=((72, 22, 50), (255, 192, 216)),
                   hl=(255, 150, 190), hl_edge=(255, 205, 228), label=(255, 192, 212), fx="petals"),
    "ice": dict(noise=((6, 24, 46), (72, 142, 192)), lift=(62, 92, 122), glow=((192, 242, 255), (120, 202, 255)),
                white=((240, 252, 255), (20, 72, 112)), black=((10, 34, 68), (172, 232, 255)),
                hl=(120, 222, 255), hl_edge=(192, 242, 255), label=(172, 216, 242), fx="snow"),
}

_cache: "collections.OrderedDict" = collections.OrderedDict()
_cache_lock = threading.Lock()
CACHE_SIZE = 4                  # a Galaxy GIF is ~1 MB; keep the memory small on a free host
_layers: dict = {}

LOG_LH = 14
LOG = [("PASS", "board.render() ok"), ("INFO", "engine.search depth=7"), ("PASS", "assert king_safe"),
       ("WARN", "slow frame 38ms"), ("PASS", "move.validate"), ("FAIL", "null ref at line 42"),
       ("INFO", "hash.lookup hit"), ("PASS", "clock.tick"), ("INFO", "net latency 31ms"),
       ("PASS", "rules.check ok"), ("WARN", "retry 1 of 3"), ("PASS", "state saved")]
LOG_PERIOD = len(LOG)
LOG_COLORS = {"PASS": (90, 255, 160), "INFO": (110, 200, 255), "WARN": (255, 200, 90), "FAIL": (255, 100, 100)}


def _mono(size: int):
    for name in ("DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return cr._font(size, True)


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
    sp_rng = random.Random(21)
    specks = [(sp_rng.uniform(4, BOARD - 4), sp_rng.random(), sp_rng.choice((1, 1, 2)), sp_rng.choice((1, 2, 3)), sp_rng.random())
              for _ in range(46)]
    bit_font = cr._font(13, True)
    log_font = _mono(11)
    tip_font = _mono(14)
    king = board.king(board.turn) if board.is_check() else None
    tip_text = "> " + (before.san(last) if animate else last.uci()) + " PASS" if last is not None else ""
    frames = []
    n = FRAMES
    for i in range(n):
        t = i / n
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
        elif theme["fx"] == "console":   # a debug console: scrolling log lines behind the pieces, CRT lines on top
            shift = t * LOG_PERIOD * LOG_LH
            for col_x, skip in ((LEFT + 6, 0), (LEFT + 262, 5)):
                for idx in range(-1, BOARD // LOG_LH + 2):
                    tag, msg_ = LOG[(idx + skip) % LOG_PERIOD]
                    y = TOP + idx * LOG_LH - shift
                    if y < TOP - 2 or y > TOP + BOARD - LOG_LH + 2:
                        continue
                    od.text((col_x, y), f"[{tag}]", font=log_font, fill=LOG_COLORS[tag] + (62,))
                    od.text((col_x + 46, y), msg_, font=log_font, fill=(170, 200, 190, 42))
            for ly in range(TOP, TOP + BOARD, 4):
                od.line((LEFT, ly, LEFT + BOARD, ly), fill=(0, 0, 0, 34))
        elif theme["fx"] in ("embers", "petals", "snow"):   # specks drifting across the board (whole loops, so the GIF repeats cleanly)
            for px, off, sp, size, ph in specks:
                if theme["fx"] == "embers":
                    k = 1 - ((t * sp + off) % 1.0)
                    x = LEFT + px + 9 * math.sin(2 * math.pi * (t * sp + ph))
                    y = TOP + k * (BOARD + 16) - 8
                    a = int(230 * min(1.0, k * 2.2) * (0.55 + 0.45 * math.sin(2 * math.pi * (t * 2 + ph))))
                    r = 0.8 + size * 0.5
                    col = (255, 150 + int(90 * k), 40)
                    od.ellipse((x - r, y - r, x + r, y + r), fill=col + (max(a, 25),))
                elif theme["fx"] == "snow":
                    k = (t * sp + off) % 1.0
                    x = LEFT + px + 6 * math.sin(2 * math.pi * (t * sp + ph))
                    y = TOP + k * (BOARD + 16) - 8
                    r = 0.9 + size * 0.5
                    od.ellipse((x - r, y - r, x + r, y + r), fill=(235, 248, 255, 215))
                else:
                    k = (t * sp + off) % 1.0
                    x = LEFT + px + 14 * math.sin(2 * math.pi * (t * sp + ph))
                    y = TOP + k * (BOARD + 16) - 8
                    ang = 2 * math.pi * (t * sp * 2 + ph)
                    w, h = 3 + size, 1.6 + size * 0.5
                    dx, dy = math.cos(ang) * w, math.sin(ang) * h
                    od.ellipse((x - abs(dx) - 1, y - abs(dy) - 1, x + abs(dx) + 1, y + abs(dy) + 1), fill=(255, 190, 212, 200))
        elif theme["fx"] == "grid":   # a glowing neon grid with a light bar sweeping down
            glow_a = int(46 + 26 * (math.sin(t * 2 * math.pi) + 1) / 2)
            for j in range(9):
                od.line((LEFT + j * TILE, TOP, LEFT + j * TILE, TOP + BOARD), fill=(255, 80, 210, glow_a), width=1)
                od.line((LEFT, TOP + j * TILE, LEFT + BOARD, TOP + j * TILE), fill=(80, 230, 255, glow_a), width=1)
            sy = TOP + t * BOARD
            for dy_, al in ((0, 70), (-3, 40), (3, 40), (-7, 18), (7, 18)):
                if TOP <= sy + dy_ <= TOP + BOARD:
                    od.line((LEFT, sy + dy_, LEFT + BOARD, sy + dy_), fill=(255, 120, 230, al), width=2)
        else:   # "rain": columns of 0s and 1s falling, like a terminal
            for col, off, sp, bits in rain:
                for row in range(5):
                    k = (t * sp + off - row * 0.045) % 1.0
                    y = TOP + k * (BOARD + 30) - 10
                    a = int(210 * (1 - row / 5) * (1 - abs(k - 0.5) * 0.6))
                    if TOP + 6 <= y <= TOP + BOARD - 6 and col < BOARD - 6:
                        od.text((LEFT + col, y), bits[row], font=bit_font, fill=(110, 255, 170, max(a, 20)), anchor="mm")
        pulse = (math.sin(t * 2 * math.pi * 2) + 1) / 2
        tips: list = []
        sliding_now = animate and i < SLIDE
        if last is not None:
            for sq in (last.from_square, last.to_square):
                x, y = sq_xy(sq)
                od.rectangle((x, y, x + TILE - 1, y + TILE - 1), fill=theme["hl"] + (int(55 + 80 * pulse),))
                od.rectangle((x, y, x + TILE - 1, y + TILE - 1), outline=theme["hl_edge"] + (int(120 + 130 * pulse),), width=3)
        if king is not None:
            x, y = sq_xy(king)
            od.ellipse((x + 4, y + 4, x + TILE - 5, y + TILE - 5), fill=(226, 60, 60, 150 + int(70 * pulse)))
            if theme["fx"] == "console":
                tips.append((king, "! CHECK", (255, 90, 90)))
        if theme["fx"] == "console" and last is not None:
            shown = tip_text if not sliding_now else tip_text[:max(1, int(len(tip_text) * (i + 1) / SLIDE))]
            tips.append((last.to_square, shown + ("_" if (sliding_now or i % 2 == 0) else " "), (110, 255, 170)))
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
        if tips:
            d = ImageDraw.Draw(img)
            for sq, text, color in tips:
                tw = int(d.textlength(text, font=tip_font)) + 12
                x, y = sq_xy(sq)
                bx = min(max(x + TILE // 2 - tw // 2, LEFT), LEFT + BOARD - tw)
                by = y - 24 if y - 24 >= TOP else y + TILE + 2
                d.rounded_rectangle((bx, by, bx + tw, by + 21), radius=4, fill=(4, 10, 14, 235),
                                    outline=color + (200 + int(55 * pulse),), width=1)
                d.text((bx + 6, by + 3), text, font=tip_font, fill=color)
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
    if skin in ims.IMAGE_SKINS:   # a picture board: one still image
        try:
            return ims.render(skin, game, flipped, fill), "png"
        except Exception as err:   # never lose the game over a cosmetic
            print(f"{skin} board failed:", type(err).__name__, err)
            return cr.board_png(game, flipped=flipped, fill=fill), "png"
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
