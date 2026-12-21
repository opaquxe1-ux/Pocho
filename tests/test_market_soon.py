import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
m = MagicMock(); m.content = "p market"; m.author.id = 1; m.author.bot = False; m.author.display_name = "U"
m.author.mention = "<@1>"; m.guild = MagicMock(); m.guild.id = 555; m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock()
m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
asyncio.run(bot.handle_prefix(m))
e = m.channel.send.call_args.kwargs["embed"]
assert "Market" in e.title and "Coming soon" in e.description, (e.title, e.description)
assert "market" in bot.commands_page(1, "other")
print("ok")
