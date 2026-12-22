"""Mafia rules and stats (no Discord code).

Flow: night -> day (talk) -> vote -> night -> ...
  * Night: the mafia pick someone to kill (they don't know each other, so they can hit their own), a doctor heals, overdoses or
    revives someone, the detective checks someone, and the vigilante may fire one shot in the whole game. It all happens at dawn.
  * Doctors: healing the same person several nights in a row can kill them by accident. Each doctor can try to revive each
    player once. A doctor who overdosed someone on purpose is bad at bringing back overdose victims.
  * Vote: the most votes is voted out. A tie, or at least as many skips, and nobody goes.
Winning:
  * Town wins when no mafia are left. The mafia win when they are at least half of the living players.
  * The jester wins alone by being voted out, which ends the game.
"""
from __future__ import annotations

import json
import os
import random
import tempfile
import time
from typing import Optional

MIN_PLAYERS, MAX_PLAYERS = 5, 15
SKIP = 0            # stands for "nobody" in votes, and for "hold fire"
ROLES = {           # role: (name, emoji, side, what they do)
    "mafia": ("Mafia", "🔪", "mafia", "Each night, pick someone to kill. You don't know who the other mafia are, so be careful: you can hit your own."),
    "doctor": ("Doctor", "💉", "town", "Each night, do one thing: **heal** someone so they can't be killed, give someone a **lethal overdose**, or **revive** someone who's out."),
    "detective": ("Detective", "🔍", "town", "Each night, check one person to learn if they are mafia. Once per game you can also make an anonymous announcement."),
    "vigilante": ("Vigilante", "🔫", "town", "You have one bullet for the whole game. Shoot someone at night, or hold your fire."),
    "jester": ("Jester", "🃏", "jester", "Get yourself voted out during the day. If they do it, you win alone."),
    "villager": ("Villager", "🧑‍🌾", "town", "No night power. Talk, find the mafia and vote them out."),
}
HEAL_RISK = (0.0, 0.25, 0.5, 0.75)      # chance that a heal kills, by how many nights in a row before this one
REVIVE_CHANCE = 1.0                     # the normal chance
REVIVE_CHANCE_GUILTY = 0.25             # overdose victims, for a doctor who overdosed someone on purpose
NIGHT_ROLES = ("mafia", "doctor", "detective", "vigilante")


class MafiaError(Exception):
    """A refusal with a message that is safe to show to people."""


def role_list(n: int) -> list[str]:
    """The roles in a game of n players."""
    if not MIN_PLAYERS <= n <= MAX_PLAYERS:
        raise MafiaError(f"Mafia needs {MIN_PLAYERS} to {MAX_PLAYERS} players.")
    mafia = 1 if n <= 6 else 2 if n <= 9 else 3 if n <= 12 else 4
    out = ["mafia"] * mafia + ["doctor", "detective"]
    if n >= 10:
        out.append("jester")
    if n >= 13:
        out += ["vigilante", "doctor"]
    return out + ["villager"] * (n - len(out))


