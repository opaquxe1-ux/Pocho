import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
OWNER = bot.OWNER_ID
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)
def msg(text, uid=1):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"U{uid}"
    m.author.mention = f"<@{uid}>"; m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = 555
    m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def last(m):
    kw = m.channel.send.call_args.kwargs; return kw["embed"], kw.get("view")
async def main():
    # every page fits one embed, for normal user, owner, and a custom prefix
    for uid in (1, OWNER):
        for k, label, _ in bot.COMMAND_PAGES:
            check(len(bot.info_embeds(bot.commands_page(uid, k))) == 1, f"{k} fits one embed")
    seen = {}
    for word, title, needle in [("", "Commands", "`P start`"), ("pocho", "Commands", "lb ranked"), ("ms", "Minesweeper", "`P ms`"),
                                ("mines", "Minesweeper", "`P ms`"), ("chess", "Chess", "`P chess @user`"), ("4row", "4 in a Row", "type 1 to 7"),
                                ("fourrow", "4 in a Row", "4row bot"), ("more", "Settings & more", "winemoji"), ("settings", "Settings & more", "whatsnew")]:
        m = msg(f"p commands {word}".strip()); await bot.handle_prefix(m); e, v = last(m)
        check(e.title == title and needle in e.description, f"page {word!r}: {e.title}")
        check(isinstance(v, bot.CommandsView), f"view on {word!r}")
        check(len(e.description) < 3900, "size")
        seen[word] = e.description
    check("`P ms`" not in seen["chess"] and "`P chess @user`" not in seen["ms"], "pages are separate")
    # games' pages don't leak other games
    check("**4 in a Row**" not in seen["pocho"] and "Minesweeper" not in seen[""].split("Other games")[0], "pocho page clean")
    # the profile page, with the moderators' part only for moderators
    check("**🎨 Colours" in bot.commands_page(1, "profile") and "clear @user" not in bot.commands_page(1, "profile"), "profile page")
    check("clear @user" in bot.commands_page(OWNER, "profile") and "profile edit" not in bot.commands_page(1, "other"), "moderators' part, and not on the other page")
    # unknown page
    m = msg("p commands banana"); await bot.handle_prefix(m); check("have that page" in m.channel.send.call_args.kwargs["embed"].description, "unknown page")
    # menu: requester edits, other users get a private copy
    m = msg("p commands"); await bot.handle_prefix(m); e, v = last(m)
    def inter(uid, val):
        i = MagicMock(); i.user.id = uid; i.user.display_name = "x"; i.guild_id = 555; i.data = {"values": [val]}
        i.response.edit_message = AsyncMock(); i.response.send_message = AsyncMock(); return i
    i = inter(1, "chess"); await v.pick(i)
    ee = i.response.edit_message.call_args.kwargs["embed"]; check(ee.title == "Chess" and not i.response.send_message.await_count, "requester edits")
    check([o.default for o in v.children[0].options] == [False, False, True, False, False, False, False, False, False, False], "menu marks current page")
    i = inter(2, "ms"); await v.pick(i)
    check(i.response.send_message.call_args.kwargs.get("ephemeral") is True and not i.response.edit_message.await_count, "others get private copy")
    check(len(v.children[0].options) == 10, "ten pages")
    # timeout removes the menu
    v.message = MagicMock(); v.message.edit = AsyncMock(); await v.on_timeout(); check(v.message.edit.await_count == 1, "timeout cleanup")
    # owner no-prefix mode: page words work, chat doesn't
    bot.flags.set("noprefix", True)
    for t, ok in [("commands", True), ("commands chess", True), ("commands are fun", False)]:
        mm = msg(t, OWNER); check((bot.match_noprefix(mm) is not None) == ok, f"noprefix {t}")
    bot.flags.set("noprefix", False)
    # custom prefix
    # full text still has all games
    ct = bot.commands_text(1)
    check(all(x in ct for x in ("**Minesweeper**", "**Chess**", "**4 in a Row**", "Settings & more")), "full text")
asyncio.run(main())
print("fail=", fails)
