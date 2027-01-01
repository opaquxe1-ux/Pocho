"""Pocho coins: who has how many, what games pay, and the daily limits (no Discord code).

data = {uid: {"coins": n, "earned": n (all time), "day": "2026-12-31", "games": coins from games today,
              "chat": coins from chatting today, "met": {other uid: games against them today}, "sent": coins paid to others today,
              "owned": ["icon:ghost", ...] bought in the shop}}
Days change at midnight UTC, like the daily leaderboards.
"""
from __future__ import annotations

import json
import os
import random
import tempfile
import time
from typing import Optional

BOT_WIN = {"easy": 10, "medium": 25, "hard": 50, "expert": 100}
PLAYER_WIN = 60
LOSS_SHARE = 0.2                # losing pays this much of the win
DRAW_SHARE = 0.5
QUICK_SHARE = {"ttt": 0.25}     # Tic-Tac-Toe takes seconds, so it pays a quarter
MIN_MOVES = {"chess": 20, "4row": 7, "ttt": 5, "bs": 20, "pocho": 8, "mafia": 1}    # shorter games pay nothing
DAILY_GAMES = 1000              # most coins a day from games
SAME_PERSON_GAMES = 5           # full pay for this many games a day against the same person...
SAME_PERSON_SHARE = 0.25        # ...then this much
CHAT_COINS = (5, 15)
CHAT_CHANCE = 0.10              # each message after the wait has this chance
CHAT_WAIT = 15 * 60               # seconds between two rewards
DAILY_CHAT = 200
DAILY_PAY = 2000                # most coins a day someone can send to others (stops farming on spare accounts)
PAY_ASK = 500                   # sending this much or more asks first
MAX_COINS = 1_000_000_000


def today(now: Optional[float] = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))


def share(amount: float) -> int:
    return max(1, round(amount))