class MafiaGame:
    def __init__(self, players: list[int], rng: Optional[random.Random] = None):
        self.rng = rng or random.SystemRandom()
        self.players = list(players)
        roles = role_list(len(self.players))
        self.rng.shuffle(roles)
        self.roles = dict(zip(self.players, roles))
        self.alive = list(self.players)
        self.phase = "night"                 # night, day, vote
        self.round = 1
        self.left: list[int] = []            # people who walked out (always a loss)
        self.picks: dict[int, int] = {}      # tonight's choices: who -> target
        self.votes: dict[int, int] = {}
        self.checks: list[tuple[int, bool]] = []   # the detective's results so far
        self.treatments: dict[int, str] = {}            # tonight, per doctor: "heal", "overdose" or "revive"
        self.streaks: dict[int, tuple[int, int]] = {}   # doctor -> (who they keep healing, nights in a row)
        self.tried_revive: dict[int, set[int]] = {}     # doctor -> players they already used their revive on
        self.overdosed: dict[int, list[int]] = {}       # doctor -> people they killed on purpose
        self.cause: dict[int, str] = {}                 # why someone is out: "killed", "overdose" or "voted"
        self.announced = False                          # the detective's one announcement
        self._alias: dict[int, str] = {}
        self.bullet = True
        self.jester_won = False
        self.quiet_rounds = 0                # full rounds in a row where nobody did anything
        self._acted = False

    def role(self, uid: int) -> Optional[str]:
        return self.roles.get(uid)

    def is_alive(self, uid: int) -> bool:
        return uid in self.alive

    def mafia(self, alive_only: bool = True) -> list[int]:
        return [u for u in (self.alive if alive_only else self.players) if self.roles[u] == "mafia"]

    def alias(self, uid: int) -> str:
        """What the other mafia know this one as: "Mafia 1", "Mafia 2"... The numbers are dealt at random and never change."""
        if not self._alias:
            order = self.mafia(alive_only=False)
            self.rng.shuffle(order)
            self._alias = {u: f"Mafia {i}" for i, u in enumerate(order, 1)}
        return self._alias.get(uid, "Mafia")

    # ---- night
    def can_act(self, uid: int) -> bool:
        """Does this person have something to do tonight?"""
        if self.phase != "night" or uid not in self.alive:
            return False
        role = self.roles[uid]
        return role in NIGHT_ROLES and (role != "vigilante" or self.bullet)

    def heal_risk(self, doctor: int, target: int) -> float:
        """The chance that healing this person tonight kills them."""
        who, nights = self.streaks.get(doctor, (None, 0))
        return HEAL_RISK[min(nights, len(HEAL_RISK) - 1)] if who == target else 0.0

    def revive_chance(self, doctor: int, target: int) -> float:
        guilty = bool(self.overdosed.get(doctor))
        return REVIVE_CHANCE_GUILTY if guilty and self.cause.get(target) == "overdose" else REVIVE_CHANCE

    def targets(self, uid: int, treatment: str = "heal") -> list[int]:
        if not self.can_act(uid):
            return []
        role = self.roles[uid]
        if role == "doctor":
            if treatment == "revive":       # living people are listed too; picking one costs nothing
                used = self.tried_revive.get(uid, set())
                return [u for u in self.players if u != uid and u not in used and u not in self.left]
            return [u for u in self.alive if treatment == "heal" or u != uid]
        if role == "detective":
            seen = {u for u, _bad in self.checks}
            return [u for u in self.alive if u != uid and (u not in seen or self.picks.get(uid) == u)]
        return [u for u in self.alive if u != uid]

    def pick(self, uid: int, target: int, treatment: str = "heal") -> Optional[bool]:
        """Record a night choice. For the detective, returns whether the target is mafia."""
        if self.phase != "night":
            raise MafiaError("The night is over.")
        if uid not in self.alive:
            raise MafiaError("You're out of the game.")
        if not self.can_act(uid):
            raise MafiaError("You have nothing to do at night.")
        role = self.roles[uid]
        if role == "detective" and uid in self.picks:
            raise MafiaError("You already checked someone tonight.")
        if not (role == "vigilante" and target == SKIP) and target not in self.targets(uid, treatment):
            raise MafiaError("You can't pick that person.")
        if role == "doctor":
            if treatment == "revive" and target in self.alive:
                raise MafiaError("They're still alive, so there's nobody to revive. Your revive isn't used up. Pick again.")
            self.treatments[uid] = treatment
        self.picks[uid] = target
        self._acted = True
        if role == "detective":
            bad = self.roles[target] == "mafia"
            self.checks.append((target, bad))
            return bad
        return None

    def night_done(self) -> bool:
        return all(u in self.picks or not self.targets(u) for u in self.alive if self.can_act(u))

    def end_night(self) -> dict:
        """Everything happens at once, then it's day. Returns
        {"dead": [uids], "saved": bool, "revived": [uids], "failed": [(doctor, target)], "accidents": [(doctor, target)]}."""
        counts: dict[int, int] = {}
        for u in self.mafia():
            if u in self.picks and self.picks[u] in self.alive:
                counts[self.picks[u]] = counts.get(self.picks[u], 0) + 1
        hits = set()                                    # knives and bullets
        if counts:
            top = max(counts.values())
            hits.add(self.rng.choice([t for t, c in counts.items() if c == top]))
        healed, slips, doses, revives = set(), [], [], []
        for u in self.alive:
            role, target = self.roles[u], self.picks.get(u)
            if role == "vigilante" and target:
                self.bullet = False
                hits.add(target)
            if role != "doctor":
                continue
            what = self.treatments.get(u) if target is not None else None
            if what == "heal":
                healed.add(target)
                if self.rng.random() < self.heal_risk(u, target):
                    slips.append((u, target))
                before, nights = self.streaks.get(u, (None, 0))
                self.streaks[u] = (target, nights + 1 if before == target else 1)
            else:
                self.streaks.pop(u, None)
                if what == "overdose":
                    doses.append((u, target))
                elif what == "revive":
                    revives.append((u, target))
        alive = set(self.alive)
        attacked = (hits | {t for _d, t in doses}) & alive
        accidents = {t for _d, t in slips} & alive
        dying = (attacked - healed) | accidents
        for doctor, target in doses:
            if target in dying:
                self.overdosed.setdefault(doctor, []).append(target)
        for u in dying:
            self.cause[u] = "killed" if u in hits and u not in healed else "overdose"
        dead = [u for u in self.players if u in dying]
        revived, failed = [], []
        for doctor, target in revives:
            self.tried_revive.setdefault(doctor, set()).add(target)
            if target in alive or target in self.left or target in revived:
                continue
            if self.rng.random() < self.revive_chance(doctor, target):
                revived.append(target)
            else:
                failed.append((doctor, target))
        failed = [(d, t) for d, t in failed if t not in revived]
        for u in revived:
            self.cause.pop(u, None)
        self.alive = [u for u in self.players if (u in alive and u not in dying) or u in revived]
        self.picks, self.treatments = {}, {}
        self.phase = "day"
        return {"dead": dead, "saved": bool((attacked & healed) - dying), "revived": revived, "failed": failed, "accidents": slips}

    # ---- day
    def start_vote(self) -> None:
        self.phase, self.votes = "vote", {}

    def vote(self, uid: int, target: int) -> None:
        if self.phase != "vote":
            raise MafiaError("Voting isn't open.")
        if uid not in self.roles:
            raise MafiaError("You're not in this game.")
        if uid not in self.alive:
            raise MafiaError("You're out, so you can't vote.")
        if target != SKIP and target not in self.alive:
            raise MafiaError("That person is already out.")
        if target == uid:
            raise MafiaError("You can't vote for yourself.")
        self.votes[uid] = target
        self._acted = True

    def vote_done(self) -> bool:
        return all(u in self.votes for u in self.alive)

    def tally(self) -> dict[int, list[int]]:
        """target -> who voted for them, most votes first."""
        out: dict[int, list[int]] = {}
        for voter, target in self.votes.items():
            out.setdefault(target, []).append(voter)
        return dict(sorted(out.items(), key=lambda kv: -len(kv[1])))

    def end_vote(self) -> Optional[int]:
        """Who was voted out, or None. Moves on to the next night."""
        tally = self.tally()
        out = None
        if tally:
            top = max(len(v) for v in tally.values())
            leaders = [t for t, v in tally.items() if len(v) == top]
            if len(leaders) == 1 and leaders[0] != SKIP:
                out = leaders[0]
        if out is not None:
            self.alive.remove(out)
            self.cause[out] = "voted"
            self.jester_won = self.roles[out] == "jester"
        self.quiet_rounds = 0 if self._acted else self.quiet_rounds + 1
        self._acted = False
        self.votes = {}
        self.phase = "night"
        self.round += 1
        return out

    def leave(self, uid: int) -> bool:
        """Someone walks out: they're dead and it counts as a loss."""
        if uid not in self.alive:
            return False
        self.alive.remove(uid)
        self.left.append(uid)
        self.picks.pop(uid, None)
        self.votes = {v: t for v, t in self.votes.items() if v != uid and t != uid}
        self.picks = {v: t for v, t in self.picks.items() if t != uid}
        return True

    # ---- the end
    def winner(self) -> Optional[str]:
        """"town", "mafia", "jester" or None while the game goes on."""
        if self.jester_won:
            return "jester"
        bad = len(self.mafia())
        if bad == 0:
            return "town"
        if bad * 2 >= len(self.alive):
            return "mafia"
        return None

    def winners(self, side: str) -> list[int]:
        return [u for u in self.players if ROLES[self.roles[u]][2] == side and u not in self.left]


