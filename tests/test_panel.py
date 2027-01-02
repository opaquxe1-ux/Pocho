import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, random, sys, tempfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
sys.path.insert(0, _ROOT)
import bot, json, updater as up
import coins as cn, mafia as mfa, shopart as sa, profilecard as pc, panelstore
from PIL import Image
from unittest.mock import AsyncMock, MagicMock
fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL", what)
A, O = 831, bot.OWNER_ID
def msg(text, uid=O, files=()):
    m = MagicMock(); m.content = text; m.author = NS(id=uid, bot=False, mention="<@1>", roles=[], display_name="Tester", name="tester", display_avatar=NS(replace=lambda **k: NS(read=AsyncMock(return_value=b"")))); m.guild.id = 5; m.guild.me = None
    m.attachments = list(files); m.mentions = []; m.channel.id = 77; m.channel.typing = AsyncMock(); m.channel.send = AsyncMock(); return m
async def go(text, uid=O, files=()):
    m = msg(text, uid, files); await bot.handle_prefix(m); return m.channel.send
def said(send): return send.call_args.kwargs["embed"].description
def inter(uid=O):
    i = MagicMock(); i.user.id = uid; i.channel.id = 77
    for n in ("defer", "send_message", "edit_message", "send_modal"): setattr(i.response, n, AsyncMock())
    i.followup.send = AsyncMock(); return i
def pic(size=(300, 200)):
    b = io.BytesIO(); Image.new("RGB", size, "red").save(b, "PNG"); return NS(size=9, read=AsyncMock(return_value=b.getvalue()))
def modal_text(m, **vals):
    for k, v in vals.items(): getattr(m, k)._value = v
