"""Shared pieces for two-player board games (no Discord code): who is who, resigning, going quiet, saving.

A game keeps `players = (first, second)` (negative ids are the bot, see chess_ai.BOT_IDS) and a `result`
of "p0" (the first player won), "p1" or "draw". Each game says what a move is and how it is saved.
"""
import json
import os
import tempfile
import time
from typing import Optional


class GameError(Exception):
    """A move or action that isn't allowed; the message is shown to the player."""


class TwoPlayerGame:
    NAME = "game"

    def __init__(self, first: int, second: int, channel_id: int):
        self.players = (first, second)
        self.channel_id = channel_id
        self.moves: list = []
        self.result: Optional[str] = None
        self.reason = ""
        self.last_move_at = time.time()
        self.msg_id = 0
        self.msg_channel = 0
        self.level = ""        # the bot's level when playing it (for rematches)
        self.thinking = False

    @property
    def first(self) -> int:
        return self.players[0]

    @property
    def second(self) -> int:
        return self.players[1]

    def opponent(self, uid: int) -> int:
        return self.second if uid == self.first else self.first

    def index_of(self, uid: int) -> int:
        return 0 if uid == self.first else 1

    @property
    def over(self) -> bool:
        return self.result is not None

    @property
    def to_move(self) -> int:
        return self.players[len(self.moves) % 2]

    @property
    def winner(self) -> Optional[int]:
        if self.result == "p0":
            return self.first
        if self.result == "p1":
            return self.second
        return None

    def check_turn(self, uid: int) -> None:
        if self.over:
            raise GameError("This game is over.")
        if uid not in self.players:
            raise GameError("You're not in this game.")
        if uid != self.to_move:
            raise GameError("It's not your turn.")

    def win_for(self, uid: int, reason: str) -> None:
        self.result = "p0" if uid == self.first else "p1"
        self.reason = reason

    def resign(self, uid: int) -> None:
        if self.over:
            raise GameError("This game is over.")
        if uid not in self.players:
            raise GameError("You're not in this game.")
        self.win_for(self.opponent(uid), "resignation")

    def forfeit_idle(self, seconds: float) -> bool:
        """The player to move has been quiet too long: they lose. True when that just happened."""
        if self.over or time.time() - self.last_move_at < seconds:
            return False
        self.win_for(self.opponent(self.to_move), "running out of time")
        return True

    # ---- saving (subclasses add their own data) ----
    def to_dict(self) -> dict:
        return {"players": list(self.players), "channel_id": self.channel_id, "moves": self.moves,
                "last_move_at": self.last_move_at, "msg_id": self.msg_id, "msg_channel": self.msg_channel,
                "level": self.level}

    def load_common(self, d: dict) -> None:
        self.last_move_at = float(d.get("last_move_at", time.time()))
        self.msg_id = int(d.get("msg_id", 0))
        self.msg_channel = int(d.get("msg_channel", 0))
        self.level = str(d.get("level", ""))


class GameStore:
    """Games in progress, saved after every change so a restart or redeploy doesn't lose them."""

    def __init__(self, path: str, cls):
        self.path = path
        self.cls = cls

    def load(self) -> list:
        games = []
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as err:
            print(f"Couldn't read {self.path}: {err}. Starting with no {self.cls.NAME} games.")
            return []
        for d in data if isinstance(data, list) else []:
            try:
                game = self.cls.from_dict(d)
            except (GameError, KeyError, ValueError, TypeError, IndexError):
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
