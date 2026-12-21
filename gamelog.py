"""A saved list of finished games, for `P <game> history` and `P <game> replay` (no Discord code).

Every record keeps the players, the result and the moves, which is all a replay needs.
"""
import json
import os
import tempfile
import time
from typing import Optional

KEEP = 600   # newest finished games kept in total


class GameLog:
    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"next": 1, "games": []}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict) and isinstance(loaded.get("games"), list):
                self.data = {"next": int(loaded.get("next", 1)), "games": loaded["games"]}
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

    def add(self, kind: str, players, result: str, reason: str, moves: list, extra: Optional[dict] = None,
            channel: int = 0) -> int:
        rid = int(self.data["next"])
        self.data["next"] = rid + 1
        self.data["games"].append({"id": rid, "kind": kind, "players": [int(p) for p in players], "result": result,
                                   "reason": reason, "moves": list(moves), "extra": extra or {}, "t": time.time(),
                                   "channel": int(channel)})
        del self.data["games"][:-KEEP]
        self._save()
        return rid

    def get(self, rid: int) -> Optional[dict]:
        for g in self.data["games"]:
            if g["id"] == rid:
                return g
        return None

    def for_user(self, uid: int, kind: str, limit: int = 10) -> list[dict]:
        """The user's newest finished games of one kind (newest first)."""
        rows = [g for g in self.data["games"] if g["kind"] == kind and int(uid) in g["players"]]
        return rows[::-1][:limit]
