import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
from PIL import Image
import discord, bot, chess_skins, chessgame as cg, cosmetics, winemojis as wl
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
OWNER = bot.OWNER_ID
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

# ---- new chess skins: animated GIFs, each looks different, a move and check and a fill picture all work
imgs = {}
for skin in ("lava", "neon", "sakura", "ice"):
    check(skin in cosmetics.ITEMS and cosmetics.find_item(skin) == skin and cosmetics.ITEMS[skin]["animated"], f"{skin} registered")
    g = cg.ChessGame(1, 2, 90)
    data, ext = chess_skins.render(skin, g)
    check(ext == "gif" and data[:3] == b"GIF", f"{skin} start gif")
    im = Image.open(io.BytesIO(data)); check(im.n_frames == chess_skins.FRAMES, f"{skin} frames {im.n_frames}")
    im.seek(0); a = im.convert("RGB").tobytes(); im.seek(5); b = im.convert("RGB").tobytes(); check(a != b, f"{skin} animates")
    imgs[skin] = a
    g.board.push_uci("e2e4"); g.moves.append("e2e4")
    d2, e2 = chess_skins.render(skin, g, flipped=True); check(e2 == "gif", f"{skin} after a move, flipped")
    fool = cg.ChessGame(1, 2, 91)
    for mv in ("f2f3", "e7e5", "g2g4", "d8h4"):
        fool.board.push_uci(mv); fool.moves.append(mv)
    d3, e3 = chess_skins.render(skin, fool); check(e3 == "gif", f"{skin} in check")
    pic = Image.new("RGBA", (30, 30), (255, 0, 0, 255))
    d4, e4 = chess_skins.render(skin, fool, fill={0: pic, 5: pic}); check(e4 == "gif", f"{skin} with winner fill")
check(len(set(imgs.values())) == 4, "the four skins look different")

# ---- winemoji cap: 5 per player (approved + waiting), owner unlimited
lib = wl.WinEmojiLibrary(tempfile.mktemp(suffix=".json"))
for i in range(3):
    err, rid = lib.submit(7, f"emo{i}", 1000 + i, False); check(err is None, f"submit {i}")
for rid, _r in lib.pending(): lib.approve(rid, f"<:win_x{rid}:{rid}>", 5000 + rid)
check(lib.count_for(7) == 3, "3 approved counted")
for i in range(3, 5):
    err, rid = lib.submit(7, f"emo{i}", 1000 + i, False); check(err is None, f"submit {i}")
check(lib.count_for(7) == 5, "5 total")
err, rid = lib.submit(7, "emo9", 1099, False); check(err and "limit" in err and rid is None, "6th refused")
err, rid = lib.submit(8, "other", 1098, False); check(err is None, "another player unaffected")
err, rid = lib.submit(7, "ownerx", 1097, False, unlimited=True); check(err is None, "unlimited passes")
lib.reject(rid); check(lib.count_for(7) == 5, "rejecting frees a slot")

# ---- owner help pages
def etext(c):
    if c is None: return ""
    e = c.kwargs.get("embed"); return "\n".join([e.title or "", e.description or ""]) if e else (c.args[0] if c.args else "")
def msg(text, uid=OWNER):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = "O"; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = 5; m.channel.id = 1; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def main():
    lines = [l for l in bot.OWNER_HELP.split("\n")[1:] if l.startswith("`")]
    pages = {k: bot.owner_help_page(k) for k, _l, _n in bot.OWNER_PAGES}
    for l in lines:
        check(sum(l in t for t in pages.values()) == 1, f"line on exactly one page: {l[:40]}")
    for k, t in pages.items():
        check(len(t) < 3900 and len(bot.info_embeds(t)) == 1, f"{k} fits")
    check("`P ban @user" in pages["mod"] and "`P restart`" in pages["bot"] and "`P share" in pages["cos"] and "`P addemoji" in pages["emoji"] and "`P games`" in pages["games"], "right homes")
    # P oc -> DM with a menu; P oc games -> that page; P oc v -> in channel with menu; P oc all -> all, no menu
    m = msg("p oc"); await bot.handle_prefix(m); kw = m.author.send.call_args.kwargs
    check("Bans" in kw["embed"].title and isinstance(kw["view"], bot.OwnerHelpView), "oc dm page 1 + menu")
    m = msg("p oc games"); await bot.handle_prefix(m); check("Games" in m.author.send.call_args.kwargs["embed"].title, "oc games")
    m = msg("p oc v cos"); await bot.handle_prefix(m); kw = m.channel.send.call_args.kwargs
    check("Cosmetics" in kw["embed"].title and isinstance(kw["view"], bot.OwnerHelpView), "oc v cos")
    m = msg("p owner commands v"); await bot.handle_prefix(m); check("Bans" in m.channel.send.call_args.kwargs["embed"].title, "owner commands v")
    m = msg("p oc all"); await bot.handle_prefix(m); sent = m.author.send.call_args_list
    check(all(c.kwargs.get("view") is None for c in sent) and "".join(c.kwargs["embed"].description or "" for c in sent).count("`P") >= len(lines), "oc all: everything, no menu")
    # menu switching
    m = msg("p oc v"); await bot.handle_prefix(m); v = m.channel.send.call_args.kwargs["view"]
    i = MagicMock(); i.user.id = OWNER; i.user.display_name = "O"; i.guild_id = 5; i.data = {"values": ["bot"]}
    i.response.edit_message = AsyncMock(); i.response.send_message = AsyncMock(); await v.pick(i)
    check("Bot & servers" in i.response.edit_message.call_args.kwargs["embed"].title, "menu edits for owner")
    # non-owner still can't
    m = msg("p oc", 99); await bot.handle_prefix(m); check(not m.author.send.await_count, "non-owner gets no help")
    # submit hint mentions the limit
    check("5" in bot.winemoji_text(1), "winemoji help mentions the limit")
asyncio.run(main())
print("fail=", fails)
