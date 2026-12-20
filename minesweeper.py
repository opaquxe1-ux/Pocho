"""Minesweeper: the board logic, tile parsing and saved stats (no Discord code)."""
import json
import os
import random
import re
import tempfile
import time
from typing import Optional

LEVELS = {"easy": (9, 9, 10), "medium": (12, 12, 25), "hard": (16, 16, 40)}  # rows, columns, mines
COLS = "abcdefghijklmnop"
MAX_CELLS_PER_MOVE = 30
TOKEN_A = re.compile(r"^([a-z])(\d{1,2})$")
TOKEN_B = re.compile(r"^(\d{1,2})([a-z])$")


class MineError(Exception):
    """A move that can't be made; the text is shown to the player."""


class Board:
    def __init__(self, level: str = "easy", rng: Optional[random.Random] = None):
        if level not in LEVELS:
            raise MineError("Pick easy, medium or hard.")
        self.level = level
        self.rows, self.cols, self.mine_count = LEVELS[level]
        self.rng = rng or random.Random()
        self.mines: Optional[set] = None      # placed on the first reveal, so it is always safe
        self.revealed: set = set()
        self.flags: set = set()
        self.status = "playing"               # playing | won | lost
        self.hit: Optional[tuple] = None
        self.started: Optional[float] = None
        self.ended: Optional[float] = None

    # ---- helpers ----
    def inside(self, r: int, c: int) -> bool:
        return 0 <= r < self.rows and 0 <= c < self.cols

    def neighbors(self, r: int, c: int):
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if (dr or dc) and self.inside(r + dr, c + dc):
                    yield r + dr, c + dc

    def count(self, r: int, c: int) -> int:
        return sum(1 for n in self.neighbors(r, c) if n in (self.mines or ()))

    @property
    def flags_left(self) -> int:
        return self.mine_count - len(self.flags)

    def seconds(self, now: Optional[float] = None) -> int:
        if self.started is None:
            return 0
        end = self.ended if self.ended is not None else (time.time() if now is None else now)
        return max(0, int(end - self.started))

    def _place(self, safe: tuple) -> None:
        banned = {safe, *self.neighbors(*safe)}
        cells = [(r, c) for r in range(self.rows) for c in range(self.cols) if (r, c) not in banned]
        if len(cells) < self.mine_count:
            cells = [(r, c) for r in range(self.rows) for c in range(self.cols) if (r, c) != safe]
        self.mines = set(self.rng.sample(cells, self.mine_count))

    def _flood(self, start: tuple) -> None:
        stack = [start]
        while stack:
            r, c = stack.pop()
            if (r, c) in self.revealed or (r, c) in self.flags:
                continue
            self.revealed.add((r, c))
            if self.count(r, c) == 0:
                stack.extend(n for n in self.neighbors(r, c) if n not in self.revealed)

    def _finish_check(self, now: float) -> None:
        if self.status == "playing" and len(self.revealed) == self.rows * self.cols - self.mine_count:
            self.status = "won"
            self.ended = now
            self.flags = set(self.mines)

    # ---- moves ----
    def hidden_around(self, r: int, c: int) -> list:
        return [n for n in self.neighbors(r, c) if n not in self.revealed]

    def reveal(self, r: int, c: int, now: Optional[float] = None, chord: bool = True) -> Optional[str]:
        """Open a tile. Returns a short note when there was something to tell the player."""
        now = time.time() if now is None else now
        if self.status != "playing":
            raise MineError("This game is over.")
        cell = (r, c)
        label = name(cell)
        if cell in self.flags:
            return f"{label} has a flag, so I left it. Remove the flag first with `f {label}`."
        if cell in self.revealed:
            # Chording: an opened number with exactly that many flags around it opens the other tiles.
            if chord and self._chord(r, c, now):
                return None
            return f"{label} is already open."
        if self.mines is None:
            self._place(cell)
            self.started = now
        if cell in self.mines:
            self.status, self.hit, self.ended = "lost", cell, now
            return None
        self._flood(cell)
        self._finish_check(now)
        return None

    def _chord(self, r: int, c: int, now: float) -> bool:
        """Open the unflagged tiles around an opened number whose flags match it. True if it did."""
        n = self.count(r, c)
        near = self.hidden_around(r, c)
        flagged = [x for x in near if x in self.flags]
        todo = [x for x in near if x not in self.flags]
        if n == 0 or len(flagged) != n or not todo:
            return False
        for x in todo:
            if x in self.mines:
                self.status, self.hit, self.ended = "lost", x, now
                return True
            self._flood(x)
        self._finish_check(now)
        return True

    def toggle_flag(self, r: int, c: int, chordflag: bool = True) -> Optional[str]:
        """Flag or unflag a tile. On an opened number, flags all its mines when they are certain."""
        if self.status != "playing":
            raise MineError("This game is over.")
        cell = (r, c)
        label = name(cell)
        if cell in self.revealed:
            n = self.count(r, c)
            hidden = self.hidden_around(r, c)
            if chordflag and n and len(hidden) == n:
                todo = [x for x in hidden if x not in self.flags]
                if not todo:
                    return f"{label} is already open and its {n} mine{'s are' if n != 1 else ' is'} already flagged."
                if len(self.flags) + len(todo) > self.mine_count:
                    return f"You don't have enough flags left to flag around {label}."
                self.flags.update(todo)
                return f"Flagged {len(todo)} mine{'s' if len(todo) != 1 else ''} around {label}."
            return f"{label} is already open."
        if cell in self.flags:
            self.flags.discard(cell)
            return None
        if len(self.flags) >= self.mine_count:
            return f"You've used all {self.mine_count} flags. Remove one first."
        self.flags.add(cell)
        return None


