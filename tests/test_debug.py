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
    # errors are remembered with a cleaned message and where they happened; secrets are blanked out
    import os as _o
    bot.errorlog.clear()
    ns = {}
    exec(compile("def boom():\n    raise ValueError('secret detail 12345 token=abcd1234efgh ghp_ABCDEFGHIJKLMNOP')", _o.path.join(bot.APP_DIR, "bot_chess.py"), "exec"), ns)
    boom = ns["boom"]
    try: boom()
    except ValueError as e: bot.note_error("matchmaking", e, "server 9 channel 8")
    bot.note_error("backup", None)
    t = bot.debug_text()
    assert "matchmaking" in t and "ValueError" in t and "secret detail 12345" in t and "server 9 channel 8" in t, t
    assert "abcd1234efgh" not in t and "ghp_ABCDEFGHIJKLMNOP" not in t and "[hidden]" in t, t
    assert "backup" in t and "Error" in t and "bot_chess.py:2 boom" in t, t      # the line in the code is shown
    # the same error again is counted, not repeated
    for i in range(3):
        try: boom()
        except ValueError as e: bot.note_error("matchmaking", e, "server 9 channel 8")
    t = bot.debug_text(); assert t.count("matchmaking") == 1 and "×4" in t, t
    # only the newest few show, the list is capped, and it survives a restart
    for i in range(30): bot.note_error(f"x{i}", KeyError(f"k{i}"))
    assert len(bot.errorlog.entries) == 20 and bot.debug_text().count("**x") == 6
    import errorlog as _el
    again = _el.ErrorLog(bot.ERRORS_PATH); assert len(again.entries) == 20 and again.entries[-1]["where"] == "x29"
    # a real token value from the environment is blanked out too
    _o.environ["BACKUP_TOKEN"] = "supersecretvalue99"; bot.note_error("env", RuntimeError("failed with supersecretvalue99 inside")); _o.environ.pop("BACKUP_TOKEN")
    assert "supersecretvalue99" not in bot.debug_text() and "failed with [hidden] inside" in bot.debug_text()
    # P debug clear (owner only)
    m = msg("p debug clear", 42); await bot.handle_prefix(m); assert len(bot.errorlog.entries) == 20 and "hahahahaha" in etext(m.channel.send.call_args)
    m = msg("p debug clear", OWNER); await bot.handle_prefix(m); assert not bot.errorlog.entries and "Recent errors: none" in bot.debug_text()
    # the slash-command and client error hooks record too, with the command and server
    tree = bot.PochoTree.__new__(bot.PochoTree)
    class Boom(Exception): pass
    import discord.app_commands as ac
    it = MagicMock(); it.command.qualified_name = "pocho chess"; it.guild_id = 77; it.channel_id = 88; it.guild = None; it.channel = None
    try:
        await bot.PochoTree.on_error(tree, it, ac.CommandInvokeError(MagicMock(), Boom("x")))
    except Exception: pass
    e = bot.errorlog.entries[-1]; assert e["kind"] == "Boom" and e["where"] == "/pocho chess" and "server 77" in e["ctx"] and "channel 88" in e["ctx"], e
    # listed in the owner help
    assert "`P debug`" in bot.OWNER_HELP or "debug" in bot.OWNER_HELP
    print("ALL DEBUG TESTS PASSED")
asyncio.run(main())
