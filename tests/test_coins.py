import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, random, sys, tempfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
sys.path.insert(0, _ROOT)
import bot, coins as cn, chess_ai as ca, fourrow as fr, profilecard as pc, minesweeper as ms
from PIL import Image
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True; bot.COIN_DELAY = 0
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)
def new(seed=1): return cn.Coins(tempfile.mktemp(suffix=".json"), random.Random(seed))
NOW = 1_800_000_000

# ---- amounts and limits
c = new()
check([c.pay_bot_game(1, "chess", lv, "win", NOW) for lv in ("easy", "medium", "hard", "expert")] == [10, 25, 50, 100], "bot wins")
check([c.pay_bot_game(2, "chess", lv, "loss", NOW) for lv in ("easy", "medium", "hard", "expert")] == [2, 5, 10, 20] and c.pay_bot_game(2, "chess", "hard", "draw", NOW) == 25, "losses are 20%, draws 50%")
check(c.pay_bot_game(2, "ttt", "expert", "draw", NOW) == 5 and c.pay_bot_game(2, "ttt", "expert", "win", NOW) == 25, "tic-tac-toe")
check(c.pay_players("chess", {3: "win", 4: "loss"}, now=NOW) == {3: 60, 4: 12} and c.pay_players("4row", {5: "draw", 6: "draw"}, now=NOW) == {5: 30, 6: 30}, "players")
c = new(); got = [c.pay_players("chess", {3: "win", 4: "loss"}, now=NOW)[3] for _ in range(7)]; check(got == [60] * 5 + [15] * 2 and c.pay_players("chess", {3: "win", 9: "loss"}, now=NOW)[3] == 60, f"same person {got}")
check(c.pay_players("chess", {3: "win", 4: "loss"}, now=NOW + 86400)[3] == 60, "fresh next day")
c = new(); total = sum(c.pay_bot_game(1, "chess", "expert", "win", NOW) for _ in range(12)); check(total == 1000 and c.info(1, NOW) == {"coins": 1000, "earned": 1000, "games": 1000, "chat": 0} and c.pay_bot_game(1, "chess", "easy", "win", NOW + 86400) == 10, "daily limit")
check(cn.Coins(c.path).balance(1) == 1010, "saved"); check(c.change(1, -5000) == 0 and c.change(1, 70) == 70 and c.info(1, NOW + 86400)["earned"] == 1010, "owner changes don't count as earned")
check(c.board() == [(1, 70)] and c.balance(999) == 0 and "999" not in c.data, "board and strangers")
# chatting
c = new(); got = [c.chat(1, f"hello number {i}", NOW + i * 10) for i in range(2000)]; hits = [g for g in got if g]; when = [i for i, g in enumerate(got) if g]
check(sum(hits) == 200 and all(1 <= h <= 15 for h in hits) and min(b - a for a, b in zip(when, when[1:])) >= 12, f"chat: limit, amounts, wait {sum(hits)}")
c = new(); check(sum(c.chat(1, "same text", NOW + i * 200) for i in range(60)) <= 15 and not any(c.chat(2, "ok", NOW + i * 200) for i in range(60)), "repeats and tiny messages")

# ---- through the games
sent = []
class Chan:
    def __init__(self, cid): self.id = cid
    async def send(self, *a, **k): sent.append((self.id, k["embed"].description))
bot.bot_client = NS(user=NS(id=1), get_partial_messageable=Chan, get_user=lambda u: None)
A, B = 10 ** 17 + 1, 10 ** 17 + 2
def reset(): bot.coins = new(); sent.clear()
def board(kind, result, moves, reason="checkmate", a=A, b=B, **kw): return NS(moves=[0] * moves, reason=reason, channel_id=7, result=result, **kw), [a, b]
async def pay(kind, result, moves, *a, **kw):
    reset(); g, players = board(kind, result, moves, *a, **kw); bot.coin_board_game(kind, g, players, result); await asyncio.sleep(0.01)
    return bot.coins.balance(players[0]), bot.coins.balance(players[1])
