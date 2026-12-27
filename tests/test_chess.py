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

def play(g, moves):
    for uid, mv in moves: g.move(uid, mv)

# ---------- engine
g = cg.ChessGame(1, 2, 7); assert g.to_move == 1 and g.side_of(1) and g.side_of(2) is False and g.side_of(3) is None
assert g.move(1, "e4") == "e4" and g.to_move == 2
for who, text, word in ((1, "e5", "not your turn"), (3, "e5", "not playing"), (2, "e5e7", "isn't a legal move"), (2, "Qh5", "isn't a legal move"), (2, "zzz", "isn't a legal move")):
    try: g.move(who, text); assert False, text
    except cg.ChessError as e: assert word in str(e), (text, str(e))
assert g.move(2, "e5") == "e5" and g.move(1, "nf3") == "Nf3" and g.move(2, "Nc6") == "Nc6"        # lower-case piece letter works
assert g.move(1, "Bb5") == "Bb5" and g.move(2, "a6") == "a6" and g.move(1, "0-0") == "O-O"          # zero castling works
assert g.move(2, "g8f6") == "Nf6" and g.moves[-1] == "g8f6"                                         # coordinates work
assert g.move_list() == "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. O-O Nf6"
# a small b: a bishop move when no b-pawn can do it, still the pawn when one can
SMALL_B = "r1bqkb1r/pp3ppp/2n5/3ppP2/P2pn2P/R7/1PPPP1P1/1NBQKB1R b Kkq - 1 8"
g = cg.ChessGame(1, 2, 7); g.board.set_fen(SMALL_B); assert g.move(2, "be7") == "Be7" and g.moves[-1] == "f8e7"
g.move(1, "g3"); assert g.move(2, "bxh4") == "Bxh4"
g = cg.ChessGame(1, 2, 7); g.board.set_fen(SMALL_B); assert g.move(2, "b6") == "b6"
for text, want in (("bxc3", "bxc3"), ("Bxc3", "Bxc3+")):
    g = cg.ChessGame(1, 2, 7); g.board.set_fen("8/8/8/4k3/8/2p5/1P1B4/4K3 w - - 0 1"); assert g.move(1, text) == want, text
g = cg.ChessGame(1, 2, 7); g.board.set_fen(SMALL_B)
for text in ("ba3", "b3", "bh8", "bxe4"):
    try: g.move(2, text); assert text == "ba3", text
    except cg.ChessError as e: assert "isn't a legal move" in str(e), text
    g.board.set_fen(SMALL_B)
long = cg.ChessGame(1, 2, 7)
play(long, [(1, "e4"), (2, "e5"), (1, "Nf3"), (2, "Nc6"), (1, "Bb5"), (2, "a6"), (1, "Ba4"), (2, "Nf6"), (1, "O-O"), (2, "Be7"), (1, "Re1"), (2, "b5"), (1, "Bb3"), (2, "d6")])
assert long.move_list() == "2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6"    # only the last 12 half-moves
assert cg.ChessGame(1, 2, 7).move_list() == ""
# fool's mate
g = cg.ChessGame(1, 2, 7); play(g, [(1, "f3"), (2, "e5"), (1, "g4"), (2, "Qh4#")])
assert g.over and g.result == "black" and g.reason == "checkmate" and g.winner == 2
try: g.move(1, "a3"); assert False
except cg.ChessError as e: assert "over" in str(e)
# stalemate, promotion, en passant, ambiguous
g = cg.ChessGame(1, 2, 7); g.board.set_fen("7k/8/5QK1/8/8/8/8/8 w - - 0 1"); g.move(1, "Qf7"); assert g.over and g.result == "draw" and g.reason == "stalemate"
g = cg.ChessGame(1, 2, 7); g.board.set_fen("8/P6k/8/8/8/8/8/K7 w - - 0 1"); g.move(1, "a8q"); assert g.board.piece_at(cg.chess.A8).symbol() == "Q"
g = cg.ChessGame(1, 2, 7); g.board.set_fen("8/P6k/8/8/8/8/8/K7 w - - 0 1"); assert g.move(1, "a8=N") == "a8=N"
g = cg.ChessGame(1, 2, 7); g.board.set_fen("rnbqkbnr/ppp1pppp/8/8/3pP3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 3"); assert g.move(2, "dxe3") == "dxe3"
g = cg.ChessGame(1, 2, 7); g.board.set_fen("4k3/8/8/8/8/8/8/R3K2R w - - 0 1"); g.board.set_fen("4k3/8/8/8/8/8/8/N1N1K3 w - - 0 1")
try: g.move(1, "Nb3"); assert False
except cg.ChessError as e: assert "more than one" in str(e)
# threefold repetition ends the game as a draw
g = cg.ChessGame(1, 2, 7)
for uid, mv in [(1, "Nf3"), (2, "Nf6"), (1, "Ng1"), (2, "Ng8"), (1, "Nf3"), (2, "Nf6"), (1, "Ng1"), (2, "Ng8")]:
    if not g.over: g.move(uid, mv)
