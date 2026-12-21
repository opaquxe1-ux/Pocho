import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, nuke as nk
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
sent = []
def msg(text, uid=5):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = 7; m.delete = AsyncMock()
    async def send(*a, **kw): sent.append((a, kw)); return MagicMock()
    m.channel.send = AsyncMock(side_effect=send); m.reply = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
    return m
fails = 0
def check(c, w):
    global fails
    if not c: fails += 1; print("FAIL:", w)
async def main():
    m = msg("P nuke Japan"); await bot.handle_prefix(m)
    a, kw = sent[-1]; check("Japan" in kw["embed"].description and kw["file"].filename == "nuke.gif", "blast sent")
    n = len(sent); m = msg("P nuke Japan"); await bot.handle_prefix(m); check("embed" not in sent[-1][1] and "recharging" in str(sent[-1]), "cooldown")
    m = msg("P nuke john", uid=6); await bot.handle_prefix(m); check("embed" not in sent[-1][1] and "real country" in str(sent[-1]), "non-country refused")
    m = msg("P nuke", uid=7); await bot.handle_prefix(m); check("embed" not in sent[-1][1] and "Which country" in str(sent[-1]), "no country")
    m = msg("P nuke USA", uid=8); await bot.handle_prefix(m); check("United States" in sent[-1][1]["embed"].description, "alias")
    check(nk.find_country("@everyone") is None and nk.find_country("<@123>") is None, "mentions rejected")
asyncio.run(main()); print("fail=", fails)
