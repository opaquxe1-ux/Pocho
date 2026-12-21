import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import sys, asyncio, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, fourrow as fr
bot.fr_store = fr.FourRowStore(tempfile.mktemp(suffix=".json"))
async def main():
    bad = 0
    for press in range(1, 8):
        g = fr.FourRowGame(1, 2, 7); bot.fr_games[1] = g; bot.fr_games[2] = g
        v = bot.FrBoardView(g)
        b = [c for c in v.children if c.label == str(press)][0]
        i = MagicMock(); i.user.id = 1; i.channel = MagicMock(); i.channel.id = 7
        i.response.is_done = MagicMock(return_value=False); i.response.send_message = AsyncMock()
        s = MagicMock(); s.id = 9; s.channel.id = 7; i.original_response = AsyncMock(return_value=s)
        await b.callback(i)
        if g.moves != [press - 1]: bad += 1; print("button", press, "played", g.moves)
        bot.fr_games.clear()
    print("bad", bad)
asyncio.run(main())
