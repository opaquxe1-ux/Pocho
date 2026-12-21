"""Cosmetics: who owns, shares and wears which skin (no Discord code).

The bot owner owns every cosmetic. For each cosmetic they can:
  * give someone ACCESS (that person can equip and unequip it),
  * make someone a CO-OWNER (can also give and remove access for others),
and take either away at any time. Only the owner can make or remove co-owners.
Default cosmetics (like the plain chess board) are free for everyone.
"""
import json
import os
import re
import tempfile
from typing import Optional

# The sections of `P inv`, in order. Games with no cosmetics yet still get a section.
GAMES = {
    "chess": ("♟️", "Chess"),
    "ms": ("💣", "Minesweeper"),
    "4row": ("🔴", "4 in a Row"),
    "pocho": ("🃏", "Pocho"),
}
GAME_ALIASES = {
    "chess": "chess", "ms": "ms", "4row": "4row", "fourrow": "4row", "mines": "ms", "minesweeper": "ms", "pocho": "pocho", "uno": "pocho",
}

# id -> details. `default` ones are free for everyone and can't be shared or removed.
ITEMS = {
    "classic": {"game": "chess", "name": "Classic", "default": True, "animated": False,
                "desc": "The normal brown board."},
    "galaxy": {"game": "chess", "name": "Galaxy", "default": False, "animated": True,
               "desc": "Animated starry nebula board with glowing pieces; your moves glide."},
    "binary": {"game": "chess", "name": "Binary", "default": False, "animated": True,
               "desc": "Animated terminal board: falling 0s and 1s and green glowing pieces."},
    # `badge`: everyone holding that role badge (P make @user tester) can use it, no sharing needed
    "near": {"game": "chess", "name": "Near", "default": False, "animated": False,
             "desc": "A manga panel behind the board: the art shows through the light squares."},
    "lava": {"game": "chess", "name": "Lava", "default": False, "animated": True,
             "desc": "Animated molten board: glowing embers rise behind fiery pieces."},
    "neon": {"game": "chess", "name": "Neon", "default": False, "animated": True,
             "desc": "Animated neon board: a pink and cyan grid with a light bar sweeping down."},
    "sakura": {"game": "chess", "name": "Sakura", "default": False, "animated": True,
               "desc": "Animated cherry-blossom board: petals drift down over soft pink squares."},
    "ice": {"game": "chess", "name": "Ice", "default": False, "animated": True,
            "desc": "Animated frozen board: snow falls over icy blue squares."},
    "tester": {"game": "chess", "name": "Tester", "default": False, "animated": True, "badge": "tester",
               "desc": "Animated debug-console board: scrolling PASS/FAIL logs, a typed PASS tag on your last move. A thank-you to the testers."},
}


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def find_item(name: str, game: Optional[str] = None) -> Optional[str]:
    """The id of the cosmetic called `name` (id or display name, any case), or None."""
    key = norm(name)
    for item_id, info in ITEMS.items():
        if game is not None and info["game"] != game:
            continue
        if key in (norm(item_id), norm(info["name"])):
            return item_id
    return None


def default_for(game: str) -> Optional[str]:
    for item_id, info in ITEMS.items():
        if info["game"] == game and info["default"]:
            return item_id
    return None


