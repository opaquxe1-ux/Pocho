import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, random, sys, tempfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
sys.path.insert(0, _ROOT)
import bot, io, coins as cn, shopart as sa
from PIL import Image
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock
fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL", what)
A, B, O = 811, 812, bot.OWNER_ID
c = cn.Coins("/tmp/fp_shopcoins.json"); c.data = {}; c.change(1, 100)
check(c.buy(1, "icon:x", 60) and c.balance(1) == 40 and not c.buy(1, "icon:x", 10) and not c.buy(1, "icon:y", 41) and c.owned(1) == ["icon:x"] and cn.Coins("/tmp/fp_shopcoins.json").owned(1) == ["icon:x"], "buy once, not too expensive, saved")
check(c.info(1)["coins"] == 40 and c.set_owned(1, "icon:x", False) and not c.set_owned(1, "icon:x", False) and c.set_owned(2, "icon:x", True) and c.owned(1) == [], "give and take")
names = ["".join(ch for ch in n.lower() if ch.isalnum()) for k in sa.ITEMS.values() for x, (n, p) in k.items()] + [x for k in sa.ITEMS.values() for x in k]
check(all(sa.find(n) == (k, x) and sa.find(x) == (k, x) and p > 0 for k, v in sa.ITEMS.items() for x, (n, p) in v.items()) and sa.find("") is None and sa.find("!!") is None and not set(sa.ITEMS["background"]) & set(bot.profilecard.BACKGROUNDS), "every item can be found")
check(set(sa._ICONS) == set(sa.ITEMS["icon"]) and set(sa.ITEMS["background"]) == set(bot.profilecard.EXTRA_BACKGROUNDS) == set(bot.profilecard.EXTRA_DRAWINGS), "every item has a drawing")
check(all(Image.open(io.BytesIO(sa.icon(k))).size == (512, 512) for k in sa.ITEMS["icon"]) and all(len(sa.sheet(k)) < 2_000_000 for k in ("background", "icon")), "icons and sheets")
def msg(text, uid=A, files=()):
    m = MagicMock(); m.content = text; m.author = NS(id=uid, bot=False, display_name="Tester", name="tester", display_avatar=NS(replace=lambda **k: NS(read=AsyncMock(return_value=b"")))); m.guild.id = 5; m.guild.me = None
    m.attachments = list(files); m.mentions = []; m.channel.id = 77; m.channel.typing = AsyncMock(); m.channel.send = AsyncMock(); return m
async def send(text, uid=A):
    m = msg(text, uid); await bot.handle_prefix(m); return m.channel.send.call_args.kwargs
def inter(uid=A):
    i = MagicMock(); i.user.id = uid; i.response.defer = AsyncMock(); i.response.is_done = lambda: False; i.response.send_message = AsyncMock(); i.edit_original_response = AsyncMock(); return i
