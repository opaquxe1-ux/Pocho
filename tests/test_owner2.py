import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, random, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot
from history import GameHistory
from game import Card, Game
OWNER = bot.OWNER_ID; G = 4242
bot.history = GameHistory(tempfile.mktemp(suffix=".jsonl")); bot.prefix_enabled = True; bot.TURN_SECONDS = 0
def table():
    t = MagicMock(); t.id = 1; t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw): t.new = table(); t.new.channel.send = t.channel.send; return t.new
    t.channel.send = AsyncMock(side_effect=send); return t
def msg(text, uid=OWNER, cid=99):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = G; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(side_effect=AssertionError("must not be called for proxied commands")); return m
def said(m): return m.channel.send.call_args.args[0]
U = 111111111111111111; V = 222222222222222222

async def main():
    h = bot.history
    # adjustments
    m = msg(f"p addwin <@{U}> 3"); await bot.handle_prefix(m); assert "Added 3 wins to" in said(m) and "3 wins in 3 games" in said(m), said(m)
    m = msg(f"p addloss <@{U}> 2"); await bot.handle_prefix(m); assert "Added 2 losses" in said(m) and "3 wins in 5 games" in said(m)
    m = msg(f"p addwin <@{U}>"); await bot.handle_prefix(m); assert "Added 1 win " in said(m) and "4 wins in 6 games" in said(m)
    m = msg(f"p addwin <@{U}> -2"); await bot.handle_prefix(m); assert "Removed 2 wins from" in said(m) and "2 wins in 4 games" in said(m)
    m = msg(f"p addwin <@{U}> -50"); await bot.handle_prefix(m); assert "0 wins" in said(m)           # never negative
    for bad, expect in [(f"p addwin <@{U}> abc", "whole number"), (f"p addwin <@{U}> 0", "between"), (f"p addwin <@{U}> 5000", "between"), ("p addwin", "Say who")]:
        m = msg(bad); await bot.handle_prefix(m); assert expect in said(m), (bad, said(m))
    bot.history.adjust(G, V, wins=2, losses=1)
    st = h.stats(G, V); assert (st["wins"], st["games"], st["rate"]) == (2, 3, 67) and st["last"] is None
    assert "Games: 3, wins: 2" in bot.stats_text(G, V) and "Last game" not in bot.stats_text(G, V)
    lb = h.leaderboard(G); assert lb[0][0] == V and lb[0][1:] == (2, 3)
    # real games still counted together with adjustments, and reset wipes both
    h.record(G, 1, [V, 5], V, 1, now=10); assert h.stats(G, V)["wins"] == 3 and h.stats(G, V)["games"] == 4 and h.stats(G, V)["last"] is not None
    m = msg(f"p resetstats <@{V}>"); await bot.handle_prefix(m); assert "Reset" in said(m) and h.stats(G, V)["games"] == 0
    assert h.stats(G, 5)["games"] == 1                                                        # others untouched
    h2 = GameHistory(h.path); assert h2.stats(G, V)["games"] == 0 and h2.stats(G, 5)["games"] == 1   # persisted
    assert h2.stats(4343, 5)["games"] == 0                                                    # per server
    assert len(h.recent(G)) == 1                                                               # adjustments aren't "games"
    # non-owner is mocked
    for t in [f"p addwin <@{U}> 3", f"p resetstats <@{U}>", f"p as <@{U}> draw"]:
        m = msg(t, uid=5); await bot.handle_prefix(m); assert "loser" in said(m)
    print("stat adjustments OK")

    # ---- run as another player ----
    s = bot.Session(U, 99); s.guild_id = G; s.players = [U, V]; s.start_players = [U, V]
    s.game = Game([U, V], random.Random(1)); s.message = table(); s.view = bot.TableView(s); bot.sessions[99] = s
    g = s.game; g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"; g.hands[U] = [Card("R", "9"), Card("B", "3")]
    m = msg(f"p as <@{U}> play red 9"); await bot.handle_prefix(m)
    assert g.top == Card("R", "9") and g.current == V, g.log
    m = msg(f"p as <@{V}> draw"); await bot.handle_prefix(m); assert g.current == U
    m = msg(f"p as <@{U}> hand"); await bot.handle_prefix(m)
    m.author.send.assert_awaited(); assert "Your hand" in m.author.send.call_args.args[0]         # DM goes to the owner
    m = msg(f"p as <@{V}> play red 1"); await bot.handle_prefix(m); assert "not your turn" in said(m)
    m = msg(f"p as <@{U}> play wild"); await bot.handle_prefix(m); assert "need a color" in said(m)
    # banned players can still be driven by the owner
    bot.blocklist.ban(U, 600); m = msg(f"p as <@{U}> hand"); await bot.handle_prefix(m); assert "banned" not in said(m) or "Your hand" in m.author.send.call_args.args[0]
    bot.blocklist.unban(U)
    # leave as someone, and end as the host
    m = msg(f"p as <@{V}> leave"); await bot.handle_prefix(m); assert g.winner == U and 99 not in bot.sessions
    # guards
    for t, expect in [(f"p as <@{U}> ban <@{V}> 5m", "as yourself"), (f"p as <@{U}> addwin <@{V}> 5", "as yourself"), (f"p as <@{U}> as <@{V}> draw", "as yourself"),
                      (f"p as <@{U}> addemoji x", "as yourself"), (f"p as <@{U}> banana", "isn't a command"), ("p as", "Use"), (f"p as <@{U}>", "Use"), ("p as nobody draw", "Use")]:
        m = msg(t); await bot.handle_prefix(m); assert expect in said(m), (t, said(m))
    assert not bot.blocklist.check(V)
    print("run-as OK")
    print("ALL OWNER2 TESTS PASSED")
asyncio.run(main())
