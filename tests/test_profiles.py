import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, random, sys, tempfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
sys.path.insert(0, _ROOT)
import bot, profilestore as ps, json, time
from PIL import Image
from unittest.mock import AsyncMock, MagicMock
fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL", what)
A, B, O = 821, 822, bot.OWNER_ID
# the store
F, D = "/tmp/fp_prs.json", "/tmp/fp_prs_dir"
s = ps.ProfileStore(F, D); s.looks, s.more = {}, {}
check(s.active(1)["name"] == "Normal" and not s.active(1)["custom"] and len(s.profiles(1)) == 1 and not s.more, "everyone has the normal one")
s.set(1, box=True); p = s.create(1, "Dark", 100, now=1000); check(p["name"] == "Dark" and p["until"] == 1100 and p["active"] and s.look(1) == {}, "new and empty")
s.set(1, opacity=10); s.put_picture(1, "bg", b"one"); s.switch(1, "0"); check(s.look(1) == {"box": True}, "the normal one is untouched"); s.create(1, "dark", 5); check(s.active(1)["name"] == "Profile 1", "no double names")
s.switch(1, "1"); check(s.look(1)["opacity"] == 10 and s.look(1)["background"] == "upload" and s.read(s.look(1)["bg_file"]) == b"one", "everything is kept")
c = s.create(1, "Copy", 5, copy=True); f = s.look(1)["bg_file"]; check(s.files() == [f], "a copy shares its picture"); s.put_picture(1, "bg", b"two"); check(s.read(f) == b"one" and len(s.files()) == 2, "changing the copy keeps the first")
s2 = ps.ProfileStore(F, D); check([x["name"] for x in s2.profiles(1)] == ["Normal", "Dark", "Profile 1", "Copy"] and s2.look(1) == s.look(1) and set(s2.files()) == set(s.files()) and set(s2.unsaved()) == set(s.files()), "saved, and all pictures get backed up")
two = s.look(1)["bg_file"]; check(s.delete(1, c["id"]) and s.active(1)["id"] == "0" and s.read(two) is None and s.read(f) == b"one" and s.look(1) == {"box": True} and not s.delete(1, "0") and not s.delete(1, c["id"]) and not s.switch(1, c["id"]), "delete")
s.create(1, "X", 5); s.put_picture(1, "bg", b"three"); s.put_picture(1, "icon", b"i"); check(s.remove_everywhere(1, "bg") and not s.remove_everywhere(1, "bg") and s.read(f) is None and [x[-10:] for x in s.files()] == [s.look(1)["icon_file"][-10:]] and s.look(1)["own_icon"], "moderators clean every profile")
check(s.find(1, "DARK")["id"] == "1" and s.find(1, "1")["name"] == "Profile 1" and s.find(1, "zz") is None, "find"); s.create(1); s.create(1); check(s.full(1), "five is the most")
json.dump({"looks": {"7": {"background": "upload", "bg_file": "a.img"}, "8": {"box": True}}, "blocked": [], "saved": []}, open(F, "w")); s = ps.ProfileStore(F, D)
check(s.active(7)["name"] == "Profile 1" and s.look(7)["bg_file"] == "a.img" and not s.active(8)["custom"] and s.files() == ["a.img"], "looks from before"); s.switch(7, "0"); check(s.look(7) == {} and ps.ProfileStore(F, D).files() == ["a.img"], "and switching away keeps them")
# commands
def msg(text, uid=A, files=()):
    m = MagicMock(); m.content = text; m.author = NS(id=uid, bot=False, display_name="Tester", name="tester", display_avatar=NS(replace=lambda **k: NS(read=AsyncMock(return_value=b"")))); m.guild.id = 5; m.guild.me = None
    m.attachments = list(files); m.mentions = []; m.channel.id = 77; m.channel.typing = AsyncMock(); m.channel.send = AsyncMock(); return m
async def go(text, uid=A, files=()):
    m = msg(text, uid, files); await bot.handle_prefix(m); return m.channel.send
def text_of(send): return " ".join(c.kwargs["embed"].description for c in send.call_args_list if c.kwargs.get("embed"))
def inter(uid=A):
    i = MagicMock(); i.user.id = uid; i.response.defer = AsyncMock(); i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock(); i.response.is_done = lambda: False; i.edit_original_response = AsyncMock(); return i
