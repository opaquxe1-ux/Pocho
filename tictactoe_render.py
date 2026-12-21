"""The Tic-Tac-Toe board as a picture, drawn with Pillow only (no Discord code)."""
import io
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter

import chess_render as cr

SIZE = 360            # final picture, in pixels
SS = 3                # drawn this many times bigger, then shrunk (smooth edges)
BG = (24, 27, 38)
PANEL = (34, 39, 55)
CELL = (44, 50, 70)
CELL_LAST = (58, 66, 92)
GRID = (96, 106, 140)
X_COL = (255, 92, 104)
O_COL = (84, 168, 255)
WIN = (255, 214, 64)
NUM = (92, 102, 134)


def render_cells(cells: list[int], win_line=None, last: Optional[int] = None, numbers: bool = True) -> bytes:
    """`cells` holds 9 values: 0 empty, 1 = X, 2 = O. `win_line` is the three winning cells, `last` the newest move."""
    s = SIZE * SS
    pad = 22 * SS
    gap = 10 * SS
    cell = (s - 2 * pad - 2 * gap) // 3
    img = Image.new("RGB", (s, s), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((6 * SS, 6 * SS, s - 6 * SS, s - 6 * SS), radius=26 * SS, fill=PANEL)
    glow = Image.new("RGB", (s, s), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    font = cr._font(30 * SS, True)

    def box(i: int):
        r, c = divmod(i, 3)
        x0 = pad + c * (cell + gap)
        y0 = pad + r * (cell + gap)
        return x0, y0, x0 + cell, y0 + cell

    for i in range(9):
        x0, y0, x1, y1 = box(i)
        d.rounded_rectangle((x0, y0, x1, y1), radius=16 * SS, fill=CELL_LAST if i == last else CELL)
        if win_line and i in win_line:
            d.rounded_rectangle((x0, y0, x1, y1), radius=16 * SS, outline=WIN, width=4 * SS)
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        m = cell * 0.27
        if cells[i] == 1:
            for dr in (d, gd):
                dr.line((cx - m, cy - m, cx + m, cy + m), fill=X_COL, width=int(cell * 0.14))
                dr.line((cx - m, cy + m, cx + m, cy - m), fill=X_COL, width=int(cell * 0.14))
            for dr in (d, gd):   # round the ends
                for px, py in ((cx - m, cy - m), (cx + m, cy + m), (cx - m, cy + m), (cx + m, cy - m)):
                    dr.ellipse((px - cell * 0.07, py - cell * 0.07, px + cell * 0.07, py + cell * 0.07), fill=X_COL)
        elif cells[i] == 2:
            r_ = cell * 0.30
            for dr in (d, gd):
                dr.ellipse((cx - r_, cy - r_, cx + r_, cy + r_), outline=O_COL, width=int(cell * 0.13))
        elif numbers:
            d.text((cx, cy), str(i + 1), font=font, fill=NUM, anchor="mm")
    # a soft glow behind the marks
    blur = glow.filter(ImageFilter.GaussianBlur(10 * SS))
    img = Image.blend(img, Image.composite(blur, img, blur.convert("L").point(lambda v: 255 if v > 8 else 0)), 0.0)
    from PIL import ImageChops
    img = ImageChops.add(img, blur.point(lambda v: int(v * 0.35)))
    d = ImageDraw.Draw(img)
    if win_line:   # a bar through the three winning cells
        a, b = box(win_line[0]), box(win_line[2])
        ax, ay = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
        bx, by = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        dx, dy = bx - ax, by - ay
        n = max((dx * dx + dy * dy) ** 0.5, 1)
        ex, ey = dx / n * cell * 0.42, dy / n * cell * 0.42
        d.line((ax - ex, ay - ey, bx + ex, by + ey), fill=WIN, width=int(cell * 0.07))
        for px, py in ((ax - ex, ay - ey), (bx + ex, by + ey)):
            d.ellipse((px - cell * 0.035, py - cell * 0.035, px + cell * 0.035, py + cell * 0.035), fill=WIN)
    out = img.resize((SIZE, SIZE), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()
