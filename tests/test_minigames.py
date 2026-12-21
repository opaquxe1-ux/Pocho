import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile, random, json
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, chess_ai as ca, tictactoe as tt, battleship as bsl, twoplayer as tp
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
A, B, OWNER = 111, 222, bot.OWNER_ID
sent = []
fails = 0
def check(c, what):
    global fails
    if not c: fails += 1; print("FAIL:", what)
def fresh_kit(kit_cls, cls):
    return kit_cls(tempfile.mktemp(suffix=".json"), tempfile.mktemp(suffix=".json"), 1800)
bot.ttt_kit = bot.TttKit(tempfile.mktemp(suffix=".json"), tempfile.mktemp(suffix=".json"), 1800)
bot.bs_kit = bot.BsKit(tempfile.mktemp(suffix=".json"), tempfile.mktemp(suffix=".json"), 3600)
bot.MINI_KITS.update({"ttt": bot.ttt_kit, "bs": bot.bs_kit}); bot.MINI_COMMANDS.update({"ttt": bot.ttt_kit, "tictactoe": bot.ttt_kit, "bs": bot.bs_kit, "battleship": bot.bs_kit})
ttt, bs = bot.ttt_kit, bot.bs_kit
def msg(text, uid=A, cid=7):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"; m.author.display_name = f"U{uid}"
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = cid; m.delete = AsyncMock(); m.add_reaction = AsyncMock()
    async def send(*a, **kw):
        s = MagicMock(); s.id = len(sent) + 1000; s.channel.id = cid; sent.append((a, kw)); return s
    m.channel.send = AsyncMock(side_effect=send)
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
    m.author.guild_permissions = MagicMock(manage_guild=True)
    return m
async def run(text, uid=A, cid=7):
    m = msg(text, uid, cid)
    for kit in bot.MINI_KITS.values():
        if await kit.bare(m): return m
    await bot.handle_prefix(m); return m
def last(): 
    for a, kw in reversed(sent):
        if kw.get("embed"): return kw["embed"], kw
def inter(uid, m):
    i = MagicMock(); i.user.id = uid; i.channel_id = m.channel.id; i.channel = m.channel; i.guild_id = 100
    i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock(); i.response.is_done = MagicMock(return_value=False)
    s = MagicMock(); s.id = 7000 + len(sent); s.channel.id = m.channel.id; i.original_response = AsyncMock(return_value=s)
    i.response.send_modal = AsyncMock(); i.followup.send = AsyncMock(return_value=s)
    return i

