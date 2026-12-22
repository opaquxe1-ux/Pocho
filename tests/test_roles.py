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
from moderation import Roles
OWNER = bot.OWNER_ID
bot.roles = Roles(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
def msg(text, uid=OWNER, atts=()):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = object(); m.channel.id = 1; m.channel.send = AsyncMock(); m.delete = AsyncMock(); m.attachments = list(atts)
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def att(): a = MagicMock(); a.size = 100; a.content_type = "image/png"; a.read = AsyncMock(return_value=b"x"); return a
def said(m): return etext(m.channel.send.call_args)
async def main():
    c = MagicMock(); bot.bot_client = c
    made = MagicMock(); made.name = "pocho_draw"; made.__str__ = lambda s: "<:pocho_draw:9>"
    c.create_application_emoji = AsyncMock(return_value=made); c.fetch_application_emojis = AsyncMock(return_value=[made])
    U = 777000000000000001
    # without the role: refused politely, nothing added
    m = msg("p addemoji pocho_draw", uid=U, atts=[att()]); await bot.handle_prefix(m)
    assert "permission" in said(m); c.create_application_emoji.assert_not_awaited()
    m = msg("p emojis", uid=U); await bot.handle_prefix(m); assert "permission" in said(m)
    # non-owner can't give roles
    m = msg(f"p give <@{U}> emojis", uid=U); await bot.handle_prefix(m); assert "loser" in said(m) and not bot.roles.has("emojis", U)
    # owner gives the role
    m = msg(f"p give <@{U}> emojis"); await bot.handle_prefix(m); assert "can now add emojis" in said(m) and bot.roles.has("emojis", U)
    m = msg(f"p give <@{U}> emojis"); await bot.handle_prefix(m); assert "already" in said(m)
    for bad in [f"p give <@{U}>", f"p give <@{U}> tester", f"p make <@{U}> emojis", "p give hello emojis"]:
        m = msg(bad); await bot.handle_prefix(m); assert "❌" in said(m), bad
    # role holder can add + list, but not delete
    m = msg("p addemoji pocho_draw", uid=U, atts=[att()]); await bot.handle_prefix(m)
    c.create_application_emoji.assert_awaited_once(); assert "Added" in said(m) and "[DEVELOPER]" not in said(m)
    m = msg("p emojis", uid=U); await bot.handle_prefix(m); assert "pocho_draw" in said(m)
    m = msg("p delemoji pocho_draw", uid=U); await bot.handle_prefix(m); assert "loser" in said(m)
    # taking it away
    m = msg(f"p take <@{U}> emojis"); await bot.handle_prefix(m); assert "can't add emojis anymore" in said(m)
    m = msg("p addemoji x", uid=U, atts=[att()]); await bot.handle_prefix(m); assert "permission" in said(m)
    m = msg(f"p take <@{U}> emojis"); await bot.handle_prefix(m); assert "doesn't have" in said(m)
    # tester badge
    m = msg("p draw", uid=U); await bot.handle_prefix(m); assert "[TESTER]" not in said(m)
    m = msg(f"p make <@{U}> tester"); await bot.handle_prefix(m); assert "TESTER" in said(m)
    m = msg("p draw", uid=U); await bot.handle_prefix(m); assert said(m).startswith("🧪 **[TESTER]** <@") , said(m)
    m = msg("p draw"); await bot.handle_prefix(m); assert "[DEVELOPER]" in said(m) and "[TESTER]" not in said(m)
    m = msg(f"p unmake <@{U}> tester"); await bot.handle_prefix(m); assert "no longer" in said(m)
    m = msg("p draw", uid=U); await bot.handle_prefix(m); assert "[TESTER]" not in said(m)
    bot.roles.add("tester", U); assert bot.roles.__class__(bot.roles.path).has("tester", U)   # persisted
    # command lists
    m = msg("p commands", uid=5); await bot.handle_prefix(m)
    t = said(m); assert "P start" in t and "P play red 5" in t and "ban" not in t and "blacklist" not in t and "addemoji" not in t
    m = msg("p commands more", uid=OWNER); await bot.handle_prefix(m); assert "addemoji" in said(m) and "ban" not in said(m)
    m = msg("p commands", uid=5); await bot.handle_prefix(m); assert "P start" in said(m)
    ta = bot.OWNER_HELP
    for word in ["p ban", "p unban", "p blacklist", "p remove", "p bans", "p games", "p end", "p skip", "p kick", "p addemoji", "p emojis", "p delemoji", "p give", "p make", "p take", "p unmake", "p oc", "p as", "p addwin", "p addloss", "p resetstats", "p backup", "p oc v", "p oc dm"]:
        assert word in ta.lower(), word
    for who in ("p owner commands", "p oc"):
        m = msg(who, uid=5); await bot.handle_prefix(m); assert "loser" in said(m)
    # custom emoji slots
    bot.custom_emojis.clear()
    assert bot.emo("pocho_draw", "📥") == "📥"
    real = discord.PartialEmoji(name="pocho_draw", id=9)
    bot.custom_emojis["pocho_draw"] = real
    assert bot.emo("pocho_draw", "📥") == "<:pocho_draw:9>"
    s = bot.Session(1, 5); v = bot.TableView(s); d = [i for i in v.children if i.label == "Draw"][0]
    assert str(d.emoji) == "<:pocho_draw:9>"
    h = [i for i in v.children if i.label == "My hand"][0]; assert str(h.emoji) == "🃏"
    bot.custom_emojis.clear()
    d2 = [i for i in bot.TableView(s).children if i.label == "Draw"][0]; assert str(d2.emoji) == "📥"
    await bot.load_custom_emojis(c); assert "pocho_draw" in bot.custom_emojis
    print("ALL ROLE TESTS PASSED")
asyncio.run(main())
