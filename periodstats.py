"""Daily and weekly win counts for the leaderboards (no Discord code).

Days and weeks follow UTC: a day starts at 00:00 UTC and a week starts on Monday at 00:00 UTC. Only human-vs-human games
are counted (the caller leaves bot games out). Old periods are dropped so the file stays small.
"""
import json
import os
import tempfile
import time
from typing import Optional

KINDS = ("chess", "4row", "ttt", "bs", "pocho", "mafia")
KEEP_DAYS = 14
KEEP_WEEKS = 8
DAY = 86400


def day_key(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def week_key(now: float) -> str:
    return time.strftime("%G-W%V", time.gmtime(now))


def next_reset(period: str, now: float) -> int:
    """When the current day or week ends (unix seconds)."""
    midnight = int(now // DAY) * DAY
    if period == "daily":
        return midnight + DAY
    weekday = time.gmtime(now).tm_wday          # Monday is 0
    return midnight - weekday * DAY + 7 * DAY


class PeriodStats:
    """data = {"daily": {"2026-12-21": {"chess": {"<uid>": [wins, losses, draws]}}}, "weekly": {...}}"""

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"daily": {}, "weekly": {}}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                for key in ("daily", "weekly"):
                    if isinstance(loaded.get(key), dict):
                        self.data[key] = loaded[key]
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

    def _bump(self, kind: str, uid: int, slot: int, now: float) -> None:
        for period, key in (("daily", day_key(now)), ("weekly", week_key(now))):
            row = self.data[period].setdefault(key, {}).setdefault(kind, {}).setdefault(str(int(uid)), [0, 0, 0])
            row[slot] += 1

    def _prune(self) -> None:
        for period, keep in (("daily", KEEP_DAYS), ("weekly", KEEP_WEEKS)):
            for key in sorted(self.data[period])[:-keep]:
                del self.data[period][key]

    def record(self, kind: str, players, result: str, now: Optional[float] = None) -> None:
        """A two-player game: result is "p0", "p1" or "draw"."""
        now = time.time() if now is None else now
        players = [int(p) for p in players]
        for i, uid in enumerate(players):
            slot = 2 if result == "draw" else (0 if result == f"p{i}" else 1)
            self._bump(kind, uid, slot, now)
        self._prune()
        self._save()

    def record_winner(self, kind: str, players, winner: Optional[int], now: Optional[float] = None) -> None:
        """A game with any number of players and one winner (Pocho). No winner means nothing is counted."""
        if winner is None:
            return
        now = time.time() if now is None else now
        for uid in players:
            self._bump(kind, int(uid), 0 if int(uid) == int(winner) else 1, now)
        self._prune()
        self._save()

    def record_team(self, kind: str, players, winners, now: Optional[float] = None) -> None:
        """A game where several people can win together (Mafia)."""
        now = time.time() if now is None else now
        won = {int(u) for u in winners}
        for uid in players:
            self._bump(kind, int(uid), 0 if int(uid) in won else 1, now)
        self._prune()
        self._save()

    def board(self, kind: str, period: str, now: Optional[float] = None, limit: int = 10) -> list[tuple[int, int, int, int]]:
        """[(uid, wins, losses, draws)] for this day or week, best first. kind "all" adds every game together."""
        now = time.time() if now is None else now
        key = day_key(now) if period == "daily" else week_key(now)
        bucket = self.data[period].get(key, {})
        totals: dict[int, list[int]] = {}
        for k in (KINDS if kind == "all" else (kind,)):
            for uid, (w, l, d) in bucket.get(k, {}).items():
                t = totals.setdefault(int(uid), [0, 0, 0])
                t[0] += w; t[1] += l; t[2] += d
        rows = [(uid, w, l, d) for uid, (w, l, d) in totals.items()]
        rows.sort(key=lambda r: (-r[1], r[2], r[0]))
        return rows[:limit] if limit else rows

    def rank_of(self, kind: str, period: str, uid: int, now: Optional[float] = None) -> Optional[tuple[int, int, int]]:
        """(place, number of players, wins) for one person, or None when they haven't played in this period."""
        rows = self.board(kind, period, now, limit=0)
        for place, (u, w, l, d) in enumerate(rows, 1):
            if u == int(uid):
                return place, len(rows), w
        return None
