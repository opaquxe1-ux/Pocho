import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, os, sys, tempfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord
import bot, profilecard as pc, profilestore as ps
from PIL import Image
from moderation import Blocklist, Roles
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.roles = Roles(tempfile.mktemp(suffix=".json"))
bot.period_stats = bot.periodstats.PeriodStats(tempfile.mktemp(suffix=".json"))
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)
def pic(size=(900, 700), color=(250, 20, 20), fmt="PNG", mode="RGB"):
    b = io.BytesIO(); Image.new(mode, size, color).save(b, fmt); return b.getvalue()
def pixels(png): return Image.open(io.BytesIO(png)).convert("RGB")
def near(a, b, t=12): return all(abs(x - y) <= t for x, y in zip(a, b))

# ---------------- the drawing
ROWS = [{"game": "Minesweeper", "value": "123456 wins", "detail": "a very long detail that can't fit in here at all", "accent": (1, 2, 3)}] * 8
CARD = {"name": "Till", "title": "Gold", "badges": list(pc.BADGES)[:5], "stats": ROWS}
for key in pc.BACKGROUNDS:
    img = pixels(pc.render(CARD, {"background": key})); check(img.size == (1024, 576), f"size {key}")
a, b = pc.render(CARD, {"background": "neon"}), pc.render(CARD, {"background": "neon", "box": True}); check(a != b, "box changes the picture")
check(pixels(b).getpixel((512, 447)) == pixels(pc.render(CARD, {"background": "neon", "box": True})).getpixel((512, 447)), "same input, same picture")
up = pc.prepare_background(pic(color=(10, 200, 30))); check(Image.open(io.BytesIO(up)).size == (1024, 576), "background cropped to size")
img = pixels(pc.render(CARD, {"background": up, "colors": {"outline": 0xFF0000}, "opacity": 0})); check(near(img.getpixel((10, 10)), (10, 200, 30)), "own background shows")
check(near(img.getpixel((177, 512 - 1)), (255, 0, 0), 60), f"own outline colour {img.getpixel((177, 511))}")
solid = pixels(pc.render(CARD, {"background": up, "colors": {"panels": 0x0000FF}, "opacity": 100})); check(near(solid.getpixel((40, 500)), (0, 0, 255)), "solid panels")
ic = pc.prepare_icon(pic(color=(5, 5, 240))); check(Image.open(io.BytesIO(ic)).size == (512, 512), "icon square")
check(near(pixels(pc.render(CARD, {"background": "midnight", "icon": ic})).getpixel((512, 268)), (5, 5, 240)), "icon in the middle")
clear = pc.prepare_icon(pic(mode="RGBA", color=(0, 0, 0, 0))); check(Image.open(io.BytesIO(clear)).mode == "RGBA", "see-through icon kept")
pc.render(CARD, {"background": b"broken", "icon": b"broken"}); check(True, "damaged pictures still draw a card")
for bad, why in ((b"not a picture", "can't read"), (pic((20, 20)), "too small"), (pic((4000, 3000)), "too large")):
    try: pc.prepare_icon(bad); check(False, f"refused: {why}")
    except pc.PictureError as err: check(why in str(err), f"{why}: {err}")
check(len(pc.prepare_background(pic((6000, 4000), fmt="JPEG"))) > 0, "big phone photos are fine")
for f in ("GIF", "WEBP"): pc.prepare_background(pic(fmt=f))
# moving pictures
def movie(colors, ms=100, size=(200, 200), fmt="GIF", mode="RGB"):
    fr = [Image.new(mode, size, c) for c in colors]; b = io.BytesIO(); fr[0].save(b, fmt, save_all=True, append_images=fr[1:], duration=ms, loop=0); return b.getvalue()