def labels(v): return [x.label for x in v.children if hasattr(x, "label")]
def button(v, start): return next(x for x in v.children if getattr(x, "label", "").startswith(start))
look = bot.profile_store.look
async def main():
    bot.coins.data = {}; bot.profile_store.looks = {}
    k = await send("p shop"); v = k["view"]; check("0 P coins" in k["embed"].description and len(k["files"]) == 1 and k["embed"].image.url == "attachment://shop.png" and len(v.children) == 2 and v.message is not None, "opens")
    k = await send("p shop titles"); check("Night Owl" in k["embed"].description and "10,000 P coins" in k["embed"].description and k["files"] == [], "titles")
    for t in ("p shop icons", "p shop bg"): check((await send(t))["view"].key is None, t)
    k = await send("p buy ghost"); v = k["view"]; check((v.kind, v.key) == ("icon", "ghost") and button(v, "You need 750 more").disabled, "too poor")
    check("nothing called" in (await send("p shop banana"))["embed"].description, "nonsense")
    check("don't own" in (await send("p profile icon ghost"))["embed"].description and "don't own" in (await send("p profile bg cherry blossom"))["embed"].description and "don't own" in (await send("p profile title night owl"))["embed"].description and not look(A), "can't use what you don't own")
    bot.coins.change(A, 800); v = (await send("p shop ghost"))["view"]; i = inter(); await v.buy(i); await v.buy(inter()); check(bot.coins.balance(A) == 50 and bot.shop_owns(A, "icon", "ghost") and "It's yours" in i.edit_original_response.call_args.kwargs["embed"].description and not look(A), "bought once even with a double tap, nothing changed yet")
    check(not await v.interaction_check(inter(B)) and await v.interaction_check(inter()), "only the opener")
    await v.use(inter()); check(look(A)["shop_icon"] == "ghost" and button(v, "On your profile").disabled, "use")
    await v.pick_item(inter(), "cat"); check(button(v, "You need 950").disabled, "another"); await v.buy(inter()); check(bot.coins.balance(A) == 50 and "enough" in v.note, "button pressed late"); await v.back(inter()); await v.buy(inter()); await v.pick_kind(inter(), "title"); check(v.key is None and v.kind == "title", "around")
    i = inter(); await v.show(i); check(i.edit_original_response.call_args.kwargs["attachments"] == [], "titles page drops the old picture")
    # custom profiles
    bot.flags.set("profile_prices", True); mine = lambda: len(bot.profile_store.profiles(B)) - 1; s = msg("p shop custom profile", B); await bot.handle_prefix(s); k = s.channel.send.call_args.kwargs; v = k["view"]
    check(v.kind == "profile" and "3,000" in k["embed"].description and "0 of 5" in k["embed"].description and button(v, "You need 3,000 more").disabled and "Custom profiles" in (await send("p shop"))["embed"].description, "custom profiles page")
    bot.coins.change(B, 3500); await v.pick_kind(inter(B), "icon"); await v.pick_kind(inter(B), "profile"); v.message = NS(edit=AsyncMock()); await button(v, "New custom profile: 3,000").callback(inter(B)); pay = s.channel.send.call_args.kwargs["view"]; check(bot.coins.balance(B) == 3500 and mine() == 0, "asks first")
    i = inter(B); i.response.edit_message = AsyncMock(); await pay.pay.callback(i); check(bot.coins.balance(B) == 500 and mine() == 1 and "in use now" in s.channel.send.call_args.kwargs["embed"].description and "1 of 5" in v.message.edit.call_args.kwargs["embed"].description, "bought")
    bot.flags.set("profile_prices", False); v.build(); await button(v, "New custom profile: free").callback(inter(B)); check(mine() == 2 and bot.coins.balance(B) == 500, "free while prices are off")
    for _ in range(3): bot.profile_store.create(B)
    v.build(); check(button(v, "You have the most").disabled, "full"); bot.profile_store.more.pop(str(B)); bot.profile_store.looks.pop(str(B), None)
    # the profile
    bot.coins.set_owned(A, "background:sakura", True); bot.coins.set_owned(A, "title:nightowl", True); seen = {}
    real = bot.profilecard.render
    def spy(card, look): seen.update(card=card, look=look); return real(card, look)
    bot.profilecard.render = spy
    k = await send("p profile background cherry blossom"); check("file" in k and look(A)["background"] == "sakura" and seen["look"]["background"] == "sakura" and seen["look"]["icon"] == sa.icon("ghost"), "own background and icon")
    await send("p profile title night owl"); check(seen["card"]["title"] == "Night Owl", "title"); await send("p profile title default"); check(seen["card"]["title"] == "Newcomer" and "title" not in look(A), "earned title")
    await send("p profile icon avatar"); check("shop_icon" not in look(A), "avatar again"); await send("p profile icon ghost")
    k = await send("p shop royal"); check(seen["look"]["background"] == "royal" and look(A)["background"] == "sakura", "a preview changes nothing")
    e = bot.ProfileEditView(A, 5, "T"); check(len(e.children) <= 9 and [x for x in labels(e)], "menu"); e.redraw = AsyncMock()
    vals = [[o.value for o in s.options] for s in e.children if hasattr(s, "options")]; check("sakura" in vals[0] and "royal" not in vals[0] and vals[2] == ["default", "nightowl"] and vals[3] == ["avatar", "ghost"], "menus list what you own")
    check(all(sum(1 for o in s.options if o.default) == 1 for s in e.children if hasattr(s, "options") and s.placeholder != "Change a colour..."), "one is marked")
    await e.pick_title(None, "nightowl"); await e.pick_icon(None, "avatar"); check(look(A)["title"] == "nightowl" and "shop_icon" not in look(A), "menu picks"); await e.pick_icon(None, "robot"); await e.pick_background(None, "royal"); check("shop_icon" not in look(A) and look(A)["background"] == "midnight", "menu can't use what isn't yours"); await e.pick_icon(None, "ghost")
    pic = io.BytesIO(); Image.new("RGB", (99, 99), "red").save(pic, "PNG"); check(await bot.profile_upload(A, "icon", NS(size=9, read=AsyncMock(return_value=pic.getvalue()))) is None and look(A)["own_icon"] and "shop_icon" not in look(A), "an upload replaces a shop icon")
    await send("p profile icon ghost"); check(look(A)["shop_icon"] == "ghost" and "own_icon" not in look(A), "and back"); await send("p profile icon mine"); check(look(A).get("own_icon") and "shop_icon" not in look(A), "mine"); await send("p profile icon ghost")
    # the owner
    check("loser" in (await send(f"p shop give <@{A}> royal"))["embed"].description and not bot.shop_owns(A, "background", "royal"), "owner only")
    check("for free" in (await send(f"p shop give <@{A}> royal gold", O))["embed"].description and bot.shop_owns(A, "background", "royal") and "already" in (await send(f"p shop give <@{A}> royal", O))["embed"].description, "give")
    await send(f"p shop take <@{A}> ghost", O); check("shop_icon" not in look(A) and not bot.shop_owns(A, "icon", "ghost"), "take also takes it off"); check("❌" in (await send(f"p shop take <@{A}> banana", O))["embed"].description and "❌" in (await send("p shop give", O))["embed"].description, "nonsense give")
    await send("p profile reset"); check(bot.shop_owns(A, "background", "royal"), "a reset keeps what you bought")
    i = inter(); i.guild = None; i.followup.send = AsyncMock(); await bot.shop_slash.callback(i, "icon"); check(i.followup.send.call_args.kwargs["view"].kind == "icon", "slash")
    # changing prices
    async def price(t, uid=O): return (await send("p shop price " + t, uid))["embed"].description
    check("loser" in await price("ghost 1", A) and sa.ITEMS["icon"]["ghost"][1] == 750, "prices: owner only"); old = sa.sheet("icon"); v = (await send("p shop cat", B))["view"]; bot.coins.data[str(B)] = {"coins": 5000, "earned": 0}
    check("900" in await price("ghost 900") and sa.ITEMS["icon"]["ghost"] == ("Ghost", 900) and sa.sheet("icon") != old and "2,500" in await price("cat 2,500"), "a new price, on the picture too")
    v.build = lambda: None; await v.buy(inter(B)); check(bot.coins.balance(B) == 5000 and "price changed" in v.note, "nobody pays more than the button said")
    check("GIFs" in await price("gif 6000") and bot.PROFILE_PRICES["gif"] == 6000 and "4,000" in await price("custom profile 4000") and "4,000" in bot.profile_prices_text() and "night" not in await price("night owl 10") and sa.ITEMS["title"]["nightowl"][1] == 10, "profile prices and names with spaces")
    for t in ("", "ghost", "ghost -5", "banana 5", "ghost lots", "5"): check("❌" in await price(t), "bad price: " + t)
    fresh = bot.pr.Prices(bot.PRICES_PATH); check(fresh.data == {"icon:ghost": 900, "icon:cat": 2500, "profile:gif": 6000, "profile:new": 4000, "title:nightowl": 10}, "saved")
    t = (await send("p shop prices"))["embed"].description; check("Ghost: **900**" in t and "GIFs: **6,000** extra" in t and len(t) < 4000, "the list")
    v = bot.ProfilePayView(B, "new", "", False, None); bot.flags.set("profile_prices", True); await price("profile 4500"); i = inter(B); i.response.edit_message = AsyncMock(); await v.pay.callback(i); check(bot.coins.balance(B) == 5000 and "price changed" in i.response.edit_message.call_args.kwargs["embed"].description, "the same for profiles"); bot.flags.set("profile_prices", False)
    for t in ("ghost", "cat", "gif", "profile", "night owl"): await price(t + " default")
    check(bot.pr.Prices(bot.PRICES_PATH).data == {} and sa.ITEMS["icon"]["ghost"][1] == 750 and bot.PROFILE_PRICES == {"new": 3000, "edit": 1000, "gif": 5000}, "default")
    bot.flags.set("noprefix", True)
    for t, ok in (("shop", 1), ("shop icons", 1), ("shop prices", 1), ("shop price ghost 900", 1), ("shop price is too high", 0), ("shop profiles", 1), ("buy custom profile", 1), ("buy a custom profile pls", 0), ("shop night owl", 1), ("buy ghost", 1), ("buy me a coffee", 0), ("shop is open", 0), (f"shop give <@{A}> cat", 1), ("profile title night owl", 1), ("profile title is cool", 0), ("profile bg cherry blossom", 1)):
        check(bool(bot.match_noprefix(msg(t, O))) == bool(ok), "no prefix: " + t)
    check("P shop give" in bot.owner_help_page("coins") and "P shop icons" in bot.commands_page(A, "shop") and "give" not in bot.commands_page(A, "shop") and "P shop" in bot.coins_help_text(), "help")
asyncio.run(main()); print("fails=", len(fails)); sys.exit(bool(fails))