def name(cell: tuple) -> str:
    return f"{COLS[cell[1]]}{cell[0] + 1}"


def parse_cells(text: str, board: Board) -> list[tuple]:
    """'b4 c5, 7d' -> [(3, 1), (4, 2), (6, 3)]. Raises MineError with a helpful message."""
    tokens = [t for t in re.split(r"[\s,]+", text.lower().strip()) if t]
    if not tokens:
        raise MineError("Say which tile, like `b4`.")
    if len(tokens) > MAX_CELLS_PER_MOVE:
        raise MineError(f"At most {MAX_CELLS_PER_MOVE} tiles at once.")
    cells = []
    for t in tokens:
        m = TOKEN_A.match(t)
        if m:
            col, row = m.group(1), int(m.group(2))
        else:
            m = TOKEN_B.match(t)
            if not m:
                raise MineError(f"`{t}` isn't a tile. Use a letter and a number, like `b4`.")
            row, col = int(m.group(1)), m.group(2)
        c, r = COLS.find(col), row - 1
        if c < 0 or c >= board.cols or r < 0 or r >= board.rows:
            raise MineError(f"`{t}` is off the board. Letters go A to {COLS[board.cols - 1].upper()}, "
                            f"numbers 1 to {board.rows}.")
        if (r, c) not in cells:
            cells.append((r, c))
    return cells


def looks_like_cells(text: str) -> bool:
    """True when the whole message is just tile names (used for typing 'b4' with no command)."""
    tokens = [t for t in re.split(r"[\s,]+", text.lower().strip()) if t]
    return bool(tokens) and len(tokens) <= MAX_CELLS_PER_MOVE and all(
        TOKEN_A.match(t) or TOKEN_B.match(t) for t in tokens
    )


class MineStats:
    """Wins, games and best time for each player and level. Saved as one small JSON file."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def record(self, uid: int, level: str, won: bool, seconds: int) -> bool:
        """Log a finished game. Returns True when it is a new personal best."""
        entry = self.data.setdefault(str(int(uid)), {}).setdefault(level, {"games": 0, "wins": 0, "best": None})
        entry["games"] += 1
        record = False
        if won:
            entry["wins"] += 1
            if entry["best"] is None or seconds < entry["best"]:
                record = True
                entry["best"] = seconds
        self._save()
        return record

    def get(self, uid: int) -> dict:
        return self.data.get(str(int(uid)), {})

    def most_wins(self, limit: int = 10) -> list[tuple[int, int, int, dict]]:
        """(user id, total wins, total games, wins per level), most wins first."""
        rows = []
        for uid, levels in self.data.items():
            wins = sum(e.get("wins", 0) for e in levels.values())
            games = sum(e.get("games", 0) for e in levels.values())
            if wins:
                rows.append((int(uid), wins, games, {lv: e.get("wins", 0) for lv, e in levels.items() if e.get("wins")}))
        rows.sort(key=lambda r: (-r[1], r[2], r[0]))
        return rows[:limit]

    def best_times(self, level: str, limit: int = 10) -> list[tuple[int, int, int]]:
        """(user id, best seconds, wins), fastest first."""
        rows = [
            (int(uid), lv[level]["best"], lv[level]["wins"])
            for uid, lv in self.data.items()
            if level in lv and lv[level].get("best") is not None
        ]
        rows.sort(key=lambda r: (r[1], r[0]))
        return rows[:limit]


SETTING_NAMES = {
    "chording": "chording", "chord": "chording",
    "chordflag": "chordflag", "chordflagging": "chordflag", "flagchord": "chordflag", "chordflags": "chordflag",
}
DEFAULT_SETTINGS = {"chording": True, "chordflag": True}


class MineSettings:
    """Each player's own Minesweeper switches (chording and chord flagging). Both default to on."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def get(self, uid: int) -> dict:
        mine = self.data.get(str(int(uid)), {})
        return {k: bool(mine.get(k, default)) for k, default in DEFAULT_SETTINGS.items()}

    def set(self, uid: int, key: str, value: bool) -> None:
        self.data.setdefault(str(int(uid)), {})[key] = bool(value)
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")


def format_time(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds >= 60 else f"{seconds}s"
