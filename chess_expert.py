"""The strongest Pocho chess bot (no Discord code): a proper alpha-beta engine in pure Python.

What makes it much stronger than the plain search in chess_ai.py:
  - iterative deepening with a time limit (always answers, never freezes)
  - a transposition table (remembers positions it already searched)
  - quiescence search (finishes capture sequences before scoring, so it doesn't blunder trades)
  - move ordering: best move from last time, good captures, killer moves, history
  - null-move pruning, late-move reductions and check extensions (search the important lines deeper)
  - piece-square tables, bishop pair, passed/doubled/isolated pawns, rook files, king safety
"""
import random
import time
from typing import Optional

import chess

PV = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
MATE = 100000
INF = 10 ** 7

# Piece-square tables, written from White's point of view with the 8th rank first (a8 ... h1).
_PAWN = [0, 0, 0, 0, 0, 0, 0, 0, 50, 50, 50, 50, 50, 50, 50, 50, 10, 10, 20, 30, 30, 20, 10, 10, 5, 5, 10, 25, 25, 10, 5, 5,
         0, 0, 0, 20, 20, 0, 0, 0, 5, -5, -10, 0, 0, -10, -5, 5, 5, 10, 10, -20, -20, 10, 10, 5, 0, 0, 0, 0, 0, 0, 0, 0]
_KNIGHT = [-50, -40, -30, -30, -30, -30, -40, -50, -40, -20, 0, 0, 0, 0, -20, -40, -30, 0, 10, 15, 15, 10, 0, -30,
           -30, 5, 15, 20, 20, 15, 5, -30, -30, 0, 15, 20, 20, 15, 0, -30, -30, 5, 10, 15, 15, 10, 5, -30,
           -40, -20, 0, 5, 5, 0, -20, -40, -50, -40, -30, -30, -30, -30, -40, -50]
_BISHOP = [-20, -10, -10, -10, -10, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 10, 10, 5, 0, -10,
           -10, 5, 5, 10, 10, 5, 5, -10, -10, 0, 10, 10, 10, 10, 0, -10, -10, 10, 10, 10, 10, 10, 10, -10,
           -10, 5, 0, 0, 0, 0, 5, -10, -20, -10, -10, -10, -10, -10, -10, -20]
_ROOK = [0, 0, 0, 0, 0, 0, 0, 0, 5, 10, 10, 10, 10, 10, 10, 5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5,
         -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, 0, 0, 0, 5, 5, 0, 0, 0]
_QUEEN = [-20, -10, -10, -5, -5, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 5, 5, 5, 0, -10,
          -5, 0, 5, 5, 5, 5, 0, -5, 0, 0, 5, 5, 5, 5, 0, -5, -10, 5, 5, 5, 5, 5, 0, -10,
          -10, 0, 5, 0, 0, 0, 0, -10, -20, -10, -10, -5, -5, -10, -10, -20]
_KING_MG = [-30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30,
            -30, -40, -40, -50, -50, -40, -40, -30, -20, -30, -30, -40, -40, -30, -30, -20, -10, -20, -20, -20, -20, -20, -20, -10,
            20, 20, 0, 0, 0, 0, 20, 20, 20, 30, 10, 0, 0, 10, 30, 20]
_KING_EG = [-50, -40, -30, -20, -20, -30, -40, -50, -30, -20, -10, 0, 0, -10, -20, -30, -30, -10, 20, 30, 30, 20, -10, -30,
            -30, -10, 30, 40, 40, 30, -10, -30, -30, -10, 30, 40, 40, 30, -10, -30, -30, -10, 20, 30, 30, 20, -10, -30,
            -30, -30, 0, 0, 0, 0, -30, -30, -50, -30, -30, -30, -30, -30, -30, -50]


def _tables(table):
    """(white lookup, black lookup) indexed by python-chess square (a1 = 0)."""
    white = [0] * 64
    black = [0] * 64
    for sq in range(64):
        rank, file = chess.square_rank(sq), chess.square_file(sq)
        white[sq] = table[(7 - rank) * 8 + file]
        black[sq] = table[rank * 8 + file]
    return white, black


PST = {chess.PAWN: _tables(_PAWN), chess.KNIGHT: _tables(_KNIGHT), chess.BISHOP: _tables(_BISHOP),
       chess.ROOK: _tables(_ROOK), chess.QUEEN: _tables(_QUEEN)}
KING_MG = _tables(_KING_MG)
KING_EG = _tables(_KING_EG)
PHASE = {chess.KNIGHT: 1, chess.BISHOP: 1, chess.ROOK: 2, chess.QUEEN: 4}   # 24 = every minor/major piece still on


