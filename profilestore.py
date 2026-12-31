"""How each player's profile looks, and the pictures they uploaded (no Discord code).

data = {"looks": {uid: {"background": built-in key or "upload", "bg_file", "icon_file": file names, "own_icon": bool,
                        "colors": {part: number}, "opacity": number, "box": bool}},
        "blocked": [uid], "saved": [file names already in the backup repo]}
Pictures are files in `folder`. Their names hold a hash of what's inside, so a new picture is always a new name.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from typing import Optional


class ProfileStore:
    def __init__(self, path: str, folder: str):
        self.path, self.folder = path, folder
        self.looks: dict = {}
        self.blocked: set[int] = set()
        self.saved: set[str] = set()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.looks = dict(data.get("looks") or {})
            self.blocked = {int(u) for u in data.get("blocked") or []}
            self.saved = set(data.get("saved") or [])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"looks": self.looks, "blocked": sorted(self.blocked), "saved": sorted(self.saved)}, f)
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

    # ---- pictures
    def file_path(self, name: str) -> str:
        return os.path.join(self.folder, os.path.basename(name))

    def _drop(self, name: Optional[str]) -> None:
        if name:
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
            self._drop(old)
            self._save()

    def remove_picture(self, uid: int, kind: str) -> bool:
        look = self.look(uid)
        name = look.get(f"{kind}_file")
        if not name:
            return False
        self._drop(name)
        changes = {f"{kind}_file": None}
        if kind == "bg" and look.get("background") == "upload":
            changes["background"] = None
        if kind == "icon":
            changes["own_icon"] = None
        self.set(uid, **changes)
        return True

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
        return [look[k] for look in list(self.looks.values()) for k in ("bg_file", "icon_file") if look.get(k)]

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
