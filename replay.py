"""Replay pictures: a finished game played back as an animated GIF (Pillow only, no Discord code)."""
import io
from typing import Optional

from PIL import Image, ImageDraw

import chess_render as cr
import chessgame as cg
import fourrow as fr
import fourrow_render as frr
import battleship as bsl
import battleship_render as bsr
import tictactoe as tt

MAX_FRAMES = 120
MAX_WIDTH = 560
STEP_MS = 700
END_MS = 3500


def _gif(images: list[Image.Image], last_ms: int = END_MS) -> bytes:
    """Frames -> a looping GIF with one shared colour table; the last frame stays up longer."""
    images = [im.convert("RGB") for im in images]
    if images[0].width > MAX_WIDTH:
        h = round(images[0].height * MAX_WIDTH / images[0].width)
        images = [im.resize((MAX_WIDTH, h), Image.LANCZOS) for im in images]
    sample = Image.new("RGB", (images[0].width * 3, images[0].height))
    for j, idx in enumerate((0, len(images) // 2, len(images) - 1)):
        sample.paste(images[idx], (j * images[0].width, 0))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    out = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    durations = [STEP_MS] * (len(out) - 1) + [last_ms]
    buf = io.BytesIO()
    out[0].save(buf, "GIF", save_all=True, append_images=out[1:], duration=durations, loop=0, disposal=1, optimize=False)
    return buf.getvalue()


def _png_to_image(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def _steps(n: int) -> list[int]:
    """Which move counts to draw (0 = the start). Long games skip some so the GIF stays small."""
    every = max(1, -(-n // MAX_FRAMES))
    steps = list(range(0, n + 1, every))
    if steps[-1] != n:
        steps.append(n)
    return steps


def chess_replay(rec: dict) -> bytes:
    white, black = rec["players"]
    steps = _steps(len(rec["moves"]))
    frames = []
    game = cg.ChessGame(white, black, 0)
    done = 0
    for n in steps:
        while done < n:
            mv = rec["moves"][done]
            game.board.push_uci(mv)
            game.moves.append(mv)
            done += 1
        frames.append(_png_to_image(cr.board_png(game)))
    return _gif(frames)


def fourrow_replay(rec: dict) -> bytes:
    red, yellow = rec["players"]
    steps = _steps(len(rec["moves"]))
    frames = []
    game = fr.FourRowGame(red, yellow, 0)
    done = 0
    for n in steps:
        while done < n:
            game.drop(game.to_move, int(rec["moves"][done]))
            done += 1
        frames.append(_png_to_image(frr.render(game)))
    return _gif(frames)


def _ttt_image(cells: list[int], line=None, title: str = "") -> Image.Image:
    size, pad = 330, 15
    img = Image.new("RGB", (size, size), (30, 34, 46))
    d = ImageDraw.Draw(img)
    cell = (size - 2 * pad) // 3
    for k in (1, 2):
        d.line((pad + k * cell, pad, pad + k * cell, size - pad), fill=(120, 130, 160), width=4)
        d.line((pad, pad + k * cell, size - pad, pad + k * cell), fill=(120, 130, 160), width=4)
    for i, v in enumerate(cells):
        r, c = divmod(i, 3)
        x0, y0 = pad + c * cell, pad + r * cell
        cx, cy = x0 + cell // 2, y0 + cell // 2
        col = (255, 214, 64) if line and i in line else None
        if v == 1:
            col = col or (236, 84, 84)
            d.line((cx - 26, cy - 26, cx + 26, cy + 26), fill=col, width=9)
            d.line((cx - 26, cy + 26, cx + 26, cy - 26), fill=col, width=9)
        elif v == 2:
            col = col or (84, 150, 236)
            d.ellipse((cx - 28, cy - 28, cx + 28, cy + 28), outline=col, width=9)
    return img


def tictactoe_replay(rec: dict) -> bytes:
    cells = [0] * 9
    frames = [_ttt_image(cells)]
    for k, cell in enumerate(rec["moves"]):
        cells[int(cell)] = 1 if k % 2 == 0 else 2
        frames.append(_ttt_image(cells, tt.winning_line(cells) if k == len(rec["moves"]) - 1 else None))
    return _gif(frames)


def battleship_replay(rec: dict, names: tuple[str, str]) -> bytes:
    a, b = rec["players"]
    game = bsl.BattleshipGame(a, b, 0)
    game.fleets = rec["extra"]["fleets"]
    moves = rec["moves"]
    steps = _steps(len(moves))
    frames = []
    done = 0
    for n in steps:
        while done < n:
            game.fire(game.to_move, int(moves[done]))
            done += 1
        frames.append(_png_to_image(bsr.render_public(game, names, reveal=True)))
    return _gif(frames)


def build(rec: dict, names: tuple[str, str] = ("Player 1", "Player 2")) -> bytes:
    kind = rec["kind"]
    if kind == "chess":
        return chess_replay(rec)
    if kind == "4row":
        return fourrow_replay(rec)
    if kind == "ttt":
        return tictactoe_replay(rec)
    if kind == "bs":
        return battleship_replay(rec, names)
    raise ValueError("unknown game")