async def main():
    # ===== Tic-Tac-Toe logic
    g = tt.TicTacToeGame(1, 2, 5)
    for c in (0, 3, 1, 4): g.place(g.to_move, c)
    try: g.place(1, 0); check(False, "occupied/not-your-turn refused")
    except tp.GameError: pass
    g.place(1, 2); check(g.result == "p0" and g.win_cells == (0, 1, 2), "row win")
    g2 = tt.TicTacToeGame(1, 2, 5)
    for c in (0, 1, 2, 4, 3, 5, 7, 6, 8): g2.place(g2.to_move, c)
    check(g2.result == "draw", "draw")
    back = tt.TicTacToeGame.from_dict(json.loads(json.dumps(g.to_dict()))); check(back.result == "p0" and back.cells == g.cells, "save/load")
    # ===== Tic-Tac-Toe in Discord: challenge, buttons, typed digits, bot, resign, stats, rematch
    await run("P ttt <@222>")
    check(any("challenges" in str(a) for a, kw in sent), "ttt challenge")
    view = sent[-1][1]["view"]; m = msg("x"); i = inter(B, m); await view.accept.callback(i)
    check(A in ttt.games and B in ttt.games, "both in a game")
    game = ttt.games[A]
    e, kw = last(); check("Tic-Tac-Toe" in e.title and len(kw["view"].children) == 10, "board = 9 cells + resign")
    first = game.to_move; second = game.opponent(first)
    await run("5", first); check(game.cells[4] == game.mark_of(first), "typed digit plays")
    await run("5", first); check(game.moves == [4], "out of turn ignored")
    v = last()[1]["view"]; cell_btn = [b for b in v.children if b.label == "1"][0]
    i = inter(second, m); await cell_btn.callback(i)
    check(game.cells[0] == game.mark_of(second), "button plays")
    # a non-player pressing
    v = last()[1]["view"]; i = inter(999, m); await [b for b in v.children if b.label == "9"][0].callback(i)
    check("isn't your game" in str(i.response.send_message.call_args), "stranger refused")
    # finish the game: first takes 5, 3 -> needs 7 for the diagonal 3-5-7; play it out
    seq = {first: [2, 6], second: [1, 8]}  # first: 3,7 -> with 5 makes 3-5-7
    for _ in range(2):
        for who_ in (first, second):
            if game.over: break
            if game.to_move != who_: continue
            await run(str(seq[who_].pop(0) + 1), who_)
    check(game.over and game.winner == first, f"first wins diagonal ({game.result} {game.moves})")
    e, kw = last(); check("wins" in e.description and any(b.label == "Rematch" for b in kw["view"].children), "result + rematch button")
    check(A not in ttt.games and ttt.stats.get(first)["wins"] == 1 and ttt.stats.get(second)["losses"] == 1, "stats recorded")
    rb = [b for b in kw["view"].children if b.label == "Rematch"][0]; i = inter(first, m); await rb.callback(i)
    check(first in ttt.games and ttt.games[first].first == game.second, "rematch swaps who starts")
    await run("P ttt resign", first)
    check(first not in ttt.games and second not in ttt.games, "resign ends the game")
    # bot game: hard never loses, stats don't count
    before = ttt.stats.get(A)["wins"] + ttt.stats.get(A)["losses"] + ttt.stats.get(A)["draws"]
    await run("P ttt bot hard", A); g3 = ttt.games[A]
    for _ in range(10):
        if g3.over: break
        if g3.to_move == A: await run(str(g3.free()[0] + 1), A)
    check(g3.over and g3.winner != A, "hard bot never loses")
    check(ttt.stats.get(A)["wins"] + ttt.stats.get(A)["losses"] + ttt.stats.get(A)["draws"] == before, "bot games don't count")
    r = await run("P ttt bot nonsense", A); check("Pick a level" in str(sent[-1]), "bad level")
    await run("P ttt @nobody"); 
    r = await run("P lb ttt", A); check("Tic-Tac-Toe leaderboard" in last()[0].description or "Tic-Tac-Toe leaderboard" in str(last()[0].title), "lb ttt")
    # ===== Battleship logic
    rg = random.Random(9); g = bsl.BattleshipGame(1, 2, 5, rg)
    check(sorted(len(s["cells"]) for s in g.fleets[0]) == [2, 3, 3, 4, 5], "fleet sizes")
    ship = g.fleets[1][4]["cells"]  # destroyer of player 2
    out = g.fire(1, ship[0]); check(out == ("hit", None), "hit")
    g.fire(2, 99 if 99 not in g.ship_cells(0) else 0)
    out = g.fire(1, ship[1]); check(out == ("sunk", "Destroyer"), "sunk")
    try: g.fire(1, ship[0]); check(False, "not your turn")
    except tp.GameError: pass
    check(not g.can_reshuffle(), "no reshuffle after shots")
    back = bsl.BattleshipGame.from_dict(json.loads(json.dumps(g.to_dict()))); check(back.moves == g.moves and back.fleets == g.fleets, "save/load keeps fleets and shots")
    # sinking everything wins
    g = bsl.BattleshipGame(1, 2, 5, random.Random(1)); targets = sorted(g.ship_cells(1)); filler = [c for c in range(100) if c not in g.ship_cells(0)]
    for k, t in enumerate(targets):
        g.fire(1, t)
        if not g.over: g.fire(2, filler[k])
    check(g.over and g.winner == 1 and g.reason == "all ships sunk", "win by sinking all")
    # ===== Battleship in Discord
    await run("P bs <@222>", A, cid=8); view = sent[-1][1]["view"]; m = msg("x", cid=8); i = inter(B, m); await view.accept.callback(i)
    game = bs.games[A]; e, kw = last()
    check("Battleship" in e.title and kw.get("files") and [b.label for b in kw["view"].children] == ["Fire", "My fleet", "Resign"], "board message")
    first = game.to_move; second = game.opponent(first)
    # my fleet is private (ephemeral) and can be reshuffled before the first shot
    fleet_btn = kw["view"].children[1]; i = inter(first, m); await fleet_btn.callback(i)
    check(i.response.send_message.call_args.kwargs["ephemeral"] is True and i.response.send_message.call_args.kwargs["file"].filename == "fleet.png", "fleet is ephemeral")
    fv = i.response.send_message.call_args.kwargs["view"]; old = json.dumps(game.fleets[game.index_of(first)])
    ri = inter(first, m); await fv.children[0].callback(ri)
    check(json.dumps(game.fleets[game.index_of(first)]) != old, "reshuffle changes the fleet")
    i = inter(999, m); await fleet_btn.callback(i); check("Only the players" in str(i.response.send_message.call_args), "strangers can't see a fleet")
    # typed shot
    other_cells = game.ship_cells(game.index_of(second))
    hit = sorted(other_cells)[0]; await run(bsl.cell_name(hit).lower(), first, cid=8)
    check(game.moves == [hit], "typed coordinate fires"); check(bs.games.get(A) is game, "game continues")
    await run("b4", first, cid=8); check(len(game.moves) == 1, "out of turn ignored")
    check(not game.can_reshuffle(), "reshuffle closed")
    # fire button opens the modal, modal fires
    v = last()[1]["view"]; i = inter(second, m); await v.children[0].callback(i); check(i.response.send_modal.await_count == 1, "fire opens modal")
    modal = i.response.send_modal.call_args.args[0]; modal.target._value = "zz"
    class T: value = "zz"
    modal.target = T(); mi = inter(second, m); await modal.on_submit(mi); check("A1 to J10" in str(mi.response.send_message.call_args), "bad coordinate in modal")
    T.value = "A1"; mi = inter(second, m); await modal.on_submit(mi); check(len(game.moves) == 2, "modal fires")
    # bot game and resign
    await run("P bs resign", first, cid=8); check(first not in bs.games, "resign")
    await run("P bs bot hard", A, cid=9); g4 = bs.games[A]
    for _ in range(300):
        if g4.over: break
        if g4.to_move == A:
            untried = [c for c in range(100) if c not in g4.shots_by(0 if g4.first == A else 1)]
            await run(bsl.cell_name(untried[0]), A, cid=9)
    check(g4.over, "bot game finishes")
    # busy channel / disable / owner end / games list
    await run("P ttt <@222>", A, cid=20); view = sent[-1][1]["view"]; m = msg("x", cid=20); i = inter(B, m); await view.accept.callback(i)
    await run("P bs <@222>", 333, cid=20); check("already running" in str(sent[-1]), f"one game per channel: {sent[-1]}")
    ttt.games.clear()
    await run("P disable ttt", OWNER, cid=21); await run("P ttt <@222>", A, cid=21); check("turned off" in str(sent[-1]), "disable ttt")
    await run("P enable ttt", OWNER, cid=21)
    await run("P ttt bot easy", A, cid=22); check(A in ttt.games, "ttt bot started"); 
    await run("P games", OWNER, cid=23); check("tic-tac-toe" in last()[0].description.lower(), "listed in P games")
    await run("P end 22", OWNER, cid=23); check(A not in ttt.games, "owner can end it")
    await run("P stats", A, cid=24)
    # persistence + idle forfeit
    await run("P ttt <@222>", A, cid=30); view = sent[-1][1]["view"]; m = msg("x", cid=30); i = inter(B, m); await view.accept.callback(i)
    loaded = ttt.store.load(); check(any(x.channel_id == 30 for x in loaded), "saved and reloads")
    gg = ttt.games[A]; gg.last_move_at -= 99999; check(gg.forfeit_idle(1800) and gg.over, "idle forfeit"); ttt.finish(gg)
    check("Tic-Tac-Toe" in bot.debug_text() and "Battleship" in bot.debug_text(), "debug lines")
    # help pages
    for key, needle in (("ttt", "`P ttt @user`"), ("bs", "`P bs @user`")):
        t = bot.commands_page(1, key); check(needle in t and len(bot.info_embeds(t)) == 1, f"help page {key}")
asyncio.run(main())
print("fail=", fails)
