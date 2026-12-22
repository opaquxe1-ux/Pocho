import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys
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
OWNER = bot.OWNER_ID
def msg(text, uid=OWNER, atts=()):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = object(); m.channel.id = 1; m.channel.send = AsyncMock(); m.delete = AsyncMock(); m.attachments = list(atts)
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def att(size=1000, ctype="image/png"):
    a = MagicMock(); a.size = size; a.content_type = ctype; a.read = AsyncMock(return_value=b"x" * size); return a
def said(m): return etext(m.channel.send.call_args)
async def main():
    c = MagicMock(); bot.bot_client = c
    made = MagicMock(); made.name = "wild"; made.__str__ = lambda s: "<:wild:1>"
    c.fetch_application_emojis = AsyncMock(return_value=[]); c.create_application_emoji = AsyncMock(return_value=made)
    # non-owner mocked
    m = msg("p addemoji wild", uid=2, atts=[att()]); await bot.handle_prefix(m); assert "permission" in said(m); c.create_application_emoji.assert_not_awaited()
    m = msg("p delemoji wild", uid=2); await bot.handle_prefix(m); assert "loser" in said(m)
    # attachment
    m = msg("p addemoji wild", atts=[att()]); await bot.handle_prefix(m)
    c.create_application_emoji.assert_awaited_once(); assert c.create_application_emoji.call_args.kwargs["name"] == "wild"
    assert "Added" in said(m) and "[DEVELOPER]" in said(m); m.delete.assert_awaited()
    # errors
    for text, atts, expect in [("p addemoji wild", [], "Attach an image"), ("p addemoji wild", [att(300000)], "under 256"),
                               ("p addemoji wild", [att(10, "text/plain")], "isn't an image"), ("p addemoji w!ld", [att()], "letters, numbers"), ("p addemoji", [att()], "Attach an image")]:
        m = msg(text, atts=atts); await bot.handle_prefix(m); assert expect in said(m), (text, said(m))
    # pasted custom emoji
    pe = MagicMock(); pe.id = 5; pe.name = "pasted"; pe.read = AsyncMock(return_value=b"img")
    orig = discord.PartialEmoji.from_str; discord.PartialEmoji.from_str = staticmethod(lambda s: pe)
    c.create_application_emoji.reset_mock(); m = msg("p addemoji <:pasted:5>"); await bot.handle_prefix(m)
    assert c.create_application_emoji.call_args.kwargs["name"] == "pasted"
    m = msg("p addemoji <:pasted:5> renamed"); await bot.handle_prefix(m); assert c.create_application_emoji.call_args.kwargs["name"] == "renamed"
    discord.PartialEmoji.from_str = orig
    # list + delete
    e1 = MagicMock(); e1.name = "wild"; e1.__str__ = lambda s: "<:wild:1>"; e1.delete = AsyncMock()
    c.fetch_application_emojis = AsyncMock(return_value=[e1])
    m = msg("p emojis"); await bot.handle_prefix(m); assert "`wild`" in said(m)
    m = msg("p delemoji nope"); await bot.handle_prefix(m); assert "don't have" in said(m)
    m = msg("p delemoji wild"); await bot.handle_prefix(m); e1.delete.assert_awaited(); assert "Deleted" in said(m)
    c.fetch_application_emojis = AsyncMock(return_value=[]); m = msg("p emojis"); await bot.handle_prefix(m); assert "no emojis" in said(m)
    # discord rejects
    c.create_application_emoji = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=400, reason="x"), "bad image"))
    m = msg("p addemoji ok", atts=[att()]); await bot.handle_prefix(m); assert "Discord said no" in said(m)
    print("ALL EMOJI TESTS PASSED")
asyncio.run(main())
