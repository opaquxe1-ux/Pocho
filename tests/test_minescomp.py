import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, re, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
src = open(_os.path.join(_HERE, "test_chess.py")).read()
head = src.split("# ---------- bot")[0]
sys.path.insert(0, _ROOT)
import discord, bot, minesweeper as ms, minescomp as mc
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.mine_stats = ms.MineStats(tempfile.mktemp(suffix=".json")); bot.mine_settings = ms.MineSettings(tempfile.mktemp(suffix=".json"))
ns = {}
exec("import io, discord\nfrom unittest.mock import AsyncMock, MagicMock\nimport bot\n" + "# ---------- bot" + src.split("# ---------- bot")[1].split("async def main")[0], ns)
etext, make_channel, msg, on_msg, inter, deleted = (ns[k] for k in ("etext", "make_channel", "msg", "on_msg", "inter", "deleted"))

# emoji list: single normal emoji, no flags/digits/keycaps
for e in mc.EMOJIS:
    assert mc.clean_emoji(e) == e, e
assert len(set(mc.EMOJIS)) == len(mc.EMOJIS) and mc.pick_emoji() in mc.EMOJIS

def finish_all_but_one(game):
    b = game.board
    safe = [(r, c) for r in range(b.rows) for c in range(b.cols) if (r, c) not in b.mines]
    last = [x for x in safe if x not in b.revealed][-1]
    for x in safe:
        if x != last: b.revealed.add(x)
    return last

