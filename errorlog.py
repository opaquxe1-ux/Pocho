"""A small saved log of what went wrong, for the owner's `P debug` (no Discord code).

Each entry keeps the kind of error, a cleaned-up message, where in the code it happened and how many
times it repeated. Passwords and tokens are blanked out before anything is stored or shown.
The log is saved to a file, so it survives restarts and updates.
"""
import json
import os
import re
import tempfile
import time
import traceback
from typing import Optional

KEEP = 20            # entries kept
MESSAGE_CHARS = 160  # longest message kept

SECRET_PATTERNS = [
    re.compile(r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{10,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{10,}"),
    re.compile(r"[A-Za-z0-9_-]{23,28}\.[A-Za-z0-9_-]{6,7}\.[A-Za-z0-9_-]{27,}"),   # a Discord bot token
    re.compile(r"(?i)\b(token|secret|password|authorization|bearer)(\s*[=:]\s*|\s+)(?=\S*\d)\S+"),
]


def _secret_values() -> list[str]:
    out = []
    for key, value in os.environ.items():
        if value and len(value) >= 8 and any(w in key.upper() for w in ("TOKEN", "SECRET", "KEY", "PASSWORD")):
            out.append(value)
    return out


def clean(text: str) -> str:
    """One short line with every secret blanked out."""
    for value in _secret_values():
        text = text.replace(value, "[hidden]")
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) + m.group(2) + "[hidden]") if m.lastindex and m.lastindex >= 2 else "[hidden]", text)
    text = " ".join(text.split())
    return text[:MESSAGE_CHARS] + ("…" if len(text) > MESSAGE_CHARS else "")


def location(err: Optional[BaseException]) -> str:
    """Where the error happened in the bot's own code: 'bot_chess.py:623 chess_play' (or '')."""
    if err is None or err.__traceback__ is None:
        return ""
    here = os.path.dirname(os.path.abspath(__file__))
    best = ""
    for frame in traceback.extract_tb(err.__traceback__):
        path = os.path.abspath(frame.filename)
        if os.path.dirname(path) == here:
            best = f"{os.path.basename(path)}:{frame.lineno} {frame.name}"
    return best


class ErrorLog:
    def __init__(self, path: str):
        self.path = path
        self.entries: list[dict] = []   # oldest first
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, list):
                self.entries = [e for e in loaded if isinstance(e, dict) and "where" in e][-KEEP:]
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        try:
            directory = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.entries, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def record(self, where: str, err: Optional[BaseException], ctx: str = "") -> None:
        kind = type(err).__name__ if err is not None else "Error"
        msg = clean(str(err)) if err is not None else ""
        loc = location(err)
        now = time.time()
        for entry in self.entries:
            if (entry["where"], entry["kind"], entry.get("msg", ""), entry.get("loc", "")) == (where, kind, msg, loc):
                entry["n"] = entry.get("n", 1) + 1
                entry["t"] = now
                entry["ctx"] = ctx or entry.get("ctx", "")
                self.entries.remove(entry)
                self.entries.append(entry)
                break
        else:
            self.entries.append({"t": now, "where": where, "kind": kind, "msg": msg, "loc": loc, "ctx": ctx, "n": 1})
            del self.entries[:-KEEP]
        self._save()

    def clear(self) -> int:
        n = len(self.entries)
        self.entries = []
        self._save()
        return n
