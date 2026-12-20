"""A small chess opponent (no Discord code): alpha-beta search over python-chess, three strengths.

Pure Python so it runs on any free host; every level is time-limited so the bot never freezes.
"""
import random
import time
from typing import Optional

import chess

BOT_IDS = {-1: "easy", -2: "medium", -3: "hard", -4: "expert"}   # fake "user ids" for the bot in a saved game
LEVEL_ID = {name: uid for uid, name in BOT_IDS.items()}

VALUE = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
MATE = 100000

# (max search depth, seconds, chance of a random move, score noise)
LEVELS = {"easy": (1, 3.0, 0.25, 60), "medium": (4, 6.0, 0.0, 10), "hard": (7, 10.0, 0.0, 0)}


EXPERT_SECONDS = 10.0   # the expert levels uses chess_expert.py (much stronger search) with this time cap per move


def is_bot(uid: int) -> bool:
    return uid in BOT_IDS


def bot_name(uid: int) -> str:
    return f"🤖 Pocho Bot ({BOT_IDS[uid].title()})"


def _centre(sq: int) -> int:
    f, r = chess.square_file(sq), chess.square_rank(sq)
    return int(6 - (abs(f - 3.5) + abs(r - 3.5)))


def evaluate(board: "chess.Board") -> int:
    """Score from the side to move's point of view: material plus a little for central and advanced pieces."""
    score = 0
    for sq, piece in board.piece_map().items():
        v = VALUE[piece.piece_type]
        if piece.piece_type in (chess.PAWN, chess.KNIGHT, chess.BISHOP):
            v += _centre(sq) * (4 if piece.piece_type != chess.PAWN else 3)
        if piece.piece_type == chess.PAWN:
            rank = chess.square_rank(sq) if piece.color == chess.WHITE else 7 - chess.square_rank(sq)
            v += rank * 4
        score += v if piece.color == chess.WHITE else -v
    return score if board.turn == chess.WHITE else -score


def _ordered(board: "chess.Board"):
    def key(m):
        s = 0
        if board.is_capture(m):
            victim = board.piece_at(m.to_square)
            attacker = board.piece_at(m.from_square)
            s += 10 * (VALUE[victim.piece_type] if victim else 100) - (VALUE[attacker.piece_type] if attacker else 0) // 10 + 1000
        if m.promotion:
            s += 900
        if board.gives_check(m):
            s += 50
        return -s
    return sorted(board.legal_moves, key=key)


class _Timeout(Exception):
    pass


def _search(board, depth, alpha, beta, deadline, ply=0):
    if time.monotonic() > deadline:
        raise _Timeout
    if board.is_checkmate():
        return -MATE + ply
    if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_fifty_moves() or board.is_repetition(3):
        return 0
    if depth <= 0:
        return evaluate(board)
    best = -MATE * 2
    for m in _ordered(board):
        board.push(m)
        try:
            score = -_search(board, depth - 1, -beta, -alpha, deadline, ply + 1)
        finally:
            board.pop()
        if score > best:
            best = score
        alpha = max(alpha, score)
        if alpha >= beta:
            break
    return best


def choose_move(board: "chess.Board", level: str, rng: Optional[random.Random] = None) -> "chess.Move":
    """Pick a move for the side to move. `board` is not changed."""
    rng = rng or random
    if level == "expert":
        import chess_expert
        return chess_expert.choose_move(board, EXPERT_SECONDS, rng=rng)
    max_depth, seconds, random_chance, noise = LEVELS[level]
    legal = list(board.legal_moves)
    if not legal:
        raise ValueError("no legal moves")
    if len(legal) == 1:
        return legal[0]
    if random_chance and rng.random() < random_chance:
        return rng.choice(legal)
    board = board.copy(stack=True)
    deadline = time.monotonic() + seconds
    best_move = None
    # iterative deepening: keep the answer from the last depth that finished in time
    for depth in range(1, max_depth + 1):
        scores = []
        try:
            alpha = -MATE * 2
            for m in _ordered(board):
                board.push(m)
                try:
                    s = -_search(board, depth - 1, -MATE * 2, -alpha, deadline, 1)
                finally:
                    board.pop()
                scores.append((s + (rng.uniform(-noise, noise) if noise else 0), m))
                alpha = max(alpha, s - 1)   # -1 keeps ties visible so noise can choose between equal moves
        except _Timeout:
            break
        best_move = max(scores, key=lambda t: t[0])[1]
        if abs(max(scores, key=lambda t: t[0])[0]) > MATE // 2:
            break   # found a forced mate (or are being mated): searching deeper won't change it
    return best_move or _ordered(board)[0]
