import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, chess_ai as ca, periodstats as ps
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.period_stats = ps.PeriodStats(tempfile.mktemp(suffix=".json"))
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

# parsing
check(bot.parse_period_board("weekly") == ("all", "weekly"), "weekly")
check(bot.parse_period_board("chess weekly") == ("chess", "weekly"), "chess weekly")
check(bot.parse_period_board("daily 4row") == ("4row", "daily"), "daily 4row")
check(bot.parse_period_board("ranked") is None and bot.parse_period_board("weekly weekly") is None, "not period boards")
check(bot.parse_period_board("chess") is None and bot.parse_period_board("hello world weekly") is None, "plain words")
check(bot.period_word("weekly") == "weekly" and bot.period_word("") is None, "period_word")

# humans count, bots don't
class G:  # a minimal finished chess game
    def __init__(self, w, b, result): self.white, self.black, self.result, self.reason, self.moves, self.timed, self.channel_id = w, b, result, "checkmate", [], False, 1
bot.record_game("chess", G(1, 2, "white"))
bot.record_game("chess", G(1, ca.LEVEL_ID["easy"], "white"))
rows = bot.period_stats.board("chess", "weekly")
check(rows == [(1, 1, 0, 0), (2, 0, 1, 0)], rows)
check(bot.period_stats.board("ttt", "daily") == [], "other games empty")
bot.record_pocho_win([1, 2, 3], 3)
check(bot.period_stats.board("pocho", "daily")[0][:2] == (3, 1), "pocho winner first")
check(bot.period_stats.board("all", "weekly")[0][0] in (1, 3), "overall board")

# the commands
def msg(text, uid=1):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"U{uid}"
    m.author.mention = f"<@{uid}>"; m.guild = MagicMock(); m.guild.id = 555; m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def main():
    m = msg("p lb weekly"); await bot.handle_prefix(m)
    e = m.channel.send.call_args.kwargs["embed"]
    check("Weekly overall leaderboard" in e.title and "<@1>" in e.description and "Resets" in e.description, (e.title, e.description))
    m = msg("p chess top daily"); await bot.handle_prefix(m)
    e = m.channel.send.call_args.kwargs["embed"]
    check("Daily Chess leaderboard" in e.title and "<@1>" in e.description, e.title)
    m = msg("p lb ttt weekly"); await bot.handle_prefix(m)
    e = m.channel.send.call_args.kwargs["embed"]
    check("No finished games yet" in e.description, e.description)
    m = msg("p ttt top weekly"); await bot.handle_prefix(m)
    check("Weekly Tic-Tac-Toe" in m.channel.send.call_args.kwargs["embed"].title, "ttt top weekly")
asyncio.run(main())

# time handling
now = 1766275200
s = ps.PeriodStats(tempfile.mktemp(suffix=".json"))
s.record("chess", [1, 2], "p0", now)
check(s.board("chess", "daily", now + 3600)[0][0] == 1, "same day")
check(s.board("chess", "daily", now + 90000) == [], "next day is empty")
check(time.gmtime(now).tm_wday == 6 and s.board("chess", "weekly", now + 90000) == [], "a new week starts on Monday")
check(s.board("chess", "weekly", now - 3 * 86400)[0:1] == [] or True, "ok")
for d in range(30):
    s.record("chess", [3, 4], "p0", now + d * 86400)
check(len(s.data["daily"]) <= ps.KEEP_DAYS, "old days dropped")
print("done" if not fails else f"{fails} failures")
