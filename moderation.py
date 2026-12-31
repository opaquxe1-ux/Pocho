"""Owner moderation: temporary bans and a permanent blacklist. No Discord code here.

The lists are saved to a small JSON file so they survive restarts (as long as the host
keeps the file between restarts).
"""
import json
import os
import re
import tempfile
import time
from typing import Optional

UNITS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "day": 86400, "days": 86400,
}
MAX_BAN_SECONDS = 3650 * 86400  # ten years; use the blacklist for "forever"
DURATION_OK = re.compile(r"(?:\d+[a-z]+)+")
DURATION_PART = re.compile(r"(\d+)([a-z]+)")


def parse_duration(text: str) -> int:
    """'60m' -> 3600, '2h30m' -> 9000, '1 day' -> 86400. Raises ValueError if unclear."""
    cleaned = re.sub(r"\s+", "", text.lower())
    if not DURATION_OK.fullmatch(cleaned):
        raise ValueError("Give a time like `60m`, `30s`, `2h` or `3d`.")
    total = 0
    for number, unit in DURATION_PART.findall(cleaned):
        if unit not in UNITS:
            raise ValueError("Time units are s (seconds), m (minutes), h (hours), d (days).")
        total += int(number) * UNITS[unit]
    if total <= 0:
        raise ValueError("The time has to be more than zero.")
    if total > MAX_BAN_SECONDS:
        raise ValueError("That's too long for a temporary ban. Use `p blacklist` instead.")
    return total


def format_duration(seconds: int) -> str:
    """3700 -> '1h 1m'. Shows the two biggest units."""
    seconds = max(int(seconds), 1)
    parts = []
    for size, label in ((86400, "d"), (3600, "h"), (60, "m"), (1, "s")):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{n}{label}")
    return " ".join(parts[:2])


class Blocklist:
    def __init__(self, path: str):
        self.path = path
        self.blacklisted: set[int] = set()
        self.bans: dict[int, float] = {}  # user id -> unix time the ban ends
        self.load()

    # ---- storage ----

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.blacklisted = {int(u) for u in data.get("blacklist", [])}
            self.bans = {int(u): float(t) for u, t in data.get("bans", {}).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as err:
            print(f"Couldn't read {self.path}: {err}. Starting with empty lists.")

    def save(self) -> bool:
        data = {"blacklist": sorted(self.blacklisted), "bans": {str(u): t for u, t in self.bans.items()}}
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self.path)
            return True
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")
            return False

    # ---- changes ----

    def ban(self, uid: int, seconds: int, now: Optional[float] = None) -> float:
        end = (time.time() if now is None else now) + seconds
        self.bans[uid] = end
        self.save()
        return end

    def unban(self, uid: int) -> bool:
        found = self.bans.pop(uid, None) is not None
        if found:
            self.save()
        return found

    def blacklist(self, uid: int) -> bool:
        """Returns False if they were already blacklisted."""
        if uid in self.blacklisted:
            return False
        self.blacklisted.add(uid)
        self.save()
        return True

    def unblacklist(self, uid: int) -> bool:
        if uid not in self.blacklisted:
            return False
        self.blacklisted.discard(uid)
        self.save()
        return True

    # ---- lookups ----

    def active_bans(self, now: Optional[float] = None) -> dict[int, int]:
        """Current temporary bans as {user id: seconds left}. Drops expired ones."""
        now = time.time() if now is None else now
        expired = [u for u, end in self.bans.items() if end <= now]
        for u in expired:
            del self.bans[u]
        if expired:
            self.save()
        return {u: int(end - now) + 1 for u, end in self.bans.items()}

    def check(self, uid: int, now: Optional[float] = None) -> Optional[tuple[str, int]]:
        """None if the user is free, else ("blacklist", 0) or ("ban", seconds_left)."""
        if uid in self.blacklisted:
            return ("blacklist", 0)
        left = self.active_bans(now).get(uid)
        return ("ban", left) if left else None


class Roles:
    """Roles the owner hands out. "emojis" may add emojis; "tester" is just a badge; "profiles" may remove people's profile pictures."""

    NAMES = ("emojis", "tester", "profiles")

    def __init__(self, path: str):
        self.path = path
        self.members: dict[str, set[int]] = {name: set() for name in self.NAMES}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for name in self.NAMES:
                self.members[name] = {int(u) for u in data.get(name, [])}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as err:
            print(f"Couldn't read {path}: {err}. Starting with no roles.")

    def has(self, role: str, uid: int) -> bool:
        return uid in self.members[role]

    def add(self, role: str, uid: int) -> bool:
        """False if they already had it."""
        if uid in self.members[role]:
            return False
        self.members[role].add(uid)
        self.save()
        return True

    def remove(self, role: str, uid: int) -> bool:
        if uid not in self.members[role]:
            return False
        self.members[role].discard(uid)
        self.save()
        return True

    def save(self) -> bool:
        data = {name: sorted(ids) for name, ids in self.members.items()}
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self.path)
            return True
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")
            return False


class Flags:
    """Small on/off settings that survive a restart (like the owner's no-prefix mode)."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict[str, bool] = {}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data = {str(k): bool(v) for k, v in loaded.items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}.")

    def get(self, name: str) -> bool:
        return self.data.get(name, False)

    def set(self, name: str, value: bool) -> None:
        self.data[name] = bool(value)
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=folder, prefix=".flags-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}.")
