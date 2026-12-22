import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, os, random, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
def etext(c):
    """Text of a send call: the message text, or an embed's title, description and fields."""
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    if e is None: return c.kwargs.get("content", "") or ""
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields])
import bot, moderation
from moderation import Blocklist, parse_duration, format_duration
from game import Card, Game, GameError

OWNER = bot.OWNER_ID
assert OWNER == 1535614224850624554

# durations
for t, want in {"60m": 3600, "30s": 30, "2h": 7200, "3d": 259200, "1h30m": 5400, "1 day": 86400, "45 mins": 2700, "10 Seconds": 10}.items():
    assert parse_duration(t) == want, t
for bad in ["", "60", "m", "0m", "abc", "5x", "99999d", "-5m"]:
    try: parse_duration(bad); raise SystemExit(f"should fail {bad!r}")
    except ValueError: pass
assert format_duration(3700) == "1h 1m" and format_duration(30) == "30s" and format_duration(90000) == "1d 1h"

# blocklist persistence + expiry
path = tempfile.mktemp(suffix=".json")
b = Blocklist(path)
b.ban(5, 60, now=1000); b.blacklist(7)
b2 = Blocklist(path)
assert b2.check(5, now=1030) == ("ban", 31) and b2.check(5, now=1061) is None
assert b2.check(7) == ("blacklist", 0) and b2.check(8) is None
assert b2.unblacklist(7) and not b2.unblacklist(7) and Blocklist(path).check(7) is None
open(path, "w").write("garbage"); assert Blocklist(path).check(1) is None
os.unlink(path)

# game.remove_player
def mk(n=4):
    g = Game(list(range(1, n + 1)), random.Random(3)); return g
g = mk(); total = sum(len(h) for h in g.hands.values()) + len(g.deck) + len(g.discard)
g.turn = 2  # player 3
g.remove_player(1); assert g.players == [2, 3, 4] and g.current == 3
g.remove_player(3); assert g.players == [2, 4] and g.current == 4
assert sum(len(h) for h in g.hands.values()) + len(g.deck) + len(g.discard) == total
g.remove_player(2); assert g.winner == 4
try: mk().remove_player(99); raise SystemExit("x")
except GameError: pass
g = mk(); g.turn = 3; g.remove_player(4); assert g.current == 1   # last seat wraps
g = mk(); g.turn = 0; g.direction = -1; g.remove_player(1); assert g.current == 4

# bot layer
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json"))
def msg(text, uid=OWNER, cid=99):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False
    m.author.mention = f"<@{uid}>"; m.author.send = AsyncMock(); m.guild = object()
    m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
    return m
def table():
    t = MagicMock(); t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw): t.new = table(); return t.new
    t.channel.send = AsyncMock(side_effect=send); return t
def session(cid=99, players=(1, 2, 3)):
    s = bot.Session(1, cid); s.players = list(players); s.where = f"Srv #c{cid}"
    s.game = Game(s.players, random.Random(5)); s.message = table(); s.view = bot.TableView(s)
    bot.sessions[cid] = s; return s
def said(m): return etext(m.channel.send.call_args)

