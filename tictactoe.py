"""Tic-tac-toe: the rules and the bot's brain (no Discord code).

Cells are numbered 1 to 9 left to right, top to bottom (0 to 8 inside the code). X moves first.
"""
import random
import time
from typing import Optional

from twoplayer import GameError, TwoPlayerGame

LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
MARK = {1: "❌", 2: "⭕"}
NAME = {1: "X", 2: "O"}


def winning_line(cells: list[int]) -> Optional[tuple[int, int, int]]:
    for a, b, c in LINES:
        if cells[a] and cells[a] == cells[b] == cells[c]:
            return (a, b, c)
    return None


class TicTacToeGame(TwoPlayerGame):
    NAME = "tic-tac-toe"

    def __init__(self, first: int, second: int, channel_id: int):
        super().__init__(first, second, channel_id)
        self.cells = [0] * 9
        self.win_cells: tuple = ()
        self.last_cell = None

    def mark_of(self, uid: int) -> int:
        return 1 if uid == self.first else 2

    def free(self) -> list[int]:
        return [i for i, v in enumerate(self.cells) if not v]

    def place(self, uid: int, cell: int) -> None:
        self.check_turn(uid)
        if not 0 <= cell < 9:
            raise GameError("Pick a cell from 1 to 9.")
        if self.cells[cell]:
            raise GameError(f"Cell {cell + 1} is taken.")
        self.cells[cell] = self.mark_of(uid)
        self.last_cell = cell
        self.moves.append(cell)
        self.last_move_at = time.time()
        line = winning_line(self.cells)
        if line:
            self.win_cells = line
            self.win_for(uid, "three in a row")
        elif len(self.moves) == 9:
            self.result, self.reason = "draw", "a full board"

    def move_list(self) -> str:
        return " ".join(str(c + 1) for c in self.moves)

    @classmethod
    def from_dict(cls, d: dict) -> "TicTacToeGame":
        game = cls(int(d["players"][0]), int(d["players"][1]), int(d["channel_id"]))
        for cell in d.get("moves", []):
            game.place(game.to_move, int(cell))
        game.load_common(d)
        return game


# ---------------------------------------------------------------- the bot
_memo: dict = {}


def _negamax(cells: list[int], turn: int) -> int:
    """Best result for the player `turn` who is about to move: +1 they win, 0 draw, -1 they lose (perfect play)."""
    key = (tuple(cells), turn)
    if key in _memo:
        return _memo[key]
    if winning_line(cells):
        v = -1                      # the player who just moved has already won
    elif all(cells):
        v = 0
    else:
        v = -2
        for i in range(9):
            if not cells[i]:
                cells[i] = turn
                v = max(v, -_negamax(cells, 3 - turn))
                cells[i] = 0
    _memo[key] = v
    return v


def choose_cell(game: TicTacToeGame, level: str = "medium", rng: Optional[random.Random] = None) -> int:
    """easy plays at random half the time, medium a fifth of the time, hard and expert never slip."""
    rng = rng or random
    free = game.free()
    slip = {"easy": 0.5, "medium": 0.2}.get(level, 0.0)
    if rng.random() < slip:
        return rng.choice(free)
    turn = game.mark_of(game.to_move)
    cells = list(game.cells)
    scores = {}
    for i in free:
        cells[i] = turn
        scores[i] = -_negamax(cells, 3 - turn)
        cells[i] = 0
    top = max(scores.values())
    return rng.choice([i for i, sc in scores.items() if sc == top])
