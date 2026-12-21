"""The computer player for solo Pocho: a medium-strength opponent.

It plays sensibly (keeps wilds for later, stacks draw cards, picks the colour it holds most of, goes
all out when you are close to winning) but now and then makes an ordinary human move, so it can be beaten.
Pure Python with no Discord code in here.
"""
from __future__ import annotations

import random
from collections import Counter

from game import COLORS, Card, Game

MISTAKE_CHANCE = 0.2   # how often it just plays a random legal card
ACTIONS = ("skip", "rev", "+2")


def pick_colour(hand: list[Card], rng: random.Random) -> str:
    """The colour it holds the most of (ties broken at random)."""
    counts = Counter(c.color for c in hand if c.color)
    if not counts:
        return rng.choice(COLORS)
    best = max(counts.values())
    return rng.choice([colour for colour, n in counts.items() if n == best])


def choose(game: Game, me: int, rng: random.Random | None = None) -> tuple[str, Card | None, str | None]:
    """Returns ("draw", None, None) or ("play", card, colour_for_wilds_or_None)."""
    rng = rng or random.Random()
    hand = list(game.hands[me])
    playable = sorted({c for c in hand if game.can_play(c, me)}, key=lambda c: (c.color or "", c.kind))
    if not playable:
        return ("draw", None, None)

    def result(card: Card) -> tuple[str, Card, str | None]:
        rest = list(hand)
        rest.remove(card)
        return ("play", card, pick_colour(rest, rng) if card.color is None else None)

    others = [len(h) for p, h in game.hands.items() if p != me]
    threat = min(others) if others else 99          # fewest cards any opponent holds
    if rng.random() < MISTAKE_CHANCE:
        return result(rng.choice(playable))

    if game.pending:                                # a draw penalty is waiting: stack it if we can
        twos = [c for c in playable if c.kind == "+2"]
        if twos:
            return result(twos[0])
        return result(playable[0])

    colour_counts = Counter(c.color for c in hand if c.color)
    wilds = sorted((c for c in playable if c.color is None), key=lambda c: c.kind != "wild")   # Wild before Draw 4
    plain = [c for c in playable if c.color is not None]
    if threat <= 2 and any(c.kind == "+4" for c in wilds):
        return result(next(c for c in wilds if c.kind == "+4"))   # someone is about to win: hit them
    if plain:
        def score(c: Card) -> float:
            s = colour_counts[c.color] * 0.6          # shed the colour we hold most of
            if c.kind in ACTIONS:
                s += 2.5 if threat <= 3 else 0.8      # hit harder when someone is close to winning
            elif c.kind.isdigit():
                s += int(c.kind) * 0.05
            if c.color != game.color:
                s -= 0.3                              # matching the number but switching colour
            return s + rng.random() * 0.5
        return result(max(plain, key=score))
    return result(wilds[0])                           # only wilds are playable
