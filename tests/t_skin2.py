import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import sys, time
sys.path.insert(0, _ROOT)
import chessgame as cg, chess_skins as sk
from PIL import Image
g = cg.ChessGame(1, 2, 3)
for m in ["e2e4","e7e5","g1f3","b8c6","f1b5","a7a6"]:
    g.board.push(cg.chess.Move.from_uci(m)); g.moves.append(m)
for skin in ("galaxy", "tester", "binary"):
    t=time.time(); d, ext = sk.render(skin, g, False, None); print(skin, ext, len(d)//1024, "KB", round(time.time()-t,2))
    open(f"/tmp/{skin}.gif","wb").write(d)
    im = Image.open(f"/tmp/{skin}.gif"); im.seek(10); im.convert("RGB").save(f"/tmp/{skin}_f.png")
