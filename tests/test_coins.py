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
c = new(); total = sum(c.pay_bot_game(1, "chess", "expert", "win", NOW) for _ in range(12)); check(total == 1000 and c.info(1, NOW) == {"coins": 1000, "earned": 1000, "games": 1000, "chat": 0, "sent": 0} and c.pay_bot_game(1, "chess", "easy", "win", NOW + 86400) == 10, "daily limit")
check(cn.Coins(c.path).balance(1) == 1010, "saved"); check(c.change(1, -5000) == 0 and c.change(1, 70) == 70 and c.info(1, NOW + 86400)["earned"] == 1010, "owner changes don't count as earned")
check(c.board() == [(1, 70)] and c.balance(999) == 0 and "999" not in c.data, "board and strangers")
# chatting
c = new(); got = [c.chat(1, f"hello number {i}", NOW + i * 10) for i in range(2000)]; hits = [g for g in got if g]; when = [i for i, g in enumerate(got) if g]
check(50 < sum(hits) <= 200 and all(1 <= h <= 15 for h in hits) and min(b - a for a, b in zip(when, when[1:])) >= 90, f"chat: amounts, wait {sum(hits)}")
wait, cn.CHAT_WAIT = cn.CHAT_WAIT, 60; c = new(); check(sum(c.chat(1, f"hello number {i}", NOW + i * 10) for i in range(2000)) == 200, "chat: limit"); cn.CHAT_WAIT = wait
c = new(); check(sum(c.chat(1, "same text", NOW + i * 200) for i in range(60)) <= 15 and not any(c.chat(2, "ok", NOW + i * 200) for i in range(60)), "repeats and tiny messages")

# paying each other
c = new(); c.change(1, 5000); check(c.pay(1, 2, 300, now=NOW) and (c.balance(1), c.balance(2)) == (4700, 300) and c.info(2, NOW)["earned"] == 0, "pay")
check(not c.pay(1, 1, 5, now=NOW) and not c.pay(1, 2, 0, now=NOW) and not c.pay(1, 2, -50, now=NOW) and not c.pay(2, 1, 301, now=NOW) and not c.pay(77, 1, 1, now=NOW), "self, zero, negative, too poor")
check(c.pay(1, 2, 1700, now=NOW) and c.pay_problem(1, 1, now=NOW) == "limit" and not c.pay(1, 2, 1, now=NOW) and c.pay(1, 2, 1, False, now=NOW) and c.pay(1, 2, 1, now=NOW + 86400), "2000 a day, owner exempt, resets")
c.data["9"] = {"coins": 50, "earned": 50, "day": cn.today(NOW), "games": 50, "chat": 0, "met": {}}; check(c.pay(9, 1, 20, now=NOW), "wallets from the last version")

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
    def m(text, uid=A, gid=5): return NS(content=text, author=NS(id=uid, bot=False), guild=NS(id=gid), add_reaction=AsyncMock(), channel=NS(id=4242, send=AsyncMock()))
    x = m("hello there"); await bot.coin_chat(x); check(bot.coins.balance(A) == 9 and not x.add_reaction.called and "received" in x.channel.send.await_args.kwargs["embed"].description and "9 coins" in x.channel.send.await_args.kwargs["embed"].description, "official server pays, with a message"); x = m("hello again"); await bot.coin_chat(x); check(bot.coins.balance(A) == 9 and not x.channel.send.called, "wait"); bot.mafia_tables[4242] = NS(game=None); x = m("hello there", B); await bot.coin_chat(x); check(not x.channel.send.called and bot.coins.balance(B) == 0, "quiet while a game runs"); del bot.mafia_tables[4242]
    await bot.coin_chat(m("hello there", B, 6)); await bot.coin_chat(m("P stats please", C)); check(bot.coins.balance(B) == 0 and bot.coins.balance(C) == 0, "other servers and commands don't"); bot.blocklist.blacklist(D); await bot.coin_chat(m("hello there", D)); check(bot.coins.balance(D) == 0, "banned people don't"); bot.SUPPORT_GUILD_ID = 0

# ---- commands
def msg(text, uid=A):
    return NS(content=text, author=NS(id=uid, display_name="x", name="x", mention=f"<@{uid}>", bot=False, roles=[]), guild=NS(id=555, get_member=lambda i: None), channel=NS(id=9, send=AsyncMock()), delete=AsyncMock(), reply=AsyncMock(), attachments=[])
async def run(text, uid=A):
    x = msg(text, uid); await bot.handle_prefix(x); e = x.channel.send.call_args.kwargs["embed"]; return f"{e.title} {e.description}"
async def commands():
    reset(); O = bot.OWNER_ID
    check("0 coins**" in await run("p coins") and str(A) not in bot.coins.data, "empty wallet"); check("loser" in await run(f"p coins add <@{A}> 500") and bot.coins.balance(A) == 0, "only the owner adds")
    check("500" in await run(f"p coins add <@{A}> 500", O) and "500" in await run("p bal") and "500" in await run(f"p coins <@{A}>", B) and "300" in await run(f"p coins take <@{A}> 200", O), "add, balance, take")
    for bad in ("p coins add x 5", f"p coins add <@{A}> -5", f"p coins add <@{A}> lots"): check("❌" in await run(bad, O), bad)
    check("300 coins" in await run("p coins top") and "expert 100" in await run("p coins help") and "❌" in await run("p coins banana"), "top, help, nonsense")
    t = await run(f"p coins add <@{B}> 1", O); check("got 🪙 **1 coin**." in t and "→" not in t, "one coin"); t = await run(f"p coins take <@{B}> 50", O); check("lost 🪙 **1 coin**." in t and "**0** left" in t, "takes what's there"); check("no coins to take" in await run(f"p coins take <@{B}> 5", O), "nothing to take")
    check("300" in await run("p coins myid"), "myid")
    i = NS(user=NS(id=A), response=NS(send_message=AsyncMock())); await bot.coins_slash.callback(i, None, None); check("300" in i.response.send_message.call_args.kwargs["embed"].description, "slash"); await bot.coins_slash.callback(i, "top", None); check("Richest" in i.response.send_message.call_args.kwargs["embed"].title, "slash top")
    check(bot.profile_card_data(1, A, "x")["coins"] == 300, "on the profile")
