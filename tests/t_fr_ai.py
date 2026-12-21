import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import sys, time, random
sys.path.insert(0, _ROOT)
import fourrow as fr, fourrow_ai as ai

# immediate win / block
g = fr.FourRowGame(1, 2, 9)
for c in (0, 6, 1, 6, 2, 5):            # red has 3 on the bottom (cols 0-2); yellow has a pile
    g.drop(g.to_move, c)
assert g.to_move == 1
for lvl in ai.LEVELS:
    assert ai.choose_column(g, lvl) == 3, lvl                                # red wins at column 4
g2 = fr.FourRowGame(1, 2, 9)
for c in (0, 6, 1, 5, 4, 6, 2):                                              # yellow to move; red threatens col 3 (0,1,2)
    g2.drop(g2.to_move, c)
print("block:", {lvl: ai.choose_column(g2, lvl) for lvl in ai.LEVELS})
assert all(ai.choose_column(g2, lvl) == 3 for lvl in ("medium", "hard", "expert"))

# speed
for lvl in ("easy", "medium", "hard", "expert"):
    g3 = fr.FourRowGame(1, 2, 9)
    for c in (3, 3, 2, 4):
        g3.drop(g3.to_move, c)
    t = time.time(); col = ai.choose_column(g3, lvl); print(lvl, col, round(time.time() - t, 2), "s")

# strength: expert vs easy, medium vs easy (both colours)
def play(red_lvl, yellow_lvl, seed):
    rng = random.Random(seed); g = fr.FourRowGame(1, 2, 9)
    while not g.over:
        lvl = red_lvl if g.to_move == 1 else yellow_lvl
        g.drop(g.to_move, ai.choose_column(g, lvl, rng))
    return g.result
res = {"hard>easy": [], "medium>easy": [], "expert>medium": []}
for seed in range(3):
    r = play("medium", "easy", seed); y = play("easy", "medium", seed); res["medium>easy"] += [r == "red", y == "yellow"]
    r = play("hard", "easy", seed); y = play("easy", "hard", seed); res["hard>easy"] += [r == "red", y == "yellow"]
for k, v in res.items():
    if v: print(k, sum(v), "of", len(v))
