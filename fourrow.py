"""4 in a Row: the rules, saving, and nothing about Discord.

Seven columns, six rows. Players take turns dropping a disc into a column; four in a row (across, up or diagonally)
wins, a full board is a draw. Red moves first. Negative player ids are the bot (see chess_ai.BOT_IDS).
"""
import json
import os
import tempfile
import time
from typing import Optional

COLS, ROWS = 7, 6
RED, YELLOW = 1, 2
COLOR_NAMES = {RED: "Red", YELLOW: "Yellow"}
COLOR_EMOJI = {RED: "🔴", YELLOW: "🟡"}


class FourRowError(Exception):
    """A move or action that isn't allowed; the message is shown to the player."""


def find_four(cells: list[list[int]]) -> Optional[list[tuple[int, int]]]:
    """The four (row, col) cells of a win, or None. Row 0 is the bottom."""
    for r in range(ROWS):
        for c in range(COLS):
            p = cells[r][c]
            if not p:
                continue
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                line = [(r + dr * k, c + dc * k) for k in range(4)]
                if all(0 <= rr < ROWS and 0 <= cc < COLS and cells[rr][cc] == p for rr, cc in line):
                    return line
    return None


class FourRowGame:
    def __init__(self, red: int, yellow: int, channel_id: int):
        self.players = (red, yellow)
        self.channel_id = channel_id
        self.cells = [[0] * COLS for _ in range(ROWS)]     # cells[row][col], row 0 = bottom
        self.moves: list[int] = []                         # columns, 0-based, in order
        self.result: Optional[str] = None                  # "red", "yellow" or "draw"
        self.reason = ""
        self.win_cells: list[tuple[int, int]] = []
        self.last_move_at = time.time()
        self.msg_id = 0
        self.msg_channel = 0
        self.level = ""                                    # the bot's level when playing it (for rematches)
        self.thinking = False
        self.fill: dict = {}
        self.fill_note = ""

    # ---- who is who ----
    @property
    def red(self) -> int:
        return self.players[0]

    @property
    def yellow(self) -> int:
        return self.players[1]

    def color_of(self, uid: int) -> int:
        return RED if uid == self.red else YELLOW

    def opponent(self, uid: int) -> int:
        return self.yellow if uid == self.red else self.red

    @property
    def over(self) -> bool:
        return self.result is not None

    @property
    def to_move(self) -> int:
        return self.red if len(self.moves) % 2 == 0 else self.yellow

    @property
    def winner(self) -> Optional[int]:
        if self.result == "red":
            return self.red
        if self.result == "yellow":
            return self.yellow
        return None

    @property
    def last_cell(self) -> Optional[tuple[int, int]]:
        if not self.moves:
            return None
        col = self.moves[-1]
        for r in range(ROWS - 1, -1, -1):
            if self.cells[r][col]:
                return r, col
        return None

    def height(self, col: int) -> int:
        return sum(1 for r in range(ROWS) if self.cells[r][col])

    def open_columns(self) -> list[int]:
        return [c for c in range(COLS) if self.cells[ROWS - 1][c] == 0]

    def empty_cells(self) -> list[tuple[int, int]]:
        return [(r, c) for r in range(ROWS) for c in range(COLS) if not self.cells[r][c]]

    def move_list(self) -> str:
        return " ".join(str(c + 1) for c in self.moves)

    # ---- playing ----
    def drop(self, uid: int, col: int) -> int:
        """Drop a disc for `uid` into column `col` (0-based). Returns the row it landed in."""
        if self.over:
            raise FourRowError("This game is over.")
        if uid not in self.players:
            raise FourRowError("You're not in this game.")
        if uid != self.to_move:
            raise FourRowError("It's not your turn.")
        if not 0 <= col < COLS:
            raise FourRowError("Pick a column from 1 to 7.")
        row = self.height(col)
        if row >= ROWS:
            raise FourRowError(f"Column {col + 1} is full.")
        self.cells[row][col] = self.color_of(uid)
        self.moves.append(col)
        self.last_move_at = time.time()
        four = find_four(self.cells)
        if four:
            self.win_cells = four
            self.result = "red" if self.cells[four[0][0]][four[0][1]] == RED else "yellow"
            self.reason = "four in a row"
        elif len(self.moves) == ROWS * COLS:
            self.result, self.reason = "draw", "a full board"
        return row

    def resign(self, uid: int) -> None:
        if self.over:
            raise FourRowError("This game is over.")
        if uid not in self.players:
            raise FourRowError("You're not in this game.")
        self.result = "yellow" if uid == self.red else "red"
        self.reason = "resignation"

    def forfeit_idle(self, seconds: float) -> bool:
        """The player to move has been quiet too long: they lose. True when that just happened."""
        if self.over or time.time() - self.last_move_at < seconds:
            return False
        self.result = "yellow" if self.to_move == self.red else "red"
        self.reason = "running out of time"
        return True

    # ---- saving ----
    def to_dict(self) -> dict:
        return {"players": list(self.players), "channel_id": self.channel_id, "moves": self.moves,
                "last_move_at": self.last_move_at, "msg_id": self.msg_id, "msg_channel": self.msg_channel,
                "level": self.level}

    @classmethod
    def from_dict(cls, d: dict) -> "FourRowGame":
        game = cls(int(d["players"][0]), int(d["players"][1]), int(d["channel_id"]))
        for col in d.get("moves", []):
            game.drop(game.to_move, int(col))
        game.last_move_at = float(d.get("last_move_at", time.time()))
        game.msg_id = int(d.get("msg_id", 0))
        game.msg_channel = int(d.get("msg_channel", 0))
        game.level = str(d.get("level", ""))
        return game


class FourRowStore:
    """Games in progress, saved after every change so a restart or redeploy doesn't lose them."""

    def __init__(self, path: str):
        self.path = path

    def load(self) -> list[FourRowGame]:
        games = []
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as err:
            print(f"Couldn't read {self.path}: {err}. Starting with no 4 in a Row games.")
            return []
        for d in data if isinstance(data, list) else []:
            try:
                game = FourRowGame.from_dict(d)
            except (FourRowError, KeyError, ValueError, TypeError, IndexError):
                continue
            if not game.over:
                games.append(game)
        return games

    def save(self, games) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump([g.to_dict() for g in games if not g.over], f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")
