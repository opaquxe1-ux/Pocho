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
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
OWNER = bot.OWNER_ID

def msg(text, uid):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.guild.id = 1; m.channel.id = 5; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m

async def main():
    m = msg("p debug", 42); await bot.handle_prefix(m)
    assert "hahahahaha" in etext(m.channel.send.call_args) and "Ping" not in etext(m.channel.send.call_args)   # not for everyone else
    bot.bot_client = MagicMock(); bot.bot_client.latency = 0.0421; bot.bot_client.guilds = [1, 2, 3]
    m = msg("p debug", OWNER); await bot.handle_prefix(m); t = etext(m.channel.send.call_args)
    for word in ("Debug", "Ping: 42 ms", "Servers: 3", "Games: 0 running", "Ranked queue: 0", "Backups:", "Recent errors: none", "discord.py", "Message Content Intent"):
        assert word in t, word
    assert (bot.TOKEN or "NOTOKEN") not in t if hasattr(bot, "TOKEN") else True
    # errors are remembered by kind only
    bot.note_error("matchmaking", ValueError("secret detail 12345")); bot.note_error("backup", None)
    t = bot.debug_text(); assert "matchmaking: ValueError" in t and "backup: Error" in t and "secret detail" not in t
    for i in range(10): bot.note_error(f"x{i}", KeyError("k"))
    assert len(bot.recent_errors) == 5
    # the slash-command and client error hooks record too
    tree = bot.PochoTree.__new__(bot.PochoTree)
    class Boom(Exception): pass
    n = len(bot.recent_errors); bot.recent_errors.clear()
    import discord.app_commands as ac
    try:
        await bot.PochoTree.on_error(tree, MagicMock(), ac.CommandInvokeError(MagicMock(), Boom("x")))
    except Exception: pass
    assert any("Boom" in e[2] for e in bot.recent_errors)
    # listed in the owner help
    assert "`P debug`" in bot.OWNER_HELP or "debug" in bot.OWNER_HELP
    print("ALL DEBUG TESTS PASSED")
asyncio.run(main())