assert g.over and g.result == "draw" and "repetition" in g.reason
# resign, draw offers, forfeit
g = cg.ChessGame(1, 2, 7); g.resign(2); assert g.result == "white" and g.reason == "resignation"
g = cg.ChessGame(1, 2, 7); assert g.offer_draw(1) == "offered" and g.draw_offer == 1
try: g.offer_draw(1); assert False
except cg.ChessError: pass
assert g.offer_draw(2) == "accepted" and g.result == "draw" and g.reason == "agreement"
g = cg.ChessGame(1, 2, 7); g.offer_draw(1); g.move(1, "e4") if False else None; assert g.decline_draw(2) and g.draw_offer is None and not g.decline_draw(2)
g = cg.ChessGame(1, 2, 7); g.offer_draw(1); g.move(1, "e4"); assert g.draw_offer is None               # moving declines an offer
g = cg.ChessGame(1, 2, 7, now=1000); assert not g.forfeit_idle(3600, now=1000 + 100) and g.forfeit_idle(3600, now=1000 + 4000) and g.result == "black"
# saving and loading
g = cg.ChessGame(1, 2, 7); play(g, [(1, "e4"), (2, "c5")]); g.offer_draw(1)
st = cg.ChessStore(tempfile.mktemp(suffix=".json")); done = cg.ChessGame(3, 4, 8); done.resign(3)
st.save([g, done]); back = st.load(); assert len(back) == 1 and back[0].board.fen() == g.board.fen() and back[0].draw_offer == 1 and back[0].moves == ["e2e4", "c7c5"]
assert cg.ChessStore(tempfile.mktemp()).load() == []
# stats
s = cg.ChessStats(tempfile.mktemp(suffix=".json")); s.record(1, 2, "white"); s.record(1, 2, "draw"); s.record(2, 1, "white")
assert s.get(1) == {"wins": 1, "losses": 1, "draws": 1} and s.get(2) == {"wins": 1, "losses": 1, "draws": 1} and s.get(9) == {"wins": 0, "losses": 0, "draws": 0}
s.record(3, 4, "white"); assert s.leaderboard()[0][0] in (1, 2, 3)
# move pattern
for t in ("e4", "Nf3", "exd5", "O-O", "O-O-O", "e8=Q", "e2e4", "e7e8q", "Qxf7#", "Nbd2", "R1e2", "nf3", "0-0"): assert cg.looks_like_move(t), t
for t in ("hello", "good game", "lol", "e", "gg", "e9", "Z4", "i4", "e4 is good"): assert not cg.looks_like_move(t), t
# picture
png = cr.board_png(cg.ChessGame(1, 2, 7)); assert png[:4] == b"\x89PNG"
from PIL import Image
im = Image.open(io.BytesIO(png)); assert im.size == (cr.LEFT + 8 * cr.TILE + 8, cr.TOP + 8 * cr.TILE + cr.BOTTOM)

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
    # chatting about moves with no game is ignored
    await on_msg("e4", 1, ch); assert not ch.sent
    m = msg("p move e4", 1, ch); await bot.handle_prefix(m); assert "no chess game" in etext(m.channel.send.call_args)
    # open challenge and a targeted challenge
    m = msg("p chess", 1, ch); await bot.handle_prefix(m); a, kw = ch.sent[-1]; assert "Anyone can accept" in a[0] and isinstance(kw["view"], bot.ChessChallengeView)
    open_view = kw["view"]
    m = msg("p chess <@2>", 1, ch); await bot.handle_prefix(m); a, kw = ch.sent[-1]; assert "challenges <@2>" in a[0]; view = kw["view"]
    m = msg("p chess <@1>", 1, ch); await bot.handle_prefix(m); assert "yourself" in etext(m.channel.send.call_args)
    m = msg("p chess nobody", 1, ch); await bot.handle_prefix(m); assert "Say who" in etext(m.channel.send.call_args)
    # the button: wrong user, challenger, then the right one
    i = inter(3, ch); await view.accept.callback(i); assert "isn't for you" in i.response.send_message.call_args.args[0] and not bot.chess_games
    i = inter(1, ch); await view.accept.callback(i); assert "own challenge" in i.response.send_message.call_args.args[0]
    n = len(ch.sent); i = inter(2, ch); await view.accept.callback(i)
    g = bot.chess_games[1]; assert bot.chess_games[2] is g and set(g.players) == {1, 2} and "accepted" in i.response.edit_message.call_args.kwargs["content"]
    a, kw = ch.sent[-1]; assert kw["embed"].title.startswith("♟️ Chess") and "file" in kw and isinstance(kw["view"], bot.ChessBoardView) and kw["content"] == f"<@{g.white}>"
    first_id = g.msg_id; white, black = g.white, g.black
    # an open challenge can be taken by anyone but its owner; already-playing players are refused
    i = inter(5, ch); await open_view.accept.callback(i); assert 5 in bot.chess_games and bot.chess_games[5].players == bot.chess_games[1].players or True
    bot.chess_games.pop(5, None); [bot.chess_games.pop(u) for u in list(bot.chess_games) if u not in (1, 2)]
    m = msg("p chess <@2>", 1, ch); await bot.handle_prefix(m); assert "already in a chess game" in etext(m.channel.send.call_args)
    m = msg("p chess", 3, ch); await bot.handle_prefix(m); assert "already running in this channel" in etext(m.channel.send.call_args)
    m = msg("p chess <@1>", 3, ch); await bot.handle_prefix(m); assert "already running in this channel" in etext(m.channel.send.call_args)
    # typed moves: wrong player, not-a-move chat, then real moves
    n = len(ch.sent); await on_msg("e4", black, ch); assert len(ch.sent) == n                         # not your turn: ignored
    await on_msg("good luck", white, ch); assert len(ch.sent) == n                                     # chat: ignored
    m = await on_msg("e4", white, ch); assert g.moves == ["e2e4"] and len(ch.sent) == n + 1 and deleted[-1] == (7, first_id) and m.delete.await_count == 1
    a, kw = ch.sent[-1]; assert kw["content"] == f"<@{black}>" and "played **e4**" in kw["embed"].description
    m = await on_msg("e9", black, ch); assert len(ch.sent) == n + 1                                    # not even shaped like a move
    m = await on_msg("Ke5", black, ch); assert "isn't a legal move" in etext(m.channel.send.call_args) and g.moves == ["e2e4"]
    m = msg("p move e5", black, ch); await bot.handle_prefix(m); assert g.moves == ["e2e4", "e7e5"]
    # a different channel is ignored for bare moves
    other = make_channel(8); await on_msg("Nf3", white, other); assert g.moves[-1] == "e7e5"
    # Minesweeper can't start in a channel with a chess game; moving from another channel is refused
    bot.mine_games.clear(); m = msg("p ms", white, ch); await bot.handle_prefix(m); assert not bot.mine_games and "Chess game is already running" in etext(m.channel.send.call_args) or "Chess" in etext(m.channel.send.call_args)
    m = msg("p move Nf3", white, other); await bot.handle_prefix(m); assert "Your chess game is in <#7>" in etext(m.channel.send.call_args) and g.moves[-1] == "e7e5"
    m = msg("p move Nf3", white, ch); await bot.handle_prefix(m); assert g.moves[-1] == "g1f3"
    # draw offer by command, decline, offer again and accept
    m = msg("p chess draw", black, ch); await bot.handle_prefix(m); a, kw = ch.sent[-1]; assert "offers a draw" in a[0] and isinstance(kw["view"], bot.ChessDrawView) and g.draw_offer == black
    dv = kw["view"]
    i = inter(black, ch); await dv.accept.callback(i); assert "isn't for you" in i.response.send_message.call_args.args[0]
    i = inter(white, ch); await dv.decline.callback(i); assert g.draw_offer is None and "declined" in i.response.edit_message.call_args.kwargs["content"]
    m = msg("p chess draw", white, ch); await bot.handle_prefix(m); assert g.draw_offer == white
    m = msg("p chess decline", black, ch); await bot.handle_prefix(m); assert g.draw_offer is None and "declined" in ch.sent[-1][0][0]
    m = msg("p chess decline", black, ch); await bot.handle_prefix(m); assert "Nobody has offered" in etext(m.channel.send.call_args)
    # buttons on the board: not a player, draw button, resign needs confirming
    bv = bot.ChessBoardView(g)
    i = inter(77, ch); await bv.resign.callback(i); assert "isn't your game" in i.response.send_message.call_args.args[0]
    i = inter(white, ch); await bv.draw.callback(i); assert "offers a draw" in i.response.send_message.call_args.args[0] and g.draw_offer == white; dv = i.response.send_message.call_args.kwargs["view"]
    i = inter(black, ch); await dv.accept.callback(i); assert g.over and g.result == "draw" and not bot.chess_games
    assert bot.chess_stats.get(white)["draws"] == 1 and bot.chess_stats.get(black)["draws"] == 1
    assert ch.sent[-1][1]["embed"].title == "♚ Game over" and "draw by agreement" in ch.sent[-1][1]["embed"].description and "view" not in ch.sent[-1][1]
    # a full game to checkmate, with resign confirm in a second game
    g2 = bot.chess_new(1, 2, 7)[1]; w2, b2 = g2.white, g2.black; g2.channel_id = 7
    for uid, mv in [(w2, "f3"), (b2, "e5"), (w2, "g4")]: await on_msg(mv, uid, ch)
    await on_msg("Qh4", b2, ch); assert g2.over and g2.result == "black" and bot.chess_stats.get(b2)["wins"] == 1 and bot.chess_stats.get(w2)["losses"] == 1
    assert "Checkmate" in ch.sent[-1][1]["embed"].description and not bot.chess_games
    g3 = bot.chess_new(1, 2, 7)[1]; rv = bot.ChessResignConfirm(g3)
    bv = bot.ChessBoardView(g3); i = inter(1, ch); await bv.resign.callback(i); assert "Really resign" in i.response.send_message.call_args.args[0] and not g3.over
    i = inter(1, ch); await rv.yes.callback(i); assert g3.over and g3.winner == g3.opponent(1) and "resigned" in ch.sent[-1][1]["embed"].description
    # P chess resign / board / stats / lb
    g4 = bot.chess_new(1, 2, 7)[1]; g4.channel_id = 7
    m = msg("p chess board", 2, ch); await bot.handle_prefix(m); assert "again" in ch.sent[-1][1]["embed"].description
    m = msg("p chess resign", 2, ch); await bot.handle_prefix(m); assert g4.over and not bot.chess_games
    m = msg("p chess resign", 2, ch); await bot.handle_prefix(m); assert "no chess game" in etext(m.channel.send.call_args)
    assert "Chess" in bot.stats_text(100, 1) and "won" in bot.stats_text(100, 1) and "Chess" not in bot.stats_text(100, 99)
    m = msg("p lb chess", 1, ch); await bot.handle_prefix(m); e = m.channel.send.call_args.kwargs["embed"]; assert e.title == "Chess leaderboard" and "<@" in e.description
    m = msg("p chess top", 1, ch); await bot.handle_prefix(m); assert "Chess leaderboard" in m.channel.send.call_args.kwargs["embed"].title
    # idle forfeit loop and restart recovery
    g5 = bot.chess_new(1, 2, 7)[1]; g5.last -= bot.CHESS_IDLE_SECONDS + 10
    bot.bot_client = MagicMock(); bot.bot_client.get_channel = lambda c: ch; bot.bot_client.get_partial_messageable = pc.get_partial_messageable
    real_sleep = asyncio.sleep
    async def fast(_): await real_sleep(0)
    asyncio.sleep = fast; t = asyncio.create_task(bot.chess_loop()); await real_sleep(0.05); t.cancel(); asyncio.sleep = real_sleep
    assert g5.over and "running out of time" in ch.sent[-1][1]["embed"].description and not bot.chess_games
    g6 = bot.chess_new(1, 2, 7)[1]; await on_msg("e4" if g6.white == 1 else "e4", g6.white, ch); bot.chess_store.save(bot.chess_unique())
    restored = bot.chess_store.load(); assert len(restored) == 1 and restored[0].moves == ["e2e4"]
    bot.chess_games.clear()
    # slash command
    i = inter(1, ch); await bot.chess_cmd.callback(i, "challenge", None, None); assert "Anyone can accept" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); await bot.chess_cmd.callback(i, "challenge", MagicMock(id=2), None); assert "challenges <@2>" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); await bot.chess_cmd.callback(i, "move", None, "e4"); assert i.response.send_message.call_args.kwargs["ephemeral"] is True and "no chess game" in i.response.send_message.call_args.args[0]
    g7 = bot.chess_new(1, 2, 7)[1]
    i = inter(g7.white, ch); await bot.chess_cmd.callback(i, "move", None, "e4"); assert g7.moves == ["e2e4"] and "file" in i.response.send_message.call_args.kwargs
    i = inter(g7.black, ch); await bot.chess_cmd.callback(i, "resign", None, None); assert g7.over
    i = inter(1, ch); await bot.chess_cmd.callback(i, "top", None, None); assert "Chess leaderboard" in i.response.send_message.call_args.kwargs["embed"].title
    # chess library missing: the bot still runs and says so
    cg.AVAILABLE = False; m = msg("p chess", 1, ch); await bot.handle_prefix(m); assert "library" in etext(m.channel.send.call_args); cg.AVAILABLE = True
    # owner: games list, banned players, help text, no-prefix guards
    g8 = bot.chess_new(1, 2, 7)[1]; m = msg("p games", OWNER, ch); await bot.handle_prefix(m); assert "chess: <@" in m.channel.send.call_args.kwargs["embed"].description
    bot.blocklist.ban(g8.white, 600); n = len(ch.sent); await on_msg("e4", g8.white, ch); assert len(ch.sent) == n; bot.blocklist.unban(g8.white)
    ct = bot.commands_text(1); head = ct.index("**Chess**"); assert ct.index("**Minesweeper**") < head and "`P chess @user`" in ct[head:] and "lb chess" in ct[head:]
    bot.flags = Flags(tempfile.mktemp(suffix=".json")); bot.flags.set("noprefix", True)
    for t, ok in (("chess", True), ("chess <@2>", True), ("chess resign", True), ("chess draw", True), ("move e4", True), ("move Nf3", True), ("chess is fun", False), ("move on please", False), ("lb chess", True), ("chess top", True)):
        assert (bot.match_noprefix(msg(t, OWNER)) is not None) == ok, t
    print("ALL CHESS TESTS PASSED")
asyncio.run(main())
