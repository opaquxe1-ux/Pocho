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
START_ELO = 0
DIVISION_SIZE = 100  # Elo per division (Copper 5 is 0-99, Copper 4 is 100-199, ...)
WIN_START = 110  # Elo for a win at the very bottom
WIN_MIN = 20  # the least a win can ever give
LOSS_MAX = 15  # the most a loss can cost
LEAVE_LOSS = 15  # leaving (or being removed for idling) costs this much, the maximum

# Tiers from lowest to highest and how many divisions each has (5 is the lowest division, 1 the
# highest). Champion comes after Diamond 1 and is numbered: Champion #1 is the highest rated.
TIERS = [
    ("Copper", 5), ("Bronze", 5), ("Silver", 5), ("Gold", 5), ("Platinum", 5), ("Emerald", 5),
    ("Diamond", 3),
]
DIVISIONS: list[tuple[str, int]] = []  # ("Copper 5", 0), ("Copper 4", 100), ...
RANKS: list[tuple[str, int]] = []  # (tier name, lowest Elo): ("Copper", 0), ("Bronze", 500), ...
_low = START_ELO
for _name, _count in TIERS:
    RANKS.append((_name, _low))
    for _i in range(_count):
        DIVISIONS.append((f"{_name} {_count - _i}", _low))
        _low += DIVISION_SIZE
CHAMPION_ELO = _low  # 3300
RANKS.append(("Champion", CHAMPION_ELO))


def tier_for(elo: int) -> str:
    """"Gold 3", or "Champion" from CHAMPION_ELO up."""
    if elo >= CHAMPION_ELO:
        return "Champion"
    label = DIVISIONS[0][0]
    for name, low in DIVISIONS:
        if elo >= low:
            label = name
    return label


def win_gain(elo: int, wins: int, games: int) -> int:
    """Elo for a win: 110 at the bottom, falling towards 20 at Champion. A better win rate keeps
    it higher for longer, a poor one lowers it faster."""
    progress = min(max(elo, 0), CHAMPION_ELO) / CHAMPION_ELO
    base = WIN_START - (WIN_START - WIN_MIN) * progress
    rate = (wins + 2) / (games + 4)  # starts at 50% and moves with real results
    return max(WIN_MIN, min(WIN_START, round(base * (0.8 + 0.4 * rate))))


def loss_cost(elo: int) -> int:
    """Elo lost for a loss: smaller near the bottom, 15 at the top."""
    progress = min(max(elo, 0), CHAMPION_ELO) / CHAMPION_ELO
    return min(LOSS_MAX, max(1, round(LOSS_MAX * (0.5 + 0.5 * progress))))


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
        rows = [(e["elo"], int(uid)) for uid, e in self.data.items() if e["elo"] >= CHAMPION_ELO]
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
        rows = [
            (int(uid), int(e["elo"])) for uid, e in self.data.items()
            if e.get("games", 0) > 0 or e["elo"] != START_ELO
        ]
        rows.sort(key=lambda r: (-r[1], r[0]))
        return rows[:limit]

    # ---- changing ----
    def set_elo(self, uid: int, value: int) -> None:
        e = self._entry(uid)
        e["elo"] = max(0, int(value))
        e["peak"] = max(int(e.get("peak", START_ELO)), e["elo"])
        self.data[str(int(uid))] = e
        self._save()

    def add_elo(self, uid: int, amount: int) -> int:
        """Owner tool: add (or remove, with a negative amount) Elo. Returns the new Elo."""
        self.set_elo(uid, self.elo(uid) + int(amount))
        return self.elo(uid)

    def apply_game(self, players: list[int], winner: int, leavers: set[int]) -> dict[int, tuple[int, int]]:
        """Rate a finished ranked game. `players` is everyone who started it (leavers included).
        Returns {user: (old_elo, new_elo)}."""
        players = [int(p) for p in players]
        winner = int(winner)
        before = {p: self._entry(p) for p in players}
        result: dict[int, tuple[int, int]] = {}
        for p in players:
            e = dict(before[p])
            old = int(e["elo"])
            if p == winner:
                change = win_gain(old, int(e.get("wins", 0)), int(e.get("games", 0)))
            elif p in leavers:
                change = -LEAVE_LOSS
            else:
                change = -loss_cost(old)
            new = max(0, old + change)
            e["elo"] = new
            e["peak"] = max(int(e.get("peak", START_ELO)), new)
            e["games"] = int(e.get("games", 0)) + 1
            key = "wins" if p == winner else "losses"
            e[key] = int(e.get(key, 0)) + 1
            self.data[str(p)] = e
            result[p] = (old, new)
        self._save()
        return result


def penalty_split(other_players: int) -> tuple[int, int]:
    """For a missed Pocho: (cards from the deck, cards asked from other players).
    1 other player: 3 + 1, 2 others: 2 + 2, 3 others: 1 + 3, 4 others: 0 + 4."""
    donors = min(other_players, RANKED_POCHO_PENALTY)
    return RANKED_POCHO_PENALTY - donors, donors