class Coins:
    def __init__(self, path: str, rng: Optional[random.Random] = None):
        self.path = path
        self.rng = rng or random.Random()
        self.data: dict = {}
        self.chat_at: dict[int, float] = {}
        self.chat_text: dict[int, str] = {}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def _row(self, uid: int, now: Optional[float] = None) -> dict:
        row = self.data.setdefault(str(int(uid)), {"coins": 0, "earned": 0})
        if row.get("day") != today(now):
            row.update(day=today(now), games=0, chat=0, met={}, sent=0)
        return row

    def balance(self, uid: int) -> int:
        return self.data.get(str(int(uid)), {}).get("coins", 0)

    def info(self, uid: int, now: Optional[float] = None) -> dict:
        """{"coins", "earned", "games", "chat"} without creating an entry."""
        row = self.data.get(str(int(uid)), {})
        fresh = row.get("day") == today(now)
        return {"coins": row.get("coins", 0), "earned": row.get("earned", 0),
                "games": row.get("games", 0) if fresh else 0, "chat": row.get("chat", 0) if fresh else 0, "sent": row.get("sent", 0) if fresh else 0}

    def change(self, uid: int, amount: int) -> int:
        """The owner's add and take. Never below zero. Returns the new balance."""
        row = self._row(uid)
        row["coins"] = min(MAX_COINS, max(0, row["coins"] + int(amount)))
        self._save()
        return row["coins"]

    # ---- the shop
    def owned(self, uid: int) -> list[str]:
        return list(self.data.get(str(int(uid)), {}).get("owned") or [])

    def buy(self, uid: int, item: str, price: int) -> bool:
        """Take the price and hand over the item in one go. False (and nothing changes) if it's theirs already or too expensive."""
        if item in self.owned(uid) or price < 0 or self.balance(uid) < price:
            return False
        row = self._row(uid)
        row["coins"] -= price
        row.setdefault("owned", []).append(item)
        self._save()
        return True

    def spend(self, uid: int, amount: int) -> bool:
        """Take the whole amount, or nothing at all (False) if they can't afford it."""
        if amount < 0 or self.balance(uid) < amount:
            return False
        self.change(uid, -amount)
        return True

    def set_owned(self, uid: int, item: str, on: bool) -> bool:
        """Give an item for free, or take it away. False if nothing changed."""
        if (item in self.owned(uid)) == on:
            return False
        items = self._row(uid).setdefault("owned", [])
        items.append(item) if on else items.remove(item)
        self._save()
        return True

    def pay_problem(self, uid: int, amount: int, limited: bool = True, now: Optional[float] = None) -> str:
        """Why this payment can't go through: "short", "limit", or "" when it can."""
        info = self.info(uid, now)
        if info["coins"] < amount:
            return "short"
        return "limit" if limited and info["sent"] + amount > DAILY_PAY else ""

    def pay(self, uid: int, other: int, amount: int, limited: bool = True, now: Optional[float] = None) -> bool:
        """Move coins from one person to another. False (and nothing moves) if it isn't allowed."""
        if uid == other or amount <= 0 or self.pay_problem(uid, amount, limited, now):
            return False
        a, b = self._row(uid, now), self._row(other, now)
        a["coins"] -= amount
        a["sent"] = a.get("sent", 0) + amount
        b["coins"] = min(MAX_COINS, b["coins"] + amount)
        self._save()
        return True

    def _earn(self, row: dict, kind: str, amount: int, limit: int) -> int:
        got = max(0, min(amount, limit - row[kind]))
        row[kind] += got
        row["coins"] = min(MAX_COINS, row["coins"] + got)
        row["earned"] += got
        return got

    # ---- games
    def pay_bot_game(self, uid: int, kind: str, level: str, outcome: str, now: Optional[float] = None) -> int:
        """outcome: "win", "loss" or "draw". Returns what was paid after the daily limit."""
        full = BOT_WIN.get(level, BOT_WIN["medium"]) * QUICK_SHARE.get(kind, 1)
        part = {"win": 1, "loss": LOSS_SHARE, "draw": DRAW_SHARE}[outcome]
        if kind == "ttt" and outcome == "draw":
            part = LOSS_SHARE           # a careful player always draws, so that can't be a job
        got = self._earn(self._row(uid, now), "games", share(full * part), DAILY_GAMES)
        self._save()
        return got

    def pay_players(self, kind: str, outcomes: dict[int, str], everyone=None, now: Optional[float] = None) -> dict[int, int]:
        """A game between people. outcomes: who gets paid, and "win", "loss" or "draw". `everyone` also counts those who aren't paid."""
        people = [int(u) for u in (everyone or outcomes)]
        rows = {u: self._row(u, now) for u in people}
        paid = {}
        for uid, outcome in outcomes.items():
            others = [str(o) for o in people if o != int(uid)]
            before = min((rows[uid]["met"].get(o, 0) for o in others), default=0)
            amount = PLAYER_WIN * QUICK_SHARE.get(kind, 1) * {"win": 1, "loss": LOSS_SHARE, "draw": DRAW_SHARE}[outcome]
            if before >= SAME_PERSON_GAMES:
                amount *= SAME_PERSON_SHARE
            paid[uid] = self._earn(rows[uid], "games", share(amount), DAILY_GAMES)
        for uid in people:
            for other in people:
                if other != uid:
                    rows[uid]["met"][str(other)] = rows[uid]["met"].get(str(other), 0) + 1
        self._save()
        return paid

    # ---- chatting in the official server
    def chat(self, uid: int, text: str, now: Optional[float] = None) -> int:
        """Maybe a few coins for a message. Returns how many (mostly 0)."""
        now = time.time() if now is None else now
        text = " ".join(text.lower().split())
        if len(text) < 4 or text == self.chat_text.get(uid) or now - self.chat_at.get(uid, 0) < CHAT_WAIT:
            return 0
        self.chat_text[uid] = text
        if self.rng.random() >= CHAT_CHANCE:
            return 0
        self.chat_at[uid] = now
        got = self._earn(self._row(uid, now), "chat", self.rng.randint(*CHAT_COINS), DAILY_CHAT)
        if got:
            self._save()
        return got

    def board(self, limit: int = 10) -> list[tuple[int, int]]:
        rows = [(int(u), r.get("coins", 0)) for u, r in self.data.items() if r.get("coins", 0) > 0]
        rows.sort(key=lambda r: (-r[1], r[0]))
        return rows[:limit]
