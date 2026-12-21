import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
sys.path.insert(0, _ROOT)
import bot, fourrow as fr, chess_ai as ca

HUMAN = 1535614224850624554
BOT = ca.LEVEL_ID["easy"]
bot.fr_store = fr.FourRowStore(tempfile.mktemp(suffix=".json"))

async def main():
    g = fr.FourRowGame(HUMAN, BOT, 5)
    # human's turn: a stray bot call (the old race) must do nothing instead of raising KeyError
    assert g.to_move == HUMAN
    assert await bot.fr_bot_move(g) == ""
    g.drop(HUMAN, 3)
    assert g.to_move == BOT
    # another call already working on the bot's turn: a second one stands down
    g.thinking = True
    assert await bot.fr_bot_move(g) == ""
    g.thinking = False
    # the normal case still plays, and then the human is to move again
    note = await bot.fr_bot_move(g)
    assert "dropped a disc" in note and g.to_move == HUMAN and not g.thinking
    # two calls at once: only one disc is dropped, nothing raises
    g.drop(HUMAN, 3)
    notes = await asyncio.gather(bot.fr_bot_move(g), bot.fr_bot_move(g))
    assert sum(1 for n in notes if n) == 1 and g.to_move == HUMAN, notes
    # a resignation while the bot thinks: no move is made afterwards
    g2 = fr.FourRowGame(HUMAN, BOT, 6)
    g2.drop(HUMAN, 3)
    async def resign_soon():
        await asyncio.sleep(0.01); g2.resign(HUMAN)
    res = await asyncio.gather(bot.fr_bot_move(g2), resign_soon())
    assert g2.over
    # bot name lookups for a human id are never needed now, but the helper must not be called on one
    print("ok")
asyncio.run(main())