class MafiaStats:
    """data = {"players": {uid: {"games", "wins", "town": [games, wins], "mafia": [...], "jester": [...]}}, "games": [...]}"""

    KEEP = 300

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"players": {}, "games": []}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                if isinstance(loaded.get("players"), dict):
                    self.data["players"] = loaded["players"]
                if isinstance(loaded.get("games"), list):
                    self.data["games"] = loaded["games"]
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

    def get(self, uid: int) -> dict:
        blank = {"games": 0, "wins": 0, "town": [0, 0], "mafia": [0, 0], "jester": [0, 0]}
        return {**blank, **self.data["players"].get(str(int(uid)), {})}

    def record(self, game: MafiaGame, side: str, now: Optional[float] = None) -> None:
        won = set(game.winners(side))
        for uid in game.players:
            row = self.get(uid)
            own = ROLES[game.roles[uid]][2]
            row["games"] += 1
            row["wins"] += uid in won
            row[own] = [row[own][0] + 1, row[own][1] + (uid in won)]
            self.data["players"][str(uid)] = row
        self.data["games"].append({
            "t": int(time.time() if now is None else now), "winner": side, "rounds": game.round,
            "roles": {str(u): r for u, r in game.roles.items()}, "won": sorted(won)})
        self.data["games"] = self.data["games"][-self.KEEP:]
        self._save()

    def board(self, limit: int = 10) -> list[tuple[int, int, int]]:
        rows = [(int(u), r["wins"], r["games"]) for u, r in self.data["players"].items()]
        rows.sort(key=lambda r: (-r[1], r[2], r[0]))
        return rows[:limit]

    def for_user(self, uid: int, limit: int = 10) -> list[dict]:
        return [g for g in reversed(self.data["games"]) if str(int(uid)) in g["roles"]][:limit]


