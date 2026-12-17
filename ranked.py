"""Ranked mode: fixed rules, Elo ratings and rank names (no Discord code)."""
import json
import os
import tempfile
from typing import Optional

# ---- the ranked rules (they can't be changed in ranked) --------------------
RATING_NAME = "Elo"
RANKED_MIN_PLAYERS = 2
RANKED_MAX_PLAYERS = 5
RANKED_DECKS = 2
RANKED_HAND_SIZE = 10
RANKED_TURN_SECONDS = 30
RANKED_POCHO_SECONDS = 15
RANKED_POCHO_PENALTY = 4  # cards: topped up from the deck and from the other players
DONATE_SECONDS = 20  # how long the other players have to give a card or keep it

# ---- ratings ----------------------------------------------------------------
START_ELO = 1000
K_TOTAL = 40.0  # what the winner gains in total from an evenly matched game
LEAVE_PENALTY = 20  # extra Elo lost for leaving a game, or being removed for idling

# (name, lowest Elo). Champion is numbered: Champion #1 is the highest rated.
RANKS = [
    ("Copper", 0),
    ("Bronze", 1100),
    ("Silver", 1250),
    ("Gold", 1400),
    ("Platinum", 1550),
    ("Emerald", 1700),
    ("Diamond", 1850),
    ("Champion", 2000),
]


def tier_for(elo: int) -> str:
    name = RANKS[0][0]
    for rank, low in RANKS:
        if elo >= low:
            name = rank
    return name


class Ratings:
    """Global (not per server) ratings, saved as a small JSON file."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict[str, dict] = {}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}.")

    # ---- saving ----
    def _save(self) -> None:
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=folder, prefix=".ratings-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}.")

    # ---- reading ----
    def _entry(self, uid: int) -> dict:
        return self.data.get(str(int(uid))) or {
            "elo": START_ELO, "wins": 0, "losses": 0, "games": 0, "peak": START_ELO,
        }

    def elo(self, uid: int) -> int:
        return int(self._entry(uid)["elo"])

    def stats(self, uid: int) -> dict:
        return dict(self._entry(uid))

    def champions(self) -> list[int]:
        """User IDs of everyone at Champion level, best first."""
        low = RANKS[-1][1]
        rows = [(e["elo"], int(uid)) for uid, e in self.data.items() if e["elo"] >= low]
        rows.sort(key=lambda r: (-r[0], r[1]))
        return [uid for _elo, uid in rows]

    def champion_number(self, uid: int) -> Optional[int]:
        champs = self.champions()
        return champs.index(int(uid)) + 1 if int(uid) in champs else None

    def rank_name(self, uid: int, elo: Optional[int] = None) -> str:
        value = self.elo(uid) if elo is None else elo
        tier = tier_for(value)
        if tier == "Champion":
            n = self.champion_number(uid)
            if n is not None and elo is None:
                return f"Champion #{n}"
        return tier

    def leaderboard(self, limit: int = 10) -> list[tuple[int, int]]:
        rows = [(int(uid), int(e["elo"])) for uid, e in self.data.items() if e.get("games", 0) > 0]
        rows.sort(key=lambda r: (-r[1], r[0]))
        return rows[:limit]

    # ---- changing ----
    def set_elo(self, uid: int, value: int) -> None:
        e = self._entry(uid)
        e["elo"] = max(0, int(value))
        e["peak"] = max(int(e.get("peak", START_ELO)), e["elo"])
        self.data[str(int(uid))] = e
        self._save()

    def apply_game(self, players: list[int], winner: int, leavers: set[int]) -> dict[int, tuple[int, int]]:
        """Rate a finished ranked game. `players` is everyone who started it (leavers included).
        Returns {user: (old_elo, new_elo)}."""
        players = [int(p) for p in players]
        winner = int(winner)
        old = {p: self.elo(p) for p in players}
        losers = [p for p in players if p != winner]
        delta = {p: 0.0 for p in players}
        if losers:
            k = K_TOTAL / len(losers)
            for loser in losers:
                expected_winner = 1 / (1 + 10 ** ((old[loser] - old[winner]) / 400))
                shift = k * (1 - expected_winner)
                delta[winner] += shift
                delta[loser] -= shift
        result: dict[int, tuple[int, int]] = {}
        for p in players:
            change = round(delta[p])
            if p == winner:
                change = max(1, change)
            else:
                change = min(-1, change)
                if p in leavers:
                    change -= LEAVE_PENALTY
            new = max(0, old[p] + change)
            e = self._entry(p)
            e["elo"] = new
            e["peak"] = max(int(e.get("peak", START_ELO)), new)
            e["games"] = int(e.get("games", 0)) + 1
            e["wins" if p == winner else "losses"] = int(e.get("wins" if p == winner else "losses", 0)) + 1
            self.data[str(p)] = e
            result[p] = (old[p], new)
        self._save()
        return result


def penalty_split(other_players: int) -> tuple[int, int]:
    """For a missed Pocho: (cards from the deck, cards asked from other players).
    1 other player: 3 + 1, 2 others: 2 + 2, 3 others: 1 + 3, 4 others: 0 + 4."""
    donors = min(other_players, RANKED_POCHO_PENALTY)
    return RANKED_POCHO_PENALTY - donors, donors