def pic(color="red", moving=False):
    b = io.BytesIO(); im = Image.new("RGB", (120, 90), color)
    if moving: im.save(b, "GIF", save_all=True, append_images=[Image.new("RGB", (120, 90), "blue")], duration=200)
    else: im.save(b, "PNG")
    return NS(size=9, read=AsyncMock(return_value=b.getvalue()))
st, coins = bot.profile_store, bot.coins
def look(): return st.look(A)
async def main():
    st.looks, st.more, coins.data = {}, {}, {}; bot.flags.set("profile_prices", False)
    # while it's free
    s = await go("p profile background", files=[pic()]); check(st.active(A)["name"] == "Profile 1" and look()["background"] == "upload" and coins.balance(A) == 0 and s.call_args.kwargs.get("file"), "an upload makes the first custom profile")
    s = await go("p profile new <@5> My *cool*   theme that is long"); check(st.active(A)["name"] == "My cool theme that i" and look() == {} and "in use now" in text_of(s) and s.call_args.kwargs.get("file"), "new, with a clean name")
    await go("p profile color outline red"); s = await go("p profile use 1"); check(look()["background"] == "upload" and s.call_args.kwargs.get("file"), "use"); await go("p profile use normal"); check(look() == {}, "normal")
    check("Say which one" in text_of(await go("p profile use banana")) and "already have" in text_of(await go("p profile new profile 1")) and "keeps its name" in text_of(await go("p profile rename x")), "refusals")
    await go("p profile use profile 1"); check("called **Sunset**" in text_of(await go("p profile rename Sunset")) and "already have" in text_of(await go("p profile rename normal")) and "Use `" in text_of(await go("p profile rename @@")), "rename")
    s = await go("p profile list"); v = s.call_args.kwargs["view"]; t = text_of(s); check("✅ **Sunset**" in t and "2 of 5" in t and "locked" not in t and [o.label for o in v.children[0].options] == ["Normal", "Sunset", "My cool theme that i"] and s.call_args.kwargs["embed"].image.url == "attachment://profile.png", "list")
    v.children[0]._values = ["0"]; i = inter(); await v.children[0].callback(i); check(st.active(A)["id"] == "0" and "✅ **Normal**" in i.edit_original_response.call_args.kwargs["embed"].description, "switch in the list"); check(not await v.interaction_check(inter(B)), "only yours")
    v.message = NS(edit=AsyncMock()); await v.children[1].callback(inter()); check(len(st.profiles(A)) == 4 and v.message.edit.await_count, "new from the list")
    s = await go("p profile delete sunset"); d = s.call_args.kwargs["view"]; n = len(st.profiles(A)); await d.no.callback(inter()); check(len(st.profiles(A)) == n, "keep"); await d.yes.callback(inter()); check(len(st.profiles(A)) == n - 1 and st.find(A, "sunset") is None, "delete"); check("can't be deleted" in text_of(await go("p profile delete normal")), "not the normal one")
    # with prices
    check("loser" in text_of(await go("p profile prices on")) and not bot.profile_charging() and "free" in text_of(await go("p profile prices")), "only the owner"); check("8,000" in bot.profile_prices_text() and "**extra**" in bot.profile_prices_text(), "GIFs are extra"); check("on now" in text_of(await go("p profile prices on", O)) and bot.profile_charging() and "3,000" in text_of(await go("p profile prices")), "prices on")
    st.looks, st.more = {}, {}; bot.PROFILE_PRICES["gif"] = 2000
    s = await go("p profile new Gold"); check("need 3,000 more" in text_of(s) and "view" not in s.call_args.kwargs and not st.more, "too poor"); coins.change(A, 10000)
    s = await go("p profile new Gold"); v = s.call_args.kwargs["view"]; check(coins.balance(A) == 10000 and v.pay.label == "Pay 3,000", "asks first"); await v.pay.callback(inter()); await v.pay.callback(inter()); check(coins.balance(A) == 7000 and [p["name"] for p in st.profiles(A)] == ["Normal", "Gold"] and 7100 < st.active(A)["until"] - time.time() <= 7200, "paid once, two hours free")
    await go("p profile box on"); bot.profile_uploaded.clear(); await go("p profile background", files=[pic()]); check(look().get("box") and look()["background"] == "upload" and coins.balance(A) == 7000, "changes are free at first")
    bot.profile_uploaded.clear(); s = await go("p profile icon", files=[pic(moving=True)]); v = s.call_args.kwargs["view"]; check(v.kind == "gif" and "icon_file" not in look(), "a GIF asks"); await v.pay.callback(inter()); check(coins.balance(A) == 5000 and "GIFs" in text_of(s) and bot.profilecard.is_animated(st.read(look()["icon_file"])), "and goes on by itself after paying")
    bot.profile_uploaded.clear(); await go("p profile icon", files=[pic("green", True)]); check(coins.balance(A) == 5000, "GIFs once per profile")
    s = await go("p profile edit"); menu = s.call_args.kwargs["view"]; st.change_active(A, until=time.time() - 1)
    i = inter(); box = next(x for x in menu.children if getattr(x, "label", "").startswith("Name box")); await box.callback(i); check(look().get("box") and "over" in i.response.send_message.call_args.kwargs["embed"].description, "an open menu stops too")
    m = bot.ProfileColorModal(menu, "outline"); i = inter(); await m.on_submit(i); check("colors" not in look() and i.response.send_message.await_count, "and the colour box")
    s = await go("p profile opacity 90"); v = s.call_args.kwargs["view"]; check(v.kind == "edit" and "opacity" not in look() and not await v.interaction_check(inter(B)), "locked"); await v.cancel.callback(inter()); check(coins.balance(A) == 5000, "cancel")
    v = (await go("p profile opacity 90")).call_args.kwargs["view"]; await v.pay.callback(inter()); check(look()["opacity"] == 90 and coins.balance(A) == 4000 and 1700 < st.active(A)["until"] - time.time() <= 1800, "paid, changed, half an hour"); await go("p profile box off"); check("box" not in look() and coins.balance(A) == 4000, "more changes in that time")
    st.change_active(A, until=0); coins.set_owned(A, "icon:cat", True); w = bot.ShopView(A, 5, "T", None, "icon", "cat"); await w.use(inter()); check("shop_icon" not in look() and "🔒" in w.note, "the shop doesn't go around it")
    v = (await go("p profile edit")).call_args.kwargs["view"]; await go("p profile use normal"); i = inter(); await v.pay.callback(i); check(coins.balance(A) == 4000 and "nothing was paid" in i.response.edit_message.call_args.kwargs["embed"].description, "switched meanwhile")
    await go("p profile color name pink"); await go("p profile bg neon"); await go("p profile icon cat"); check(look()["shop_icon"] == "cat" and look()["background"] == "neon" and coins.balance(A) == 4000, "the normal profile is free")
    bot.profile_uploaded.clear(); v = (await go("p profile background", files=[pic("green")])).call_args.kwargs["view"]; check(v.kind == "new", "uploads need a custom one"); await v.pay.callback(inter()); check(coins.balance(A) == 1000 and st.active(A)["name"] == "Profile 1" and look()["background"] == "upload" and look()["shop_icon"] == "cat", "made with the look they had")
    check("free changes until" in text_of(await go("p profile list")) and "locked" in text_of(await go("p profile list")), "list says what's locked")
    bot.profile_uploaded.clear(); st.block(A, True); st.change_active(A, until=0); check("can't upload" in text_of(await go("p profile background", files=[pic()])), "blocked people aren't asked to pay"); st.block(A, False)
    await go(f"p shop take <@{A}> cat", O); await go("p profile use normal"); check("shop_icon" not in look(), "taken off every profile")
    st.more[str(A)]["profiles"].update({str(90 + n): {"name": f"n{n}", "until": 0, "look": {}} for n in range(3)}); coins.change(A, 9000); s = await go("p profile new six"); check("which is the most" in text_of(s) and "view" not in s.call_args.kwargs, "limit")
    bot.profile_uploaded.clear(); check("which is the most" in text_of(await go("p profile background", files=[pic()])) and coins.balance(A) == 10000, "limit for uploads"); bot.flags.set("profile_prices", False); bot.profile_uploaded.clear(); check("Switch to one" in text_of(await go("p profile background", files=[pic()])), "limit while free")
    bot.flags.set("noprefix", True)
    for t, ok in (("profile list", 1), ("profile new", 1), ("profile new Gold", 1), ("profile use gold", 1), ("profile prices on", 1), ("profile list is long", 0), ("profile new look is so cool", 0), ("profile use", 0)): check(bool(bot.match_noprefix(msg(t, O))) == bool(ok), "no prefix: " + t)
    p = bot.commands_page(A, "profile"); check("P profile new My name" in p and "prices on" not in p and "prices on" in bot.commands_page(O, "profile") and "prices on" in bot.owner_help_page("coins") and len(bot.commands_page(O, "profile")) < 4000, "help")
    # the inventory
    st.looks, st.more, coins.data = {}, {}, {}; st.create(A, "Dark"); coins.set_owned(A, "title:nightowl", True); st.set(A, title="nightowl")
    s = await go("p inv"); v = s.call_args.kwargs["view"]; check("Chess" in " ".join(f.name for f in s.call_args.kwargs["embed"].fields) and len(v.children) == 1 and "file" not in s.call_args.kwargs, "inventory opens on boards")
    v.children[0]._values = ["profiles"]; i = inter(); await v.children[0].callback(i); k = i.edit_original_response.call_args.kwargs; f = {x.name: x.value for x in k["embed"].fields}
    check("✅ **Dark**" in k["embed"].description and f["Titles"] == "✅ Night Owl" and f["Icons"] == "None yet" and len(k["attachments"]) == 1 and len(v.children) == 3, "the profiles page")
    v.children[0]._values = ["0"]; i = inter(); await v.children[0].callback(i); check(not st.active(A)["custom"] and "✅ **Normal**" in i.edit_original_response.call_args.kwargs["embed"].description and "▫️ Night Owl" in [x.value for x in i.edit_original_response.call_args.kwargs["embed"].fields][2], "switch there")
    v.children[2]._values = ["boards"]; i = inter(); await v.children[2].callback(i); check(i.edit_original_response.call_args.kwargs["attachments"] == [] and len(v.children) == 1, "and back"); check(not await v.interaction_check(inter(B)), "only yours")
    s = await go("p inv profiles"); check(s.call_args.kwargs["view"].tab == "profiles" and s.call_args.kwargs.get("file"), "straight to it"); check("P inv profiles" in bot.commands_page(A, "profile"), "help")
    i = inter(); i.guild = None; i.followup.send = AsyncMock(); await bot.cosmetics_inventory_cmd.callback(i, "profiles"); check(i.followup.send.call_args.kwargs["ephemeral"] and "profiles" in i.followup.send.call_args.kwargs["embed"].title, "slash")
    for t, ok in (("inv", 1), ("inv profiles", 1), ("inventory check please", 0)): check(bool(bot.match_noprefix(msg(t, O))) == bool(ok), "no prefix: " + t)
    # stats show every game
    real = bot.mafia_stats.get; bot.mafia_stats.get = lambda u: {"games": 8, "wins": 6, "town": (7, 6), "mafia": (1, 0), "jester": (0, 0)}
    rs = bot.ratings.stats; bot.ratings.stats = lambda u: {**rs(u), "games": 2, "wins": 2, "losses": 0}; hs = bot.history.stats; bot.history.stats = lambda g, u: {**hs(g, u), "games": 2, "wins": 0, "last": None}
    bot.puzzle_stats.data["players"][str(A)] = {"solved": 3, "tried": 3, "streak": 0, "best": 0, "last": ""}; t = bot.stats_text(5, A); check("**Mafia**\n6 won, 2 lost\nWon 6 of 7 as town, 0 of 1 as mafia" in t and "jester" not in t and "3 solved" in t, "stats have Mafia and puzzles")
    row = bot.profile_card_data(5, A, "T")["stats"][0]; check(row["value"] == "2 wins" and row["detail"] == "4 games, 50% won", "ranked wins count on the profile")
    bot.mafia_stats.get, bot.ratings.stats, bot.history.stats = real, rs, hs; del bot.puzzle_stats.data["players"][str(A)]; t = bot.stats_text(5, A); check("Mafia" not in t and "Puzzles" not in t, "nothing played, nothing shown")
asyncio.run(main()); print("fails=", len(fails)); sys.exit(bool(fails))
