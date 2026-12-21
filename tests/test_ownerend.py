import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, fourrow as fr
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.fr_store = fr.FourRowStore(tempfile.mktemp(suffix=".json")); bot.fr_stats = bot.cg.ChessStats(tempfile.mktemp(suffix=".json"))
sent = []
def msg(text, uid):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = 7; m.delete = AsyncMock()
    async def send(*a, **kw): sent.append((a, kw)); return MagicMock()
    m.channel.send = AsyncMock(side_effect=send); m.reply = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
    return m
fails = 0
def check(c, w):
    global fails
    if not c: fails += 1; print("FAIL:", w, sent[-1:] )
async def main():
    O = bot.OWNER_ID
    err, g = bot.fr_new(11, 22, 555); check(err is None, "4row game")
    await bot.handle_prefix(msg("P games", O)); e = sent[-1][1]["embed"]; check("4row" in e.description and "P end" in e.description, "games lists it with a hint")
    await bot.handle_prefix(msg("P end 555", 33)); check(11 in bot.fr_games, "non-owner can't end it")
    await bot.handle_prefix(msg("P end 555", O)); check(11 not in bot.fr_games and 22 not in bot.fr_games, "owner ended 4row")
    check(bot.fr_stats.get(11)["wins"] + bot.fr_stats.get(11)["losses"] == 0, "no stats recorded")
    check("Ended 4 in a Row" in str(sent[-1]), "message")
    await bot.handle_prefix(msg("P end 555", O)); check("no Pocho" in str(sent[-1]).lower() or "There's no" in str(sent[-1]), "nothing left")
asyncio.run(main()); print("fail=", fails)
