"""Battleship: the rules, the bot's brain and saving (no Discord code).

A 10 by 10 sea: columns A to J, rows 1 to 10. Each player has five ships, placed at random (they may reshuffle
until the first shot). Players take turns firing at one cell; sink all of the other fleet to win.
Cells are numbered 0 to 99 inside the code (row * 10 + column).
"""
import random
import re
import time
from typing import Optional

from twoplayer import GameError, TwoPlayerGame

SIZE = 10
FLEET = [("Carrier", 5), ("Battleship", 4), ("Cruiser", 3), ("Submarine", 3), ("Destroyer", 2)]
COORD = re.compile(r"^([a-jA-J])\s*(10|[1-9])$")


def cell_name(cell: int) -> str:
    return f"{'ABCDEFGHIJ'[cell % SIZE]}{cell // SIZE + 1}"


def parse_cell(text: str) -> Optional[int]:
    m = COORD.match(text.strip())
    if not m:
        return None
    return (int(m.group(2)) - 1) * SIZE + "abcdefghij".index(m.group(1).lower())


def random_fleet(rng: Optional[random.Random] = None) -> list[dict]:
    """Five ships placed at random without touching each other's cells."""
    rng = rng or random
    while True:
        taken: set = set()
        ships = []
        ok = True
        for name, length in FLEET:
            for _ in range(200):
                horizontal = rng.random() < 0.5
                r = rng.randrange(SIZE if horizontal else SIZE - length + 1)
                c = rng.randrange(SIZE - length + 1 if horizontal else SIZE)
                cells = [(r + (0 if horizontal else k)) * SIZE + c + (k if horizontal else 0) for k in range(length)]
                if not taken.intersection(cells):
                    taken.update(cells)
                    ships.append({"name": name, "cells": cells})
                    break
            else:
                ok = False
                break
        if ok:
            return ships


class BattleshipGame(TwoPlayerGame):
    NAME = "battleship"

    def __init__(self, first: int, second: int, channel_id: int, rng: Optional[random.Random] = None):
        super().__init__(first, second, channel_id)
        self.fleets = [random_fleet(rng), random_fleet(rng)]    # fleets[i] belongs to players[i]
        self.last_shot_msg = ""

    # ---- looking at the sea ----
    def shots_by(self, idx: int) -> list[int]:
        """Cells that player `idx` has fired at, in order."""
        return self.moves[idx::2]

    def ship_cells(self, idx: int) -> set:
        return {c for ship in self.fleets[idx] for c in ship["cells"]}

    def hits_on(self, idx: int) -> set:
        """Cells of player idx's fleet that have been hit."""
        return self.ship_cells(idx) & set(self.shots_by(1 - idx))

    def misses_on(self, idx: int) -> set:
        return set(self.shots_by(1 - idx)) - self.ship_cells(idx)

    def sunk_on(self, idx: int) -> list[dict]:
        shot = set(self.shots_by(1 - idx))
        return [s for s in self.fleets[idx] if set(s["cells"]) <= shot]

    def afloat_on(self, idx: int) -> list[dict]:
        sunk = {s["name"] for s in self.sunk_on(idx)}
        return [s for s in self.fleets[idx] if s["name"] not in sunk]

    # ---- playing ----
    def fire(self, uid: int, cell: int) -> tuple[str, Optional[str]]:
        """Fire at `cell` (0 to 99). Returns ("miss" | "hit" | "sunk", the ship's name when sunk)."""
        self.check_turn(uid)
        if not 0 <= cell < SIZE * SIZE:
            raise GameError("Pick a cell from A1 to J10.")
        me = self.index_of(uid)
        if cell in self.shots_by(me):
            raise GameError(f"You already fired at {cell_name(cell)}.")
        target = 1 - me
        self.moves.append(cell)
        self.last_move_at = time.time()
        for ship in self.fleets[target]:
            if cell in ship["cells"]:
                if set(ship["cells"]) <= set(self.shots_by(me)):
                    outcome, name = "sunk", ship["name"]
                else:
                    outcome, name = "hit", None
                break
        else:
            outcome, name = "miss", None
        if not self.afloat_on(target):
            self.win_for(uid, "all ships sunk")
        return outcome, name

    def can_reshuffle(self) -> bool:
        return not self.moves and not self.over

    def reshuffle(self, uid: int, rng: Optional[random.Random] = None) -> None:
        if uid not in self.players:
            raise GameError("You're not in this game.")
        if not self.can_reshuffle():
            raise GameError("Too late: the first shot has been fired.")
        self.fleets[self.index_of(uid)] = random_fleet(rng)

    # ---- saving ----
    def to_dict(self) -> dict:
        d = super().to_dict()
        d["fleets"] = self.fleets
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "BattleshipGame":
        game = cls(int(d["players"][0]), int(d["players"][1]), int(d["channel_id"]))
        fleets = d["fleets"]
        if len(fleets) != 2 or any(sorted(len(s["cells"]) for s in f) != sorted(n for _, n in FLEET) for f in fleets):
            raise GameError("bad fleet")
        game.fleets = [[{"name": str(s["name"]), "cells": [int(c) for c in s["cells"]]} for s in f] for f in fleets]
        for cell in d.get("moves", []):
            game.fire(game.to_move, int(cell))
        game.load_common(d)
        return game