async def paying():
    reset(); O = bot.OWNER_ID; bot.coins.change(A, 3000)
    async def who_(g, uid, user=None): return None if uid == 404000000000000000 else NS(id=uid, bot=uid == 505000000000000000)
    bot.profile_user = who_
    x = msg(f"p pay <@{B}> 100"); await bot.handle_prefix(x); k = x.channel.send.call_args.kwargs; check(bot.coins.balance(B) == 100 and k["content"] == f"<@{B}>" and "sent" in k["embed"].description, "pay and ping")
    for bad, why in ((f"p pay <@{A}> 5", "yourself"), (f"p pay <@{B}> 99999", "only have"), (f"p pay <@{B}> -5", "Use `"), (f"p pay <@{B}>", "Use `"), ("p pay", "Use `"), (f"p pay <@{B}> 1.5", "Use `"), ("p pay <@404000000000000000> 5", "can't find"), ("p pay <@505000000000000000> 5", "Bots"), (f"p pay <@{B}> 2500", "a day")):
        check(why in await run(bad) and bot.coins.balance(A) == 2900, f"{bad}: {why}")
    bot.blocklist.blacklist(B + 9); check("banned" in await run(f"p pay <@{B + 9}> 5"), "banned people")
    x = msg(f"p coins pay <@{B}> 500"); await bot.handle_prefix(x); v = x.channel.send.call_args.kwargs["view"]; check(bot.coins.balance(B) == 100 and v.message is not None, "big payments ask")
    def inter(uid): return NS(user=NS(id=uid), guild_id=5, response=NS(send_message=AsyncMock(), edit_message=AsyncMock()))
    check(not await v.interaction_check(inter(B)) and await v.interaction_check(inter(A)), "only the payer"); i = inter(A); await v.send.callback(i); await v.send.callback(inter(A)); check(bot.coins.balance(B) == 600 and bot.coins.balance(A) == 2400 and "sent" in i.response.edit_message.call_args.kwargs["embed"].description, "sent once, even with a double tap")
    x = msg(f"p pay <@{B}> 1,000"); await bot.handle_prefix(x); v = x.channel.send.call_args.kwargs["view"]; bot.coins.change(A, -2000); i = inter(A); await v.send.callback(i); check(bot.coins.balance(B) == 600 and "only have" in i.response.edit_message.call_args.kwargs["embed"].description, "spent meanwhile")
    x = msg(f"p pay <@{B}> 500", O); bot.coins.change(O, 9000); await bot.handle_prefix(x); v = x.channel.send.call_args.kwargs["view"]; await v.cancel.callback(inter(O)); check(bot.coins.balance(O) == 9000, "cancel")
    x = msg(f"p pay <@{B}> 9000", O); await bot.handle_prefix(x); await x.channel.send.call_args.kwargs["view"].send.callback(inter(O)); check(bot.coins.balance(B) == 9600, "owner has no limit")
    i = NS(user=NS(id=A), guild=None, response=NS(defer=AsyncMock()), followup=NS(send=AsyncMock())); await bot.pay_slash.callback(i, NS(id=B), 50); check(bot.coins.balance(B) == 9650, "slash")
    p = bot.owner_help_page("coins"); check("coins add @user" in p and "profile clear" in p and "profile clear" not in bot.owner_help_page("bot") and "`P pay @user 100`" in bot.commands_page(A, "coins"), "help pages")
async def no_embeds():
    reset(); x = msg("p coins"); x.guild.me = NS(id=1); x.channel.permissions_for = lambda me: NS(embed_links=False)
    await bot.handle_prefix(x); c = x.channel.send.call_args; check(c.args and "Embed Links" in c.args[0] and "embed" not in c.kwargs, "says why it can't answer")
    x = msg("p coins"); x.guild.me = NS(id=1); x.channel.permissions_for = lambda me: NS(embed_links=True); await bot.handle_prefix(x); check("embed" in x.channel.send.call_args.kwargs, "normal answer")
async def main(): await no_embeds(); await games(); await commands(); await paying()
asyncio.run(main())
bot.flags.set("noprefix", True)
for text, ok in (("coins", 1), ("coins top", 1), ("coins are cool", 0), (f"coins <@{A}>", 1), (f"coins add <@{A}> 5", 1), ("balance", 1), ("pay attention", 0), (f"pay <@{A}> 50", 1), (f"coins pay <@{A}> 50", 1), ("pay me 50", 0), ("coins top is nice", 0)): check((bot.match_noprefix(msg(text, bot.OWNER_ID)) is not None) == bool(ok), f"no-prefix {text}")
bot.flags.set("noprefix", False)
# ---- the picture
card = {"name": "Till", "title": "Gold", "badges": [], "stats": []}
a = pc.render({**card, "coins": 12450}, {"background": "neon"}); check(a != pc.render(card, {"background": "neon"}) and Image.open(io.BytesIO(a)).size == (1024, 576), "coin bar"); open("/tmp/prof_coin.png", "wb").write(a)
print("fails=", fails)
sys.exit(1 if fails else 0)
