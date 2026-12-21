import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import sys, random
sys.path.insert(0, _ROOT)
import fourrow as fr, fourrow_ai as ai

ai.LEVELS["expert"] = (5, 1.0, 0.0)          # a quick expert, so the test is fast


def first_moves(env, n=40):
    _old = _os.environ.get("EXPERT_SLIP")
    if env is None: _os.environ.pop("EXPERT_SLIP", None)
    else: _os.environ["EXPERT_SLIP"] = env
    try:
        g = fr.FourRowGame(1, 2, 3)
        return [ai.choose_column(g, "expert", random.Random(i)) for i in range(n)]
    finally:
        if _old is None: _os.environ.pop("EXPERT_SLIP", None)
        else: _os.environ["EXPERT_SLIP"] = _old

off = first_moves("0")
assert set(off) == {3}, off                              # switched off: always the centre
on = first_moves("1")
assert set(on) != {3} and all(c in (1, 2, 3, 4, 5) for c in on), on   # slips, but only to reasonable columns
assert off.count(3) == 40 and on.count(3) < 40

# late in the game nothing changes: slips only happen with 8 or fewer pieces
g = fr.FourRowGame(1, 2, 3)
for col in (0, 1, 0, 1, 2, 3, 2, 3, 4, 5, 4, 5):
    g.drop(g.to_move, col)
assert not g.over
a = {ai.choose_column(g, "expert", random.Random(i)) for i in range(10)}
_os.environ["EXPERT_SLIP"] = "1"
b = {ai.choose_column(g, "expert", random.Random(i)) for i in range(10)}
assert a == b and len(b) == 1, (a, b)

# a slip never throws away an available win or skips a forced block
g = fr.FourRowGame(1, 2, 3)
for col in (0, 1, 0, 1, 0):
    g.drop(g.to_move, col)       # red has three in column 0, yellow to move must block column 0
assert ai.choose_column(g, "expert", random.Random(1)) == 0
print("ok")
