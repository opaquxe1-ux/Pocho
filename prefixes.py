"""Per-server command prefixes (no Discord code)."""
import json
import os
import re
import tempfile
from typing import Optional

DEFAULT_PREFIX = "P"
MAX_PREFIX_LENGTH = 5
BAD_CHARS = set("`@#<>/\\")  # would break formatting, mentions or slash commands


def check_prefix(text: str) -> tuple[Optional[str], str]:
    """Returns (error, cleaned prefix)."""
    p = text.strip()
    if not p:
        return "Give me the new prefix, like `!` or `pc`.", ""
    if len(p) > MAX_PREFIX_LENGTH:
        return f"A prefix can be at most {MAX_PREFIX_LENGTH} characters.", ""
    if any(ch.isspace() for ch in p):
        return "A prefix can't contain spaces.", ""
    if any(ch in BAD_CHARS for ch in p):
        return "A prefix can't contain these: ` @ # < > / \\", ""
    return None, p


def command_regex(prefix: str) -> "re.Pattern[str]":
    """Letters/digits (like "P" or "pc") need a space before the command ("P draw");
    symbols (like "!" or ".") don't ("!draw")."""
    gap = r"\s+" if prefix[-1].isalnum() else r"\s*"
    return re.compile(rf"^{re.escape(prefix)}{gap}(\w+)\s*(.*)$", re.IGNORECASE | re.DOTALL)


def spaced(prefix: str) -> str:
    """How to show it in help text, ready to put in front of a command: "P " or "!"."""
    return prefix + (" " if prefix[-1].isalnum() else "")


class Prefixes:
    def __init__(self, path: str):
        self.path = path
        self.data: dict[str, str] = {}
        self._regex: dict[str, "re.Pattern[str]"] = {}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data = {str(k): v for k, v in loaded.items() if isinstance(v, str) and not check_prefix(v)[0]}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}.")

    def get(self, guild_id: Optional[int]) -> str:
        return self.data.get(str(guild_id), DEFAULT_PREFIX)

    def regex(self, guild_id: Optional[int]) -> "re.Pattern[str]":
        p = self.get(guild_id)
        if p not in self._regex:
            self._regex[p] = command_regex(p)
        return self._regex[p]

    def set(self, guild_id: int, prefix: str) -> None:
        if prefix == DEFAULT_PREFIX:
            self.data.pop(str(guild_id), None)
        else:
            self.data[str(guild_id)] = prefix
        self._save()

    def reset(self, guild_id: int) -> None:
        self.data.pop(str(guild_id), None)
        self._save()

    def _save(self) -> None:
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=folder, prefix=".prefixes-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}.")