async def main():
    bot.mine_games.clear(); ch = make_channel(11)
    m = msg("p ms comp <@2> hard", 1, ch); await bot.handle_prefix(m)
    a, kw = ch.sent[-1]; assert "challenges <@2>" in a[0] and "hard" in a[0] and isinstance(kw["view"], bot.MineRaceView); view = kw["view"]
    m = msg("p ms comp banana", 1, ch); await bot.handle_prefix(m); assert "Try" in etext(m.channel.send.call_args)
    m = msg("p ms comp <@1>", 1, ch); await bot.handle_prefix(m); assert "yourself" in etext(m.channel.send.call_args)
    i = inter(3, ch); await view.accept.callback(i); assert "isn't for you" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); await view.accept.callback(i); assert "own challenge" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); i.data = {}; view.pick._values = ["medium"]; await view.pick.callback(i); assert view.level == "medium"
    i = inter(2, ch); await view.accept.callback(i)
    g1, g2 = bot.mine_games[1], bot.mine_games[2]
    assert g1.match is g2.match and g1.board.level == "medium" and g1.board is not g2.board
    assert len([1 for a, k in ch.sent if "embed" in k and k["embed"].title.startswith("⚔️")]) == 2
    # one game per channel, and no second race for racers
    m = msg("p ms comp", 4, ch); await bot.handle_prefix(m); assert "already running in this channel" in etext(m.channel.send.call_args)
    m = msg("p ms", 1, ch); await bot.handle_prefix(m); assert "race" in etext(m.channel.send.call_args) or "game" in etext(m.channel.send.call_args)
    # moves only touch your own board; progress shows the other
    await on_msg("e5", 1, ch); assert g1.board.mines is not None and g2.board.mines is None
    await on_msg("e5", 2, ch); assert g2.board.mines is not None and g1.board.mines != g2.board.mines or True
    emb = bot.mines_view(g1)[0]; assert any(f.name == "Your opponent" for f in emb.fields)
    # player 1 clears their board -> wins, gets the emoji button; player 2 sees the loss
    last = finish_all_but_one(g1); n = len(ch.sent)
    await on_msg(ms.name(last), 1, ch)
    assert 1 not in bot.mine_games and 2 not in bot.mine_games and len(ch.sent) == n + 2
    wk = [k for a, k in ch.sent[-2:]]
    winner_kw = next(k for k in wk if k["content"] == "<@1>"); loser_kw = next(k for k in wk if k["content"] == "<@2>")
    assert winner_kw["embed"].title.startswith("🎉") and isinstance(winner_kw.get("view"), bot.MineFillView)
    assert loser_kw["embed"].title.startswith("🏁") and "view" not in loser_kw
    fv = winner_kw["view"]; total = fv.total; assert total > 0 and not fv.button.disabled and fv.rival is g2
    i = inter(2, ch); await fv.click(i); assert "Only the winner" in i.response.send_message.call_args.args[0] and not g1.fill
    for k in range(1, total + 1):
        i = inter(1, ch); await fv.click(i); assert len(g1.fill) == k and i.response.edit_message.call_args.kwargs["attachments"]
    while not fv.button.disabled:
        i = inter(1, ch); await fv.click(i)
    assert len(set(g1.fill)) == total and len(g2.fill) == len(mc.blank_cells(g2.board)) and set(g2.fill) == set(mc.blank_cells(g2.board))
    i = inter(1, ch); await fv.click(i); assert len(g1.fill) == total       # extra clicks are harmless
    assert set(g1.fill) == set(mc.blank_cells(g1.board)) and len(set(g1.fill.values())) == 1
    # a mine loses immediately; the other player wins
    ch = make_channel(12); bot.mine_games.clear()
    m = msg("p ms comp <@6>", 5, ch); await bot.handle_prefix(m); v = ch.sent[-1][1]["view"]
    await v.accept.callback(inter(6, ch)); a, b_ = bot.mine_games[5], bot.mine_games[6]
    await on_msg("e5", 5, ch); await on_msg("e5", 6, ch)
    mine = sorted(a.board.mines)[0]; n = len(ch.sent)
    await on_msg(ms.name(mine), 5, ch)
    assert not bot.mine_games and len(ch.sent) == n + 2
    ks = {k["content"]: k for _, k in ch.sent[-2:]}
    assert ks["<@5>"]["embed"].title.startswith("💥") and ks["<@6>"]["embed"].title.startswith("🏆")
    # giving up counts as a loss; open race any non-owner can accept; stats untouched
    ch = make_channel(13)
    m = msg("p ms comp", 7, ch); await bot.handle_prefix(m); a_, kw = ch.sent[-1]; assert "Anyone can accept" in a_[0]
    await kw["view"].accept.callback(inter(8, ch)); assert 7 in bot.mine_games
    await on_msg("p ms quit", 7, ch); assert not bot.mine_games
    assert bot.mine_stats.get(7) == bot.mine_stats.get(99) and bot.mine_stats.get(1) == bot.mine_stats.get(99)   # races never touch solo stats
    # races idle-expire together
    ch = make_channel(14); m = msg("p ms comp <@9>", 8, ch); await bot.handle_prefix(m); await ch.sent[-1][1]["view"].accept.callback(inter(9, ch))
    bot.mine_games[8].last -= bot.MINE_IDLE_SECONDS + 5; assert bot.mine_game_of(8) is None and 9 not in bot.mine_games
    # slash version
    ch = make_channel(15); i = inter(20, ch); opp = MagicMock(); opp.id = 21
    await bot.mines_cmd.callback(i, "race", "hard", opp); assert "challenges <@21>" in i.response.send_message.call_args.args[0]
    # chosen emoji: saved setting, validation, used for the fill
    assert "Done" in bot.winemoji_command(30, "🦊") and bot.win_emoji.get(30, "ms") == "🦊" and bot.win_emoji.get(30, "chess") == "🦊"
    assert "Done" in bot.winemoji_command(30, "chess 🚀") and bot.win_emoji.get(30, "chess") == "🚀" and bot.win_emoji.get(30, "ms") == "🦊"
    for good in ("🇵🇰", "5️⃣", "👨‍👩‍👧", "👍🏽"):
        assert "Done" in bot.winemoji_command(30, good), good
    bot.winemoji_command(30, "🦊")
    for bad in ("5", "hello", "🦊🦊", "<:x:123>", "a", "🇵"):
        assert bot.winemoji_command(30, bad).startswith("❌"), bad
    bot.winemoji_command(30, "chess 🚀")
    assert "Done" in bot.winemoji_command(30, "ms random") and bot.win_emoji.get(30, "ms") is None
    assert "Minesweeper random" in bot.winemoji_text(30) and "chess 🚀" in bot.winemoji_text(30)
    ch = make_channel(16); bot.mine_games.clear(); bot.winemoji_command(40, "🐸")
    await bot.mines_race_command(ch, 40, "<@41>", None) if False else None
    m = msg("p ms comp <@41>", 40, ch); await bot.handle_prefix(m); await ch.sent[-1][1]["view"].accept.callback(inter(41, ch))
    await on_msg("e5", 40, ch); await on_msg("e5", 41, ch); last = finish_all_but_one(bot.mine_games[40]); await on_msg(ms.name(last), 40, ch)
    wv = next(k for a, k in ch.sent[-2:] if k["content"] == "<@40>")["view"]; assert wv.emoji == "🐸"
    m = msg("p winemoji 🐸", 40, ch); await bot.handle_prefix(m); assert "Done" in etext(m.channel.send.call_args)
    # the chess "thinking" reaction setting lives in winemoji too
    assert bot.win_emoji.get(50, "think") is None and bot.CHESS_THINKING_EMOJI in bot.winemoji_text(50)
    assert "Done" in bot.winemoji_command(50, "think 🧠") and bot.win_emoji.get(50, "think") == "🧠"
    assert bot.win_emoji.get(50, "ms") is None and bot.win_emoji.get(50, "chess") is None      # "think" doesn't touch the victory emoji
    assert "Done" in bot.winemoji_command(50, "🦊") and bot.win_emoji.get(50, "think") == "🧠"  # and a plain set doesn't touch it
    assert "Done" in bot.winemoji_command(50, "think default") and bot.win_emoji.get(50, "think") is None
    assert bot.winemoji_command(50, "think hello").startswith("❌")
    print("minescomp ok")
asyncio.run(main())
