"""How each player's profile looks, and the pictures they uploaded (no Discord code).

data = {"looks": {uid: {"background": built-in key or "upload", "bg_file", "icon_file": file names, "own_icon": bool,
                        "colors": {part: number}, "opacity": number, "box": bool}},
        "more": {uid: {"active": id, "next": number, "profiles": {id: {"name", "until": free changes end then, "gif": bool, "look": {...}}}}},
        "blocked": [uid], "saved": [file names already in the backup repo]}
"looks" is always what the player shows now. When they switch, it's put away in "more" and the other one comes out.
Id "0" is the normal profile everyone has; the rest are custom ones they made. Players without any aren't in "more".
Pictures are files in `folder`. Their names hold a hash of what's inside, so a new picture is always a new name.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from typing import Optional

MAX_CUSTOM = 5                  # custom profiles each; the pictures have to fit on a small host
NORMAL = "0"


class ProfileStore:
    def __init__(self, path: str, folder: str):
        self.path, self.folder = path, folder
        self.looks: dict = {}
        self.more: dict = {}
        self.blocked: set[int] = set()
        self.saved: set[str] = set()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.looks = dict(data.get("looks") or {})
            self.more = dict(data.get("more") or {})
            self.blocked = {int(u) for u in data.get("blocked") or []}
            self.saved = set(data.get("saved") or [])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")
        for uid, look in self.looks.items():        # from before there were several: an uploaded look becomes the first custom profile
            if uid not in self.more and (look.get("bg_file") or look.get("icon_file")):
                self.more[uid] = {"active": "1", "next": 2, "profiles": {
                    NORMAL: {"name": "Normal", "look": {}}, "1": {"name": "Profile 1", "until": 0, "gif": True, "look": {}}}}

    def _save(self) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"looks": self.looks, "more": self.more, "blocked": sorted(self.blocked), "saved": sorted(self.saved)}, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def look(self, uid: int) -> dict:
        return dict(self.looks.get(str(int(uid)), {}))

    def set(self, uid: int, **changes) -> None:
        """Change some settings. None takes a setting away."""
        look = self.look(uid)
        for key, value in changes.items():
            if value is None:
                look.pop(key, None)
            else:
                look[key] = value
        if look:
            self.looks[str(int(uid))] = look
        else:
            self.looks.pop(str(int(uid)), None)
        self._save()

    def set_color(self, uid: int, part: str, value: Optional[int]) -> None:
        colors = dict(self.look(uid).get("colors") or {})
        if value is None:
            colors.pop(part, None)
        else:
            colors[part] = value
        self.set(uid, colors=colors or None)

    # ---- several profiles
    def profiles(self, uid: int) -> list[dict]:
        """[{"id", "name", "custom", "active", "until", "gif"}], the normal one first."""
        mine = self.more.get(str(int(uid))) or {"active": NORMAL, "profiles": {NORMAL: {"name": "Normal"}}}
        return [{"id": k, "name": p["name"], "custom": k != NORMAL, "active": k == mine["active"], "until": p.get("until", 0), "gif": bool(p.get("gif"))}
                for k, p in mine["profiles"].items()]

    def active(self, uid: int) -> dict:
        return next(p for p in self.profiles(uid) if p["active"])

    def find(self, uid: int, name: str) -> Optional[dict]:
        """By name, whatever the capitals. "2" also finds "Profile 2"."""
        name = name.strip().lower()
        rows = self.profiles(uid)
        return next((p for p in rows if p["name"].lower() == name), None) or next((p for p in rows if p["name"].lower() == f"profile {name}"), None)

    def full(self, uid: int) -> bool:
        return len(self.profiles(uid)) > MAX_CUSTOM

    def create(self, uid: int, name: str = "", free: float = 0, copy: bool = False, now: Optional[float] = None) -> dict:
        """A new custom profile, used right away. `copy` starts it off with the look they have now."""
        key, look = str(int(uid)), self.look(uid)
        mine = self.more.setdefault(key, {"active": NORMAL, "next": 1, "profiles": {NORMAL: {"name": "Normal", "look": {}}}})
        taken = {p["name"].lower() for p in mine["profiles"].values()}
        if not name or name.lower() in taken:
            name = next(f"Profile {n}" for n in range(1, 99) if f"profile {n}" not in taken)
        new = str(mine["next"])
        mine["next"] += 1
        mine["profiles"][new] = {"name": name, "until": (time.time() if now is None else now) + free, "gif": False, "look": look if copy else {}}
        self.switch(uid, new)
        return self.active(uid)

    def switch(self, uid: int, to: str) -> bool:
        key = str(int(uid))
        mine = self.more.get(key)
        if not mine or to not in mine["profiles"]:
            return False
        if to != mine["active"]:
            mine["profiles"][mine["active"]]["look"] = self.look(uid)
            mine["active"] = to
            look, mine["profiles"][to]["look"] = mine["profiles"][to].get("look") or {}, {}
            if look:
                self.looks[key] = look
            else:
                self.looks.pop(key, None)
        self._save()
        return True

    def delete(self, uid: int, which: str) -> bool:
        """Delete a custom profile and its pictures. If it was in use, the normal one comes back."""
        mine = self.more.get(str(int(uid)))
        if not mine or which == NORMAL or which not in mine["profiles"]:
            return False
        if which == mine["active"]:
            self.switch(uid, NORMAL)
        look = mine["profiles"].pop(which).get("look") or {}
        for kind in ("bg", "icon"):
            self._drop(uid, look.get(f"{kind}_file"))
        self._save()
        return True

    def change_active(self, uid: int, **changes) -> None:
        """Change the custom profile in use: name, until or gif."""
        mine = self.more[str(int(uid))]
        mine["profiles"][mine["active"]].update(changes)
        self._save()

    def _looks_of(self, uid: int) -> list[dict]:
        """Every look someone has, the one in use first (the stored ones themselves, not copies)."""
        key = str(int(uid))
        put_away = [p["look"] for p in (self.more.get(key) or {"profiles": {}})["profiles"].values() if p.get("look")]
        return ([self.looks[key]] if key in self.looks else []) + put_away

    def strip(self, uid: int, setting: str, value) -> None:
        """Take a setting off all their profiles, wherever it has this value."""
        for look in self._looks_of(uid):
            if look.get(setting) == value:
                del look[setting]
        self._save()

    # ---- pictures
    def file_path(self, name: str) -> str:
        return os.path.join(self.folder, os.path.basename(name))

    def _drop(self, uid: int, name: Optional[str]) -> None:
        """Delete a picture, unless another of their profiles uses it too."""
        if name and not any(name in (look.get("bg_file"), look.get("icon_file")) for look in self._looks_of(uid)):
            self.saved.discard(name)
            try:
                os.remove(self.file_path(name))
            except OSError:
                pass

    def put_picture(self, uid: int, kind: str, data: bytes) -> None:
        """Keep an uploaded picture and start using it. kind: "bg" or "icon". Raises OSError if the disk refuses."""
        os.makedirs(self.folder, exist_ok=True)
        name = f"profile_{int(uid)}_{kind}_{hashlib.sha256(data).hexdigest()[:12]}.img"
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, self.file_path(name))
        old = self.look(uid).get(f"{kind}_file")
        self.set(uid, **{f"{kind}_file": name}, **({"background": "upload"} if kind == "bg" else {"own_icon": True}))
        if old != name:
            self._drop(uid, old)
            self._save()

    def remove_picture(self, uid: int, kind: str) -> bool:
        look = self.look(uid)
        name = look.get(f"{kind}_file")
        if not name:
            return False
        changes = {f"{kind}_file": None}
        if kind == "bg" and look.get("background") == "upload":
            changes["background"] = None
        if kind == "icon":
            changes["own_icon"] = None
        self.set(uid, **changes)
        self._drop(uid, name)
        self._save()
        return True

    def remove_everywhere(self, uid: int, kind: str) -> bool:
        """For moderators: the uploaded backgrounds or icons of all their profiles."""
        names = set()
        for look in self._looks_of(uid):
            if look.get(f"{kind}_file"):
                names.add(look.pop(f"{kind}_file"))
                if kind == "icon":
                    look.pop("own_icon", None)
                elif look.get("background") == "upload":
                    del look["background"]
        for name in names:
            self._drop(uid, name)
        self._save()
        return bool(names)

    def reset(self, uid: int) -> None:
        for kind in ("bg", "icon"):
            self.remove_picture(uid, kind)
        self.looks.pop(str(int(uid)), None)
        self._save()

    def read(self, name: Optional[str]) -> Optional[bytes]:
        try:
            with open(self.file_path(name), "rb") as f:
                return f.read()
        except (OSError, TypeError):
            return None

    # ---- finished moving cards, so showing the same one again is instant
    CACHE_FILES = 30

    def cached(self, uid: int, key: str) -> Optional[bytes]:
        return self.read(f"cache_{int(uid)}_{key}.gif")

    def cache(self, uid: int, key: str, data: bytes) -> None:
        """Keep one finished card per player, and only the newest ones overall. Losing them costs nothing."""
        try:
            os.makedirs(self.folder, exist_ok=True)
            for name in os.listdir(self.folder):
                if name.startswith(f"cache_{int(uid)}_"):
                    os.remove(self.file_path(name))
            with open(self.file_path(f"cache_{int(uid)}_{key}.gif"), "wb") as f:
                f.write(data)
            old = sorted((n for n in os.listdir(self.folder) if n.startswith("cache_")), key=lambda n: os.path.getmtime(self.file_path(n)))
            for name in old[:-self.CACHE_FILES]:
                os.remove(self.file_path(name))
        except OSError as err:
            print(f"Couldn't cache a profile: {err}")

    # ---- backup
    def files(self) -> list[str]:
        return list(dict.fromkeys(look[k] for uid in {*self.looks, *self.more} for look in self._looks_of(int(uid)) for k in ("bg_file", "icon_file") if look.get(k)))

    def unsaved(self) -> list[str]:
        return [n for n in self.files() if n not in self.saved]

    def mark_saved(self, names) -> None:
        self.saved |= set(names) & set(self.files())
        self._save()

    def block(self, uid: int, on: bool) -> bool:
        """Stop someone from uploading pictures (or allow it again). False if nothing changed."""
        if (uid in self.blocked) == on:
            return False
        (self.blocked.add if on else self.blocked.discard)(int(uid))
        self._save()
        return True