# ---------------------------------------------------------------- the bot
def _neighbours(cell: int) -> list[int]:
    r, c = divmod(cell, SIZE)
    out = []
    if r > 0: out.append(cell - SIZE)
    if r < SIZE - 1: out.append(cell + SIZE)
    if c > 0: out.append(cell - 1)
    if c < SIZE - 1: out.append(cell + 1)
    return out


def _knowledge(game: BattleshipGame, me: int):
    """What the shooter can see: cells tried, live hits (not part of a sunk ship), sunk ship cells, ship sizes left."""
    target = 1 - me
    tried = set(game.shots_by(me))
    sunk = game.sunk_on(target)
    sunk_cells = {c for s in sunk for c in s["cells"]}
    live_hits = {c for c in tried if c in game.ship_cells(target)} - sunk_cells
    misses = tried - game.ship_cells(target)
    left = sorted((len(s["cells"]) for s in game.afloat_on(target)), reverse=True)
    return tried, live_hits, sunk_cells, misses, left


def _density(game: BattleshipGame, me: int) -> dict:
    tried, live_hits, sunk_cells, misses, left = _knowledge(game, me)
    blocked = misses | sunk_cells
    score = {c: 0 for c in range(SIZE * SIZE) if c not in tried}
    for length in left:
        for horizontal in (True, False):
            for r in range(SIZE if horizontal else SIZE - length + 1):
                for c in range(SIZE - length + 1 if horizontal else SIZE):
                    cells = [(r + (0 if horizontal else k)) * SIZE + c + (k if horizontal else 0) for k in range(length)]
                    if blocked.intersection(cells):
                        continue
                    covered = len(live_hits.intersection(cells))
                    weight = 1 + (50 * covered if live_hits else 0)
                    for cell in cells:
                        if cell in score:
                            score[cell] += weight
    return score


def choose_target(game: BattleshipGame, level: str = "medium", rng: Optional[random.Random] = None) -> int:
    """easy: random. medium: random on a checkerboard, then finishes off a ship it has hit.
    hard and expert: counts where the ships left could still be and fires at the likeliest cell."""
    rng = rng or random
    me = game.index_of(game.to_move)
    tried, live_hits, sunk_cells, misses, left = _knowledge(game, me)
    untried = [c for c in range(SIZE * SIZE) if c not in tried]
    if level == "easy":
        return rng.choice(untried)
    if level == "medium":
        around = []
        for h in live_hits:
            for n in _neighbours(h):
                if n not in tried:
                    around.append(n)
        if around:
            # prefer continuing a line of two hits
            lines = [n for n in around if any((n + (n - h2)) in live_hits for h2 in _neighbours(n) if h2 in live_hits) or
                     any(h2 in live_hits and (2 * h2 - n) in live_hits for h2 in _neighbours(n))]
            return rng.choice(lines or around)
        parity = [c for c in untried if (c // SIZE + c % SIZE) % 2 == 0]
        return rng.choice(parity or untried)
    score = _density(game, me)
    top = max(score.values())
    best = [c for c, s in score.items() if s == top]
    return rng.choice(best)
