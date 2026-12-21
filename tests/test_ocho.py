import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import random
import sys

sys.path.insert(0, _ROOT)
from game import Card, Game, GameError, build_deck

assert len(build_deck()) == 108


def total(g):
    return len(g.deck) + len(g.discard) + sum(len(h) for h in g.hands.values())


def simulate(seed, n_players):
    rng = random.Random(seed)
    g = Game(list(range(1, n_players + 1)), rng)
    for step in range(20000):
        assert total(g) == 108, "card count drifted"
        if g.winner is not None:
            return step
        p = g.current
        playable = [c for c in g.hands[p] if g.can_play(c)]
        if playable and rng.random() < 0.9:
            c = rng.choice(playable)
            g.play(p, c, rng.choice("RYGB") if c.color is None else None)
        else:
            g.draw(p)
    raise AssertionError("game did not finish")


steps = [simulate(seed, 2 + seed % 7) for seed in range(300)]
print("300 random games finished, avg steps", sum(steps) / len(steps))

# --- targeted rule checks ---
def fresh(n=3):
    g = Game(list(range(1, n + 1)), random.Random(1))
    g.discard = [Card("R", "5")]
    g.color = "R"
    g.pending = 0
    g.pending_kind = None
    g.turn = 0
    g.direction = 1
    return g


# Draw 2 and Draw 4 stack on each other in any order
g = fresh()
g.hands[1] = [Card("R", "+2"), Card("R", "1"), Card("B", "9")]
g.hands[2] = [Card("B", "+2"), Card(None, "+4"), Card("G", "3")]
g.hands[3] = [Card("G", "+2"), Card(None, "+4"), Card("G", "4")]
g.play(1, Card("R", "+2"))
assert g.pending == 2 and g.current == 2
try:
    g.play(2, Card("G", "3")); raise SystemExit("normal card allowed on penalty")
except GameError:
    pass
g.play(2, Card("B", "+2"))  # stack
assert g.pending == 4 and g.current == 3
g.play(3, Card(None, "+4"), "G")  # +4 on +2 -> pending 8
assert g.pending == 8 and g.color == "G" and g.current == 1
g.hands[1].append(Card("Y", "+2"))
g.play(1, Card("Y", "+2"))  # +2 on a +4 is allowed too
assert g.pending == 10 and g.current == 2
before = len(g.hands[2])
g.draw(2)
assert len(g.hands[2]) == before + 10 and g.pending == 0 and g.current == 3
print("stacking OK")

# Reverse with 2 players == skip; with 3 players flips
g = fresh(2)
g.hands[1] = [Card("R", "rev"), Card("R", "1")]
g.play(1, Card("R", "rev"))
assert g.current == 1
g = fresh(3)
g.hands[1] = [Card("R", "rev"), Card("R", "1")]
g.play(1, Card("R", "rev"))
assert g.current == 3 and g.direction == -1
# Skip
g = fresh(3)
g.hands[1] = [Card("R", "skip"), Card("R", "1")]
g.play(1, Card("R", "skip"))
assert g.current == 3
print("skip/reverse OK")

# Win
g = fresh(2)
g.hands[1] = [Card("R", "9")]
g.play(1, Card("R", "9"))
assert g.winner == 1
print("win OK")

# Draw takes one card and ends the turn automatically
g = fresh(2)
g.deck.append(Card("R", "7"))  # playable card, but drawing still ends the turn
g.hands[1] = [Card("B", "1")]
g.draw(1)
assert g.hands[1] == [Card("B", "1"), Card("R", "7")] and g.current == 2
assert not hasattr(Game, "pass_turn")
print("draw auto-pass OK")
print("ALL TESTS PASSED")
