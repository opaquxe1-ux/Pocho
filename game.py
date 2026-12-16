"""Ppocho (Uno-style) game rules.

Pure Python with no Discord code in here, so it is easy to test and to tweak.

House rules implemented:
  * Draw cards stack. A Draw 2 can be answered with a Draw 2 or a Wild Draw 4.
    A Wild Draw 4 can only be answered with another Wild Draw 4.
    If you can't (or don't want to) stack, you draw the whole pile and lose your turn.
  * Reverse acts like Skip with 2 players.
  * Wild Draw 4 can be played at any time (no challenges).
  * No playable card: draw one. If it is playable you may play it, otherwise pass.
  * Pressing "Ppocho!" when someone is down to one card: if it is that player, they are
    safe. If it is anyone else, that player draws 2.
  * First player to empty their hand wins the round.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

COLORS = ["R", "Y", "G", "B"]
COLOR_NAMES = {"R": "Red", "Y": "Yellow", "G": "Green", "B": "Blue"}
COLOR_EMOJI = {"R": "🟥", "Y": "🟨", "G": "🟩", "B": "🟦"}

MIN_PLAYERS = 2
MAX_PLAYERS = 8
HAND_SIZE = 7
POCHO_PENALTY = 2

KIND_LABELS = {
    "skip": "Skip",
    "rev": "Reverse",
    "+2": "Draw 2",
    "wild": "Wild",
    "+4": "Wild Draw 4",
}
KIND_ORDER = [str(n) for n in range(10)] + ["skip", "rev", "+2", "wild", "+4"]


class GameError(Exception):
    """Raised for an illegal move. The message is safe to show to players."""


@dataclass(frozen=True)
class Card:
    color: str | None  # None for wild cards
    kind: str  # "0".."9", "skip", "rev", "+2", "wild", "+4"

    @property
    def code(self) -> str:
        return f"{self.color or 'W'}{self.kind}"

    @staticmethod
    def from_code(code: str) -> "Card":
        color = None if code[0] == "W" else code[0]
        return Card(color, code[1:])

    @property
    def text(self) -> str:
        label = KIND_LABELS.get(self.kind, self.kind)
        emoji = COLOR_EMOJI[self.color] if self.color else "🌈"
        return f"{emoji} {label}"


def sort_key(card: Card):
    color_index = COLORS.index(card.color) if card.color else len(COLORS)
    return (color_index, KIND_ORDER.index(card.kind))


def build_deck() -> list[Card]:
    """Standard 108-card Uno deck."""
    deck: list[Card] = []
    for color in COLORS:
        deck.append(Card(color, "0"))
        for n in range(1, 10):
            deck += [Card(color, str(n))] * 2
        for kind in ("skip", "rev", "+2"):
            deck += [Card(color, kind)] * 2
    deck += [Card(None, "wild")] * 4
    deck += [Card(None, "+4")] * 4
    return deck


class Game:
    def __init__(self, players: list[int], rng: random.Random | None = None):
        if not MIN_PLAYERS <= len(players) <= MAX_PLAYERS:
            raise GameError(f"Ppocho needs {MIN_PLAYERS} to {MAX_PLAYERS} players.")
        self.rng = rng or random.Random()
        self.players = list(players)

        self.deck = build_deck()
        self.rng.shuffle(self.deck)
        self.discard: list[Card] = []
        self.hands = {p: [self.deck.pop() for _ in range(HAND_SIZE)] for p in self.players}

        # The starting card is always a number card (put anything else at the bottom).
        while True:
            card = self.deck.pop()
            if card.kind.isdigit():
                break
            self.deck.insert(0, card)
        self.discard.append(card)

        self.color: str = card.color
        self.turn = 0
        self.direction = 1
        self.pending = 0  # draw penalty waiting for the current player
        self.pending_kind: str | None = None  # "+2" or "+4"
        self.drawn: Card | None = None  # card just drawn that may still be played
        self.vulnerable: int | None = None  # player on one card who hasn't been called
        self.winner: int | None = None
        self.log = f"Game started! First card: {card.text}."

    # ---- read-only helpers -------------------------------------------------

    @property
    def top(self) -> Card:
        return self.discard[-1]

    @property
    def current(self) -> int:
        return self.players[self.turn]

    def hand(self, player: int) -> list[Card]:
        return sorted(self.hands[player], key=sort_key)

    def can_stack(self, card: Card) -> bool:
        if self.pending_kind == "+2":
            return card.kind in ("+2", "+4")
        if self.pending_kind == "+4":
            return card.kind == "+4"
        return False

    def can_play(self, card: Card) -> bool:
        if self.pending:
            return self.can_stack(card)
        if card.color is None:
            return True
        return card.color == self.color or card.kind == self.top.kind

    # ---- internals ---------------------------------------------------------

    def _advance(self, steps: int = 1) -> int:
        return (self.turn + self.direction * steps) % len(self.players)

    def _take(self, n: int) -> list[Card]:
        cards: list[Card] = []
        for _ in range(n):
            if not self.deck:
                if len(self.discard) <= 1:
                    break
                top = self.discard.pop()
                self.deck = self.discard
                self.discard = [top]
                self.rng.shuffle(self.deck)
            cards.append(self.deck.pop())
        return cards

    def _check_turn(self, player: int) -> None:
        if self.winner is not None:
            raise GameError("The game is over.")
        if player not in self.hands:
            raise GameError("You're not in this game.")
        if player != self.current:
            raise GameError("It's not your turn.")

    # ---- actions -----------------------------------------------------------

    def check_play(self, player: int, card: Card) -> None:
        self._check_turn(player)
        if card not in self.hands[player]:
            raise GameError("You don't have that card.")
        if self.drawn is not None and card != self.drawn:
            raise GameError(
                f"After drawing you can only play the card you drew ({self.drawn.text}), or pass."
            )
        if not self.can_play(card):
            if self.pending:
                raise GameError(
                    f"A +{self.pending} penalty is active. Stack a draw card or draw them."
                )
            raise GameError(
                f"You can't play {card.text} on {self.top.text} "
                f"(color: {COLOR_NAMES[self.color]})."
            )

    def play(self, player: int, card: Card, color: str | None = None) -> None:
        self.check_play(player, card)
        if card.color is None and color not in COLORS:
            raise GameError("Pick a color for your wild card.")

        self.vulnerable = None
        hand = self.hands[player]
        hand.remove(card)
        self.discard.append(card)
        self.drawn = None
        self.color = card.color or color

        me = f"<@{player}>"
        n = len(self.players)
        nxt = self.players[self._advance(1)]
        steps = 1
        text = f"{me} played {card.text}"
        if card.color is None:
            text += f" and chose {COLOR_EMOJI[self.color]} {COLOR_NAMES[self.color]}"
        text += "."

        if card.kind == "skip":
            steps = 2
            text += f" <@{nxt}> is skipped."
        elif card.kind == "rev":
            if n == 2:
                steps = 2
                text += " With 2 players Reverse works like Skip."
            else:
                self.direction *= -1
                text += " Direction reversed."
        elif card.kind in ("+2", "+4"):
            self.pending += int(card.kind[1:])
            self.pending_kind = card.kind
            text += f" <@{nxt}> must stack or draw {self.pending}."

        if not hand:
            self.winner = player
            self.log = f"🏆 {me} played their last card and wins!"
            return

        if len(hand) == 1:
            self.vulnerable = player
            text += f" {me} has ONE card left. Press Ppocho!"

        self.log = text
        self.turn = self._advance(steps)

    def draw(self, player: int) -> None:
        self._check_turn(player)
        if self.drawn is not None:
            raise GameError("You already drew. Play that card or pass.")
        self.vulnerable = None
        me = f"<@{player}>"

        if self.pending:
            cards = self._take(self.pending)
            self.hands[player].extend(cards)
            self.log = f"{me} drew {len(cards)} cards and lost their turn."
            self.pending = 0
            self.pending_kind = None
            self.turn = self._advance(1)
            return

        cards = self._take(1)
        if not cards:
            self.log = f"{me} tried to draw but the deck is empty. Turn passes."
            self.turn = self._advance(1)
            return
        card = cards[0]
        self.hands[player].append(card)
        if self.can_play(card):
            self.drawn = card
            self.log = f"{me} drew a card. They may play it or pass."
        else:
            self.log = f"{me} drew a card and can't play it. Turn passes."
            self.turn = self._advance(1)

    def pass_turn(self, player: int) -> None:
        self._check_turn(player)
        if self.drawn is None:
            raise GameError("You can only pass after drawing a card.")
        self.vulnerable = None
        self.drawn = None
        self.log = f"<@{player}> passed."
        self.turn = self._advance(1)

    def call_pocho(self, presser: int) -> None:
        if self.winner is not None:
            raise GameError("The game is over.")
        if presser not in self.hands:
            raise GameError("You're not in this game.")
        target = self.vulnerable
        if target is None:
            raise GameError("Nobody needs to call Ppocho right now.")
        self.vulnerable = None
        if presser == target:
            self.log = f"<@{target}> called Ppocho and is safe!"
        else:
            cards = self._take(POCHO_PENALTY)
            self.hands[target].extend(cards)
            self.log = (
                f"<@{presser}> caught <@{target}> without calling Ppocho! "
                f"<@{target}> draws {len(cards)}."
            )