def evaluate(board: "chess.Board") -> int:
    """Score for the side to move (centipawns)."""
    score = 0
    phase = 0
    pawns = {chess.WHITE: [0] * 8, chess.BLACK: [0] * 8}
    bishops = {chess.WHITE: 0, chess.BLACK: 0}
    kings = {}
    for sq, piece in board.piece_map().items():
        color = piece.color
        pt = piece.piece_type
        sign = 1 if color == chess.WHITE else -1
        if pt == chess.KING:
            kings[color] = sq
            continue
        v = PV[pt] + PST[pt][0 if color == chess.WHITE else 1][sq]
        score += sign * v
        phase += PHASE.get(pt, 0)
        if pt == chess.PAWN:
            pawns[color][chess.square_file(sq)] += 1
        elif pt == chess.BISHOP:
            bishops[color] += 1
    phase = min(phase, 24)
    for color in (chess.WHITE, chess.BLACK):
        sign = 1 if color == chess.WHITE else -1
        idx = 0 if color == chess.WHITE else 1
        ksq = kings[color]
        score += sign * ((KING_MG[idx][ksq] * phase + KING_EG[idx][ksq] * (24 - phase)) // 24)
        if bishops[color] >= 2:
            score += sign * 30
        files = pawns[color]
        for f in range(8):
            n = files[f]
            if n > 1:
                score -= sign * 12 * (n - 1)                      # doubled pawns
            if n and not (f > 0 and files[f - 1]) and not (f < 7 and files[f + 1]):
                score -= sign * 12 * n                            # isolated pawns
        # king shelter in the middlegame: pawns directly in front of the king
        if phase > 10:
            kf, kr = chess.square_file(ksq), chess.square_rank(ksq)
            step = 1 if color == chess.WHITE else -1
            shelter = 0
            for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
                for dr in (1, 2):
                    r = kr + step * dr
                    if 0 <= r < 8:
                        p = board.piece_at(chess.square(f, r))
                        if p and p.piece_type == chess.PAWN and p.color == color:
                            shelter += 12 if dr == 1 else 6
                            break
            score += sign * shelter * phase // 24
        # rooks on open and half-open files, passed pawns
        for sq in board.pieces(chess.ROOK, color):
            f = chess.square_file(sq)
            if not files[f]:
                score += sign * (20 if not pawns[not color][f] else 10)
        enemy = board.pieces(chess.PAWN, not color)
        for sq in board.pieces(chess.PAWN, color):
            f, r = chess.square_file(sq), chess.square_rank(sq)
            passed = True
            for e in enemy:
                ef, er = chess.square_file(e), chess.square_rank(e)
                if abs(ef - f) <= 1 and ((er > r) if color == chess.WHITE else (er < r)):
                    passed = False
                    break
            if passed:
                rank = r if color == chess.WHITE else 7 - r
                score += sign * (10 + rank * rank * 3)
    score += 8 if board.turn == chess.WHITE else -8   # a little for having the move
    return score if board.turn == chess.WHITE else -score


class _Stop(Exception):
    pass


class Searcher:
    def __init__(self, seconds: float):
        self.deadline = time.monotonic() + seconds
        self.nodes = 0
        self.tt: dict = {}
        self.killers = [[None, None] for _ in range(128)]
        self.history: dict = {}
        self.depth_reached = 0

    def _check_time(self):
        self.nodes += 1
        if self.nodes & 511 == 0 and time.monotonic() > self.deadline:
            raise _Stop

    def _order(self, board, moves, tt_move, ply):
        killers = self.killers[ply] if ply < 128 else (None, None)
        scored = []
        for m in moves:
            if m == tt_move:
                s = 10 ** 7
            elif board.is_capture(m):
                victim = board.piece_at(m.to_square)
                attacker = board.piece_at(m.from_square)
                v = PV[victim.piece_type] if victim else 100       # en passant takes a pawn
                s = 10 ** 6 + 10 * v - (PV[attacker.piece_type] if attacker else 0) // 10
            elif m.promotion:
                s = 9 * 10 ** 5 + (PV[m.promotion] if m.promotion else 0)
            elif m == killers[0]:
                s = 8 * 10 ** 5
            elif m == killers[1]:
                s = 7 * 10 ** 5
            else:
                s = self.history.get((board.turn, m.from_square, m.to_square), 0)
            scored.append((-s, m))
        scored.sort(key=lambda t: t[0])
        return [m for _, m in scored]

    def quiesce(self, board, alpha, beta, qply=0):
        self._check_time()
        stand = evaluate(board)
        if stand >= beta:
            return stand
        if stand > alpha:
            alpha = stand
        if qply >= 8:
            return stand
        caps = [m for m in board.legal_moves if board.is_capture(m) or m.promotion]
        for m in self._order(board, caps, None, 127):
            if board.is_capture(m) and not m.promotion:
                victim = board.piece_at(m.to_square)
                gain = PV[victim.piece_type] if victim else 100
                if stand + gain + 200 < alpha:                     # even winning this piece can't help
                    continue
            board.push(m)
            try:
                score = -self.quiesce(board, -beta, -alpha, qply + 1)
            finally:
                board.pop()
            if score >= beta:
                return score
            if score > alpha:
                alpha = score
        return alpha

    def search(self, board, depth, alpha, beta, ply, allow_null=True):
        self._check_time()
        if ply > 0:
            if board.is_repetition(2) or board.halfmove_clock >= 100 or board.is_insufficient_material():
                return 0
        in_check = board.is_check()
        if in_check:
            depth += 1
        if depth <= 0:
            return self.quiesce(board, alpha, beta)
        key = board._transposition_key()
        entry = self.tt.get(key)
        tt_move = None
        alpha_orig = alpha
        if entry is not None:
            e_depth, e_flag, e_score, e_move = entry
            tt_move = e_move
            if e_depth >= depth and ply > 0:
                if e_flag == 0:
                    return e_score
                if e_flag == 1 and e_score >= beta:
                    return e_score
                if e_flag == 2 and e_score <= alpha:
                    return e_score
        if (allow_null and not in_check and depth >= 3 and ply > 0 and beta < MATE // 2
                and any(board.pieces(pt, board.turn) for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN))):
            board.push(chess.Move.null())
            try:
                score = -self.search(board, depth - 3, -beta, -beta + 1, ply + 1, False)
            finally:
                board.pop()
            if score >= beta:
                return beta
        moves = list(board.legal_moves)
        if not moves:
            return -MATE + ply if in_check else 0
        best = -INF
        best_move = None
        for i, m in enumerate(self._order(board, moves, tt_move, ply)):
            quiet = not board.is_capture(m) and not m.promotion
            gives_check = board.gives_check(m)
            board.push(m)
            try:
                reduce = 1 if (i >= 4 and quiet and depth >= 3 and not in_check and not gives_check) else 0
                if i == 0:
                    score = -self.search(board, depth - 1, -beta, -alpha, ply + 1)
                else:
                    score = -self.search(board, depth - 1 - reduce, -alpha - 1, -alpha, ply + 1)
                    if score > alpha and (reduce or score < beta):
                        score = -self.search(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.pop()
            if score > best:
                best, best_move = score, m
            if score > alpha:
                alpha = score
            if alpha >= beta:
                if quiet and ply < 128:
                    k = self.killers[ply]
                    if k[0] != m:
                        k[1], k[0] = k[0], m
                    hk = (board.turn, m.from_square, m.to_square)
                    self.history[hk] = self.history.get(hk, 0) + depth * depth
                break
        flag = 0 if alpha_orig < best < beta else (1 if best >= beta else 2)
        if len(self.tt) > 400000:
            self.tt.clear()
        self.tt[key] = (depth, flag, best, best_move)
        return best


def choose_move(board: "chess.Board", seconds: float = 10.0, max_depth: int = 40,
                rng: Optional[random.Random] = None) -> "chess.Move":
    """Best move found within `seconds`. `board` is not changed."""
    rng = rng or random
    legal = list(board.legal_moves)
    if not legal:
        raise ValueError("no legal moves")
    if len(legal) == 1:
        return legal[0]
    board = board.copy(stack=True)
    s = Searcher(seconds)
    best_move = legal[0]
    pv_move = None
    try:
        for depth in range(1, max_depth + 1):
            alpha, beta = -INF, INF
            iter_best, iter_score = None, -INF
            for i, m in enumerate(s._order(board, legal, pv_move, 0)):
                board.push(m)
                try:
                    if i == 0:
                        score = -s.search(board, depth - 1, -beta, -alpha, 1)
                    else:
                        score = -s.search(board, depth - 1, -alpha - 1, -alpha, 1)
                        if score > alpha:
                            score = -s.search(board, depth - 1, -beta, -alpha, 1)
                finally:
                    board.pop()
                if score > iter_score:
                    iter_best, iter_score = m, score
                    best_move = m       # a move that beat the previous best is safe to play even if time runs out
                if score > alpha:
                    alpha = score
            pv_move = iter_best
            s.depth_reached = depth
            if abs(iter_score) > MATE // 2:
                break                   # forced mate found (or being mated)
    except _Stop:
        pass
    choose_move.last_depth = s.depth_reached
    return best_move