P = bot.PANEL_PATH
async def main():
    # every number: goes in, does something, is saved, comes back
    before = {k: s.get() for g in bot.PANEL_SETTINGS.values() for k, s in g.items()}
    for g, rows in bot.PANEL_SETTINGS.items():
        for k, s in rows.items():
            check(s.lo <= s.get() <= s.hi and len(s.label) <= 45, f"{k} normal value is allowed"); new = s.hi - 1 if s.hi - 1 != s.get() else s.lo
            check(bot.panel_set(g, k, str(new)) is None and s.get() == new, f"set {k}"); check(bot.panel_set(g, k, str(s.hi + 1)) and bot.panel_set(g, k, "lots") and bot.panel_set(g, k, "-1") and s.get() == new, f"{k} limits")
    st = panelstore.PanelStore(P); check(st.values["maf_night"] == 599 and "price_gif" not in st.values and bot.shop_prices.data["profile:gif"] == 999999, "saved")
    check(cn.BOT_WIN["easy"] == 99999 and bot.MAFIA_NIGHT == 599 and mfa.SELF_HEAL_RISK == 0.99 and mfa.HEAL_RISK == (0.0, 0.99, 0.99, 0.99) and bot.PROFILE_FREE == 10079 * 60 and bot.profilestore.MAX_CUSTOM == 14 and bot.TURN_SECONDS == 899, "really changed")
    bot.panel_apply(); check(bot.MAFIA_NIGHT == 599, "put in place at start")
    for g, rows in bot.PANEL_SETTINGS.items():
        for k in rows: bot.panel_set(g, k, "default")
    check({k: s.get() for g in bot.PANEL_SETTINGS.values() for k, s in g.items()} == before and mfa.HEAL_RISK == (0.0, 0.25, 0.5, 0.75) and mfa.SELF_HEAL_RISK == 0.05, "default")
    bot.panel_set("coins", "chat_low", "50"); check(cn.CHAT_COINS == (50, 50), "smallest can't be over biggest"); bot.panel_set("coins", "chat_low", "default"); bot.panel_set("coins", "chat_high", "default"); check(cn.CHAT_COINS == (5, 15), "chat back")
    bot.panel_set("profiles", "free_time", "90"); check("90 minutes" in bot.profile_prices_text(), "text follows"); bot.panel_set("profiles", "free_time", "default"); check("2 hours of free" in bot.profile_prices_text() and bot.profile_span(3600) == "1 hour", "and back")
    # the menu
    check("loser" in " ".join(str(x) for x in (await go("p panel", A)).call_args), "owner only")
    v = (await go("p panel")).call_args.kwargs["view"]; check(v.page == "games" and v.message is not None, "opens"); i = inter(A); check(not await v.interaction_check(i) and "loser" in i.response.send_message.call_args.kwargs["embed"].description and await v.interaction_check(inter()), "only the owner presses")
    for p in bot.PANEL_PAGES: i = inter(); await v.pick_page(i, p); k = i.response.edit_message.call_args.kwargs; check(k["view"] is v and len(k["embed"].description) < 4000 and len(v.children) <= 5, "page " + p)
    v = (await go("p panel mafia")).call_args.kwargs["view"]; check(v.page == "mafia", "straight to a page"); i = inter(); await v.pick_number(i, "maf_day"); m = i.response.send_modal.call_args.args[0]; check(m.text.default == "120", "shows the number now")
    modal_text(m, text="200"); i = inter(); await m.on_submit(i); check(bot.MAFIA_DAY == 200 and "(normal: 120 seconds)" in i.response.edit_message.call_args.kwargs["embed"].description, "changed there"); modal_text(m, text="5"); i = inter(); await m.on_submit(i); check(bot.MAFIA_DAY == 200 and "❌" in i.response.edit_message.call_args.kwargs["embed"].description, "refused there"); bot.panel_set("mafia", "maf_day", "default")
    # games
    v = bot.PanelView("games"); i = inter(); await v.pick_game(i, "chess"); m = i.response.send_modal.call_args.args[0]; modal_text(m, text="Chess is being   fixed"); await m.on_submit(inter())
    check(bot.channel_block(77, "chess") == "🚫 Chess is being fixed" and bot.channel_block(77, "ttt") is None and panelstore.PanelStore(P).off == {"chess": "Chess is being fixed"}, "off everywhere"); check("being fixed" in str((await go("p chess bot easy", A)).call_args), "players see it")
    bot.panel_switch("pocho", False); check("switched off for now" in str((await go("p start bot", A)).call_args) and "switched off" in bot.join_queue(NS(id=77), A, "x"), "Pocho too"); bot.panel_switch("pocho", True)
    await v.pick_game(inter(), "chess"); check(bot.channel_block(77, "chess") is None and not bot.panel_store.off, "on again")
    # shop items
    m = bot.PanelTitleModal(v); modal_text(m, name="Big Boss", price="700"); v.page = "shop"; i = inter(); await m.on_submit(i); check(sa.ITEMS["title"]["bigboss"] == ("Big Boss", 700) and "Big Boss** (title)" in i.response.edit_message.call_args.kwargs["embed"].description, "a title")
    check("loser" in said(await go("p shop add title 5 Hacker", A)) and "✅" in said(await go("p shop add title 5 Speed Demon")), "command")
    for bad in ("p shop add title 5 Big Boss", "p shop add title 5 Ghost", "p shop add title x Foo Bar", "p shop add title 5 !!", "p shop add icon 5 Foxy", "p shop add", "p shop add title 5 icons", "p shop add background 5 neon"): check("❌" in said(await go(bad)), bad)
    check("✅" in said(await go("p shop add icon 1000 Foxy", files=[pic()])) and Image.open(io.BytesIO(sa.icon("foxy"))).size == (512, 512), "an icon"); check("✅" in said(await go("p shop add background 2000 City Lights", files=[pic()])) and Image.open(io.BytesIO(pc._builtin("citylights"))).size == (1024, 576), "a background")
    check("❌" in said(await go("p shop add icon 5 Bad One", files=[NS(size=9, read=AsyncMock(return_value=b"nope"))])) and "❌" in said(await go("p shop add icon 5 Bad One", files=[NS(size=99999999)])), "bad files")
    bot.coins.change(A, 9000); w = (await go("p shop foxy", A)).call_args.kwargs["view"]; w.show = AsyncMock(); await w.buy(None); await w.use(None); check(bot.coins.balance(A) == 8000 and bot.profile_store.look(A)["shop_icon"] == "foxy", "bought and used"); check((await go("p profile", A)).call_args.kwargs.get("file"), "drawn")
    s2 = panelstore.PanelStore(P); check(s2.items["icon:foxy"]["price"] == 1000 and set(s2.items) == {"title:bigboss", "title:speeddemon", "icon:foxy", "background:citylights"}, "saved items"); check("850" in said(await go("p shop price foxy 850")) and sa.ITEMS["icon"]["foxy"][1] == 850, "price of an own item"); await go("p shop price foxy default"); check(sa.ITEMS["icon"]["foxy"][1] == 1000, "its normal price")
    real, bot.backup.put_file = bot.backup.put_file, MagicMock(); check(len(bot.panel_backup_pictures()) == 2 and bot.panel_backup_pictures() == [] and bot.backup.put_file.call_count == 2, "pictures are backed up once"); bot.backup.put_file = real
    old = sa.sheet("icon"); check("off sale" in said(await go("p shop remove foxy")) and "foxy" not in sa.on_sale("icon") and sa.sheet("icon") != old and "nothing called" in said(await go("p shop foxy", O)) and (await go("p shop foxy", A)).call_args.kwargs["view"].key == "foxy" and bot.shop_owned(A, "icon") == ["foxy"], "off sale, but kept")
    w = bot.ShopView(O, 5, "T", None, "icon", "foxy"); w.shown = 1000; w.show = AsyncMock(); bot.coins.change(O, 5000); await w.buy(None); check(not bot.shop_owns(O, "icon", "foxy") and "for sale" in w.note, "an open shop can't sell it"); check("already" in said(await go("p shop remove foxy")) and "back on sale" in said(await go("p shop restore foxy")) and "foxy" in sa.on_sale("icon"), "restore")
    for k in sa.ITEMS["title"]: bot.panel_store.hidden.append("title:" + k)
    bot.panel_refresh_shop(); check(len((await go("p shop titles")).call_args.kwargs["view"].children) == 1, "nothing on sale doesn't break it"); bot.panel_store.hidden.clear(); bot.panel_refresh_shop()
    os_ = _os; os_.remove(bot.profile_store.file_path(bot.panel_store.items["icon:foxy"]["file"])); os_.remove(bot.profile_store.file_path(bot.panel_store.items["background:citylights"]["file"])); pc._builtin.cache_clear(); sa.sheet.cache_clear()
    bot.profile_store.set(A, background="citylights"); check(sa.icon("foxy") is None and sa.sheet("icon") and sa.sheet("background") and (await go("p profile", A)).call_args.kwargs.get("file"), "lost pictures don't break anything")
    # update page and going back
    seen = []; realr = bot.handle_restart
    async def fake(m, c, t, say): seen.append((m.channel.id, c)); await say("hi")
    bot.handle_restart = fake; v = bot.PanelView("bot")
    for b in v.children[1:]: await b.callback(inter())
    bot.handle_restart = realr; check(seen == [(77, "update"), (77, "rollback"), (77, "restart")], "buttons")
    d = tempfile.mkdtemp(); u = up.Updater("a/b", "t", None, d); w = lambda n, t: open(_os.path.join(d, n), "w").write(t); r = lambda n: open(_os.path.join(d, n)).read()
    try: u.rollback_sync(); check(False, "nothing to go back to")
    except up.UpdateError as err: check("no earlier" in str(err).lower(), "says so")
    w("bot.py", "x = 1"); w("keep.py", "k = 1"); u.install({"bot.py": b"import new", "new.py": b"y = 2"}, ["bot.py", "new.py"]); check(u.rollback_sync() == ["bot.py", "new.py"] and r("bot.py") == "x = 1" and not _os.path.exists(_os.path.join(d, "new.py")) and r("keep.py") == "k = 1", "back, without the new file")
    check(u.rollback_sync() and r("bot.py") == "import new" and r("new.py") == "y = 2", "and forward again"); check(open(_os.path.join(d, "previous_version", "bot.py")).read() == "x = 1" and open(_os.path.join(d, "previous_version", "new_files.txt")).read() == "new.py" and not [n for n in _os.listdir(d) if "json" in n or n.endswith("_new")], "the old version is kept as plain files")
    w("previous_version.json", "old"); up.Updater("a/b", "t", None, d); check(not _os.path.exists(_os.path.join(d, "previous_version.json")), "the encoded file is cleaned up"); w("previous_version/bot.py", "import nope_nope"); w("previous_version/new_files.txt", "../evil.py")
    try: u.rollback_sync(); check(False, "broken")
    except up.UpdateError: check(r("bot.py") == "import new", "a version that doesn't load isn't put back")
    bot.flags.set("noprefix", True)
    for t, ok in (("panel", 1), ("panel mafia", 1), ("panel discussion", 0), ("rollback", 1), ("rollback now please", 0), ("shop add title 500 Big Boss", 1), ("shop remove ghost", 1), ("shop restore ghost", 1), ("shop remove that thing", 0)): check(bool(bot.match_noprefix(msg(t))) == bool(ok), "no prefix: " + t)
    h = bot.owner_help_page("bot"); check("P panel" in h and "P rollback" in h and "shop add title" in bot.owner_help_page("coins"), "help")
asyncio.run(main()); print("fails=", len(fails)); sys.exit(bool(fails))
