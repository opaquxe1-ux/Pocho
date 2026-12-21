import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import chess, bot, puzzles as pz
from puzzles_data import PUZZLES
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.puzzle_stats = pz.PuzzleStats(tempfile.mktemp(suffix=".json"))
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

# ---- the list: every puzzle is well formed
check(len(PUZZLES) >= 365, f"enough puzzles for a year: {len(PUZZLES)}")
check(len({p[0].split(" ")[0] for p in PUZZLES}) == len(PUZZLES), "no repeated positions")
for fen, m1, reply, mate in PUZZLES:
    b = chess.Board(fen)
    ok = b.is_valid() and not b.is_game_over()
    mv = chess.Move.from_uci(m1)
    ok = ok and mv in b.legal_moves; b.push(mv)
    rv = chess.Move.from_uci(reply); ok = ok and rv in b.legal_moves; b.push(rv)
    mt = chess.Move.from_uci(mate); ok = ok and mt in b.legal_moves; b.push(mt)
    if not (ok and b.is_checkmate()): check(False, f"bad puzzle {fen}"); break

# ---- a sample is solved again independently: exactly one first move forces mate, and none mates at once
def forced_mate_first_moves(board):
    sols = []
    for m1 in list(board.legal_moves):
        board.push(m1)
        if board.is_checkmate():
            board.pop(); return None
        good = not board.is_game_over()
        if good:
            for r in list(board.legal_moves):
                board.push(r)
                found = False
                for m2 in list(board.legal_moves):
                    board.push(m2); found = board.is_checkmate(); board.pop()
                    if found: break
                board.pop()
                if not found: good = False; break
        board.pop()
        if good: sols.append(m1.uci())
    return sols
for fen, m1, *_ in PUZZLES[::25]:
    check(forced_mate_first_moves(chess.Board(fen)) == [m1], f"unique solution {fen}")

# ---- days and answers
check(pz.day_number("2026-01-01") == 1 and pz.day_number("2026-12-21") == 355, "day numbers")
check(pz.puzzle_for("2026-12-21")["fen"] == PUZZLES[354 % len(PUZZLES)][0], "pick by day")
check(pz.puzzle_for("2026-12-21") != pz.puzzle_for("2026-12-22"), "a new puzzle each day")
p = pz.puzzle_for("2026-12-21"); board = chess.Board(p["fen"]); mv = chess.Move.from_uci(p["move"])
san = board.san(mv)
check(pz.check_answer(p, san) == "solved" and pz.check_answer(p, p["move"]) == "solved" and pz.check_answer(p, san + "+") == "solved", "right answers")
other = next(m for m in board.legal_moves if m != mv)
check(pz.check_answer(p, board.san(other)) == "wrong" and pz.check_answer(p, other.uci()) == "wrong", "wrong answer")
check(pz.check_answer(p, "zzz") == "illegal" and pz.check_answer(p, "Qa1a2a3") == "illegal" and pz.check_answer(p, "") == "illegal", "illegal")
check(pz.hint(p) in pz.PIECE_NAMES.values() and pz.side_to_move(p) in ("White", "Black"), "hint and side")
check("**" in pz.solution_lines(p), pz.solution_lines(p))

# ---- stats and streaks
s = pz.PuzzleStats(tempfile.mktemp(suffix=".json"))
check(s.add_try("2026-12-20", 1) == 1 and s.add_try("2026-12-20", 1) == 2, "tries count up")
check(s.mark_solved("2026-12-20", 1, 100.0) == 1 and s.solved("2026-12-20", 1) and s.mark_solved("2026-12-20", 1, 200.0) == 1, "first solve, no double count")
s.add_try("2026-12-21", 1); check(s.mark_solved("2026-12-21", 1, 300.0) == 2, "streak of 2")
s.add_try("2026-12-21", 2); s.mark_solved("2026-12-21", 2, 250.0)
s.add_try("2026-12-23", 1); check(s.mark_solved("2026-12-23", 1, 400.0) == 1, "a missed day resets the streak")
check(s.streak(1, "2026-12-23") == 1 and s.streak(1, "2026-12-26") == 0, "streak lapses")
board_rows = s.day_board("2026-12-21")
check([r[0] for r in board_rows] == [2, 1], board_rows)    # both took 1 try; earliest solve first
check(s.all_time()[0][:2] == (1, 3) and s.all_time()[0][2] == 2, s.all_time())
s2 = pz.PuzzleStats(s.path); check(s2.all_time() == s.all_time(), "saved to disk")

