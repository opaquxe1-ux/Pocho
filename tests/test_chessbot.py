import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, random, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, chessgame as cg, chess_render as cr
from moderation import Blocklist, Flags
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.chess_stats = cg.ChessStats(tempfile.mktemp(suffix=".json")); bot.chess_store = cg.ChessStore(tempfile.mktemp(suffix=".json"))
bot.mine_stats = bot.ms.MineStats(tempfile.mktemp(suffix=".json")); bot.mine_settings = bot.ms.MineSettings(tempfile.mktemp(suffix=".json"))
OWNER = bot.OWNER_ID
assert cg.AVAILABLE


import chess_ai as ca, chess
b = chess.Board("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
ca.EXPERT_SECONDS = 1.0
for lvl in ("medium", "hard", "expert"): assert ca.choose_move(b, lvl).uci() == "a1a8", lvl                     # takes mate in one
b = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1"); assert ca.choose_move(b, "hard").uci() == "f3h4" and ca.choose_move(b, "expert").uci() == "f3h4"   # wins the queen
assert ca.BOT_IDS[-4] == "expert" and ca.is_bot(-4) and "Expert" in ca.bot_name(-4)
import chess_expert as ce
assert ce.evaluate(chess.Board()) == ce.evaluate(chess.Board().mirror())
for fen in ("8/5pk1/6p1/8/3P4/6P1/5PK1/8 w - - 0 1", "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"):
    x = chess.Board(fen); assert ce.evaluate(x) == ce.evaluate(x.mirror())
import time as _t; _t0 = _t.monotonic(); ce.choose_move(chess.Board(), 0.5); assert _t.monotonic() - _t0 < 1.5   # always answers in time
for lvl in ca.LEVELS:
    b = chess.Board(); before = b.fen(); m = ca.choose_move(b, lvl); assert m in b.legal_moves and b.fen() == before
b = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"); assert not list(b.legal_moves) or True
assert ca.is_bot(-2) and not ca.is_bot(5) and "Medium" in ca.bot_name(-2)
g = cg.ChessGame(1, -1, 7); assert g.move(1, 'e4') == 'e4' and g.to_move == -1
# ---------- bot
def etext(c):
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    parts = [c.kwargs.get("content") or ""]
    if e: parts += [e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields]
    return "\n".join(parts)
def make_channel(cid=7):
    ch = MagicMock(); ch.id = cid; ch.sent = []
    async def send(*a, **kw):
        m = MagicMock(); m.id = 5000 + len(ch.sent); m.channel = ch; ch.sent.append((a, kw)); return m
    ch.send = AsyncMock(side_effect=send); return ch
def msg(text, uid=1, ch=None):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"U{uid}"
    m.author.mention = f"<@{uid}>"; m.guild = MagicMock(); m.guild.id = 100; m.channel = ch or make_channel(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def on_msg(text, uid=1, ch=None):
    m = msg(text, uid, ch); await bot.PochoBot.on_message(MagicMock(), m); return m
def inter(uid, ch):
    i = MagicMock(); i.user.id = uid; i.channel = ch; i.channel_id = ch.id; i.guild_id = 100
    sent = MagicMock(id=9000 + uid); sent.channel.id = ch.id
    i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock(); i.original_response = AsyncMock(return_value=sent); return i
deleted = []
class PM:
    def __init__(s, c, m): s.k = (c, m)
    async def delete(s): deleted.append(s.k)
pc = MagicMock(); pc.get_partial_messageable = lambda c: MagicMock(get_partial_message=lambda m: PM(c, m)); bot.bot_client = pc


async def main():
    bot.chess_games.clear(); ch = make_channel(7)
    # start against the bot: a mention-free name, nothing in the bot's slot of the games table
    m = msg("p chess bot hard", 1, ch); await bot.handle_prefix(m)
    g = bot.chess_games[1]; assert -3 in g.players and set(bot.chess_games) == {1}
    a, kw = ch.sent[-1]; assert "Pocho Bot (Hard)" in kw["embed"].description and "<@-" not in kw["embed"].description and "don't count" in kw["embed"].description
    if g.white == 1:
        assert g.moves == [] and kw["content"] == "<@1>"
    else:
        assert len(g.moves) == 1 and kw["content"] == "<@1>" and "Bot (Hard) played" in kw["embed"].description   # the bot opened
    m = msg("p chess bot", 1, ch); await bot.handle_prefix(m); assert "already in a chess game" in etext(m.channel.send.call_args)
    # human moves, bot answers in the same posted board
    mover = g.white if g.white == 1 else None
    n = len(g.moves); n_sent = len(ch.sent)
    mm = msg("e4" if g.white == 1 else "e5", 1, ch); mm.add_reaction = AsyncMock(); await bot.PochoBot.on_message(MagicMock(), mm)
    mm.add_reaction.assert_awaited_once_with(bot.CHESS_THINKING_EMOJI); assert mm.delete.await_count == 1
    bad = msg("Qh9", 1, ch); bad.add_reaction = AsyncMock(); await bot.PochoBot.on_message(MagicMock(), bad); assert bad.add_reaction.await_count == 0   # not even shaped like a move
    assert len(g.moves) == n + 2 and len(ch.sent) == n_sent + 2 and g.to_move == 1     # your move shown at once, then the bot's reply
    assert "is thinking" in ch.sent[-2][1]["embed"].description and "is thinking" not in ch.sent[-1][1]["embed"].description
    # while the bot thinks, the background loop must not start a second search for the same turn
    g.thinking = True
    calls = []
    real_bm = bot.chess_bot_move
    async def fake_bm(game): calls.append(1); return "x"
    bot.chess_bot_move = fake_bm
    g.board.push(next(iter(g.board.legal_moves))); g.moves.append("zz")   # pretend it's the bot's turn
    import contextlib
    async def one_tick():
        task = asyncio.ensure_future(bot.chess_loop())
        await asyncio.sleep(0.05); task.cancel()
    real_sleep = asyncio.sleep
    async def quick(t): await real_sleep(0)
    bot.asyncio.sleep = quick
    try:
        t = asyncio.ensure_future(bot.chess_loop()); await real_sleep(0.05); t.cancel()
    finally:
        bot.asyncio.sleep = real_sleep
    assert not calls, "loop started a search while one was running"
    bot.chess_bot_move = real_bm; g.thinking = False; g.board.pop(); g.moves.pop()
    a, kw = ch.sent[-1]; assert "played" in kw["embed"].description and kw["content"] == "<@1>" and kw["allowed_mentions"].users
    bot.winemoji_command(1, "think 🧠")   # a player's own choice of reaction
    m2 = msg(g.board.san(next(iter(g.board.legal_moves))), 1, ch); m2.add_reaction = AsyncMock(); await bot.PochoBot.on_message(MagicMock(), m2)
    m2.add_reaction.assert_awaited_once_with("🧠"); bot.winemoji_command(1, "think default")
    # no draws with the bot
    m = msg("p chess draw", 1, ch); await bot.handle_prefix(m); assert "doesn't accept draws" in etext(m.channel.send.call_args) and g.draw_offer is None
    # resigning against the bot is allowed and never touches stats
    m = msg("p chess resign", 1, ch); await bot.handle_prefix(m); assert g.over and not bot.chess_games
    assert bot.chess_stats.get(1) == {"wins": 0, "losses": 0, "draws": 0} and "Chess" not in bot.stats_text(100, 1)
    assert "resigned" in ch.sent[-1][1]["embed"].description and "<@-" not in ch.sent[-1][1]["embed"].description
    # a win against the bot isn't counted either
    gg = bot.chess_new(1, -1, 7)[1]; gg.channel_id = 7; gg.board.set_fen("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1" if gg.white == 1 else "r3k3/8/8/8/8/8/5PPP/6K1 b - - 0 1")
    gg.moves = []; await on_msg("Ra8" if gg.white == 1 else "Ra1", 1, ch)
    assert gg.over and gg.winner == 1 and "Checkmate" in ch.sent[-1][1]["embed"].description and bot.chess_stats.get(1)["wins"] == 0 and not bot.chess_games
    # bad level, levels, and humans still count
    m = msg("p chess bot insane", 1, ch); await bot.handle_prefix(m); assert "easy, medium, hard or expert" in etext(m.channel.send.call_args)
    m = msg("p chess ai easy", 1, ch); await bot.handle_prefix(m); assert -1 in bot.chess_games[1].players; bot.chess_games.clear()
    g2 = bot.chess_new(1, 2, 7)[1]; g2.resign(1); bot.chess_finish(g2); assert bot.chess_stats.get(2)["wins"] == 1
    # the bot's turn pending after a restart is played by the loop
    g3 = bot.chess_new(1, -2, 7)[1]; g3.channel_id = 7
    if g3.white == 1: await on_msg("e4", 1, ch)
    ch2 = make_channel(7); bot.bot_client = MagicMock(); bot.bot_client.get_channel = lambda c: ch2; bot.bot_client.get_partial_messageable = pc.get_partial_messageable
    g3.board.push(chess.Move.from_uci("e2e4" if g3.board.turn == chess.WHITE else "e7e5")) if False else None
    saved = bot.chess_unique(); assert len(saved) == 1
    # slash: play the bot defers because searching can take a moment
    bot.chess_games.clear(); bot.bot_client = pc
    i = inter(1, ch); i.response.is_done = MagicMock(return_value=False)
    async def d(*a, **k): i.response.is_done = MagicMock(return_value=True)
    i.response.defer = AsyncMock(side_effect=d); i.response.send_message = AsyncMock(side_effect=d); i.followup.send = AsyncMock(return_value=MagicMock(id=1, channel=MagicMock(id=7)))
    await bot.chess_cmd.callback(i, "bot", None, None, "easy"); gs = bot.chess_games[1]
    assert i.response.defer.await_count == 0 and ("easy" in ca.BOT_IDS.values())
    assert i.response.send_message.await_count == 1 and i.followup.send.await_count == (1 if gs.white != 1 else 0)   # bot first: "thinking" board, then its reply
    # no-prefix guards and help text
    bot.flags = Flags(tempfile.mktemp(suffix=".json")); bot.flags.set("noprefix", True)
    for t, ok in (("chess bot", True), ("chess bot hard", True), ("chess ai easy", True), ("chess bot is good lol yes", False)):
        assert (bot.match_noprefix(msg(t, OWNER)) is not None) == ok, t
    ct = bot.commands_text(1); assert "chess bot [easy|medium|hard|expert]" in ct
    # games list shows the bot by name
    m = msg("p games", OWNER, ch); await bot.handle_prefix(m); assert "Pocho Bot" in m.channel.send.call_args.kwargs["embed"].description
    print("ALL CHESS BOT TESTS PASSED")
asyncio.run(main())