async def main():
    # non-owner can't use owner commands: they get mocked
    for text in ["p ban <@5> 10m", "p blacklist <@5>", "p games", "p kick <@2>", "p skip", "p owner", "p bans"]:
        m = msg(text, uid=2); assert await bot.handle_prefix(m) is True
        assert "hahahahaha loser" in said(m); assert not bot.blocklist.check(5)

    # ban with mention and with raw id
    bot.sessions.clear(); s = session()
    m = msg("p ban <@2> 60m"); await bot.handle_prefix(m)
    assert "banned for 1h" in said(m) and "removed from 1 game" in said(m), said(m)
    assert bot.blocklist.check(2)[0] == "ban" and 2 not in s.game.players
    m = msg("p ban 123456789012345678 2h30m"); await bot.handle_prefix(m)
    assert "2h 30m" in said(m)
    for bad, expect in [("p ban <@2>", "Give a time"), ("p ban <@2> 10", "Give a time"), ("p ban hello 5m", "Say who"), ("p ban <@2> 5x", "units"), (f"p ban {OWNER} 5m", "That's you")]:
        m = msg(bad); await bot.handle_prefix(m); assert expect in said(m), (bad, said(m))

    m = msg("p blacklist <@31>"); await bot.handle_prefix(m)
    assert "delete_after" not in m.channel.send.call_args.kwargs      # confirmations stay
    m = msg("p remove <@31> f blacklist"); await bot.handle_prefix(m)
    assert "delete_after" not in m.channel.send.call_args.kwargs
    m = msg("p bans"); await bot.handle_prefix(m); assert "delete_after" not in m.channel.send.call_args.kwargs
    assert "[DEVELOPER]" in m.channel.send.call_args.kwargs["embed"].footer.text and "Bans and blacklist" in said(m)
    m = msg("p draw", uid=2); await bot.handle_prefix(m); assert "[DEVELOPER]" not in said(m)
    # banned user is blocked everywhere
    m = msg("p draw", uid=2); await bot.handle_prefix(m)
    assert "banned" in said(m) and "1h" in said(m)
    m = msg("p rules", uid=2); await bot.handle_prefix(m); assert "banned" in said(m)
    view = bot.TableView(s); i = MagicMock(); i.user.id = 2; i.response.send_message = AsyncMock()
    assert await view.interaction_check(i) is False and i.response.send_message.call_args.kwargs["ephemeral"]
    i.user.id = 3; assert await view.interaction_check(i) is True
    i.user.id = OWNER; assert await view.interaction_check(i) is True
    tree = bot.PochoTree.__new__(bot.PochoTree); i.user.id = 2
    assert await tree.interaction_check(i) is False

    # unban + blacklist + remove from blacklist
    m = msg("p unban <@2>"); await bot.handle_prefix(m); assert "can play again" in said(m) and bot.blocklist.check(2) is None
    s = session(players=(1, 2, 3))
    m = msg("p blacklist <@3>"); await bot.handle_prefix(m); assert "blacklisted" in said(m) and "removed from 1" in said(m)
    assert bot.blocklist.check(3) == ("blacklist", 0)
    m = msg("p draw", uid=3); await bot.handle_prefix(m); assert "blacklisted" in said(m)
    for bad in ["p remove <@3>", "p remove <@3> blacklist", "p remove <@3> x blacklist", "p remove <@3> f nothing"]:
        m = msg(bad); await bot.handle_prefix(m); assert "Use" in said(m), bad
    m = msg("p remove <@3> f blacklist"); await bot.handle_prefix(m)
    assert "off the blacklist" in said(m) and bot.blocklist.check(3) is None
    m = msg("p remove <@3> from blacklist"); await bot.handle_prefix(m); assert "isn't blacklisted" in said(m)
    m = msg("p blacklist <@9>"); await bot.handle_prefix(m); m = msg("p blacklist <@9>"); await bot.handle_prefix(m); assert "already" in said(m)
    m = msg("p ban <@8> 1d"); await bot.handle_prefix(m)
    m = msg("p bans"); await bot.handle_prefix(m); assert "<@9>" in said(m) and "<@8>" in said(m)
    # blacklisting persists across a fresh Blocklist object
    assert Blocklist(bot.blocklist.path).check(9) == ("blacklist", 0)

    # games, end any channel, skip, kick
    bot.sessions.clear(); a = session(99); c = session(55)
    m = msg("p games"); await bot.handle_prefix(m); assert "`55`" in said(m) and "Srv #c99" in said(m)
    m = msg("p end 55", cid=99); await bot.handle_prefix(m); assert 55 not in bot.sessions and 99 in bot.sessions
    m = msg("p end 12345"); await bot.handle_prefix(m); assert "no Pocho" in said(m)
    stranger = msg("p end 99", uid=5); await bot.handle_prefix(stranger); assert "Only the host" in said(stranger)  # digits ignored for non-owners
    m = msg("p skip"); cur = a.game.current; before = len(a.game.hands[cur]); await bot.handle_prefix(m)
    assert a.game.current != cur and len(a.game.hands[cur]) == before + 1 and "draw and pass" in said(m)
    m = msg("p kick <@2>"); await bot.handle_prefix(m); assert "Removed" in said(m) and 2 not in a.game.players
    m = msg("p kick <@77>"); await bot.handle_prefix(m); assert "isn't in" in said(m)
    m = msg("p kick <@1>"); await bot.handle_prefix(m)   # 2 left -> last wins
    assert a.game.winner is not None and 99 not in bot.sessions
    # lobby kick/ban
    lob = bot.Session(1, 44); lob.players = [1, 2]; lob.message = table(); bot.sessions[44] = lob
    await bot.remove_everywhere(2); assert lob.players == [1]; lob.message.edit.assert_awaited()
    await bot.remove_everywhere(1); assert 44 not in bot.sessions
    m = msg("p owner"); await bot.handle_prefix(m); assert "Owner commands" in etext(m.author.send.call_args) and "Sent to your DMs" in said(m)

    # rules are public and stay
    m = msg("p rules", uid=2); await bot.handle_prefix(m)
    assert "delete_after" not in m.channel.send.call_args.kwargs and "How to play Pocho" in m.channel.send.call_args.kwargs["embed"].title
    import inspect; src = inspect.getsource(bot.rules_cmd.callback)
    assert "ephemeral" not in src
    print("ALL OWNER TESTS PASSED")

asyncio.run(main())