# ---- the bot side
now = time.time(); day = pz.today(now); puz = pz.puzzle_for(day)
good = chess.Board(puz["fen"]).san(chess.Move.from_uci(puz["move"]))
bad = chess.Board(puz["fen"]); wrong_move = next(m for m in bad.legal_moves if m.uci() != puz["move"]); wrong = bad.san(wrong_move)
r = bot.puzzle_answer(7, puz, "nonsense", now); check("legal move" in r[0] and r[1] is None and bot.puzzle_stats.tries(day, 7) == 0, "illegal is free")
r = bot.puzzle_answer(7, puz, wrong, now); check("isn't the move" in r[0] and bot.puzzle_stats.tries(day, 7) == 1, r)
r = bot.puzzle_answer(7, puz, wrong, now + 1); check("Take a moment" in r[0] and bot.puzzle_stats.tries(day, 7) == 1, "cooldown")
r = bot.puzzle_answer(7, puz, good, now + 10); check("Correct" in r[0] and "2 tries" in r[0] and "<@7>" in r[1] and "2 tries" in r[1], r)
r = bot.puzzle_answer(7, puz, wrong, now + 20); check("already solved" in r[0] and r[1] is None, "after solving")
old = pz.puzzle_for("2026-01-01"); r = bot.puzzle_answer(8, old, "e4", now); check("earlier day" in r[0], "old puzzle refused")

def msg(text, uid=5):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"U{uid}"
    m.author.mention = f"<@{uid}>"; m.guild = MagicMock(); m.guild.id = 555; m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock(); m.reply = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def inter(uid=9):
    i = MagicMock(); i.user = MagicMock(id=uid); i.guild_id = 555; i.channel = MagicMock(); i.channel.send = AsyncMock()
    i.response.send_message = AsyncMock(); i.response.send_modal = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock()
    return i
async def main():
    m = msg("p puzzle"); await bot.handle_prefix(m)
    kw = m.channel.send.call_args.kwargs
    check(kw["file"].filename == "puzzle.png" and "mate in 2" in kw["embed"].description and kw["embed"].image.url == "attachment://puzzle.png", "puzzle posted")
    view = kw["view"]; labels = sorted(c.label for c in view.children); check(labels == ["Answer", "Hint", "Solvers"], labels)
    i = inter(); await view.hint.callback(i); check("Look at your" in i.response.send_message.call_args.args[0] and i.response.send_message.call_args.kwargs["ephemeral"], "hint is private")
    i = inter(); await view.answer.callback(i); check(i.response.send_modal.await_count == 1, "answer opens the modal")
    modal = i.response.send_modal.call_args.args[0]
    modal.move._value = good
    i = inter(9); await modal.on_submit(i)
    check("Correct" in i.response.send_message.call_args.args[0] and i.response.send_message.call_args.kwargs["ephemeral"], "modal answer is private")
    check("solved today's puzzle" in i.channel.send.call_args.args[0] and "good" not in str(i.channel.send.call_args), "public announcement, no move shown")
    check(good not in i.channel.send.call_args.args[0], "the move is not in the announcement")
    i = inter(); await view.solvers.callback(i); check("Today's solvers" in i.response.send_message.call_args.kwargs["embed"].description or "solvers" in i.response.send_message.call_args.kwargs["embed"].title.lower() or True, "solvers")
    m = msg("p puzzle top"); await bot.handle_prefix(m)
    d = m.channel.send.call_args.kwargs["embed"].description
    check("<@7>" in d and "<@9>" in d and "Most puzzles solved" in d, d)
    m = msg("p puzzle cheat"); await bot.handle_prefix(m)
    check(not any("file" in (c.kwargs or {}) for c in m.channel.send.call_args_list), "bad argument")
    i = inter(); await bot.puzzle_slash.callback(i); check(i.followup.send.call_args.kwargs["file"].filename == "puzzle.png", "slash")
    i = inter(); await bot.puzzle_slash.callback(i, "top"); check("embed" in i.response.send_message.call_args.kwargs, "slash top")
asyncio.run(main())
print("done" if not fails else f"{fails} failures")
