"""Chess: a game wrapper around the python-chess library, plus saved stats (no Discord code)."""
import json
import os
import re
import tempfile
import time
from typing import Optional

try:
    import chess
    AVAILABLE = True
except ImportError:  # the host hasn't installed it yet; the bot still starts and says so
    chess = None
    AVAILABLE = False

# What a typed move can look like: SAN (e4, Nf3, exd5, O-O, e8=Q+) or coordinates (e2e4, e7e8q).
MOVE_RE = re.compile(
    r"^(?:[O0]-[O0](?:-[O0])?[+#]?|[KQRBNkqrn]?[a-h]?[1-8]?[x:]?[a-h][1-8](?:=?[QRBNqrbn])?[+#]?[!?]*|[a-h][1-8][a-h][1-8][qrbnQRBN]?)$"
)


class ChessError(Exception):
    """A move or action that can't be done; the text is shown to the player."""


class ChessTimeout(ChessError):
    """The player to move ran out of time; the game is now over."""


MAX_MINUTES, MAX_WINDOW, MAX_INCREMENT = 180, 600, 600


def make_clock(minutes: int, window: int, increment: int) -> Optional[dict]:
    """Timed-game settings. `minutes` is each player's total time; a move made in under `window` seconds
    earns `increment` seconds back. 0 minutes means no clock; a 0 window or 0 increment means no bonus."""
    if not (0 <= minutes <= MAX_MINUTES and 0 <= window <= MAX_WINDOW and 0 <= increment <= MAX_INCREMENT):
        raise ChessError(f"Minutes must be 0 to {MAX_MINUTES}, seconds 0 to {MAX_WINDOW} and increment 0 to {MAX_INCREMENT}.")
    if minutes == 0:
        return None
    return {"minutes": minutes, "window": window, "increment": increment}


def clock_text(clock: Optional[dict]) -> str:
    if not clock:
        return "no clock"
    text = f"{clock['minutes']} min each"
    if clock["window"] and clock["increment"]:
        text += f", +{clock['increment']}s for every move made in under {clock['window']}s"
    return text


def format_clock(seconds: float) -> str:
    seconds = max(0, int(seconds + 0.999))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def looks_like_move(text: str) -> bool:
    return bool(MOVE_RE.match(text.strip()))


def normalize_san(raw: str) -> str:
    """python-chess wants capital piece letters and '=Q' for promotions; people type 'nf3' and 'e8q'."""
    san = raw
    if san[:1] in ("k", "q", "r", "n") and len(san) > 2:
        san = san[0].upper() + san[1:]
    m = re.search(r"([a-h][18])=?([qrbnQRBN])([+#]?)$", san)
    if m:
        san = san[:m.start()] + f"{m.group(1)}={m.group(2).upper()}{m.group(3)}"
    return san


def parse_san_loose(board, san: str):
    """A small 'b' is a pawn from the b-file first. If no pawn can do that, try it as a bishop ('be7' -> 'Be7')."""
    try:
        return board.parse_san(san)
    except (chess.InvalidMoveError, chess.IllegalMoveError):
        if san[:1] != "b" or len(san) < 3:
            raise
        return board.parse_san("B" + san[1:])


def clean_move(text: str) -> str:
    """Tolerate zeros for castling, a capture colon, and a lower-case piece letter like 'nf3'."""
    t = text.strip().replace("0-0-0", "O-O-O").replace("0-0", "O-O").replace(":", "x").rstrip("!?")
    return t


