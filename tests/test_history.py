import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, random, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
def etext(c):
    """Text of a send call: the message text, or an embed's title, description and fields."""
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    if e is None: return c.kwargs.get("content", "") or ""
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields])
import discord, bot
from history import GameHistory
from game import Card, Game
path = tempfile.mktemp(suffix=".jsonl")
bot.history = GameHistory(path); bot.prefix_enabled = True
G = 1000

h = bot.history
h.record(G, 1, [1, 2, 3], 1, 100, now=200); h.record(G, 1, [1, 2], 2, 300, now=400); h.record(G, 1, [1, 2, 3], 1, 500, now=600)
h.record(G, 1, [1, 2], None, 700, now=800)                 # ended, no winner: not counted
h.record(2000, 9, [1, 4], 4, 1, now=2)                       # other server
assert h.stats(G, 1)["games"] == 3 and h.stats(G, 1)["wins"] == 2 and h.stats(G, 1)["rate"] == 67
assert h.stats(G, 2)["wins"] == 1 and h.stats(G, 3)["games"] == 2 and h.stats(G, 99)["games"] == 0 and h.stats(G, 99)["last"] is None
lb = h.leaderboard(G); assert lb[0] == (1, 2, 3) and lb[1] == (2, 1, 3) and lb[2] == (3, 0, 2) and all(r[0] != 4 for r in lb)
assert len(h.recent(G)) == 4 and h.recent(G)[0]["end"] == 800 and len(h.recent(G, 2)) == 2
h2 = GameHistory(path); assert len(h2.games) == 5 and h2.stats(G, 1)["wins"] == 2     # persisted
open(path, "a").write("not json\n"); assert len(GameHistory(path).games) == 5          # bad line skipped
print("history core OK")

def table():
    t = MagicMock(); t.id = 1; t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw): t.new = table(); t.new.channel.send = t.channel.send; return t.new
    t.channel.send = AsyncMock(side_effect=send); return t
def msg(text, uid=1, cid=99, gid=G):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.guild.id = gid; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def said(m): return etext(m.channel.send.call_args)

async def main():
    bot.TURN_SECONDS = 0
    # a real game logs when someone wins
    bot.history = GameHistory(tempfile.mktemp(suffix=".jsonl"))
    s = bot.Session(1, 99); s.guild_id = 555; s.players = [1, 2, 3]; s.start_players = [1, 2, 3]; s.started_at = 50
    s.game = Game([1, 2, 3], random.Random(1)); s.message = table(); s.view = bot.TableView(s); bot.sessions[99] = s
    g = s.game; g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"; g.hands[1] = [Card("R", "9")]
    await bot.act(s, bot.PrefixContext(msg("p play red 9", 1)), lambda g_: g_.play(1, Card("R", "9")))
    assert bot.history.stats(555, 1) == {**bot.history.stats(555, 1), "games": 1, "wins": 1}
    assert bot.history.games[-1]["players"] == [1, 2, 3] and bot.history.games[-1]["start"] == 50
    # leavers still count as having played
    s2 = bot.Session(1, 98); s2.guild_id = 555; s2.players = [1, 2, 3]; s2.start_players = [1, 2, 3]
    s2.game = Game([1, 2, 3], random.Random(2)); s2.message = table(); s2.view = bot.TableView(s2); bot.sessions[98] = s2
    s2.game.turn = 0
    await bot.remove_from_session(s2, 3, "left the game."); await bot.remove_from_session(s2, 2, "left the game.")
    assert s2.game.winner == 1 and bot.history.stats(555, 3)["games"] == 2 and bot.history.stats(555, 3)["wins"] == 0
    # ending a running game without a winner is logged, but doesn't count
    s3 = bot.Session(1, 97); s3.guild_id = 555; s3.players = [1, 2]; s3.start_players = [1, 2]
    s3.game = Game([1, 2], random.Random(3)); s3.message = table(); s3.view = bot.TableView(s3); bot.sessions[97] = s3
    before = bot.history.stats(555, 2)["games"]; await bot.end_session(s3)
    assert bot.history.games[-1]["winner"] is None and bot.history.stats(555, 2)["games"] == before
    # ending a lobby logs nothing
    n = len(bot.history.games); lob = bot.Session(1, 96); lob.message = table(); bot.sessions[96] = lob; await bot.end_session(lob); assert len(bot.history.games) == n
    print("recording OK")

    # prefix commands
    m = msg("p stats", uid=1, gid=555); await bot.handle_prefix(m); assert "Games: 2, wins: 2, win rate: 100%" in said(m), said(m)
    m = msg("p stats <@3>", uid=1, gid=555); await bot.handle_prefix(m); assert "Games: 2, wins: 0, win rate: 0%" in said(m) and "lost" in said(m)
    m = msg("p stats <@99>", uid=1, gid=555); await bot.handle_prefix(m); assert "No finished casual games here yet" in said(m)
    m = msg("p stats nobody", uid=1, gid=555); await bot.handle_prefix(m); assert "Say who" in said(m)
    m = msg("p leaderboard", uid=5, gid=555); await bot.handle_prefix(m); assert "1. <@1>: 2 wins in 2 games (100%)" in said(m) and "<@2>: 0 wins" in said(m)
    m = msg("p lb", uid=5, gid=555); await bot.handle_prefix(m); assert "leaderboard" in said(m)
    m = msg("p history", uid=5, gid=555); await bot.handle_prefix(m); t = said(m)
    assert "Recent games" in t and "won against 2 other players" in t and "ended without a winner" in t
    m = msg("p leaderboard", uid=5, gid=777); await bot.handle_prefix(m); assert "No finished casual games" in said(m)
    m = msg("p history", uid=5, gid=777); await bot.handle_prefix(m); assert "No games have been played" in said(m)
    m = msg("p commands", uid=5); await bot.handle_prefix(m); assert "leaderboard" in said(m) and "stats" in said(m)
    # slash
    i = MagicMock(); i.guild_id = 555; i.user.id = 1; i.response.send_message = AsyncMock()
    await bot.stats_cmd.callback(i, None); assert "Games: 2" in etext(i.response.send_message.call_args)
    u = MagicMock(); u.id = 3; await bot.stats_cmd.callback(i, u); assert "Games: 2" in etext(i.response.send_message.call_args)
    await bot.leaderboard_cmd.callback(i); assert "leaderboard" in etext(i.response.send_message.call_args)
    await bot.history_cmd.callback(i); assert "Recent games" in etext(i.response.send_message.call_args)
    assert i.response.send_message.call_args.kwargs["allowed_mentions"].users is False
    assert sorted(c.name for c in bot.pocho.commands) == sorted(["call","disable","enable","draw","end","fourrow","hand","history","join","chess","leaderboard","leave","mines","play","pocho","prefix","queue","rank","ranked","rankedlb","rematch","rules","start","stats","unqueue"])
    print("ALL HISTORY TESTS PASSED")
asyncio.run(main())