RGBC = [(220, 20, 20), (20, 200, 40), (30, 30, 230)]
mv = pc.prepare_background(movie(RGBC)); check(pc.is_animated(mv) and len(pc._unpack(mv)) == 3 and not pc.is_animated(pc.prepare_background(movie([RGBC[0]] * 3))), "GIF keeps its frames, one that never changes is a still")
check(len(pc._unpack(pc.prepare_background(movie(RGBC * 40)))) == pc.MAX_FRAMES and len(pc._unpack(pc.prepare_icon(movie(RGBC, 300)))) == 9 and len(pc._unpack(pc.prepare_icon(movie(RGBC * 4, 50)))) == 6, "4 seconds at most, right speed")
check(pc.is_animated(pc.prepare_icon(movie(RGBC, fmt="WEBP"))) and pc.is_animated(pc.prepare_icon(movie(RGBC, fmt="PNG"))), "moving WEBP and PNG")
def gif(data): return Image.open(io.BytesIO(data))
def at(img, n, xy): img.seek(n); return img.convert("RGB").getpixel(xy)
g = gif(pc.render_animated(CARD, {"background": mv, "colors": {"outline": 0xFF8800}})); check(g.format == "GIF" and g.n_frames == 3 and g.size == (800, 450) and g.info["duration"] == 100 and g.info.get("loop") == 0, "card GIF")
check(all(near(at(g, n, (5, 5)), c, 25) for n, c in enumerate(RGBC)) and at(g, 0, (300, 300)) != at(g, 1, (300, 300)), "background moves")
still = pixels(pc.render(CARD, {"background": mv, "colors": {"outline": 0xFF8800}})).resize((800, 450)); g.seek(0); a_ = g.convert("RGB")
check(all(near(still.getpixel(xy), a_.getpixel(xy), 30) for xy in ((60, 350), (150, 380), (700, 380), (10, 400))), "a moving card looks like the still one")
g = gif(pc.render_animated(CARD, {"background": "meadow", "icon": pc.prepare_icon(movie(RGBC[:2])), "box": True})); check(g.n_frames == 2 and near(at(g, 0, (400, 210)), RGBC[0], 25) and near(at(g, 1, (400, 210)), RGBC[1], 25) and near(at(g, 0, (5, 5)), at(g, 1, (5, 5)), 3), "only the icon moves")
g = gif(pc.render_animated(CARD, {"background": mv, "icon": pc.prepare_icon(movie(RGBC[:2]))})); check(g.n_frames == 6, "two loops that both close")
import random as _r; noise = [Image.frombytes("RGB", (400, 225), _r.Random(i).randbytes(400 * 225 * 3)) for i in range(8)]; b_ = io.BytesIO(); noise[0].save(b_, "GIF", save_all=True, append_images=noise[1:] * 5, duration=100, loop=0)
big = pc.render_animated(CARD, {"background": pc.prepare_background(b_.getvalue())}, max_bytes=2_000_000); check(len(big) <= 2_000_000, f"stays under the limit {len(big)}")
check(pc.readable("𝓙𝓪𝓬𝓴 🦊 Ж★ × é") == "Jack Ж★ × é" and pc.readable("محمد🎉") == "", "names")
for nm in ("محمد", "", "W" * 90, "👑"): pc.render({"name": nm, "fallback": "", "title": "x" * 80, "badges": [], "stats": []}, {"background": "midnight"})

# ---------------- the store
folder = tempfile.mkdtemp(); path = tempfile.mktemp(suffix=".json")
st = ps.ProfileStore(path, folder)
st.set(1, box=True); st.set_color(1, "name", 5); st.put_picture(1, "bg", b"one"); first = st.look(1)["bg_file"]
check(st.look(1)["background"] == "upload" and st.read(first) == b"one" and st.unsaved() == [first], "picture kept")
st.mark_saved([first]); st.put_picture(1, "bg", b"two"); check(not os.path.exists(st.file_path(first)) and first not in st.saved and len(os.listdir(folder)) == 1, "old picture deleted")
again = ps.ProfileStore(path, folder); check(again.look(1) == st.look(1) and again.read(again.look(1)["bg_file"]) == b"two", "saved to disk")
st.set(1, background="neon"); check(st.look(1).get("bg_file"), "upload kept when switching away"); check(st.remove_picture(1, "bg") and st.look(1)["background"] == "neon", "remove keeps the other choice")
st.put_picture(1, "icon", b"i"); st.reset(1); check(st.look(1) == {} and os.listdir(folder) == [], "reset")
check(st.block(9, True) and not st.block(9, True) and 9 in ps.ProfileStore(path, folder).blocked, "blocked")

