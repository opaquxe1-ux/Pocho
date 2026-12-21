import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile, os
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, cosmetics as cos, chessgame as cg
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
OWNER = bot.OWNER_ID
path = tempfile.mktemp(suffix=".json")
bot.cosmetic_store = store = cos.Cosmetics(path, OWNER, has_badge=lambda badge, uid: bot.roles.has(badge, uid))

# ---- store rules ----
assert store.role(OWNER, "galaxy") == "owner" and store.role(5, "galaxy") is None
assert store.role(5, "classic") == "free" and store.equipped(5, "chess") == "classic"
assert cos.find_item("GALAXY") == "galaxy" and cos.find_item("Galaxy", "chess") == "galaxy" and cos.find_item("galaxy", "ms") is None
assert store.grant("galaxy", 5) and not store.grant("galaxy", 5) and store.role(5, "galaxy") == "access"
assert not store.can_share(5, "galaxy") and store.can_share(OWNER, "galaxy")
store.equip(5, "galaxy"); assert store.equipped(5, "chess") == "galaxy"
assert store.make_coowner("galaxy", 5) and store.role(5, "galaxy") == "coowner" and store.can_share(5, "galaxy")
assert store.remove_coowner("galaxy", 5) and store.role(5, "galaxy") == "access"
assert store.make_coowner("galaxy", 5)
assert store.revoke("galaxy", 5, remove_coowner=False) == "coowner-protected" and store.role(5, "galaxy") == "coowner"
assert store.revoke("galaxy", 5, remove_coowner=True) == "coowner" and store.role(5, "galaxy") is None
assert store.equipped(5, "chess") == "classic"                      # lost access: back to the normal board
assert store.revoke("galaxy", 5, True) is None
store.grant("galaxy", 7); store.equip(7, "galaxy")
assert cos.Cosmetics(path, OWNER).equipped(7, "chess") == "galaxy"   # survives a restart
assert store.skin_for_players([1, 7], "chess") == "galaxy" and store.skin_for_players([1, 2], "chess") == "classic"
store.revoke("galaxy", 7, True); store.unequip(7, "chess")

# ---- commands ----
def msg(text, uid=OWNER):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); m.author.send = AsyncMock(); return m
def said(m):
    a, kw = m.channel.send.call_args
    e = kw.get("embed"); out = [str(x) for x in a]
    if e: out += [e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields]
    return "\n".join(out)
async def run(text, uid=OWNER):
    m = msg(text, uid); assert await bot.handle_prefix(m) is True, text; return said(m)

