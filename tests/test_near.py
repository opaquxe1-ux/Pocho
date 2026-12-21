import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import sys, tempfile
sys.path.insert(0, _ROOT)
import chessgame as cg, chess_skins as sk, cosmetics as cos
g = cg.ChessGame(1, 2, 9)
d, ext = sk.render("near", g); assert ext == "png" and d[:4] == b"\x89PNG"
g.board.push_uci("e2e4"); g.moves.append("e2e4")
d2, _ = sk.render("near", g, flipped=True, fill=None); assert d2 != d
s = cos.Cosmetics(tempfile.mktemp(suffix=".json"), 5)
assert s.role(5, "near") == "owner" and s.role(6, "near") is None
s.grant("near", 6); s.equip(6, "near"); assert s.equipped(6, "chess") == "near"
assert s.skin_for_players([6], "chess") == "near"
print("near ok")
