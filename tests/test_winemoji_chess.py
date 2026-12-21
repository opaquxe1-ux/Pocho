import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
src = open(_os.path.join(_HERE, "test_chess.py")).read()
sys.path.insert(0, _ROOT)
import discord, bot, chess, minescomp as mc, chessgame as cg
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
ns = {}
exec("import io, discord\nfrom unittest.mock import AsyncMock, MagicMock\nimport bot\n# ---------- bot" + src.split("# ---------- bot")[1].split("async def main")[0], ns)
make_channel, inter, etext = ns["make_channel"], ns["inter"], ns["etext"]
async def main():
    bot.chess_games.clear(); bot.winemoji_command(1, "chess 🐸"); ch = make_channel(21)
    g = cg.ChessGame(1, 2, 21)
    for mv in ["f2f3", "e7e5", "g2g4", "d8h4"]: g.board.push_uci(mv); g.moves.append(mv)
    g.finish("black", "checkmate") if hasattr(g, "finish") else None
    if not g.over: g.result, g.reason = "black", "checkmate"
    assert g.winner == 2
    bot.winemoji_command(2, "chess 🚀")
    await bot.post_chess(ch, g, "Checkmate!")
    a, kw = ch.sent[-1]; v = kw["view"]; assert isinstance(v, bot.ChessFillView) and v.emoji == "🚀" and v.total == 64 - len(g.board.piece_map())
    i = inter(1, ch); await v.click(i); assert "Only the winner" in i.response.send_message.call_args.args[0]
    for k in range(1, v.total + 1):
        i = inter(2, ch); i.response.defer = AsyncMock(); i.edit_original_response = AsyncMock(); await v.click(i); assert len(g.fill) == k and i.edit_original_response.call_args.kwargs["attachments"]
    assert v.button.disabled and not any(g.board.piece_at(sq) for sq in g.fill)
    # draws and bot wins get no button
    g2 = cg.ChessGame(1, 2, 21); g2.result, g2.reason = "draw", "agreement"; await bot.post_chess(ch, g2, "")
    assert "view" not in ch.sent[-1][1]
    print("chess winemoji ok")
asyncio.run(main())
