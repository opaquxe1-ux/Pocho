import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile, random, io, json
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
from PIL import Image
import discord, bot, chess_ai as ca, chessgame as cg, fourrow as fr, tictactoe as tt, battleship as bsl, gamelog, replay as rp
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.game_log = gamelog.GameLog(tempfile.mktemp(suffix=".json"))
bot.chess_stats = cg.ChessStats(tempfile.mktemp(suffix=".json")); bot.fr_stats = cg.ChessStats(tempfile.mktemp(suffix=".json"))
bot.ttt_kit = bot.TttKit(tempfile.mktemp(suffix=".json"), tempfile.mktemp(suffix=".json"), 1800)
bot.bs_kit = bot.BsKit(tempfile.mktemp(suffix=".json"), tempfile.mktemp(suffix=".json"), 3600)
bot.MINI_KITS.update({"ttt": bot.ttt_kit, "bs": bot.bs_kit}); bot.MINI_COMMANDS.update({"ttt": bot.ttt_kit, "tictactoe": bot.ttt_kit, "bs": bot.bs_kit, "battleship": bot.bs_kit})
A, B, C, OWNER = 111, 222, 333, bot.OWNER_ID
sent = []; fails = 0
def check(c, w):
    global fails
    if not c: fails += 1; print("FAIL:", w)
def msg(text, uid=A, cid=7):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"; m.author.display_name = f"U{uid}"
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = cid; m.delete = AsyncMock(); m.add_reaction = AsyncMock()
    async def send(*a, **kw):
        s = MagicMock(); s.id = len(sent) + 1000; s.channel.id = cid; sent.append((a, kw)); return s
    m.channel.send = AsyncMock(side_effect=send)
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); m.author.guild_permissions = MagicMock(manage_guild=True)
    return m
async def run(text, uid=A, cid=7):
    m = msg(text, uid, cid); await bot.handle_prefix(m); return m
def lastkw(): return sent[-1][1]
def gif_frames(kw):
    f = kw["file"]; f.fp.seek(0); im = Image.open(io.BytesIO(f.fp.read())); return im.n_frames, im.format

async def main():
    bot.replay_last.clear()
    # ---- records are written when games end
    # chess: fool's mate between A (white) and B
    g = cg.ChessGame(A, B, 7); bot.chess_games[A] = bot.chess_games[B] = g
    for mv in ("f2f3", "e7e5", "g2g4", "d8h4"): g.board.push_uci(mv); g.moves.append(mv)
    g.result, g.reason = "black", "checkmate"; bot.chess_finish(g)
    # 4row: A red wins with four in column 1
    fg = fr.FourRowGame(A, B, 7); bot.fr_games[A] = bot.fr_games[B] = fg
    for col in (0, 1, 0, 1, 0, 1, 0): fg.drop(fg.to_move, col)
    bot.fr_finish(fg)
    # ttt: A wins; vs bot game recorded too
    bot.ttt_kit.games.clear(); e, tg = bot.ttt_kit.new(A, B, 7)
    first, second = tg.first, tg.second
    for cell in (0, 3, 1, 4, 2): tg.place(tg.to_move, cell)
    bot.ttt_kit.finish(tg)
    # bs: whole game
    bg = bsl.BattleshipGame(A, B, 7, random.Random(5)); bot.bs_kit.games[A] = bot.bs_kit.games[B] = bg
    rr = random.Random(1)
    while not bg.over: bg.fire(bg.to_move, bsl.choose_target(bg, "hard", rr))
    bot.bs_kit.finish(bg)
    kinds = [r["kind"] for r in bot.game_log.data["games"]]; check(kinds == ["chess", "4row", "ttt", "bs"], kinds)
    check(bot.game_log.get(1)["result"] == "p1" and bot.game_log.get(2)["result"] == "p0", "results normalised")
    # ---- history lists
    for word, kind, label in (("chess", "chess", "Chess history"), ("4row", "4row", "4 in a Row history"), ("ttt", "ttt", "Tic-Tac-Toe history"), ("bs", "bs", "Battleship history")):
        await run(f"P {word} history", A); e = lastkw()["embed"]
        check(label in (e.title or "") and "`#" in e.description and "vs <@222>" in e.description, f"{word} history: {e.description!r}")
    await run("P chess history", B); check("Lost" in lastkw()["embed"].description or "Won" in lastkw()["embed"].description, "history for the other player")
    await run("P chess history <@222>", A); check("<@222>'s" in lastkw()["embed"].description, "history of another player")
    await run("P chess history", C); check("no finished Chess games" in lastkw()["embed"].description, "empty history")
    # ---- replays: every game gives a real GIF
    for word in ("chess", "4row", "ttt", "bs"):
        bot.replay_last.clear(); await run(f"P {word} replay", A, cid=40); kw = lastkw()
        n, fmt = gif_frames(kw); check(fmt == "GIF" and n >= 3, f"{word} replay gif {fmt} {n}")
        check("replay" in kw["embed"].title.lower(), f"{word} replay title")
    n, _ = gif_frames(lastkw())
    check(n == len(bot.game_log.get(4)["moves"]) + 1, f"bs replay has one frame per shot + start ({n})")
    bot.replay_last.clear(); await run("P chess replay 1", A); n, _ = gif_frames(lastkw()); check(n == 5, f"chess replay frames {n}")
    bot.replay_last.clear(); await run("P 4row replay #2", B); n, _ = gif_frames(lastkw()); check(n == 8, f"4row replay frames {n}")
    # ---- rules: only players, right game, cooldown, bad input
    bot.replay_last.clear(); await run("P chess replay 1", C); check("only replay games you played" in str(sent[-1]), "strangers can't replay")
    await run("P chess replay 1", OWNER); check(lastkw().get("file") is not None, "owner can replay any game")
    bot.replay_last.clear(); await run("P chess replay 2", A); check("don't have a Chess game" in str(sent[-1]), "wrong kind of game")
    await run("P chess replay 999", A); check("don't have" in str(sent[-1]), "unknown number")
    await run("P chess replay abc", A); check("replay <number>" in str(sent[-1]), "bad number")
    await run("P chess replay 1", A); await run("P chess replay 1", A); check("Try again in" in str(sent[-1]), "cooldown")
    await run("P ttt replay", C); check("no finished" in str(sent[-1]), "no games to replay")
    # ---- long games stay small
    long_rec = {"kind": "ttt", "players": [A, B], "result": "draw", "reason": "", "moves": [0, 1, 2, 4, 3, 5, 7, 6, 8], "extra": {}}
    check(len(rp._steps(500)) <= rp.MAX_FRAMES + 1 and rp._steps(500)[-1] == 500, "frame cap keeps the last move")
    # ---- log keeps only the newest and survives a restart
    for i in range(700): bot.game_log.add("ttt", [A, B], "draw", "", [0])
    check(len(bot.game_log.data["games"]) == gamelog.KEEP, "capped")
    again = gamelog.GameLog(bot.game_log.path); check(again.data["next"] == bot.game_log.data["next"] and len(again.data["games"]) == gamelog.KEEP, "saved")
    # ---- help text
    for key in ("chess", "4row", "ttt", "bs"): check("history" in bot.commands_page(1, key) and "replay" in bot.commands_page(1, key), f"help {key}")
asyncio.run(main())
print("fail=", fails)
