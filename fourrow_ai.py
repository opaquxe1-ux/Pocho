"""The 4 in a Row bot. Pure Python, no extra libraries.

Boards are bitboards (7 bits per column: 6 cells plus a spare bit on top). The search is negamax with alpha-beta
pruning, a transposition table and centre-first move ordering. Levels differ in how deep and how long it looks:

    easy    1 move ahead, often misses a block or an easy win, and plays a random move 4 times in 10
    medium  3 moves ahead, plays a random move about 1 time in 8
    hard    iterative deepening for up to 3 seconds
    expert  iterative deepening for up to 8 seconds (nearly perfect play, with a few near-best slips in the opening)
"""
import os
import random
import time
from typing import Optional

import fourrow as fr

COLS, ROWS = fr.COLS, fr.ROWS
H1 = ROWS + 1                                   # bits per column
ORDER = [3, 2, 4, 1, 5, 0, 6]                   # centre first: better pruning and better play
BOTTOM = sum(1 << (c * H1) for c in range(COLS))
BOARD_MASK = BOTTOM * ((1 << ROWS) - 1)         # every real cell
WIN_SCORE = 10_000

# (level) -> (max depth, seconds, chance of a random move)
LEVELS = {"easy": (1, 1.0, 0.40), "medium": (3, 2.0, 0.12), "hard": (12, 3.0, 0.0), "expert": (42, 8.0, 0.0)}


# Expert's opening slips: in its first 4 moves (8 or fewer pieces on the board) it picks a near-best move instead of the
# top one with this chance. Set the optional environment variable EXPERT_SLIP to 0 to switch it off (or 0.5 for more slips).
def _slip_chance() -> float:
    try:
        return max(0.0, min(1.0, float(os.environ.get("EXPERT_SLIP", "0.3"))))
    except ValueError:
        return 0.3


SLIP_MARGIN = 8        # a slip may be at most this many search points worse than the best move
SLIP_PIECES = 8        # slips only happen while the board has at most this many pieces


def _windows() -> list[int]:
    out = []
    for c in range(COLS):
        for r in range(ROWS):
            for dc, dr in ((1, 0), (0, 1), (1, 1), (1, -1)):
                cells = [(c + dc * k, r + dr * k) for k in range(4)]
                if all(0 <= cc < COLS and 0 <= rr < ROWS for cc, rr in cells):
                    out.append(sum(1 << (cc * H1 + rr) for cc, rr in cells))
    return out


WINDOWS = _windows()


def has_four(pos: int) -> bool:
    m = pos & (pos >> H1)
    if m & (m >> (2 * H1)):
        return True
    m = pos & (pos >> (H1 - 1))
    if m & (m >> (2 * (H1 - 1))):
        return True
    m = pos & (pos >> (H1 + 1))
    if m & (m >> (2 * (H1 + 1))):
        return True
    m = pos & (pos >> 1)
    return bool(m & (m >> 2))


def from_game(game: "fr.FourRowGame") -> tuple[int, int]:
    """(discs of the player to move, discs of the other player) as bitboards."""
    me, other = 0, 0
    to_move = game.color_of(game.to_move)
    for r in range(ROWS):
        for c in range(COLS):
            v = game.cells[r][c]
            if v == to_move:
                me |= 1 << (c * H1 + r)
            elif v:
                other |= 1 << (c * H1 + r)
    return me, other


def _playable(mask: int) -> list[tuple[int, int]]:
    """(column, bit) for every column that still has room, centre first."""
    moves = []
    possible = (mask + BOTTOM) & BOARD_MASK
    for c in ORDER:
        bit = possible & (((1 << H1) - 1) << (c * H1))
        if bit:
            moves.append((c, bit))
    return moves



def _evaluate(me: int, other: int) -> int:
    """How good the position looks for the player to move: open windows count more the fuller they are."""
    score = 0
    for w in WINDOWS:
        a, b = me & w, other & w
        if a and not b:
            n = bin(a).count("1")
            score += 1 if n == 1 else 5 if n == 2 else 25
        elif b and not a:
            n = bin(b).count("1")
            score -= 1 if n == 1 else 5 if n == 2 else 25
    centre = ((1 << ROWS) - 1) << (3 * H1)
    return score + 3 * (bin(me & centre).count("1") - bin(other & centre).count("1"))


