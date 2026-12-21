"""Community victory emojis: players submit a custom Discord emoji, the owner approves it, and then everybody can
pick it by name with `P winemoji <name>`. This file holds the saved lists and the picture download (no Discord code)."""
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from typing import Optional

CUSTOM = re.compile(r"<(a?):(\w{2,32}):(\d{15,25})>")
NAME = re.compile(r"[a-z0-9_]{2,20}")
MAX_BYTES = 256 * 1024
MAX_PENDING_PER_USER = 3
MAX_PER_USER = 5      # approved + waiting, per player (the owner has no limit)
MAX_PENDING = 50
CDN = "https://cdn.discordapp.com/emojis/{id}.{ext}?size=128"


def parse_custom(text: str) -> Optional[tuple[bool, str, int]]:
    """(animated, name, id) of a pasted custom emoji like <:fox:123456789012345678>, or None."""
    m = CUSTOM.fullmatch((text or "").strip())
    return (bool(m.group(1)), m.group(2), int(m.group(3))) if m else None


HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PochoBot/1.0; +https://github.com/opaquxe1-ux/Pocho)", "Accept": "image/*,*/*;q=0.8"}
HOSTS = ("https://cdn.discordapp.com", "https://media.discordapp.net")


def fetch_image(emoji_id: int, animated: bool = False) -> bytes:
    """Blocking: the emoji's picture from Discord's CDN. Raises ValueError with a readable reason.
    Discord refuses requests that carry Python's default User-Agent, so we send our own."""
    ext = "gif" if animated else "png"
    reason = "unknown error"
    for host in HOSTS:
        req = urllib.request.Request(f"{host}/emojis/{int(emoji_id)}.{ext}?size=128", headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 (fixed https hosts, numeric id)
                data = resp.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as err:
            reason = f"Discord answered {err.code}"
            continue
        except Exception as err:
            reason = type(err).__name__
            continue
        if len(data) > MAX_BYTES:
            raise ValueError("That emoji's picture is over 256 KB.")
        return data
    raise ValueError(f"I couldn't download that emoji's picture ({reason}).")


class WinEmojiLibrary:
    """`pending`: requests waiting for the owner. `approved`: name -> the bot's own emoji (token like <:win_fox:123>)."""

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"next": 1, "pending": {}, "approved": {}}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data.update({k: loaded[k] for k in ("next", "pending", "approved") if k in loaded})
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    # ---- reading ----
    def names(self) -> list[str]:
        return sorted(self.data["approved"])

    def token(self, name: str) -> Optional[str]:
        e = self.data["approved"].get(name.lower())
        return e["token"] if e else None

    def name_for_token(self, token: str) -> Optional[str]:
        for name, e in self.data["approved"].items():
            if e["token"] == token:
                return name
        return None

    def approved_tokens(self) -> set:
        return {e["token"] for e in self.data["approved"].values()}

    def request(self, rid: int) -> Optional[dict]:
        return self.data["pending"].get(str(rid))

    def pending(self) -> list[tuple[int, dict]]:
        return sorted((int(k), v) for k, v in self.data["pending"].items())

    def count_for(self, uid: int) -> int:
        """How many emojis this player has: approved ones plus the ones waiting for approval."""
        uid = int(uid)
        return (sum(1 for e in self.data["approved"].values() if e.get("by") == uid)
                + sum(1 for r in self.data["pending"].values() if r["by"] == uid))

    # ---- changing ----
    def submit(self, uid: int, name: str, emoji_id: int, animated: bool, unlimited: bool = False) -> tuple[Optional[str], Optional[int]]:
        """Returns (error, request id)."""
        name = name.lower().strip(":")
        if not NAME.fullmatch(name):
            return "Names can only use lowercase letters, numbers and underscores (2 to 20 characters).", None
        if name in self.data["approved"] or any(r["name"] == name for r in self.data["pending"].values()):
            return f"The name `{name}` is already taken. Pick another name.", None
        if any(r["emoji_id"] == emoji_id for r in self.data["pending"].values()) or \
                any(e["source_id"] == emoji_id for e in self.data["approved"].values()):
            return "That emoji has already been submitted.", None
        if not unlimited and self.count_for(uid) >= MAX_PER_USER:
            return f"You already have {MAX_PER_USER} community emojis (approved plus waiting). That's the limit per player.", None
        if sum(1 for r in self.data["pending"].values() if r["by"] == uid) >= MAX_PENDING_PER_USER:
            return f"You already have {MAX_PENDING_PER_USER} emojis waiting for approval. Wait for the owner to decide.", None
        if len(self.data["pending"]) >= MAX_PENDING:
            return "There are too many requests waiting right now. Try again later.", None
        rid = int(self.data["next"])
        self.data["next"] = rid + 1
        self.data["pending"][str(rid)] = {"by": int(uid), "name": name, "emoji_id": int(emoji_id), "animated": bool(animated)}
        self._save()
        return None, rid

    def approve(self, rid: int, token: str, app_emoji_id: int) -> Optional[dict]:
        req = self.data["pending"].pop(str(rid), None)
        if req is None:
            return None
        self.data["approved"][req["name"]] = {"token": token, "id": int(app_emoji_id), "by": req["by"], "source_id": req["emoji_id"]}
        self._save()
        return req

    def reject(self, rid: int) -> Optional[dict]:
        req = self.data["pending"].pop(str(rid), None)
        if req is not None:
            self._save()
        return req

    def remove(self, name: str) -> Optional[dict]:
        e = self.data["approved"].pop(name.lower(), None)
        if e is not None:
            self._save()
        return e
