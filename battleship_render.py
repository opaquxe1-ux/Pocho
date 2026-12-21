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

K = 4   # ship sprites are drawn this many times bigger, then shrunk, so the edges are smooth


def _shade(col, f):
    return tuple(max(0, min(255, int(v * f))) for v in col)


def _sprite(name: str, n: int, sunk: bool) -> Image.Image:
    """A top-down warship lying left to right (bow on the right), n cells long."""
    L, H = n * CELL * K, CELL * K
    im = Image.new("RGBA", (L, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    hull = (96, 108, 122) if not sunk else (52, 54, 60)
    deck = (136, 148, 160) if not sunk else (70, 72, 78)
    dark = _shade(hull, 0.6)
    metal = (58, 66, 78) if not sunk else (36, 38, 44)
    m = int(H * 0.16)                       # margin above and below the hull
    top, bot, mid = m, H - m, H // 2
    stern, bow = int(H * 0.08), L - int(H * 0.06)
    tip = int(H * 0.42)                     # how long the pointed bow is
    sub = name == "Submarine"
    if sub:                                  # a rounded black-grey tube
        top, bot = int(H * 0.26), int(H * 0.74)
        d.rounded_rectangle((stern, top, bow, bot), radius=(bot - top) // 2, fill=hull)
        d.rounded_rectangle((stern + 6 * K, top + 6 * K, bow - 6 * K, bot - 6 * K), radius=(bot - top) // 2, fill=deck)
        d.line((stern + H // 2, mid, bow - H // 2, mid), fill=dark, width=2 * K)
    else:
        poly = [(stern, top + int(H * 0.04)), (bow - tip, top), (bow, mid), (bow - tip, bot), (stern, bot - int(H * 0.04))]
        d.polygon(poly, fill=hull)
        inset = 5 * K
        d.polygon([(stern + inset, top + inset), (bow - tip, top + inset), (bow - inset * 2, mid), (bow - tip, bot - inset),
                   (stern + inset, bot - inset)], fill=deck)

    def turret(cx, r=0.17):
        rr = int(H * r)
        d.ellipse((cx - rr, mid - rr, cx + rr, mid + rr), fill=metal, outline=dark, width=K)
        d.line((cx, mid, cx + int(rr * 2.1), mid), fill=_shade(metal, 0.7), width=int(H * 0.07))   # the gun barrel

    def tower(cx, w=0.34, h=0.3):
        w, h = int(H * w), int(H * h)
        d.rounded_rectangle((cx - w // 2, mid - h // 2, cx + w // 2, mid + h // 2), radius=3 * K, fill=_shade(deck, 1.18),
                            outline=dark, width=K)

    unit = CELL * K
    if name == "Carrier":                    # flat flight deck with a runway line, a side island and parked planes
        d.line((stern + 12 * K, mid, bow - tip - 8 * K, mid), fill=(235, 235, 225) if not sunk else (110, 110, 105), width=K)
        for i in range(1, n - 1):
            x = int(unit * (i + 0.2))
            d.line((x, mid - int(H * 0.2), x + int(H * 0.12), mid - int(H * 0.2)), fill=metal, width=3 * K)
        tower(int(unit * (n * 0.55)), 0.3, 0.22)
        im2 = ImageDraw.Draw(im)
        im2.rectangle((int(unit * (n * 0.55)) - int(H * 0.15), top + 3 * K, int(unit * (n * 0.55)) + int(H * 0.15), top + 9 * K), fill=metal)
        for x in (unit * 0.9, unit * 1.5, unit * (n - 1.9)):
            px = int(x)
            d.polygon([(px, bot - 12 * K), (px + 18 * K, bot - 6 * K), (px, bot - 3 * K - 3 * K)], fill=metal)
    elif name == "Battleship":               # three big turrets and a bridge
        turret(int(unit * 0.95)); turret(int(unit * 1.75)); turret(int(unit * (n - 1.15)))
        tower(int(unit * 2.5), 0.26, 0.34)
    elif name == "Cruiser":
        turret(int(unit * 0.9), 0.15); turret(int(unit * (n - 0.9)), 0.15)
        tower(int(unit * n * 0.5), 0.26, 0.32)
    elif name == "Submarine":                # conning tower
        rr = int(H * 0.15)
        cx = int(unit * n * 0.58)
        d.ellipse((cx - int(H * 0.28), mid - rr, cx + int(H * 0.28), mid + rr), fill=_shade(hull, 1.25), outline=dark, width=K)
        d.line((cx + int(H * 0.04), mid, cx + int(H * 0.04), mid - int(H * 0.0)), fill=dark, width=K)
    else:                                    # Destroyer: one gun, a small bridge
        turret(int(unit * (n - 0.95)), 0.14)
        tower(int(unit * 0.8), 0.24, 0.3)
    if sunk:                                 # a dark smudge so a wreck is obvious
        d.line((stern + 8 * K, top + 4 * K, bow - tip, bot - 4 * K), fill=(18, 18, 20), width=2 * K)
    return im.resize((n * CELL, CELL), Image.LANCZOS)


def _ship(img: Image.Image, ox: int, oy: int, ship: dict, sunk: bool) -> None:
    cells = sorted(ship["cells"])
    spr = _sprite(ship["name"], len(cells), sunk)
    vertical = len(cells) > 1 and cells[1] - cells[0] == SIZE
    x, y = ox + (cells[0] % SIZE) * CELL, oy + (cells[0] // SIZE) * CELL
    if vertical:
        spr = spr.rotate(-90, expand=True)   # the bow now points down
    img.paste(spr, (x, y), spr)


def _board(img: Image.Image, draw: ImageDraw.ImageDraw, ox: int, oy: int, title: str, game: BattleshipGame, idx: int, show_ships: bool,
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
        _ship(img, ox, oy, ship, sunk)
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
        _board(img, d, ox, MARGIN_T, f"{names[idx]}'s waters", game, idx, reveal,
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
    _board(img, d, MARGIN_L, MARGIN_T, f"Your fleet ({name})", game, idx, True, last if shooter is not None and 1 - shooter == idx else None,
           cr._font(16, True), cr._font(12, True))
    return _png(img)