class Cosmetics:
    """data = {"access": {item: {"co": [uid], "users": [uid]}}, "equipped": {uid: {game: item}}}"""

    def __init__(self, path: str, owner_id: int, has_badge=None):
        self.path = path
        self.owner_id = int(owner_id)
        self.has_badge = has_badge or (lambda badge, uid: False)   # (badge name, user id) -> bool
        self.data: dict = {"access": {}, "equipped": {}}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data["access"] = loaded.get("access", {}) or {}
                self.data["equipped"] = loaded.get("equipped", {}) or {}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    # ---- saving ----
    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def _entry(self, item: str) -> dict:
        entry = self.data["access"].setdefault(item, {"co": [], "users": []})
        entry.setdefault("co", [])
        entry.setdefault("users", [])
        return entry

    # ---- who is what ----
    def role(self, uid: int, item: str) -> Optional[str]:
        """'owner', 'coowner', 'access', 'free' (a default cosmetic) or None (can't use it)."""
        info = ITEMS.get(item)
        if info is None:
            return None
        if int(uid) == self.owner_id:
            return "owner"
        if info["default"]:
            return "free"
        entry = self.data["access"].get(item, {})
        if int(uid) in entry.get("co", []):
            return "coowner"
        if int(uid) in entry.get("users", []):
            return "access"
        if info.get("badge") and self.has_badge(info["badge"], int(uid)):
            return "badge"
        return None

    def can_use(self, uid: int, item: str) -> bool:
        return self.role(uid, item) is not None

    def can_share(self, uid: int, item: str) -> bool:
        return self.role(uid, item) in ("owner", "coowner") and not ITEMS[item]["default"]

    def coowners(self, item: str) -> list[int]:
        return list(self.data["access"].get(item, {}).get("co", []))

    def users(self, item: str) -> list[int]:
        return list(self.data["access"].get(item, {}).get("users", []))

    def owned_by(self, uid: int, game: str) -> list[str]:
        """Cosmetics of a game that this person can use, defaults first."""
        items = [i for i, info in ITEMS.items() if info["game"] == game and self.can_use(uid, i)]
        return sorted(items, key=lambda i: (not ITEMS[i]["default"], ITEMS[i]["name"]))

    # ---- sharing ----
    def grant(self, item: str, uid: int) -> bool:
        """Give access. False if they already could use it."""
        if self.role(uid, item) in ("owner", "coowner", "access", "free"):
            return False
        self._entry(item)["users"].append(int(uid))
        self._save()
        return True

    def revoke(self, item: str, uid: int, remove_coowner: bool) -> Optional[str]:
        """Take access away. Returns what they were ('access'/'coowner'), or None if they had nothing.
        A co-owner is only removed when `remove_coowner` is true (the owner doing it)."""
        entry = self._entry(item)
        uid = int(uid)
        was = None
        if uid in entry["co"]:
            if not remove_coowner:
                return "coowner-protected"
            entry["co"].remove(uid)
            was = "coowner"
        if uid in entry["users"]:
            entry["users"].remove(uid)
            was = was or "access"
        if was:
            self._unequip_if_locked(uid, item)
            self._save()
        return was

    def purge(self, item: str) -> list[int]:
        """Take access away from everyone except co-owners (and the owner). Returns who lost it."""
        entry = self._entry(item)
        removed = [u for u in entry["users"] if u not in entry["co"]]
        entry["users"] = [u for u in entry["users"] if u in entry["co"]]
        for uid in removed:
            self._unequip_if_locked(uid, item)
        if removed:
            self._save()
        return removed

    def make_coowner(self, item: str, uid: int) -> bool:
        entry = self._entry(item)
        uid = int(uid)
        if uid in entry["co"]:
            return False
        entry["co"].append(uid)
        if uid not in entry["users"]:
            entry["users"].append(uid)
        self._save()
        return True

    def remove_coowner(self, item: str, uid: int) -> bool:
        """Back to plain access (they keep wearing it; `revoke` takes that away too)."""
        entry = self._entry(item)
        uid = int(uid)
        if uid not in entry["co"]:
            return False
        entry["co"].remove(uid)
        if uid not in entry["users"]:
            entry["users"].append(uid)
        self._save()
        return True

    # ---- wearing ----
    def equipped(self, uid: int, game: str) -> Optional[str]:
        """What this person wears in a game: the skin they chose if they can still use it, else the default."""
        item = self.data["equipped"].get(str(int(uid)), {}).get(game)
        if item in ITEMS and ITEMS[item]["game"] == game and self.can_use(uid, item):
            return item
        return default_for(game)

    def equip(self, uid: int, item: str) -> None:
        game = ITEMS[item]["game"]
        mine = self.data["equipped"].setdefault(str(int(uid)), {})
        if ITEMS[item]["default"]:
            mine.pop(game, None)
        else:
            mine[game] = item
        self._save()

    def unequip(self, uid: int, game: str) -> bool:
        mine = self.data["equipped"].get(str(int(uid)), {})
        had = game in mine
        mine.pop(game, None)
        if had:
            self._save()
        return had

    def _unequip_if_locked(self, uid: int, item: str) -> None:
        mine = self.data["equipped"].get(str(int(uid)), {})
        game = ITEMS[item]["game"]
        if mine.get(game) == item and not self.can_use(uid, item):
            mine.pop(game, None)

    def skin_for_players(self, uids: list[int], game: str) -> str:
        """A shared board uses the skin of the first player (White first) who has one equipped."""
        default = default_for(game)
        for uid in uids:
            item = self.equipped(uid, game)
            if item and item != default:
                return item
        return default
