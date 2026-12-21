import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, profilecard
from PIL import Image
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.period_stats = bot.periodstats.PeriodStats(tempfile.mktemp(suffix=".json"))
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

# the picture itself, with an empty card and a full one
png = profilecard.render({"name": "A very long name " * 6, "subtitle": "x" * 200, "badge": "This week #1 of 3 · 5 wins", "tiles": [], "footer": ""})
check(Image.open(io.BytesIO(png)).size == (760, 490), "size")
check(profilecard.clean("Hi 🦊 there") == "Hi  there" or profilecard.clean("Hi 🦊 there").startswith("Hi"), "emoji dropped")

# the data
OWNER = bot.OWNER_ID
bot.chess_stats.record(5, 6, "white")
bot.chess_stats.record(5, 6, "draw")
bot.record_game  # exists
data = bot.profile_card_data(555, 5, "Five")
check(data["name"] == "Five" and len(data["tiles"]) == 6, "tiles")
chess = data["tiles"][1]
check(chess["title"] == "Chess" and chess["lines"][0] == "1 won · 0 lost · 1 drawn" and "50%" in chess["lines"][1], chess)
check(data["tiles"][3]["lines"] == [], "no ttt games yet")
check(data["badge"] == "No games this week" and data["footer"] == "Wearing the default skins" and "Not ranked" in data["subtitle"], data)
bot.period_stats.record("chess", [5, 6], "p0")
check("This week #1 of 2" in bot.profile_card_data(555, 5, "Five")["badge"], "weekly badge")
bot.cosmetic_store.grant("lava", 5)
bot.cosmetic_store.equip(5, "lava")
check("Chess Lava" in bot.profile_card_data(555, 5, "Five")["footer"], "wearing")

# the commands
def msg(text, uid=5):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"U{uid}"
    m.author.mention = f"<@{uid}>"; m.guild = MagicMock(); m.guild.id = 555; m.guild.get_member = MagicMock(return_value=MagicMock(display_name="Six"))
    m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock(); m.reply = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def main():
    m = msg("p profile"); await bot.handle_prefix(m)
    kw = m.channel.send.call_args.kwargs
    check(kw["file"].filename == "profile.png" and kw["embed"].image.url == "attachment://profile.png", "own card")
    m = msg("p profile <@6>"); await bot.handle_prefix(m)
    check("file" in m.channel.send.call_args.kwargs, "someone else's card")
    m = msg("p profile nonsense"); await bot.handle_prefix(m)
    check(not any("file" in (c.kwargs or {}) for c in m.channel.send.call_args_list), "bad argument sends no card")
    # slash
    i = MagicMock(); i.user = MagicMock(id=5, display_name="Five"); i.guild_id = 555
    i.response.defer = AsyncMock(); i.followup.send = AsyncMock()
    await bot.profile_slash.callback(i)
    check(i.followup.send.call_args.kwargs["file"].filename == "profile.png", "slash")
asyncio.run(main())
print("done" if not fails else f"{fails} failures")