async def games():
    check(await pay("chess", "p0", 40) == (60, 12) and sent == [(7, f"🪙 <@{A}> +60 · <@{B}> +12")], f"announced {sent}")
    check(await pay("chess", "p1", 6) == (0, 0) and not sent, "too short"); check(await pay("chess", "p0", 40, "resignation") == (60, 12), "resigning a real game")
    check(await pay("chess", "p0", 40, "running out of time") == (60, 0) and await pay("chess", "p0", 40, "running out of time", timed=True) == (60, 12), "walking out; a timed loss is a real loss")
    check(await pay("chess", "p1", 40, "checkmate", A, -4) == (20, 0) and await pay("chess", "p0", 40, "checkmate", A, -4) == (100, 0), "expert bot")
    check(await pay("chess", "p1", 40, "resignation", A, -4) == (0, 0) and await pay("4row", "p1", 9, "running out of time", -1, A) == (0, 10), "giving up against the bot")
    check(str(-4) not in bot.coins.data and "-1" not in bot.coins.data, "the bot has no wallet")
    # the real finish functions call it once
    reset()
    f = fr.FourRowGame(A, -2, 7); f.moves = [0] * 9; f.result = "red"; f.reason = "four in a row"; bot.fr_finish(f); check(bot.coins.balance(A) == 25, "4 in a row finish")
    # minesweeper
    reset(); b = ms.Board("hard"); b.revealed = {(0, i) for i in range(5)}; mg = NS(uid=A, channel_id=7, board=b)
    bot.coin_mines(mg, False); check(bot.coins.balance(A) == 0, "early mine"); b.revealed = {(r, k) for r in range(10) for k in range(16)}; bot.coin_mines(mg, False); check(bot.coins.balance(A) == 10, "late mine"); bot.coin_mines(mg, True); check(bot.coins.balance(A) == 60, "hard board")
    reset(); bot.coin_race(A, B, 7, False, 30); check((bot.coins.balance(A), bot.coins.balance(B)) == (60, 12), "race"); reset(); bot.coin_race(A, B, 7, True, 30); check((bot.coins.balance(A), bot.coins.balance(B)) == (60, 0), "race quit"); reset(); bot.coin_race(A, B, 7, False, 5); check(not bot.coins.data, "race too short")
    # pocho
    def ses(winner, inside, start, turns=30, solo=None): return NS(game=NS(winner=winner, players=inside), turn_no=turns, solo_bot=solo, start_players=start)
    bot_slots = bot.all_slots; bot.all_slots = lambda s: [(NS(channel=NS(id=7)), None), (NS(channel=NS(id=8)), None)]
    C, D = B + 1, B + 2
    await asyncio.sleep(0.01); reset(); bot.coin_pocho(ses(A, [A, B], [A, B, C])); await asyncio.sleep(0.01); check([bot.coins.balance(u) for u in (A, B, C)] == [60, 12, 0] and [x[0] for x in sent] == [7, 8], "pocho: leaver gets nothing, told in both channels")
    reset(); bot.coin_pocho(ses(A, [A, B], [A, B], 3)); check(not bot.coins.data, "pocho too short"); reset(); bot.coin_pocho(ses(A, [A, 1], [A, 1], 0, 1)); check(bot.coins.balance(A) == 25 and "1" not in bot.coins.data, "pocho bot"); reset(); bot.coin_pocho(ses(1, [A, 1], [A, 1], 0, 1)); check(bot.coins.balance(A) == 5, "lost to the pocho bot")
    reset(); bot.coin_pocho(ses(1, [1], [A, 1], 0, 1)); check(not bot.coins.data, "left the bot game"); bot.all_slots = bot_slots
    # mafia
    reset(); g = NS(players=[A, B, C, D], left=[D], winners=lambda s: [A, B]); bot.coin_mafia(NS(game=g, channel_id=7), "town"); check([bot.coins.balance(u) for u in (A, B, C, D)] == [60, 60, 12, 0], "mafia")
    def boom(): raise ValueError("x")
    bot.coins_safely("test", boom); check(True, "errors never reach the game")
    # chatting
    reset(); bot.SUPPORT_GUILD_ID = 5; bot.coins.rng = NS(random=lambda: 0.0, randint=lambda a, b: 9)
    def m(text, uid=A, gid=5): return NS(content=text, author=NS(id=uid, bot=False), guild=NS(id=gid), add_reaction=AsyncMock())
    x = m("hello there"); await bot.coin_chat(x); check(bot.coins.balance(A) == 9 and x.add_reaction.await_args.args == ("🪙",), "official server pays"); x = m("hello again"); await bot.coin_chat(x); check(bot.coins.balance(A) == 9 and not x.add_reaction.called, "wait")
    await bot.coin_chat(m("hello there", B, 6)); await bot.coin_chat(m("P stats please", C)); check(bot.coins.balance(B) == 0 and bot.coins.balance(C) == 0, "other servers and commands don't"); bot.blocklist.blacklist(D); await bot.coin_chat(m("hello there", D)); check(bot.coins.balance(D) == 0, "banned people don't"); bot.SUPPORT_GUILD_ID = 0

