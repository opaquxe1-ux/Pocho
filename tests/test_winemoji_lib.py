import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, winemojis as wl
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.wm_lib = wl.WinEmojiLibrary(tempfile.mktemp(suffix=".json"))
bot.win_emoji = bot.mc.WinEmoji(tempfile.mktemp(suffix=".json"))
OWNER, U = bot.OWNER_ID, 4242
sent = []
wl.fetch_image = lambda i, a=False: b"\x89PNG fake"
client = MagicMock(); bot.bot_client = client
owner_user = MagicMock(); owner_user.send = AsyncMock()
sub_user = MagicMock(); sub_user.send = AsyncMock()
client.fetch_user = AsyncMock(side_effect=lambda uid: owner_user if uid == OWNER else sub_user)
created = MagicMock(); created.name = "win_fox"; created.id = 777000000000000001; created.animated = False
client.create_application_emoji = AsyncMock(return_value=created)
client.fetch_application_emojis = AsyncMock(return_value=[]); 
bot.load_custom_emojis = AsyncMock()
def msg(text, uid):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = 7; m.delete = AsyncMock(); m.add_reaction = AsyncMock()
    async def send(*a, **kw): sent.append((a, kw)); return MagicMock()
    m.channel.send = AsyncMock(side_effect=send); m.author.guild_permissions = MagicMock(manage_guild=True)
    return m
def said():
    a, kw = sent[-1]; e = kw.get("embed")
    return "\n".join([str(x) for x in a] + ([e.title or "", e.description or ""] if e else []))
fails = 0
def check(c, w):
    global fails
    if not c: fails += 1; print("FAIL:", w)
async def run(text, uid):
    m = msg(text, uid); await bot.handle_prefix(m); return m
async def main():
    # unapproved custom emoji refused for a normal user
    await run("P winemoji <:fox:111111111111111111>", U); check("isn't approved" in said(), "unapproved refused")
    # submit
    await run("P winemoji submit <:foxy:111111111111111111> fox", U); check("request #1" in said(), "submitted: " + said())
    check(owner_user.send.called, "owner DM sent")
    kw = owner_user.send.call_args.kwargs; check(kw["view"] is not None and kw["embed"] is not None, "DM has buttons + picture")
    # duplicates / bad
    await run("P winemoji submit <:foxy:111111111111111111> fox2", U); check("already been submitted" in said(), "dup emoji")
    await run("P winemoji submit <:other:222222222222222222> fox", U); check("taken" in said(), "dup name")
    await run("P winemoji submit <:oo:222222222222222222> BAD-NAME", U); check("lowercase" in said() or "Names" in said(), "bad name: " + said())
    await run("P winemoji submit notanemoji", U); check("Paste a custom emoji" in said(), "not custom")
    for i in range(3):
        await run(f"P winemoji submit <:a{i}:33333333333333333{i}> n{i}", U)
    check("3 emojis waiting" in said() or "waiting" in said(), "pending cap: " + said())
    # non-owner can't approve
    await run("P winemoji approve 1", U); check("Only the owner" in said(), "non-owner blocked")
    await run("P winemoji requests", OWNER); check("fox" in said(), "requests list")
    # approve via the button
    view = kw["view"]; inter = MagicMock(); inter.user.id = 999; inter.response.send_message = AsyncMock()
    await view.children[0].callback(inter); check(inter.response.send_message.called and bot.wm_lib.token("fox") is None, "button blocked for others")
    inter2 = MagicMock(); inter2.user.id = OWNER; inter2.response.defer = AsyncMock(); inter2.edit_original_response = AsyncMock()
    await view.children[0].callback(inter2)
    check(bot.wm_lib.token("fox") == "<:win_fox:777000000000000001>", "approved token")
    check(sub_user.send.called, "submitter told")
    # now anyone can pick by name and by token
    await run("P winemoji fox", U); check(bot.win_emoji.get(U, "ms") == "<:win_fox:777000000000000001>" and bot.win_emoji.get(U, "4row"), "picked by name")
    await run("P winemoji chess random", U); check(bot.win_emoji.get(U, "chess") is None, "reset")
    await run("P winemoji list", U); check("fox" in said(), "list")
    # 4row fill button accepts the custom token
    g = bot.fr.FourRowGame(U, 55, 7)
    v = bot.FrFillView(g, "<:win_fox:777000000000000001>"); check(v.button is not None, "fill view with custom emoji")
    # reject
    await run("P winemoji reject 2", OWNER); check("Rejected" in said(), "rejected")
    await run("P winemoji reject 2", OWNER); check("no waiting" in said(), "reject twice")
    # remove clears users' choice
    await run("P winemoji remove fox", OWNER); check(bot.wm_lib.token("fox") is None and bot.win_emoji.get(U, "ms") is None, "removed and cleared")
    # persistence
    lib2 = wl.WinEmojiLibrary(bot.wm_lib.path); check(lib2.data["next"] == bot.wm_lib.data["next"], "persists")
    # plain unicode still works
    await run("P winemoji 🦊", U); check(bot.win_emoji.get(U, "ms") == "🦊", "unicode still fine")
    await run("P winemoji notathing", U); check("approved one" in said() or "winemoji list" in said(), "bad word message")
asyncio.run(main()); print("fail=", fails)
