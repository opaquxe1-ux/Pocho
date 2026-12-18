"""Finished-game history, win stats and leaderboards (no Discord code)."""
import json
import os
import time
from typing import Optional


class GameHistory:
    """Saved as one JSON line per game, so the file only ever grows by appending."""

    def __init__(self, path: str):
        self.path = path
        self.games: list[dict] = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        self.games.append(json.loads(line))
                    except ValueError:
                        continue
        except FileNotFoundError:
            pass
        except OSError as err:
            print(f"Couldn't read {path}: {err}.")

    def record(self, guild_id: int, channel_id: int, players: list[int], winner: Optional[int],
               started: float, now: Optional[float] = None, ranked: bool = False) -> dict:
        """Log a game. winner=None means it was ended without a winner."""
        now = time.time() if now is None else now
        entry = {
            "guild": int(guild_id), "channel": int(channel_id), "players": [int(p) for p in players],
            "winner": None if winner is None else int(winner),
            "start": int(started), "end": int(now),
        }
        if ranked:
            entry["ranked"] = True
        return self._append(entry)

    def _append(self, entry: dict) -> dict:
        self.games.append(entry)
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError as err:
            print(f"Couldn't write {self.path}: {err}")
        return entry

    def adjust(self, guild_id: int, uid: int, wins: int = 0, losses: int = 0,
               now: Optional[float] = None) -> dict:
        """Owner tool: add (or, with negative numbers, remove) wins and losses for a player."""
        return self._append({"type": "adjust", "guild": int(guild_id), "user": int(uid),
                             "wins": int(wins), "losses": int(losses),
                             "end": int(time.time() if now is None else now)})

    def reset(self, guild_id: int, uid: int, now: Optional[float] = None) -> dict:
        """Owner tool: wipe a player's stats in this server."""
        return self._append({"type": "reset", "guild": int(guild_id), "user": int(uid),
                             "end": int(time.time() if now is None else now)})

    # ---- lookups (per server) ----

    def _totals(self, guild_id: int) -> dict[int, dict]:
        """Replay the log: {user id: {"wins", "games", "last"}}."""
        totals: dict[int, dict] = {}

        def row(uid):
            return totals.setdefault(uid, {"wins": 0, "games": 0, "last": None})

        for e in self.games:
            if e["guild"] != guild_id:
                continue
            kind = e.get("type", "game")
            if kind == "game" and bool(e.get("ranked")):
                continue  # ranked games are counted separately (see Ratings)
            if kind == "game" and e["winner"] is not None:
                for p in e["players"]:
                    r = row(p)
                    r["games"] += 1
                    r["last"] = e
                row(e["winner"])["wins"] += 1
            elif kind == "adjust":
                r = row(e["user"])
                r["wins"] = max(0, r["wins"] + e["wins"])
                r["games"] = max(r["wins"], r["games"] + e["wins"] + e["losses"])
            elif kind == "reset":
                totals.pop(e["user"], None)
        return totals

    def stats(self, guild_id: int, uid: int) -> dict:
        r = self._totals(guild_id).get(uid) or {"wins": 0, "games": 0, "last": None}
        return {
            "games": r["games"], "wins": r["wins"],
            "rate": round(100 * r["wins"] / r["games"]) if r["games"] else 0,
            "last": r["last"],
        }

    def leaderboard(self, guild_id: int, limit: int = 10) -> list[tuple[int, int, int]]:
        """[(user id, wins, games)], best first."""
        rows = [(u, r["wins"], r["games"]) for u, r in self._totals(guild_id).items() if r["games"]]
        rows.sort(key=lambda r: (-r[1], -(r[1] / r[2]), r[2], r[0]))
        return rows[:limit]

    def recent(self, guild_id: int, limit: int = 10) -> list[dict]:
        games = [g for g in self.games if g["guild"] == guild_id and g.get("type", "game") == "game"]
        return games[-limit:][::-1]

    def recent_ranked(self, limit: int = 10) -> list[dict]:
        games = [g for g in self.games if g.get("type", "game") == "game" and g.get("ranked")]
        return games[-limit:][::-1]