class _Timeout(Exception):
    pass


class Searcher:
    def __init__(self, deadline: Optional[float]):
        self.deadline = deadline
        self.nodes = 0
        self.table: dict = {}

    def negamax(self, me: int, other: int, depth: int, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        if self.deadline is not None and (self.nodes & 1023) == 0 and time.time() > self.deadline:
            raise _Timeout
        mask = me | other
        moves = _playable(mask)
        if not moves:
            return 0                                          # full board: a draw
        for _, bit in moves:                                  # win right now?
            if has_four(me | bit):
                return WIN_SCORE - ply
        if depth <= 0:
            return _evaluate(me, other)
        key = (me, other, depth)
        hit = self.table.get(key)
        if hit is not None:
            value, flag = hit
            if flag == 0 or (flag == 1 and value >= beta) or (flag == -1 and value <= alpha):
                return value
        start_alpha = alpha
        best = -WIN_SCORE
        for _, bit in moves:
            score = -self.negamax(other, me | bit, depth - 1, -beta, -alpha, ply + 1)
            if score > best:
                best = score
            if best > alpha:
                alpha = best
            if alpha >= beta:
                break
        flag = -1 if best <= start_alpha else 1 if best >= beta else 0    # upper bound, lower bound or exact
        self.table[key] = (best, flag)
        return best


def _root_scores(me: int, other: int, depth: int, searcher: Searcher) -> dict[int, int]:
    scores = {}
    for col, bit in _playable(me | other):
        if has_four(me | bit):
            scores[col] = WIN_SCORE
            continue
        scores[col] = -searcher.negamax(other, me | bit, depth - 1, -WIN_SCORE, WIN_SCORE, 1)
    return scores


def choose_column(game: "fr.FourRowGame", level: str, rng: Optional[random.Random] = None) -> int:
    """The bot's move (a 0-based column) for the player to move."""
    rng = rng or random
    max_depth, seconds, blunder = LEVELS[level]
    me, other = from_game(game)
    open_cols = game.open_columns()
    if len(open_cols) == 1:
        return open_cols[0]
    # always take a win, and always block a loss (even the easy bot sees one move ahead)
    for col, bit in _playable(me | other):
        if has_four(me | bit) and not (level == "easy" and rng.random() < 0.25):   # the easy bot sometimes misses a win
            return col
    blocks = [col for col, bit in _playable(me | other) if has_four(other | bit)]
    if blocks and rng.random() >= blunder:
        return blocks[0]
    if rng.random() < blunder:
        return rng.choice(open_cols)
    deadline = time.time() + seconds if level in ("hard", "expert") else None
    searcher = Searcher(deadline)
    best_scores: dict[int, int] = {}
    for depth in range(1, max_depth + 1):
        try:
            scores = _root_scores(me, other, depth, searcher)
        except _Timeout:
            break
        best_scores = scores
        top = max(scores.values())
        if abs(top) >= WIN_SCORE - 60:                       # a forced win or loss is known: no need to look deeper
            break
        if deadline is None and depth >= max_depth:
            break
    if not best_scores:
        return rng.choice(open_cols)
    top = max(best_scores.values())
    if level == "expert" and bin(me | other).count("1") <= SLIP_PIECES and rng.random() < _slip_chance():
        sure_win = top >= WIN_SCORE - 60
        near = [c for c, v in best_scores.items() if 0 < c < COLS - 1 and v < top and v >= top - SLIP_MARGIN and v > -(WIN_SCORE - 60)
                and (not sure_win or v >= WIN_SCORE - 60)]
        if near:
            return rng.choice(near)
    choices = [c for c, s in best_scores.items() if s == top]
    if level in ("easy", "medium") and len(choices) > 1:
        return rng.choice(choices)              # the weaker bots vary their play among equally good moves
    return choices[0]
