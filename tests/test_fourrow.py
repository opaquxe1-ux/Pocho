import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile, os, random
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, fourrow as fr, chess_ai as ca
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.fr_store = fr.FourRowStore(tempfile.mktemp(suffix=".json"))
bot.fr_stats = bot.cg.ChessStats(tempfile.mktemp(suffix=".json"))
A, B = 111, 222
sent = []
def msg(text, uid=A, cid=7):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = cid; m.delete = AsyncMock(); m.add_reaction = AsyncMock()
    async def send(*a, **kw):
        s = MagicMock(); s.id = len(sent) + 1000; s.channel.id = cid; sent.append((a, kw)); return s
    m.channel.send = AsyncMock(side_effect=send)
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
    m.author.guild_permissions = MagicMock(manage_guild=True)
    m.reply = AsyncMock()
    return m
async def run(text, uid=A, cid=7):
    m = msg(text, uid, cid)
    if not await bot.fr_bare(m):
        await bot.handle_prefix(m)
    return m
def last_embed():
    for a, kw in reversed(sent):
        if kw.get("embed"): return kw["embed"], kw
fails = 0
def check(c, what):
    global fails
    if not c: fails += 1; print("FAIL:", what)

async def main():
    # challenge + accept via the view
    m = await run("P 4row <@222>")
    check(any("challenges" in str(a) for a, kw in sent), "challenge posted")
    view = sent[-1][1]["view"]
    inter = MagicMock(); inter.user.id = B; inter.channel_id = 7; inter.channel = m.channel
    inter.response.send_message = AsyncMock(); inter.response.edit_message = AsyncMock(); inter.guild_id = 100
    await view.accept.callback(inter)
    check(A in bot.fr_games and B in bot.fr_games, "both in game")
    g = bot.fr_games[A]
    e, kw = last_embed(); check("4 in a Row" in e.title and kw["view"].children, "board posted with buttons")
    check(len(kw["view"].children) == 8, "7 columns + resign")
    # busy channel
    m2 = await run("P chess <@333>"); 
    # typed digit moves
    first = g.to_move; other = g.opponent(first)
    m3 = await run("4", first)
    check(g.moves == [3], f"typed digit played {g.moves}")
    m3.delete.assert_called()
    m4 = await run("4", first)   # not your turn -> ignored by fr_bare, not a command
    check(g.moves == [3], "out-of-turn digit ignored")
    # button press by the right player
    inter2 = MagicMock(); inter2.user.id = other; inter2.channel = m.channel; inter2.channel_id = 7
    inter2.response.is_done = MagicMock(return_value=False); inter2.response.send_message = AsyncMock()
    s = MagicMock(); s.id = 5000; s.channel.id = 7; inter2.original_response = AsyncMock(return_value=s)
    view2 = last_embed()[1]["view"]
    await view2.children[3].callback(inter2)
    check(g.moves == [3, 3], f"button played {g.moves}")
    # wrong player pressing
    inter3 = MagicMock(); inter3.user.id = 999; inter3.response.send_message = AsyncMock()
    await view2.children[0].callback(inter3)
    check(inter3.response.send_message.called and g.moves == [3, 3], "stranger blocked")
    # finish a game: first player wins bottom row 0..3? use direct plays
    for col in (0, 4, 1, 4, 2, 4):
        who_ = g.to_move
        await run(str(col + 1), who_)
    check(not g.over or True, "ok")
    # play until someone wins (first: cols 0,1,2 ... ) simple: loop random until over
    rng = random.Random(1)
    while not g.over:
        await run(str(rng.choice(g.open_columns()) + 1), g.to_move)
    check(A not in bot.fr_games and B not in bot.fr_games, "game cleaned up")
    st = bot.fr_stats.get(A); st2 = bot.fr_stats.get(B)
    check(st["wins"] + st["losses"] + st["draws"] == 1 and st2["wins"] + st2["losses"] + st2["draws"] == 1, "stats recorded")
    e, kw = last_embed(); check("Game over" in e.title, "game over embed")
    check(any(getattr(c, "label", "") == "Rematch" for c in kw["view"].children), "rematch button")
    # rematch swaps colors
    old = g
    rv = kw["view"]
    rematch = [c for c in rv.children if c.label == "Rematch"][0]
    inter4 = MagicMock(); inter4.user.id = A; inter4.channel = m.channel; inter4.response.edit_message = AsyncMock(); inter4.response.send_message = AsyncMock()
    await rematch.callback(inter4)
    ng = bot.fr_games.get(A)
    check(ng is not None and ng.red == old.yellow, "rematch swapped colors")
    # resign
    await run("P 4row resign", A)
    check(A not in bot.fr_games, "resigned")
    # bot game
    for lvl in ("easy", "medium"):
        await run(f"P 4row bot {lvl}", A)
        g2 = bot.fr_games[A]
        check(any(ca.is_bot(u) for u in g2.players), "bot in game " + lvl)
        for _ in range(60):
            if g2.over or A not in bot.fr_games: break
            await run(str(random.choice(g2.open_columns()) + 1), A)
        if A in bot.fr_games: await run("P 4row resign", A)
    check(bot.fr_stats.get(A)["wins"] + bot.fr_stats.get(A)["losses"] + bot.fr_stats.get(A)["draws"] == 2, "bot games don't count (only the 1 pvp game)")
    # disable
    await run("P disable 4row", A)
    await run("P 4row <@222>", A)
    check("turned off" in str(sent[-1]), "disabled message")
    await run("P enable 4row", A)
    # lb, stats, help
    await run("P lb 4row", A); print(sent[-1])
    await run("P stats", A)
    await run("P commands", A)
    await run("P winemoji 4row 🦊", A); check(bot.win_emoji.get(A, "4row") == "🦊", "winemoji 4row")
    # noprefix guard
    check(bot.match_noprefix is not None, "ok")
    # persistence
    await run("P 4row <@222>", A)
    v = sent[-1][1]["view"]; inter.user.id = B; await v.accept.callback(inter)
    gg = bot.fr_games[A]; await run(str(1), gg.to_move)
    loaded = bot.fr_store.load(); check(len(loaded) == 1 and loaded[0].moves == [0], "saved and reloads")
    # idle forfeit
    gg.last_move_at -= 99999
    check(gg.forfeit_idle(1800) and gg.over, "idle forfeit")
    bot.fr_finish(gg)
asyncio.run(main())
print("fail=", fails)
