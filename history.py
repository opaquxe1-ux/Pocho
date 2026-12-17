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
               started: float, now: Optional[float] = None) -> dict:
        """Log a game. winner=None means it was ended without a winner."""
        now = time.time() if now is None else now
        entry = {
            "guild": int(guild_id), "channel": int(channel_id), "players": [int(p) for p in players],
            "winner": None if winner is None else int(winner),
            "start": int(started), "end": int(now),
        }
        self.games.append(entry)
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError as err:
            print(f"Couldn't write {self.path}: {err}")
        return entry

    # ---- lookups (per server) ----

    def _finished(self, guild_id: int):
        return [g for g in self.games if g["guild"] == guild_id and g["winner"] is not None]

    def stats(self, guild_id: int, uid: int) -> dict:
        mine = [g for g in self._finished(guild_id) if uid in g["players"]]
        wins = sum(1 for g in mine if g["winner"] == uid)
        return {
            "games": len(mine), "wins": wins,
            "rate": round(100 * wins / len(mine)) if mine else 0,
            "last": mine[-1] if mine else None,
        }

    def leaderboard(self, guild_id: int, limit: int = 10) -> list[tuple[int, int, int]]:
        """[(user id, wins, games)], best first."""
        wins: dict[int, int] = {}
        games: dict[int, int] = {}
        for g in self._finished(guild_id):
            for p in g["players"]:
                games[p] = games.get(p, 0) + 1
            wins[g["winner"]] = wins.get(g["winner"], 0) + 1
        rows = [(u, wins.get(u, 0), n) for u, n in games.items()]
        rows.sort(key=lambda r: (-r[1], -(r[1] / r[2]), r[2], r[0]))
        return rows[:limit]

    def recent(self, guild_id: int, limit: int = 10) -> list[dict]:
        return [g for g in self.games if g["guild"] == guild_id][-limit:][::-1]
