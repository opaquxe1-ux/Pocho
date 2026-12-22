"""The daily chess puzzle: which puzzle is today's, checking answers, and who solved it (no Discord code).

Every puzzle is a "mate in 2" with exactly one first move that forces checkmate (checked when the list was made).
You answer with that first move only. The list itself lives in puzzles_data.py (it has to be a .py file so `P update` ships it).
"""
import datetime
import json
import os
import tempfile
import time
from typing import Optional

import chess

from puzzles_data import PUZZLES

EPOCH = datetime.date(2026, 1, 1)
PIECE_NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}


def today(now: Optional[float] = None) -> str:
    """The puzzle day (UTC), like '2026-12-21'."""
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))


def day_number(day: str) -> int:
    """1 for 2026-01-01, 2 for the next day, and so on."""
    return (datetime.date.fromisoformat(day) - EPOCH).days + 1


def next_reset(now: Optional[float] = None) -> int:
    now = time.time() if now is None else now
    return int(now // 86400) * 86400 + 86400


def puzzle_for(day: str) -> dict:
    fen, move, reply, mate = PUZZLES[(day_number(day) - 1) % len(PUZZLES)]
    return {"day": day, "number": day_number(day), "fen": fen, "move": move, "reply": reply, "mate": mate}


def side_to_move(puzzle: dict) -> str:
    return "White" if chess.Board(puzzle["fen"]).turn == chess.WHITE else "Black"


def hint(puzzle: dict) -> str:
    board = chess.Board(puzzle["fen"])
    return PIECE_NAMES[board.piece_at(chess.Move.from_uci(puzzle["move"]).from_square).piece_type]


def parse_move(board: "chess.Board", text: str) -> Optional["chess.Move"]:
    """A legal move from text like Qh5, Nxe5+, O-O, or d1h5. None when it isn't a legal move here."""
    text = text.strip().replace("0-0-0", "O-O-O").replace("0-0", "O-O").rstrip("+#!?")
    if not text:
        return None
    for attempt in (lambda: board.parse_san(text), lambda: board.parse_san(text[:1].upper() + text[1:]),
                    lambda: chess.Move.from_uci(text.lower())):
        try:
            move = attempt()
        except ValueError:
            continue
        if move in board.legal_moves:
            return move
    return None


def check_answer(puzzle: dict, text: str) -> str:
    """'solved', 'wrong' or 'illegal' (not a legal move, so it doesn't count as a try)."""
    board = chess.Board(puzzle["fen"])
    move = parse_move(board, text)
    if move is None:
        return "illegal"
    return "solved" if move.uci() == puzzle["move"] else "wrong"


def solution_lines(puzzle: dict) -> str:
    """The answer, with one example of how the mate goes."""
    board = chess.Board(puzzle["fen"])
    first = board.san(chess.Move.from_uci(puzzle["move"]))
    board.push_uci(puzzle["move"])
    reply = board.san(chess.Move.from_uci(puzzle["reply"]))
    board.push_uci(puzzle["reply"])
    mate = board.san(chess.Move.from_uci(puzzle["mate"]))
    return f"**{first}**, and for example after {reply} comes {mate}"


class PuzzleStats:
    """data = {"days": {day: {uid: {"tries": n, "solved_at": ts or None}}}, "players": {uid: {"solved", "last", "streak", "best"}}}"""

    KEEP_DAYS = 30

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"days": {}, "players": {}}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data["days"] = loaded.get("days", {}) or {}
                self.data["players"] = loaded.get("players", {}) or {}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        try:
            directory = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def _entry(self, day: str, uid: int) -> dict:
        return self.data["days"].setdefault(day, {}).setdefault(str(int(uid)), {"tries": 0, "solved_at": None})

    def tries(self, day: str, uid: int) -> int:
        return int(self.data["days"].get(day, {}).get(str(int(uid)), {}).get("tries", 0))

    def solved(self, day: str, uid: int) -> bool:
        return self.data["days"].get(day, {}).get(str(int(uid)), {}).get("solved_at") is not None

    def add_try(self, day: str, uid: int) -> int:
        entry = self._entry(day, uid)
        entry["tries"] += 1
        for old in sorted(self.data["days"])[:-self.KEEP_DAYS]:
            del self.data["days"][old]
        self._save()
        return entry["tries"]

    def mark_solved(self, day: str, uid: int, now: Optional[float] = None) -> int:
        """Record a solve and return the player's streak (days in a row, today included)."""
        entry = self._entry(day, uid)
        if entry["solved_at"] is not None:
            return self.streak(uid, day)
        entry["solved_at"] = time.time() if now is None else now
        p = self.data["players"].setdefault(str(int(uid)), {"solved": 0, "last": "", "streak": 0, "best": 0})
        yesterday = (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
        p["streak"] = p["streak"] + 1 if p["last"] == yesterday else 1
        p["best"] = max(p["best"], p["streak"])
        p["last"] = day
        p["solved"] += 1
        self._save()
        return p["streak"]

    def streak(self, uid: int, day: Optional[str] = None) -> int:
        """The current streak, or 0 if the last solve was before yesterday."""
        p = self.data["players"].get(str(int(uid)))
        if not p:
            return 0
        day = day or today()
        yesterday = (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
        return p["streak"] if p["last"] in (day, yesterday) else 0

    def day_board(self, day: str, limit: int = 10) -> list[tuple[int, int, float]]:
        """[(uid, tries, solved_at)] for people who solved that day: fewest tries first, then earliest."""
        rows = [(int(u), e["tries"], e["solved_at"]) for u, e in self.data["days"].get(day, {}).items() if e.get("solved_at") is not None]
        rows.sort(key=lambda r: (r[1], r[2], r[0]))
        return rows[:limit]

    def all_time(self, limit: int = 10) -> list[tuple[int, int, int]]:
        """[(uid, puzzles solved, best streak)], most solved first."""
        rows = [(int(u), p["solved"], p["best"]) for u, p in self.data["players"].items() if p["solved"]]
        rows.sort(key=lambda r: (-r[1], -r[2], r[0]))
        return rows[:limit]
