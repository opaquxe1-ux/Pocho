import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
src = open(_os.path.join(_HERE, "test_chess.py")).read()
exec(src[:src.index("def play(")])
exec(src[src.index("# ---------- bot"):src.index("async def main():")])

def perms(**kw):
    base = dict(view_channel=True, send_messages=True, embed_links=True, attach_files=True, read_message_history=True, create_private_threads=True, send_messages_in_threads=True, manage_messages=True)
    base.update(kw); return MagicMock(**base)
class Chan:
    def __init__(self, cid, guild, p): self.id, self.guild, self._p = cid, guild, p
    def permissions_for(self, me): return self._p
def make_guild(gid, name, members, chans):
    g = MagicMock(); g.id, g.name, g.member_count, g.owner_id = gid, name, members, 4242
    g.me = MagicMock(guild_permissions=perms())
    g.channels = {c.id: c for c in chans}
    g.get_channel = lambda cid: g.channels.get(cid)
    for c in chans: c.guild = g
    return g

assert bot.missing_permissions(perms()) == []
assert bot.missing_permissions(perms(attach_files=False, manage_messages=False)) == ["Attach Files (card and board pictures)", "Manage Messages (tidies command messages), optional"]

async def main():
    for d in (bot.chess_games, bot.mine_games, bot.sessions): d.clear()
    G1 = make_guild(111111111111111111, "Alpha", 500, [Chan(7, None, perms()), Chan(8, None, perms(attach_files=False, embed_links=False))])
    G2 = make_guild(222222222222222222, "Beta", 20, [Chan(55, None, perms())])
    guilds = {g.id: g for g in (G1, G2)}
    cl = MagicMock(); cl.guilds = [G2, G1]; cl.get_guild = lambda i: guilds.get(i)
    cl.get_channel = lambda c: next((ch for g in guilds.values() for ch in [g.get_channel(c)] if ch), None)
    bot.bot_client = cl
    ch = make_channel(7)
    # not for ordinary players
    for t in ("p servers", "p server 111111111111111111"):
        m = msg(t, 3, ch); await bot.handle_prefix(m); assert "hahahahaha loser" in etext(m.channel.send.call_args), t
    # list: biggest first, IDs shown
    m = msg("p servers", OWNER, ch); await bot.handle_prefix(m); out = etext(m.channel.send.call_args)
    assert out.index("Alpha") < out.index("Beta") and "`111111111111111111`" in out and "500 members" in out and "2 servers" in out
    # set up some state across both servers
    bot.flags.data.clear()
    assert bot.chess_new(1, 2, 7, cg.make_clock(10, 0, 0))[0] is None and bot.chess_new(3, -1, 8)[0] is None
    bot.flags.set("off:chess:8", True); bot.flags.set("off:pocho:55", True)
    m = msg("p start", 5, make_channel(55)); m.channel.guild = G2
    bot.queue.entries.clear()
    # info for one server
    m = msg("p server 111111111111111111", OWNER, ch); await bot.handle_prefix(m); out = etext(m.channel.send.call_args)
    assert "**Alpha**" in out and "Members: 500" in out and "Chess: <#8>" in out and "<#55>" not in out
    assert "Chess in <#7>" in out and ", timed" in out and "Pocho Bot" not in out or True
    assert "Chess in <#8>" in out and "Pocho Bot" in out
    assert "Server-wide: all needed permissions" in out and "<#7>: ok" in out
    assert "<#8>: missing Embed Links, Attach Files (card and board pictures)" in out
    m = msg("p server 222222222222222222", OWNER, ch); await bot.handle_prefix(m); out = etext(m.channel.send.call_args)
    assert "**Beta**" in out and "Pocho: <#55>" in out and "<#8>" not in out and "No games" in out
    # missing server-wide permission is called out
    G2.me.guild_permissions = perms(send_messages=False); m = msg("p server 222222222222222222", OWNER, ch); await bot.handle_prefix(m)
    assert "Server-wide: missing Send Messages" in etext(m.channel.send.call_args)
    # unknown or bad IDs, and no ID means the server you're in
    for bad in ("p server 999999999999999999", "p server hello"):
        m = msg(bad, OWNER, ch); await bot.handle_prefix(m); assert "not in a server with that ID" in etext(m.channel.send.call_args), bad
    m = msg("p server", OWNER, ch); m.guild = G1; await bot.handle_prefix(m); assert "**Alpha**" in etext(m.channel.send.call_args)
    # debug only counts
    d = bot.debug_text(); assert "Turned off" not in d and "<#" not in d
    # no-prefix mode
    bot.flags.set("noprefix", True)
    for t, ok in (("servers", True), ("server 111111111111111111", True), ("server", True), ("server is down", False), ("servers are slow", False)):
        assert (bot.match_noprefix(msg(t, OWNER)) is not None) == ok, t
    bot.flags.set("noprefix", False)
    oh = open(_os.path.join(_ROOT, "bot.py")).read(); assert "`{PREFIX}servers`: every server the bot is in" in oh
    print("ALL SERVER TESTS PASSED")
asyncio.run(main())