class MafiaRooms:
    """Each server's Mafia channel, and who is muted there right now (so a restart can undo it).

    data = {"channels": {guild id: channel id}, "muted": {channel id: {uid: [allow, deny] or None}}}
    The saved pair is the person's own channel permissions from before; None means they had none.
    """

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"channels": {}, "muted": {}}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                for key in self.data:
                    if isinstance(loaded.get(key), dict):
                        self.data[key] = loaded[key]
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    _save = MafiaStats._save

    def channel(self, gid: int) -> Optional[int]:
        return self.data["channels"].get(str(gid))

    def set_channel(self, gid: int, cid: Optional[int]) -> None:
        if cid is None:
            self.data["channels"].pop(str(gid), None)
        else:
            self.data["channels"][str(gid)] = int(cid)
        self._save()

    def remember(self, cid: int, uid: int, pair: Optional[list]) -> None:
        """Keep the first saved permissions, so muting twice can't overwrite the real ones."""
        people = self.data["muted"].setdefault(str(cid), {})
        if str(uid) not in people:
            people[str(uid)] = pair
            self._save()

    def forget(self, cid: int, uid: int) -> None:
        people = self.data["muted"].get(str(cid), {})
        if people.pop(str(uid), 0) != 0:
            if not people:
                del self.data["muted"][str(cid)]
            self._save()

    def muted(self, cid: int) -> dict[int, Optional[list]]:
        return {int(u): p for u, p in self.data["muted"].get(str(cid), {}).items()}

    def muted_channels(self) -> list[int]:
        return [int(c) for c in self.data["muted"]]