# ---- commands
def msg(text, uid=A):
    return NS(content=text, author=NS(id=uid, display_name="x", name="x", mention=f"<@{uid}>", bot=False, roles=[]), guild=NS(id=555, get_member=lambda i: None), channel=NS(id=9, send=AsyncMock()), delete=AsyncMock(), reply=AsyncMock(), attachments=[])
async def run(text, uid=A):
    x = msg(text, uid); await bot.handle_prefix(x); e = x.channel.send.call_args.kwargs["embed"]; return f"{e.title} {e.description}"
async def commands():
    reset(); O = bot.OWNER_ID
    check("0** coins" in await run("p coins") and str(A) not in bot.coins.data, "empty wallet"); check("loser" in await run(f"p coins add <@{A}> 500") and bot.coins.balance(A) == 0, "only the owner adds")
    check("500" in await run(f"p coins add <@{A}> 500", O) and "500" in await run("p bal") and "500" in await run(f"p coins <@{A}>", B) and "300" in await run(f"p coins take <@{A}> 200", O), "add, balance, take")
    for bad in ("p coins add x 5", f"p coins add <@{A}> -5", f"p coins add <@{A}> lots"): check("❌" in await run(bad, O), bad)
    check(f"<@{A}>: 300" in await run("p coins top") and "expert 100" in await run("p coins help") and "❌" in await run("p coins banana"), "top, help, nonsense")
    check("300" in await run("p coins myid"), "myid")
    i = NS(user=NS(id=A), response=NS(send_message=AsyncMock())); await bot.coins_slash.callback(i, None, None); check("300" in i.response.send_message.call_args.kwargs["embed"].description, "slash"); await bot.coins_slash.callback(i, "top", None); check("Richest" in i.response.send_message.call_args.kwargs["embed"].title, "slash top")
    check(bot.profile_card_data(1, A, "x")["coins"] == 300, "on the profile")
async def main(): await games(); await commands()
asyncio.run(main())
bot.flags.set("noprefix", True)
for text, ok in (("coins", 1), ("coins top", 1), ("coins are cool", 0), (f"coins <@{A}>", 1), (f"coins add <@{A}> 5", 1), ("balance", 1), ("coins top is nice", 0)): check((bot.match_noprefix(msg(text, bot.OWNER_ID)) is not None) == bool(ok), f"no-prefix {text}")
bot.flags.set("noprefix", False)
# ---- the picture
card = {"name": "Till", "title": "Gold", "badges": [], "stats": []}
a = pc.render({**card, "coins": 12450}, {"background": "neon"}); check(a != pc.render(card, {"background": "neon"}) and Image.open(io.BytesIO(a)).size == (1024, 576), "coin bar"); open("/tmp/prof_coin.png", "wb").write(a)
print("fails=", fails)
sys.exit(1 if fails else 0)
