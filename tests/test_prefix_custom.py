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
import discord, bot, prefixes
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
pf = tempfile.mktemp(suffix=".json"); bot.prefixes = prefixes.Prefixes(pf)
OWNER = bot.OWNER_ID

def msg(text, uid=5, gid=100, admin=False, cid=7):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.guild_permissions.manage_guild = admin
    m.guild = MagicMock(); m.guild.id = gid; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def said(m): return etext(m.channel.send.call_args)

async def main():
    # ---- validation and matching helpers
    assert prefixes.check_prefix("!") == (None, "!") and prefixes.check_prefix("  pc ") == (None, "pc")
    for bad in ("", "   ", "toolong", "a b", "`", "@x", "#", "<", "/", "\\"): assert prefixes.check_prefix(bad)[0], bad
    assert prefixes.spaced("P") == "P " and prefixes.spaced("!") == "!" and prefixes.spaced("pc") == "pc " and prefixes.spaced("?") == "?"
    r = prefixes.command_regex("P"); assert r.match("p draw") and r.match("P DRAW") and not r.match("Pdraw") and not r.match(".draw") and not r.match("Pizza time")
    r = prefixes.command_regex("!"); assert r.match("!draw") and r.match("! draw") and not r.match("draw")
    r = prefixes.command_regex("."); assert r.match(".play r2").group(2) == "r2"
    # ---- the default is P only: the dot prefix is gone
    for t in ("p rules", "P rules", "P RULES"):
        m = msg(t); assert await bot.handle_prefix(m) is True, t
    for t in (".rules", ". rules", "!rules", "rules", "Prules"):
        assert await bot.handle_prefix(msg(t)) is False, t
    m = msg("p rules"); await bot.handle_prefix(m); e = m.channel.send.call_args.kwargs["embed"]; txt = " ".join(f.value for f in e.fields)
    assert "`P draw`" in txt and "dot" not in txt.lower() and ".play" not in txt and "`P prefix`" in txt
    print("default OK")
    # ---- showing and changing it
    m = msg("p prefix"); await bot.handle_prefix(m); t = said(m)
    assert "`P`" in t and "Manage Server" in t and "works as a prefix too" in t
    m = msg("p prefix !"); await bot.handle_prefix(m); assert "Manage Server permission" in said(m) and bot.prefixes.get(100) == "P"    # a normal member can't
    m = msg("p prefix !", admin=True); await bot.handle_prefix(m); assert "now `!`" in said(m) and "`!rules`" in said(m) and bot.prefixes.get(100) == "!"
    assert bot.prefixes.get(200) == "P"                                                                                              # other servers unaffected
    # the new prefix works there, the old one no longer does
    for t in ("!rules", "! rules", "!RULES"):
        assert await bot.handle_prefix(msg(t)) is True, t
    assert await bot.handle_prefix(msg("p rules")) is False and await bot.handle_prefix(msg("P rules")) is False
    assert await bot.handle_prefix(msg("p rules", gid=200)) is True                                                                  # still P in another server
    assert await bot.handle_prefix(msg("!rules", gid=200)) is False
    # help text follows the server's prefix
    m = msg("!rules"); await bot.handle_prefix(m); txt = " ".join(f.value for f in m.channel.send.call_args.kwargs["embed"].fields)
    assert "`!draw`" in txt and "`!play red 5`" in txt and "`P draw`" not in txt and "`P " not in txt
    m = msg("!commands"); await bot.handle_prefix(m); t = said(m); assert "`!start`" in t and "`!hand`" in t and "`P " not in t
    m = msg("!prefix"); await bot.handle_prefix(m); assert "`!`" in said(m) and "`!draw`" in said(m)
    # persisted
    assert prefixes.Prefixes(pf).get(100) == "!" and prefixes.Prefixes(pf).get(200) == "P"
    print("change OK")
    # ---- word prefixes need a space; symbols don't; invalid ones are refused
    m = msg("!prefix pc", admin=True); await bot.handle_prefix(m); assert bot.prefixes.get(100) == "pc" and "`pc rules`" in said(m)
    assert await bot.handle_prefix(msg("pc rules")) is True and await bot.handle_prefix(msg("PC RULES")) is True and await bot.handle_prefix(msg("pcrules")) is False
    m = msg("pc commands"); await bot.handle_prefix(m); assert "`pc start`" in said(m)
    for bad in ("toolong", "a b", "@here", "`x"):
        m = msg(f"pc prefix {bad}", admin=True); await bot.handle_prefix(m); assert "❌" in said(m) and bot.prefixes.get(100) == "pc", bad
    m = msg("pc prefix .", admin=True); await bot.handle_prefix(m); assert await bot.handle_prefix(msg(".rules")) is True and await bot.handle_prefix(msg(". rules")) is True
    # the owner can change it anywhere; so can the bot's own proxy
    m = msg(".prefix ?", uid=OWNER); await bot.handle_prefix(m); assert bot.prefixes.get(100) == "?" and await bot.handle_prefix(msg("?rules")) is True
    # reset
    m = msg("?prefix reset", admin=True); await bot.handle_prefix(m); assert bot.prefixes.get(100) == "P" and "`P`" in said(m) and "`P rules`" in said(m)
    assert 100 not in [int(k) for k in bot.prefixes.data] and await bot.handle_prefix(msg("p rules")) is True
    print("kinds OK")
    # ---- mentioning the bot always works (even after forgetting the prefix)
    bot.bot_client = MagicMock(); bot.bot_client.user.id = 999; bot.bot_client.user.mention = "<@999>"
    m = msg("p prefix $", admin=True); await bot.handle_prefix(m)
    assert await bot.handle_prefix(msg("p rules")) is False
    m = msg("<@999> prefix"); assert await bot.handle_prefix(m) is True and "`$`" in said(m)
    m = msg("<@!999> rules"); assert await bot.handle_prefix(m) is True
    m = msg("<@999>prefix reset", admin=True); assert await bot.handle_prefix(m) is True and bot.prefixes.get(100) == "P"
    assert await bot.handle_prefix(msg("<@12345> rules")) is False                          # someone else's mention
    # ---- owner commands and "as" still work with a custom prefix; the bare word pocho needs no prefix
    await bot.handle_prefix(msg("p prefix !", admin=True))
    m = msg("!bans", uid=5); await bot.handle_prefix(m); assert "hahahahaha" in said(m)
    m = msg("!bans", uid=OWNER); await bot.handle_prefix(m); assert "Nobody" in said(m)
    m = msg("!as <@7> hand", uid=OWNER); await bot.handle_prefix(m)             # runs through the proxy using the same prefix
    assert "isn't a command" not in said(m)
    m = msg("!as <@7> bans", uid=OWNER); await bot.handle_prefix(m); assert "owner commands as yourself" in said(m)
    # ---- slash command
    i = MagicMock(); i.guild_id = 100; i.user.id = 5; i.permissions.manage_guild = False; i.response.send_message = AsyncMock()
    await bot.prefix_cmd.callback(i, None); assert "`!`" in etext(i.response.send_message.call_args) and i.response.send_message.call_args.kwargs["ephemeral"] is True
    await bot.prefix_cmd.callback(i, "%"); assert "Manage Server" in etext(i.response.send_message.call_args) and bot.prefixes.get(100) == "!"
    i.permissions.manage_guild = True; await bot.prefix_cmd.callback(i, "%"); assert bot.prefixes.get(100) == "%" and "now `%`" in etext(i.response.send_message.call_args)
    await bot.prefix_cmd.callback(i, "reset"); assert bot.prefixes.get(100) == "P"
    # ---- a broken save file doesn't break the bot
    bad = tempfile.mktemp(suffix=".json"); open(bad, "w").write("{oops"); assert prefixes.Prefixes(bad).get(1) == "P"
    open(bad, "w").write('{"1": "ok!", "2": "a b", "3": 5}'); p = prefixes.Prefixes(bad); assert p.get(1) == "ok!" and p.get(2) == "P" and p.get(3) == "P"
    # ---- debug text / rules still render
    assert "dot" not in bot.commands_text(5).lower().replace("dots", "")
    print("ALL CUSTOM PREFIX TESTS PASSED")
asyncio.run(main())
