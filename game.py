"""Pocho (Uno-style) game rules.

Pure Python with no Discord code in here, so it is easy to test and to tweak.

House rules implemented:
  * Draw cards stack. A Draw 2 can be answered with a Draw 2 or a Wild Draw 4.
    A Wild Draw 4 can only be answered with another Wild Draw 4.
    If you can't (or don't want to) stack, you draw the whole pile and lose your turn.
  * Reverse acts like Skip with 2 players.
  * Wild Draw 4 can be played at any time (no challenges).
  * No playable card: draw one card. Drawing ends your turn automatically.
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

    @property
    def name(self) -> str:
        """Plain text name, no emoji: "Red 5", "Blue Skip", "Wild Draw 4"."""
        label = KIND_LABELS.get(self.kind, self.kind)
        return f"{COLOR_NAMES[self.color]} {label}" if self.color else label


def sort_key(card: Card):
    color_index = COLORS.index(card.color) if card.color else len(COLORS)
    return (color_index, KIND_ORDER.index(card.kind))


def build_deck(decks: int = 1) -> list[Card]:
    """Standard 108-card Uno deck (or several of them)."""
    deck: list[Card] = []
    for color in COLORS:
        deck.append(Card(color, "0"))
        for n in range(1, 10):
            deck += [Card(color, str(n))] * 2
        for kind in ("skip", "rev", "+2"):
            deck += [Card(color, kind)] * 2
    deck += [Card(None, "wild")] * 4
    deck += [Card(None, "+4")] * 4
    return deck * max(1, decks)


class Game:
    def __init__(
        self,
        players: list[int],
        rng: random.Random | None = None,
        decks: int = 1,
        hand_size: int = HAND_SIZE,
        strict_finish: bool = False,
    ):
        if not MIN_PLAYERS <= len(players) <= MAX_PLAYERS:
            raise GameError(f"Pocho needs {MIN_PLAYERS} to {MAX_PLAYERS} players.")
        self.rng = rng or random.Random()
        self.players = list(players)

        self.strict_finish = strict_finish  # can't win by playing a +2 or +4
        self.deck = build_deck(decks)
        self.rng.shuffle(self.deck)
        self.discard: list[Card] = []
        self.hands = {p: [self.deck.pop() for _ in range(hand_size)] for p in self.players}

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

    def finishes_with_draw_card(self, card: Card, player: int | None) -> bool:
        """Strict finish: a +2 or +4 can't be your last card."""
        return bool(
            self.strict_finish and player in self.hands and len(self.hands[player]) == 1
            and card.kind in ("+2", "+4")
        )

    def can_play(self, card: Card, player: int | None = None) -> bool:
        if self.finishes_with_draw_card(card, player):
            return False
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
        if self.finishes_with_draw_card(card, player):
            raise GameError(
                "You can't win with a +2 or +4. Draw instead, or wait to play a different last card."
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

        hand = self.hands[player]
        hand.remove(card)
        self.discard.append(card)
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

        self.log = text
        self.turn = self._advance(steps)

    def draw(self, player: int) -> None:
        """Draw one card (or take the whole draw penalty). Drawing ends your turn."""
        self._check_turn(player)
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
        if cards:
            self.hands[player].extend(cards)
            self.log = f"{me} drew a card. Turn passes."
        else:
            self.log = f"{me} tried to draw but the deck is empty. Turn passes."
        self.turn = self._advance(1)

    def penalize(self, player: int, n: int = 2) -> int:
        """Give a player n extra cards (used for forgetting to call Pocho). Returns how many."""
        if player not in self.hands:
            raise GameError("That player isn't in this game.")
        cards = self._take(n)
        self.hands[player].extend(cards)
        return len(cards)

    def give_card(self, giver: int, taker: int, card: Card) -> None:
        """Move one card from one player's hand to another's (ranked missed-Pocho penalty)."""
        if giver not in self.hands or taker not in self.hands:
            raise GameError("That player isn't in this game.")
        if len(self.hands[giver]) <= 1:
            raise GameError("You can't give away your last card.")
        if card not in self.hands[giver]:
            raise GameError("You don't have that card.")
        self.hands[giver].remove(card)
        self.hands[taker].append(card)

    def remove_player(self, player: int, why: str = "was removed from the game.") -> None:
        """Take a player out mid-game (leave, idle, owner kick or ban). Their cards go to the
        bottom of the deck. If only one player is left, that player wins."""
        if player not in self.hands:
            raise GameError("That player isn't in this game.")
        idx = self.players.index(player)
        self.deck[0:0] = self.hands.pop(player)
        self.players.pop(idx)
        if len(self.players) == 1:
            self.winner = self.players[0]
            self.turn = 0
            self.pending = 0
            self.pending_kind = None
            self.log = f"<@{player}> {why} <@{self.winner}> wins!"
            return
        if idx < self.turn:
            self.turn -= 1
        elif idx == self.turn:
            # The leaver was up (and facing any draw penalty); the next player starts clean.
            self.pending = 0
            self.pending_kind = None
            self.turn = (idx - 1) % len(self.players) if self.direction == -1 else idx % len(self.players)
        self.log = f"<@{player}> {why}"


# ---- typing cards as text (for prefix commands like "p play red 5") -------

COLOR_WORDS = {
    "r": "R", "red": "R", "y": "Y", "yellow": "Y",
    "g": "G", "green": "G", "b": "B", "blue": "B",
}
KIND_WORDS = {
    "skip": "skip", "reverse": "rev", "rev": "rev",
    "+2": "+2", "draw2": "+2", "d2": "+2", "plus2": "+2",
    "wild": "wild", "w": "wild",
    "+4": "+4", "wild4": "+4", "w4": "+4", "draw4": "+4", "d4": "+4",
}
KIND_WORDS.update({str(n): str(n) for n in range(10)})

PLAY_HELP = "Try `P play red 5`, `.play blue skip`, `.play red +2` or `.play wild green`."


def parse_card(text: str) -> tuple[Card, str | None]:
    """Turn text like "red 5", "r5", "blue skip" or "wild green" into (card, chosen_color).

    chosen_color is only set for wild cards. Raises GameError with a friendly message.
    """
    color: str | None = None
    kind: str | None = None
    for token in text.lower().replace(",", " ").split():
        if token in COLOR_WORDS and color is None:
            color = COLOR_WORDS[token]
        elif token in KIND_WORDS and kind is None:
            kind = KIND_WORDS[token]
        elif (
            len(token) > 1 and token[0] in "rygb" and token[1:] in KIND_WORDS
            and color is None and kind is None
        ):
            color, kind = COLOR_WORDS[token[0]], KIND_WORDS[token[1:]]
        else:
            raise GameError(f"I don't understand \"{token}\". {PLAY_HELP}")
    if kind is None:
        raise GameError(f"Which card? {PLAY_HELP}")
    if kind in ("wild", "+4"):
        return Card(None, kind), color
    if color is None:
        raise GameError(f"Which color? {PLAY_HELP}")
    return Card(color, kind), None