class ChessGame:
    def __init__(self, white: int, black: int, channel_id: int, now: Optional[float] = None,
                 clock: Optional[dict] = None):
        if not AVAILABLE:
            raise ChessError("Chess needs a library the host doesn't have yet. Redeploy the bot once on the host.")
        self.white, self.black = white, black
        self.channel_id = channel_id
        self.board = chess.Board()
        self.moves: list[str] = []            # UCI strings, so a saved game can be replayed
        self.draw_offer: Optional[int] = None  # user id of whoever offered
        self.result: Optional[str] = None      # white | black | draw
        self.reason = ""
        self.started = time.time() if now is None else now
        self.last = self.started
        self.msg_id: Optional[int] = None
        self.msg_channel: Optional[int] = None
        self.clock = clock
        total = float(clock["minutes"] * 60) if clock else 0.0
        self.time_left = {True: total, False: total}   # seconds left per colour, as of the last move
        self.turn_start = self.started

    # ---- who ----
    @property
    def players(self) -> tuple[int, int]:
        return self.white, self.black

    def side_of(self, uid: int) -> Optional[bool]:
        if uid == self.white:
            return chess.WHITE
        if uid == self.black:
            return chess.BLACK
        return None

    @property
    def to_move(self) -> int:
        return self.white if self.board.turn == chess.WHITE else self.black

    def opponent(self, uid: int) -> int:
        return self.black if uid == self.white else self.white

    @property
    def over(self) -> bool:
        return self.result is not None

    @property
    def timed(self) -> bool:
        return self.clock is not None

    @property
    def view_white(self) -> bool:
        """Which side the board picture is drawn from: whoever is to move (the human, against the bot)."""
        if self.over:
            return True
        if self.white < 0:
            return False
        if self.black < 0:
            return True
        return self.board.turn == chess.WHITE

    def remaining(self, color: bool, now: Optional[float] = None) -> float:
        """Seconds left for `color`; the player to move is still using their clock."""
        now = time.time() if now is None else now
        left = self.time_left[color]
        if self.timed and not self.over and color == self.board.turn:
            left -= max(0.0, now - self.turn_start)
        return left

    def flag_if_out_of_time(self, now: Optional[float] = None) -> bool:
        """End the game if the player to move has used up their clock. True if it ended."""
        if not self.timed or self.over or self.remaining(self.board.turn, now) > 0:
            return False
        self.result = "black" if self.board.turn == chess.WHITE else "white"
        self.reason = "running out of time"
        self.time_left[self.board.turn] = 0.0
        return True

    @property
    def winner(self) -> Optional[int]:
        return {"white": self.white, "black": self.black}.get(self.result or "")

    # ---- moves ----
    def move(self, uid: int, text: str, now: Optional[float] = None) -> str:
        """Play a move for `uid`. Returns the move in standard notation (like 'Nf3+')."""
        now = time.time() if now is None else now
        if self.over:
            raise ChessError("This game is over.")
        if self.side_of(uid) is None:
            raise ChessError("You're not playing in this game.")
        if uid != self.to_move:
            raise ChessError("It's not your turn.")
        if self.flag_if_out_of_time(now):
            raise ChessTimeout("⏰ You ran out of time.")
        raw = clean_move(text)
        try:
            if re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbnQRBN]?", raw):
                mv = chess.Move.from_uci(raw.lower())
                if mv not in self.board.legal_moves:
                    raise ValueError("illegal")
            else:
                mv = parse_san_loose(self.board, normalize_san(raw))
        except chess.AmbiguousMoveError:
            raise ChessError(f"`{text}` could mean more than one piece. Add the file or rank, like `Nbd2` or `R1e2`.") from None
        except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError):
            raise ChessError(f"`{text.strip()}` isn't a legal move here.") from None
        shown = self.board.san(mv)
        if self.timed:
            mover = self.board.turn
            took = max(0.0, now - self.turn_start)
            self.time_left[mover] -= took
            if self.clock["window"] and self.clock["increment"] and took < self.clock["window"]:
                self.time_left[mover] += self.clock["increment"]
        self.board.push(mv)
        self.turn_start = now
        self.moves.append(mv.uci())
        self.draw_offer = None
        self.last = now
        outcome = self.board.outcome(claim_draw=True)
        if outcome is not None:
            if outcome.winner is None:
                self.result = "draw"
            else:
                self.result = "white" if outcome.winner == chess.WHITE else "black"
            self.reason = {
                "CHECKMATE": "checkmate", "STALEMATE": "stalemate", "INSUFFICIENT_MATERIAL": "insufficient material",
                "FIVEFOLD_REPETITION": "repetition", "THREEFOLD_REPETITION": "threefold repetition",
                "SEVENTYFIVE_MOVES": "the 75-move rule", "FIFTY_MOVES": "the 50-move rule",
            }.get(outcome.termination.name, outcome.termination.name.lower().replace("_", " "))
        return shown

    def resign(self, uid: int) -> None:
        side = self.side_of(uid)
        if side is None:
            raise ChessError("You're not playing in this game.")
        if self.over:
            raise ChessError("This game is over.")
        self.result = "black" if side == chess.WHITE else "white"
        self.reason = "resignation"

    def offer_draw(self, uid: int) -> str:
        """Offer a draw, or accept the other player's offer. Returns 'offered' or 'accepted'."""
        if self.side_of(uid) is None:
            raise ChessError("You're not playing in this game.")
        if self.over:
            raise ChessError("This game is over.")
        if self.draw_offer is not None and self.draw_offer != uid:
            self.result, self.reason = "draw", "agreement"
            return "accepted"
        if self.draw_offer == uid:
            raise ChessError("You've already offered a draw. Waiting for your opponent.")
        self.draw_offer = uid
        return "offered"

    def decline_draw(self, uid: int) -> bool:
        if self.draw_offer is not None and self.draw_offer != uid and self.side_of(uid) is not None:
            self.draw_offer = None
            return True
        return False

    def forfeit_idle(self, idle_seconds: float, now: Optional[float] = None) -> bool:
        """End the game when the player to move has gone quiet for too long. True if it ended."""
        now = time.time() if now is None else now
        if self.over or now - self.last < idle_seconds:
            return False
        self.result = "black" if self.board.turn == chess.WHITE else "white"
        self.reason = "running out of time"
        return True

    # ---- text ----
    @property
    def in_check(self) -> bool:
        return not self.over and self.board.is_check()

    def move_list(self, limit: int = 12) -> str:
        """The last few moves as '7. Nf3 Nc6 8. Bb5 a6'."""
        replay = chess.Board()
        sans = []
        for uci in self.moves:
            mv = chess.Move.from_uci(uci)
            sans.append(replay.san(mv))
            replay.push(mv)
        start = max(0, len(sans) - limit)
        if start % 2 == 1:
            start -= 1 if start > 0 else 0
        parts = []
        for i in range(start, len(sans)):
            if i % 2 == 0:
                parts.append(f"{i // 2 + 1}. {sans[i]}")
            elif i == start:
                parts.append(f"{i // 2 + 1}... {sans[i]}")
            else:
                parts.append(sans[i])
        return " ".join(parts)

    # ---- saving ----
    def to_dict(self) -> dict:
        return {
            "white": self.white, "black": self.black, "channel": self.channel_id, "moves": self.moves,
            "draw_offer": self.draw_offer, "started": self.started, "last": self.last,
            "clock": self.clock, "left_white": self.time_left[True], "left_black": self.time_left[False],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ChessGame":
        clock = d.get("clock")
        if clock is not None:
            clock = make_clock(int(clock["minutes"]), int(clock["window"]), int(clock["increment"]))
        g = cls(int(d["white"]), int(d["black"]), int(d["channel"]), now=float(d.get("started", time.time())), clock=clock)
        for uci in d.get("moves", []):
            mv = chess.Move.from_uci(uci)
            if mv not in g.board.legal_moves:
                raise ChessError("saved game is corrupt")
            g.board.push(mv)
            g.moves.append(uci)
        g.draw_offer = d.get("draw_offer")
        g.last = float(d.get("last", g.started))
        if clock is not None:
            g.time_left = {True: float(d["left_white"]), False: float(d["left_black"])}
        g.turn_start = time.time()   # a restart doesn't cost anyone clock time
        return g


class ChessStore:
    """Games in progress, saved after every change so a restart or redeploy doesn't lose them."""

    def __init__(self, path: str):
        self.path = path

    def load(self) -> list[ChessGame]:
        games = []
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as err:
            print(f"Couldn't read {self.path}: {err}. Starting with no chess games.")
            return []
        for d in data if isinstance(data, list) else []:
            try:
                games.append(ChessGame.from_dict(d))
            except (ChessError, KeyError, ValueError, TypeError):
                continue
        return games

    def save(self, games) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump([g.to_dict() for g in games if not g.over], f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")


class ChessStats:
    """Wins, losses and draws per player. One small JSON file."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def record(self, white: int, black: int, result: str) -> None:
        for uid, outcome in ((white, "win" if result == "white" else "loss" if result == "black" else "draw"),
                             (black, "win" if result == "black" else "loss" if result == "white" else "draw")):
            e = self.data.setdefault(str(int(uid)), {"wins": 0, "losses": 0, "draws": 0})
            e[{"win": "wins", "loss": "losses", "draw": "draws"}[outcome]] += 1
        self._save()

    def get(self, uid: int) -> dict:
        e = self.data.get(str(int(uid)), {})
        return {"wins": e.get("wins", 0), "losses": e.get("losses", 0), "draws": e.get("draws", 0)}

    def leaderboard(self, limit: int = 10) -> list[tuple[int, int, int, int]]:
        """(user id, wins, losses, draws), most wins first."""
        rows = [(int(u), e.get("wins", 0), e.get("losses", 0), e.get("draws", 0)) for u, e in self.data.items()
                if e.get("wins", 0) or e.get("losses", 0) or e.get("draws", 0)]
        rows.sort(key=lambda r: (-r[1], r[2], -r[3], r[0]))
        return rows[:limit]


DEFAULT_TIMED = (15, 30, 15)   # minutes, bonus window in seconds, increment in seconds


class ChessSettings:
    """Each player's saved timed-game settings (used when they start a timed game)."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Using defaults.")

    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def get(self, uid: int) -> dict:
        m, w, i = DEFAULT_TIMED
        try:
            m, w, i = (int(x) for x in self.data.get(str(int(uid)), DEFAULT_TIMED))
            return make_clock(m, w, i) or make_clock(*DEFAULT_TIMED)
        except (ChessError, ValueError, TypeError):
            return make_clock(*DEFAULT_TIMED)

    def set(self, uid: int, minutes: int, window: int, increment: int) -> dict:
        if minutes < 1:
            raise ChessError("A timed game needs at least 1 minute per player.")
        clock = make_clock(minutes, window, increment)
        self.data[str(int(uid))] = [minutes, window, increment]
        self._save()
        return clock

    def reset(self, uid: int) -> dict:
        self.data.pop(str(int(uid)), None)
        self._save()
        return make_clock(*DEFAULT_TIMED)
