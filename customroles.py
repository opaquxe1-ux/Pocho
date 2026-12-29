"""Custom Discord roles for the support server: who owns them, who co-owns them, and who is wearing them.

Pure Python with no Discord code. The bot makes the real Discord roles; this file only remembers the people.

  * An OWNER and CO-OWNERS manage a role. That is separate from WEARING it (the role being on someone's account).
  * Each role has one SHORTCUT (a short word, like "x") that the people who manage it type in commands.
    A shortcut only has to be unique among the roles one person manages, so two owners can both use "x".
  * `wearers` is who the bot has given the role to. The bot can't list a role's members on its own
    without the privileged members intent, so this is what purge works from.

data = {"roles": {"<discord role id>": {"name", "shortcut", "owner", "co": [uid], "wearers": [uid]}}}
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from typing import Optional

SHORTCUT = re.compile(r"[a-z0-9]{1,12}")
RESERVED = {
    "create", "make", "new", "coown", "uncoown", "transfer", "purge", "delete", "remove", "alias", "edit",
    "info", "list", "help", "give", "take", "me", "all", "none",
    "name", "rename", "color", "colour", "myid",
}
MAX_NAME = 50


class RoleError(Exception):
    """A refusal with a message that is safe to show to people."""


def clean_shortcut(text: str) -> str:
    """The shortcut in its stored form (lower case). Raises RoleError if it isn't allowed."""
    word = (text or "").strip().lower()
    if not SHORTCUT.fullmatch(word):
        raise RoleError("A shortcut is 1 to 12 letters or numbers, with no spaces.")
    if word in RESERVED:
        raise RoleError(f"`{word}` is a command word, so it can't be a shortcut. Pick another.")
    return word


def clean_name(text: str) -> str:
    name = " ".join((text or "").split())
    if not name:
        raise RoleError("Give the role a name.")
    if len(name) > MAX_NAME:
        raise RoleError(f"A role name can be up to {MAX_NAME} characters.")
    return name


COLORS = {
    "red": 0xE74C3C, "orange": 0xE67E22, "yellow": 0xF1C40F, "gold": 0xFFD700, "green": 0x2ECC71, "lime": 0x32CD32, "teal": 0x1ABC9C,
    "cyan": 0x00FFFF, "blue": 0x3498DB, "navy": 0x1F3A93, "purple": 0x9B59B6, "magenta": 0xFF00FF, "pink": 0xFF69B4, "brown": 0x8B4513,
    "white": 0xFFFFFF, "silver": 0xC0C0C0, "grey": 0x95A5A6, "gray": 0x95A5A6, "black": 0x000001,
    "none": 0, "default": 0, "off": 0,
}
# Members pick role names themselves, so a name mustn't make someone look like staff.
STAFF_WORDS = {"admin", "admins", "administrator", "administrators", "mod", "mods", "moderator", "moderators", "owner", "owners",
               "coowner", "staff", "developer", "developers", "manager", "managers"}


def parse_color(text: str) -> int:
    """'#ff8800', 'ff8800', '#f80', 'red' or 'none' -> the colour number. Raises RoleError."""
    word = (text or "").strip().lower()
    if word in COLORS:
        return COLORS[word]
    m = re.fullmatch(r"#?([0-9a-f]{6})|#([0-9a-f]{3})", word)
    if not m:
        raise RoleError("I don't know that colour. Use a code like `#ff8800`, a name like `red`, `blue` or `pink`, or `none`.")
    code = m.group(1) or "".join(c * 2 for c in m.group(2))
    return int(code, 16) or 1       # Discord reads 0 as "no colour", so pure black becomes almost black


def plain(name: str) -> str:
    """A name with fancy letters, accents, case and symbols taken out, for comparing."""
    text = unicodedata.normalize("NFKD", name).casefold()
    return "".join(c if c.isalnum() else " " for c in text if not unicodedata.combining(c))


def check_member_name(name: str, taken: list[str]) -> str:
    """A role name picked by a member: not a staff title, and not the same as another role in the server."""
    name = clean_name(name)
    words = plain(name).split()
    if any(w in STAFF_WORDS for w in words) or "".join(words) in STAFF_WORDS:
        raise RoleError("That name looks like a staff role. Pick another.")
    if name.lstrip().startswith("@") or "".join(words) in ("everyone", "here"):
        raise RoleError("That name isn't allowed. Pick another.")
    same = "".join(words) or name
    if any(("".join(plain(t).split()) or t) == same for t in taken):
        raise RoleError("Another role in this server already has that name. Pick another.")
    return name