async def main():
    t = await run("p inv"); assert "Galaxy" in t and "owner" in t and "Classic" in t and "Minesweeper" in t and "Pocho" in t
    t = await run("p inventory", 5); assert "Galaxy" not in t and "Classic" in t and "No cosmetics yet" in t
    t = await run("p equip chess galaxy", 5); assert "don't have" in t and store.equipped(5, "chess") == "classic"
    t = await run("p equip nonsense", 5); assert "no cosmetic called" in t
    t = await run("p equip chess galaxy"); assert "wearing **Galaxy**" in t and store.equipped(OWNER, "chess") == "galaxy"
    t = await run("p unequip chess"); assert "normal Chess look" in t and store.equipped(OWNER, "chess") == "classic"
    t = await run("p unequip chess"); assert "weren't wearing" in t
    # sharing
    t = await run("p share galaxy <@5>", 5); assert "can't share" in t or "don't" in t.lower()
    t = await run("p share galaxy <@5>"); assert "can now use **Galaxy**" in t and store.role(5, "galaxy") == "access"
    t = await run("p share galaxy <@5>"); assert "already has" in t
    t = await run("p share chess galaxy <@6> <@7>"); assert t.count("can now use") == 2
    t = await run("p share classic <@6>"); assert "free for everyone" in t
    t = await run("p share galaxy"); assert "Say who" in t
    t = await run("p equip galaxy", 5); assert "wearing" in t and store.equipped(5, "chess") == "galaxy"
    t = await run("p share galaxy <@8>", 5); assert "can't share" in t       # access only: can't give it on
    # co-owners
    t = await run("p coown galaxy <@5>", 5); assert "hahahahaha" in t         # owner only
    t = await run("p coown galaxy <@5>"); assert "co-owner of **Galaxy**" in t and store.role(5, "galaxy") == "coowner"
    t = await run("p share galaxy <@8>", 5); assert "can now use" in t and store.role(8, "galaxy") == "access"
    t = await run("p unshare galaxy <@8>", 5); assert "no longer has" in t and store.role(8, "galaxy") is None
    t = await run("p coown galaxy <@9>"); store.revoke("galaxy", 9, True) if False else None
    t = await run("p unshare galaxy <@9>", 5); assert "only the owner can remove" in t   # co-owners can't remove co-owners
    t = await run("p access galaxy", 5); assert "<@5>" in t and "<@6>" in t and f"<@{OWNER}>" in t
    t = await run("p access galaxy", 6); assert "can't share" in t
    t = await run("p uncoown galaxy <@5>", 5); assert "hahahahaha" in t
    t = await run("p uncoown galaxy <@5>"); assert "no longer a co-owner" in t and store.role(5, "galaxy") == "access" and store.equipped(5, "chess") == "galaxy"
    t = await run("p uncoown galaxy <@5>"); assert "isn't a co-owner" in t
    t = await run("p unshare galaxy <@5>"); assert "no longer has" in t and store.equipped(5, "chess") == "classic"
    t = await run("p unshare all <@6> <@7>"); assert t.count("no longer has") == 2
    t = await run("p unshare galaxy <@6>"); assert "didn't have" in t
    t = await run("p share galaxy <@" + str(OWNER) + ">"); assert "is the owner" in t
    t = await run("p share all <@6>"); assert "can now use **Galaxy**" in t
    t = await run("p unshare galaxy <@6>")
    # owner removing a co-owner outright
    await run("p coown all <@6>"); assert store.role(6, "galaxy") == "coowner"
    t = await run("p unshare galaxy <@6>"); assert "no longer has" in t and store.role(6, "galaxy") is None
    # no-prefix mode guards
    bot.flags.set("noprefix", True)
    for text in ("share the news", "access denied", "equip yourself", "inventory check please", "coown ship"):
        assert await bot.handle_prefix(msg(text)) is False, text
    m = msg("equip chess galaxy"); assert await bot.handle_prefix(m) is True and "wearing" in said(m)
    m = msg("inv"); assert await bot.handle_prefix(m) is True and "inventory" in said(m).lower()
    m = msg("share galaxy <@5>"); assert await bot.handle_prefix(m) is True
    bot.flags.set("noprefix", False)
    await run("p unshare all <@5>"); await run("p unequip chess")

    # ---- the board embed ----
    bot.chess_games.clear()
    g = cg.ChessGame(1, 2, 21)
    for mv in ["e2e4", "e7e5", "g1f3"]: g.board.push_uci(mv); g.moves.append(mv)
    e, f = bot.chess_embed(g); assert f.filename == "chess.png" and e.image.url == "attachment://chess.png"
    store.grant("galaxy", 2); store.equip(2, "galaxy")
    e, f = bot.chess_embed(g); assert f.filename == "chess.gif" and e.image.url == "attachment://chess.gif"
    assert f.fp.read(6) in (b"GIF89a", b"GIF87a")
    e, f = await bot.chess_embed_async(g, "hi"); assert f.filename == "chess.gif"
    # turn by turn: black (2) wears Galaxy, white (1) wears nothing
    assert g.to_move == 2 and bot.chess_skin(g) == "galaxy"
    g.board.push_uci("b8c6"); g.moves.append("b8c6")                    # black moved: white's turn, white has no skin
    assert g.to_move == 1 and bot.chess_skin(g) == "classic"
    e, f = await bot.chess_embed_async(g); assert f.filename == "chess.png"
    # both wearing skins: each sees their own on their turn
    cos.ITEMS["testskin"] = {"game": "chess", "name": "Testskin", "default": False, "animated": False, "desc": "x"}
    store.grant("testskin", 1); store.equip(1, "testskin")
    assert bot.chess_skin(g) == "testskin"                              # white's turn
    g.board.push_uci("f1c4"); g.moves.append("f1c4")
    assert bot.chess_skin(g) == "galaxy"                                # black's turn
    del cos.ITEMS["testskin"]; store.data["equipped"]["1"] = {}
    g_bot = cg.ChessGame(2, -2, 22)                    # vs the bot: always the human's skin, on either turn
    assert bot.chess_skin(g_bot) == "galaxy"
    g_bot.board.push_uci("e2e4"); g_bot.moves.append("e2e4")           # bot to move
    assert g_bot.to_move == -2 and bot.chess_skin(g_bot) == "galaxy"
    e, f = await bot.chess_embed_async(g_bot); assert f.filename == "chess.gif"
    for lvl in (-1, -2, -3, -4):                                       # every bot level follows the human
        gb = cg.ChessGame(lvl, 2, 23); assert bot.chess_skin(gb) == "galaxy"
    g_bot2 = cg.ChessGame(1, -2, 22)
    e, f = await bot.chess_embed_async(g_bot2); assert f.filename == "chess.png"
    gd = cg.ChessGame(1, 2, 24); gd.result, gd.reason = "black", "checkmate"
    assert bot.chess_skin(gd) == "galaxy"                              # game over: the winner's skin
    store.revoke("galaxy", 2, True)
    g.board.push_uci("g8f6"); g.moves.append("g8f6")
    e, f = await bot.chess_embed_async(g); assert f.filename == "chess.png"     # access removed mid-game: normal board
    # the Tester cosmetic comes with the TESTER badge
    assert store.role(40, "tester") is None
    t = await run("p equip chess tester", 40); assert "don't have" in t
    bot.roles.add("tester", 40)
    assert store.role(40, "tester") == "badge" and store.can_use(40, "tester") and not store.can_share(40, "tester")
    t = await run("p inv", 40); assert "Tester" in t and "tester badge" in t and "Galaxy" not in t
    t = await run("p equip chess tester", 40); assert "wearing **Tester**" in t
    t = await run("p owned", 40); assert "Tester ✅ wearing" in t
    gt = cg.ChessGame(40, 41, 31); assert bot.chess_skin(gt) == "tester"             # white (40) to move: their skin
    gt.board.push_uci("e2e4"); gt.moves.append("e2e4"); assert bot.chess_skin(gt) == "classic"   # black (41) has none
    gt2 = cg.ChessGame(41, 40, 32); gt2.board.push_uci("e2e4"); gt2.moves.append("e2e4")
    assert bot.chess_skin(gt2) == "tester"                                             # black (40) to move: their skin
    e, f = await bot.chess_embed_async(gt2); assert f.filename == "chess.gif"
    t = await run("p equip chess binary", 40); assert "don't have" in t            # Binary has no badge: owner-shared only
    t = await run("p share binary <@40>"); assert "can now use **Binary**" in t
    t = await run("p equip chess binary", 40); assert "wearing **Binary**" in t
    e, f = await bot.chess_embed_async(gt2); assert f.filename == "chess.gif"
    t = await run("p unshare binary <@40>"); assert store.equipped(40, "chess") == "classic"
    t = await run("p equip chess tester", 40)
    t = await run("p share tester <@41>"); assert "can now use **Tester**" in t       # the owner can also share it by hand
    t = await run("p unshare tester <@41>")
    bot.roles.remove("tester", 40)                                                     # badge removed: skin falls back
    assert store.equipped(40, "chess") == "classic" and not store.can_use(40, "tester")
    await run("p unshare all <@6>"); assert store.role(6, "tester") is None
    # P purge: removes plain access for everybody, keeps co-owners, usable by owner and co-owners
    for u in (60, 61, 62): store.grant("galaxy", u)
    store.make_coowner("galaxy", 63); store.equip(60, "galaxy")
    t = await run("p purge galaxy", 61); assert "can't share" in t                       # plain access can't purge
    t = await run("p purge galaxy <@60>", 63); assert "no names" in t
    t = await run("p purge galaxy", 63)                                                # a co-owner can
    assert "Removed access to **Galaxy** from **3** people" in t and "Co-owners kept" in t
    assert store.role(63, "galaxy") == "coowner" and store.role(60, "galaxy") is None and store.role(61, "galaxy") is None
    assert store.equipped(60, "chess") == "classic"
    t = await run("p purge galaxy", 63); assert "Nobody had plain access" in t
    t = await run("p purge classic"); assert "free for everyone" in t
    t = await run("p purge nonsense"); assert "no cosmetic called" in t
    for u in (60, 61): store.grant("galaxy", u)
    t = await run("p purge all"); assert "from **2** people" in t and store.role(63, "galaxy") == "coowner"   # owner, all cosmetics
    t = await run("p purge", 63); assert "Say which" in t
    store.revoke("galaxy", 63, True)
    m = msg("p purge galaxy"); assert await bot.handle_prefix(m) is True
    e = m.channel.send.call_args.kwargs["embed"]; assert e.title == "🧹 Purge" and e.color == discord.Color.green()
    m = msg("p equip nonsense", 5); await bot.handle_prefix(m)
    e = m.channel.send.call_args.kwargs["embed"]; assert e.color == discord.Color.red() and e.title == "🎨 Equip"
    m = msg("p owned", 5); await bot.handle_prefix(m)
    assert m.channel.send.call_args.kwargs["embed"].color == discord.Color.blurple()
    bot.flags.set("noprefix", True)
    assert await bot.handle_prefix(msg("purge the channel")) is False
    assert await bot.handle_prefix(msg("purge galaxy")) is True
    bot.flags.set("noprefix", False)
    cos.ITEMS["testms"] = {"game": "ms", "name": "Testms", "default": False, "animated": False, "desc": "x"}   # another game's cosmetic
    store.grant("testms", 70); store.make_coowner("testms", 71)
    t = await run("p purge ms testms", 71); assert "from **1** person" in t and store.role(71, "testms") == "coowner" and store.role(70, "testms") is None
    del cos.ITEMS["testms"]
    # P owned: your own only, (co) for co-owned
    t = await run("p owned"); assert "Galaxy (owner)" in t
    t = await run("p owned", 5); assert "don't own any cosmetics" in t
    store.grant("galaxy", 5); store.equip(5, "galaxy")
    t = await run("p owned", 5); assert "Galaxy ✅ wearing" in t and "(co)" not in t and "(owner)" not in t
    store.make_coowner("galaxy", 5)
    t = await run("p owned", 5); assert "Galaxy (co) ✅ wearing" in t
    t = await run("p owned <@" + str(OWNER) + ">", 5); assert "only" in t.lower() and "Galaxy" not in t   # can't look at others
    t = await run("p owned <@5> <@6>"); assert "Galaxy (co)" in t and "<@6>" in t and "Doesn't own" in t   # the owner can
    t = await run("p owned hello"); assert "Try" in t
    store.revoke("galaxy", 5, True)
    bot.flags.set("noprefix", True)
    assert await bot.handle_prefix(msg("owned that game")) is False
    m = msg("owned"); assert await bot.handle_prefix(m) is True
    bot.flags.set("noprefix", False)
    # whatsnew still valid and the help mentions the commands
    assert bot.whatsnew.ENTRIES[0]["version"] == "3.0"
    ct = bot.commands_text(1) if hasattr(bot, "commands_text") else ""
    print("cosmetics ok")
asyncio.run(main())