# ---------------- the card's data
bot.profile_store = store = ps.ProfileStore(tempfile.mktemp(suffix=".json"), tempfile.mkdtemp())
bot.chess_stats.record(5, 6, "white"); bot.chess_stats.record(5, 6, "draw")
d = bot.profile_card_data(555, 5, "Five"); row = {r["game"]: r for r in d["stats"]}
check(len(d["stats"]) == 8 and row["Chess"]["value"] == "1 win" and row["Chess"]["detail"] == "0 lost, 1 drawn", row["Chess"])
check(row["Tic-Tac-Toe"]["detail"] == "No games yet" and row["Puzzles"]["value"] == "0 solved" and d["title"] == "Newcomer" and d["badges"] == [], "empty games")
for _ in range(25): bot.chess_stats.record(5, 6, "white")
bot.roles.add("tester", 5); d = bot.profile_card_data(555, 5, "Five"); check(d["badges"] == ["winner", "grandmaster", "tester"] and d["title"] == "Regular", d["badges"])

# ---------------- commands
OWNER = bot.OWNER_ID; MOD = 123456789012345678
class Http(discord.HTTPException):
    def __init__(self): super().__init__(MagicMock(status=404), "x")
def user(uid): return NS(id=uid, name=f"user{uid}", display_name=f"U{uid}", mention=f"<@{uid}>", bot=False, roles=[],
                         display_avatar=NS(replace=lambda **k: NS(read=AsyncMock(return_value=pic(color=(200, 0, 200))))))
def msg(text, uid=5, files=()):
    async def fetch(i): return user(i)
    return NS(content=text, author=user(uid), guild=NS(id=555, get_member=lambda i: None, fetch_member=fetch), delete=AsyncMock(), reply=AsyncMock(),
              channel=NS(id=7, send=AsyncMock(return_value=NS(edit=AsyncMock()))), attachments=list(files))
def att(data, size=None): return NS(size=size or len(data), read=AsyncMock(return_value=data))
def words(m): return " ".join((c.kwargs["embed"].description or "") for c in m.channel.send.call_args_list if c.kwargs.get("embed"))
async def go(text, uid=5, files=()):
    bot.profile_uploaded.clear(); m = msg(text, uid, files); await bot.handle_prefix(m); return m
def shown(m):
    f = m.channel.send.call_args.kwargs.get("file"); return pixels(f.fp.read()) if f else None
class Inter:
    def __init__(self, uid=5):
        self.user = user(uid); self.guild_id = 555; self.shown = None
        self.response = NS(defer=AsyncMock(), send_message=AsyncMock(), send_modal=AsyncMock())
    async def edit_original_response(self, **kw): self.shown = kw
def item(view, start): return next(x for x in view.children if (getattr(x, "label", None) or getattr(x, "placeholder", "")).startswith(start))