class CustomRoles:
    def __init__(self, path: str):
        self.path = path
        self.data: dict = {"roles": {}}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict) and isinstance(loaded.get("roles"), dict):
                self.data["roles"] = loaded["roles"]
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

    # ---- lookups ----
    def get(self, role_id: int) -> Optional[dict]:
        return self.data["roles"].get(str(role_id))

    def level(self, uid: int, role_id: int) -> Optional[str]:
        """'owner', 'co' or None."""
        entry = self.get(role_id)
        if entry is None:
            return None
        if int(uid) == entry["owner"]:
            return "owner"
        if int(uid) in entry.get("co", []):
            return "co"
        return None

    def managed_by(self, uid: int) -> list[tuple[int, dict, str]]:
        """(role id, entry, 'owner' or 'co') for every role this person manages, owned roles first."""
        out = []
        for key, entry in self.data["roles"].items():
            lvl = self.level(uid, int(key))
            if lvl:
                out.append((int(key), entry, lvl))
        out.sort(key=lambda t: (t[2] != "owner", t[1]["shortcut"]))
        return out

    def find(self, uid: int, shortcut: str) -> Optional[tuple[int, dict, str]]:
        """The role this person manages with that shortcut, or None."""
        word = (shortcut or "").strip().lower()
        for role_id, entry, lvl in self.managed_by(uid):
            if entry["shortcut"] == word:
                return role_id, entry, lvl
        return None

    def find_any(self, shortcut: str) -> list[tuple[int, dict]]:
        """Every role with that shortcut (used by the bot owner, who can act on anyone's role)."""
        word = (shortcut or "").strip().lower()
        return [(int(k), e) for k, e in self.data["roles"].items() if e["shortcut"] == word]

    def _check_free(self, uid: int, shortcut: str, ignore: Optional[int] = None) -> None:
        for role_id, entry, _lvl in self.managed_by(uid):
            if entry["shortcut"] == shortcut and role_id != ignore:
                raise RoleError(f"<@{uid}> already manages a role with the shortcut `{shortcut}`.")

    # ---- changes ----
    def create(self, role_id: int, name: str, shortcut: str, owner: int) -> dict:
        shortcut = clean_shortcut(shortcut)
        name = clean_name(name)
        if str(role_id) in self.data["roles"]:
            raise RoleError("That role is already registered.")
        self._check_free(owner, shortcut)
        entry = {"name": name, "shortcut": shortcut, "owner": int(owner), "co": [], "wearers": []}
        self.data["roles"][str(role_id)] = entry
        self._save()
        return entry

    def add_coowner(self, role_id: int, uid: int) -> bool:
        entry = self._entry(role_id)
        uid = int(uid)
        if uid == entry["owner"]:
            raise RoleError(f"<@{uid}> is the owner of this role already.")
        if uid in entry["co"]:
            return False
        self._check_free(uid, entry["shortcut"], ignore=role_id)
        entry["co"].append(uid)
        self._save()
        return True

    def remove_coowner(self, role_id: int, uid: int) -> bool:
        entry = self._entry(role_id)
        if int(uid) not in entry["co"]:
            return False
        entry["co"].remove(int(uid))
        self._save()
        return True

    def transfer(self, role_id: int, new_owner: int) -> None:
        """Ownership moves. Co-owners stay, and nobody's wearing changes."""
        entry = self._entry(role_id)
        new_owner = int(new_owner)
        if new_owner == entry["owner"]:
            raise RoleError(f"<@{new_owner}> already owns this role.")
        # They may already be a co-owner of this very role; that's fine, they just become the owner.
        self._check_free(new_owner, entry["shortcut"], ignore=role_id)
        if new_owner in entry["co"]:
            entry["co"].remove(new_owner)
        entry["owner"] = new_owner
        self._save()

    def set_shortcut(self, role_id: int, shortcut: str) -> str:
        entry = self._entry(role_id)
        shortcut = clean_shortcut(shortcut)
        for uid in [entry["owner"], *entry["co"]]:
            self._check_free(uid, shortcut, ignore=role_id)
        entry["shortcut"] = shortcut
        self._save()
        return shortcut

    def set_name(self, role_id: int, name: str) -> str:
        entry = self._entry(role_id)
        entry["name"] = clean_name(name)
        self._save()
        return entry["name"]

    def add_wearer(self, role_id: int, uid: int) -> None:
        entry = self._entry(role_id)
        if int(uid) not in entry["wearers"]:
            entry["wearers"].append(int(uid))
            self._save()

    def remove_wearer(self, role_id: int, uid: int) -> None:
        entry = self._entry(role_id)
        if int(uid) in entry["wearers"]:
            entry["wearers"].remove(int(uid))
            self._save()

    def clear_wearers(self, role_id: int) -> list[int]:
        entry = self._entry(role_id)
        old = list(entry["wearers"])
        entry["wearers"] = []
        self._save()
        return old

    def delete(self, role_id: int) -> None:
        self._entry(role_id)
        del self.data["roles"][str(role_id)]
        self._save()

    def forget_missing(self, existing_role_ids: set[int]) -> list[int]:
        """Drop roles that someone deleted by hand in Discord. Returns the ids dropped."""
        gone = [int(k) for k in self.data["roles"] if int(k) not in existing_role_ids]
        for role_id in gone:
            del self.data["roles"][str(role_id)]
        if gone:
            self._save()
        return gone

    def _entry(self, role_id: int) -> dict:
        entry = self.get(role_id)
        if entry is None:
            raise RoleError("That role isn't one of the custom roles.")
        entry.setdefault("co", [])
        entry.setdefault("wearers", [])
        return entry
