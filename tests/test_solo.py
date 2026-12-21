import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, random, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, pochobot
from game import Game, Card
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

# ---- strategy
rng = random.Random(3)
g = Game([1, 2], rng=rng)
g.hands[2] = [Card("R", "5"), Card(None, "wild"), Card("B", "skip")]
g.color = "R"; g.discard.append(Card("R", "7")); g.turn = 1
pochobot.MISTAKE_CHANCE = 0
act, card, col = pochobot.choose(g, 2, random.Random(1))
check(act == "play" and card == Card("R", "5"), f"plays the plain match before the wild: {card}")
g.hands[2] = [Card(None, "wild"), Card("G", "1"), Card("G", "2")]; g.color = "R"
act, card, col = pochobot.choose(g, 2, random.Random(1))
check(card == Card(None, "wild") and col == "G", f"wild only: picks the colour it holds: {card} {col}")
g.hands[2] = [Card("G", "1"), Card("B", "2")]
check(pochobot.choose(g, 2)[0] == "draw", "draws with nothing playable")
g.hands[2] = [Card("R", "+2"), Card(None, "+4"), Card("R", "1")]; g.pending = 2; g.pending_kind = "+2"
act, card, col = pochobot.choose(g, 2, random.Random(1))
check(act == "play" and card == Card("R", "+2"), "stacks the smaller draw card first")
g.pending = 0; g.pending_kind = None
# it always makes legal moves, over many full games against a random player
wins = 0
for seed in range(150):
    r = random.Random(seed); g = Game([1, 2], rng=r)
    for _ in range(800):
        if g.winner: break
        me = g.current
        if me == 2:
            act, card, col = pochobot.choose(g, 2, r)
        else:
            pl = [c for c in set(g.hands[1]) if g.can_play(c, 1)]
            if pl:
                card = r.choice(pl); act = "play"; col = r.choice("RYGB") if card.color is None else None
            else: act = "draw"
        (g.draw(me) if act == "draw" else g.play(me, card, col))
    check(g.winner is not None, f"game {seed} finishes")
    wins += g.winner == 2
check(wins > 60, f"bot is competitive: {wins}/150")

# ---- the session
bot.history = bot.history.__class__(tempfile.mktemp(suffix=".json")) if hasattr(bot.history, "__class__") else bot.history
bot.bot_client = MagicMock(); bot.bot_client.user.id = 999
bot.BOT_THINK_SECONDS = (0, 0)
recorded = []
bot.history.record = lambda *a, **k: recorded.append(a)
bot.record_pocho_win = lambda *a, **k: recorded.append(a)
def channel(cid):
    ch = MagicMock(); ch.id = cid; ch.guild = MagicMock(id=77); ch.guild.name = "S"; ch.name = "c"
    async def send(**kw):
        m = MagicMock(); m.channel = ch; m.id = random.randint(1, 10**9); m.edit = AsyncMock(); m.delete = AsyncMock(); m.kw = kw
        ch.last = m; return m
    ch.send = AsyncMock(side_effect=send)
    return ch
async def main():
    ch = channel(4242)
    err = await bot.start_solo(ch, 5)
    check(err is None, err)
    s = bot.sessions.get(4242)
    check(s is not None and s.solo_bot == 999 and sorted(s.game.players) == [5, 999] and not s.ranked, "solo session set up")
    check(await bot.start_solo(ch, 5), "can't start a second game in the same channel")
    moves = 0
    for _ in range(2000):
        if bot.sessions.get(4242) is not s: break
        g = s.game
        if g.current == 5:
            async with s.lock:
                pl = [c for c in set(g.hands[5]) if g.can_play(c, 5)]
                if pl:
                    c = pl[0]; g.play(5, c, "R" if c.color is None else None)
                else: g.draw(5)
                bot.sync_calls(s, 5)
                await bot.refresh(s)
            moves += 1
        else:
            check(s.timer is None and s.deadline == 0, "no turn timer while the bot is up")
            await asyncio.sleep(0.01)
    check(bot.sessions.get(4242) is not s, "game ended and was cleaned up")
    check(s.game.winner in (5, 999), "has a winner")
    check(not recorded, f"bot games are not recorded: {recorded}")
    check(4242 not in bot.last_games, "no rematch for bot games")
    check("view" not in ch.last.kw, "no rematch button under the final table")
    # a human leaving ends it with the bot as winner and no stats
    ch2 = channel(4343); await bot.start_solo(ch2, 6); s2 = bot.sessions[4343]
    await bot.remove_from_session(s2, 6)
    check(bot.sessions.get(4343) is not s2 and not recorded, "leaving ends the solo game")
    # ending the game cancels the bot
    ch3 = channel(4444); await bot.start_solo(ch3, 7); s3 = bot.sessions[4444]
    await bot.end_session(s3); await asyncio.sleep(0.05)
    check(not recorded and bot.sessions.get(4444) is None, "ended game records nothing")
asyncio.run(main())
print("done" if not fails else f"{fails} failures")