async def main():
    m = await go("p profile"); img = shown(m); check(img and near(img.getpixel((512, 268)), (200, 0, 200)) and not m.channel.send.call_args.kwargs.get("embed"), "a picture, no embed, avatar in the middle")
    m = await go("p profile <@123456789012345679>"); check(shown(m), "someone else's"); m = await go("p profile myid"); check(shown(m), "myid")
    m = await go("p profile nonsense"); check(not shown(m) and "profile edit" in words(m), "help for nonsense")
    # uploads
    m = await go("p profile background", files=[att(pic(color=(10, 200, 30)))]); check(near(shown(m).getpixel((8, 8)), (10, 200, 30)), "own background")
    m = await go("p profile icon", files=[att(pic(color=(5, 5, 240)))]); check(near(shown(m).getpixel((512, 268)), (5, 5, 240)), "own icon")
    m = await go("p profile <@5>".replace("5", "555555555555555555")); check(shown(m), "other people unaffected")
    m = await go("p profile icon avatar"); check(near(shown(m).getpixel((512, 268)), (200, 0, 200)) and store.look(5).get("icon_file"), "back to the avatar, upload kept")
    before = dict(store.look(5))
    for text, files, why in (("p profile background", [], "Attach a picture"), ("p profile background", [att(b"junk")], "can't read"), ("p profile icon", [att(pic(), 11 * 1024 * 1024)], "too big"),
                             ("p profile color hat red", [], "Pick a part"), ("p profile color name glitter", [], "don't know that colour"), ("p profile opacity 200", [], "number from 0"), ("p profile box maybe", [], "box on")):
        m = await go(text, files=files); check(why in words(m) and store.look(5) == before, f"{text}: {words(m)}")
    m = msg("p profile icon", files=[att(pic())]); bot.profile_uploaded[5] = bot.time.monotonic(); await bot.handle_prefix(m); check("Slow down" in words(m), "upload limit")
    m = await go("p profile color outline #ff0000"); check(store.look(5)["colors"] == {"outline": 0xFF0000} and shown(m), "colour")
    await go("p profile colour border pink"); check(store.look(5)["colors"]["outline"] == bot.crl.COLORS["pink"], "aliases")
    await go("p profile color outline default"); check("colors" not in store.look(5), "colour undone")
    await go("p profile opacity 30%"); await go("p profile box on"); check(store.look(5)["opacity"] == 30 and store.look(5)["box"] is True, "opacity and box")
    await go("p profile box off"); await go("p profile background neon"); check("box" not in store.look(5) and store.look(5)["background"] == "neon", "built-in background")
    await go("p profile background mine"); check(store.look(5)["background"] == "upload", "back to the upload")
    # GIFs through the bot
    m = await go("p profile background", files=[att(movie(RGBC))]); f = m.channel.send.call_args.kwargs["file"]; check(f.filename == "profile.gif" and gif(f.fp.read()).n_frames == 3, "moving card sent as a GIF")
    caches = [n for n in os.listdir(store.folder) if n.startswith("cache_")]; real, calls = pc.render_animated, []; pc.render_animated = lambda *a: calls.append(1) or real(*a)
    m = await go("p profile"); check(len(caches) == 1 and not calls and m.channel.send.call_args.kwargs["file"].filename == "profile.gif", "second time comes from the cache")
    await go("p profile color name red"); check(len(calls) == 1 and len([n for n in os.listdir(store.folder) if n.startswith("cache_")]) == 1, "a change draws it again, one file kept"); pc.render_animated = real
    m = await go("p profile edit"); check(m.channel.send.call_args.kwargs["file"].filename == "profile.png", "menu is still"); await go("p profile color name default")
    store.CACHE_FILES = 2; [store.cache(n, "k", b"x") for n in range(1, 5)]; check(len([n for n in os.listdir(store.folder) if n.startswith("cache_")]) == 2, "cache stays small")
    for n in os.listdir(store.folder):
        if n.startswith("cache_"): os.remove(store.file_path(n))
    # the menu
    m = await go("p profile edit"); view = m.channel.send.call_args.kwargs["view"]; check(shown(m), "menu shows the picture")
    i = Inter(6); check(not await view.interaction_check(i) and i.response.send_message.called, "only its owner"); check(await view.interaction_check(Inter()), "owner allowed")
    i = Inter(); await view.pick_background(i, "meadow"); check(store.look(5)["background"] == "meadow" and i.shown["attachments"], "menu background")
    i = Inter(); await item(view, "Name box: off").callback(i); check(store.look(5)["box"] and item(view, "Name box: on"), "menu box")
    i = Inter(); await item(view, "Icon: Discord avatar").callback(i); check(store.look(5)["own_icon"] and item(view, "Icon: my picture"), "menu icon")
    i = Inter(); await item(view, "Panels: 30%").callback(i); check(store.look(5)["opacity"] == 40, "menu opacity")
    i = Inter(); await view.pick_color(i, "name"); modal = i.response.send_modal.call_args.args[0]
    modal.text = NS(value="lime"); j = Inter(); await modal.on_submit(j); check(store.look(5)["colors"]["name"] == bot.crl.COLORS["lime"] and j.shown, "menu colour")
    modal.text = NS(value="??"); j = Inter(); await modal.on_submit(j); check(j.response.send_message.called and not j.shown, "menu bad colour")
    store.remove_picture(5, "bg"); i = Inter(); await view.pick_background(i, "upload"); check(store.look(5)["background"] == "midnight", "upload removed meanwhile")
    i = Inter(); await item(view, "Reset").callback(i); check(store.look(5) == {} and os.listdir(store.folder) == [], "menu reset")
    # moderation
    await go("p profile background", files=[att(pic())], uid=MOD - 1)
    m = await go(f"p profile clear <@{MOD - 1}>", uid=5); check("Only the bot owner" in words(m) and store.look(MOD - 1), "players can't clear others")
    m = await go(f"p give <@{MOD}> profiles", uid=OWNER); check(bot.roles.has("profiles", MOD) and not bot.roles.has("emojis", MOD), "owner gives the power")
    m = await go(f"p profile block <@{MOD - 1}>", uid=MOD); check("Removed" in words(m) and "can't upload" in words(m) and store.look(MOD - 1) == {} and "\\n" not in words(m), words(m))
    m = await go("p profile icon", uid=MOD - 1, files=[att(pic())]); check("can't upload" in words(m), "blocked from uploading"); m = await go("p profile color name red", uid=MOD - 1); check(shown(m), "blocked people keep colours")
    m = await go(f"p profile unblock <@{MOD - 1}>", uid=MOD); check("again" in words(m) and not store.blocked, "unblocked")
    m = await go(f"p profile clear <@{OWNER}>", uid=MOD); check("can't do that to the bot owner" in words(m), "not the owner")
    await go(f"p take <@{MOD}> profiles", uid=OWNER); check(not bot.roles.has("profiles", MOD), "taken away")
    # slash
    i = MagicMock(); i.user = user(5); i.guild_id = 555; i.response.defer = AsyncMock(); i.followup.send = AsyncMock()
    await bot.profile_slash.callback(i); check(i.followup.send.call_args.kwargs["file"].filename == "profile.png", "slash")
    # backup: each picture once, and back again when the host lost it
    cloud, puts = {}, []
    def request(method, name, body=None, raw=False):
        if method == "PUT": puts.append(name); cloud[name] = bot.backup_module_b64(body["content"]); return {}
        return cloud.get(name) if raw else ({"sha": "1"} if name in cloud else None)
    import base64; bot.backup_module_b64 = base64.b64decode
    bot.backup.repo, bot.backup.token, bot.backup._request = "a/b", "t", request
    await go("p profile background", files=[att(pic(color=(10, 200, 30)))]); check(len(bot.backup_profile_pictures()) == 1 and bot.backup_profile_pictures() == [] and len(puts) == 1, "backed up once")
    name = store.look(5)["bg_file"]; os.remove(store.file_path(name)); m = await go("p profile"); check(near(shown(m).getpixel((8, 8)), (10, 200, 30)) and os.path.exists(store.file_path(name)), "restored from the backup")
    cloud.clear(); os.remove(store.file_path(name)); m = await go("p profile"); check(shown(m), "gone everywhere: plain background"); bot.backup.repo = ""
asyncio.run(main())

bot.flags.set("noprefix", True)
for text, files, ok in (("profile edit", 0, 1), ("profile background", 1, 1), ("profile background", 0, 0), ("profile bg neon", 0, 1), ("profile icon avatar", 0, 1), ("profile color name red", 0, 1), ("profile color is ugly", 0, 0),
                        ("profile box on", 0, 1), ("profile opacity 40", 0, 1), ("profile pics are nice", 0, 0), ("profile reset now please", 0, 0), (f"profile block <@{MOD}>", 0, 1), ("profile block him", 0, 0)):
    m = msg(text, OWNER, [att(b"x")] * files); check((bot.match_noprefix(m) is not None) == bool(ok), f"no-prefix {text!r}")
bot.flags.set("noprefix", False)
print("done" if not fails else f"{fails} failures")
sys.exit(1 if fails else 0)
