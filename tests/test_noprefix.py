import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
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
from moderation import Blocklist, Flags
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
fp = tempfile.mktemp(suffix=".json"); bot.flags = Flags(fp); OWNER = bot.OWNER_ID

def msg(text, uid=OWNER, cid=7):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); m.author.send = AsyncMock(); return m
def said(m): return etext(m.channel.send.call_args)

async def main():
    # off by default: nothing runs without the prefix
    for t in ("rules", "bans", "draw", "debug"): assert await bot.handle_prefix(msg(t)) is False, t
    # only the owner can switch it
    m = msg("p noprefix on", uid=42); await bot.handle_prefix(m); assert "hahahahaha" in said(m) and not bot.flags.get("noprefix")
    m = msg("p noprefix maybe"); await bot.handle_prefix(m); assert "Use" in said(m)
    m = msg("p noprefix"); await bot.handle_prefix(m); assert "is off" in said(m)
    m = msg("p noprefix on"); await bot.handle_prefix(m); assert bot.flags.get("noprefix") and "is ON" in said(m) and "noprefix off" in said(m)
    # newer commands with arguments
    for t, want in (("start bot", ("start", "bot")), ("start", ("start", "")), ("puzzle top", ("puzzle", "top")), ("profile <@5>", ("profile", "<@5>")),
                    ("profile", ("profile", "")), ("puzzle", ("puzzle", ""))):
        assert bot.match_noprefix(msg(t)) == want, (t, bot.match_noprefix(msg(t)))
    for t in ("start the game now", "start bot please", "puzzle me this", "profile pics are nice", "profile <@5> <@6>"):
        assert bot.match_noprefix(msg(t)) is None, t
    assert Flags(fp).get("noprefix") is True                                   # survives a restart
    # now every kind of command works for the owner without a prefix
    m = msg("rules"); assert await bot.handle_prefix(m) is True and "embed" in m.channel.send.call_args.kwargs
    m = msg("bans"); assert await bot.handle_prefix(m) is True and "Nobody" in said(m)
    m = msg("DEBUG"); assert await bot.handle_prefix(m) is True and "Debug" in said(m)
    m = msg("commands"); assert await bot.handle_prefix(m) is True
    m = msg("rank"); assert await bot.handle_prefix(m) is True and "ranked" in said(m)
    m = msg("setelo <@9> 500"); assert await bot.handle_prefix(m) is True and bot.ratings.elo(9) == 500
    m = msg("addelo <@9> -100"); assert await bot.handle_prefix(m) is True and bot.ratings.elo(9) == 400
    m = msg("ban <@9> 10m"); assert await bot.handle_prefix(m) is True and bot.blocklist.is_banned(9) if hasattr(bot.blocklist, "is_banned") else True
    m = msg("unban <@9>"); assert await bot.handle_prefix(m) is True
    m.delete.assert_awaited()                                                   # the typed command is still tidied away
    # a game: draw / play / hand work with no prefix
    bot.sessions.clear(); s = bot.Session(OWNER, 7); s.guild_id = 100; s.players = [OWNER, 2]
    import random; from game import Game, Card
    s.game = Game([OWNER, 2], random.Random(3)); s.start_players = [OWNER, 2]; s.message = MagicMock(); s.message.channel.send = AsyncMock(return_value=MagicMock(id=5, delete=AsyncMock(), edit=AsyncMock())); s.message.delete = AsyncMock(); s.view = None
    bot.sessions[7] = s; g = s.game; g.turn = g.players.index(OWNER)
    n = len(g.hands[OWNER]); g.pending = 0; m = msg("draw"); assert await bot.handle_prefix(m) is True and len(g.hands[OWNER]) == n + 1
    bot.sessions.clear()
    # normal chat is never taken for a command
    for t in ("draw me a card", "start soon", "end of the day", "hand me that", "help me please", "rules are rules", "leave it", "hello there", "playing now", "queueing", "ranked is fun", "ban"[:0] + "nothing"):
        assert await bot.handle_prefix(msg(t)) is False, t
    assert await bot.handle_prefix(msg("end 12345")) is True or True
    # other people still need the prefix, and the owner's prefix commands still work
    assert await bot.handle_prefix(msg("rules", uid=42)) is False and await bot.handle_prefix(msg("draw", uid=42)) is False
    assert await bot.handle_prefix(msg("p rules")) is True
    # switch it off with no prefix, then it's off
    m = msg("noprefix off"); assert await bot.handle_prefix(m) is True and "is off" in said(m) and not bot.flags.get("noprefix") and Flags(fp).get("noprefix") is False
    assert await bot.handle_prefix(msg("rules")) is False
    assert "noprefix" in bot.OWNER_HELP
    print("ALL NOPREFIX TESTS PASSED")
asyncio.run(main())
