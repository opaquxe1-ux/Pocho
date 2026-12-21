import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import sys, time, os
sys.path.insert(0, _ROOT)
import chessgame as cg, chess_skins as sk
g = cg.ChessGame(1, 2, 3)
for m in ["e2e4","e7e5","g1f3","b8c6","f1c4","g8f6"]:
    g.board.push(cg.chess.Move.from_uci(m)); g.moves.append(m)
t=time.time(); data, ext = sk.render("galaxy", g, False, None); print(ext, len(data)//1024, "KB", round(time.time()-t,2), "s")
t=time.time(); d2, _ = sk.render("galaxy", g, False, None); print("cached", round(time.time()-t,3), d2 is data)
open("/tmp/g1.gif","wb").write(data)
t=time.time(); d3, e3 = sk.render("galaxy", g, True, None); print("flipped", len(d3)//1024, round(time.time()-t,2))
open("/tmp/g2.gif","wb").write(d3)
from PIL import Image
im = Image.open("/tmp/g1.gif"); print(im.n_frames, im.size)
im.seek(im.n_frames-1); im.convert("RGB").save("/tmp/g1_last.png")
im.seek(2); im.convert("RGB").save("/tmp/g1_slide.png")
print(sk.render("classic", g)[1])
