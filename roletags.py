"""Tags that come from Discord roles in the support server, plus each person's choice of which one to show.

Pure Python, no Discord code.
data = {"tags": {key: {"role": role id, "label": "Server Manager", "support": bool}},
        "choice": {user id: key or "none"}}
`support` True means the tag only shows in the support server itself.
Emoji slot for a tag: pocho_tag_<key> (the owner adds it with `P addemoji`).
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from typing import Optional

KEY = re.compile(r"[a-z0-9]{1,12}")
RESERVED = {"none", "auto", "owner", "dev", "developer", "tester", "list", "add", "remove"}


class TagError(Exception):
    pass


def slot_for(key: str) -> str:
    return f"pocho_tag_{key}"


class RoleTags:
    def __init__(self, path: str):
        self.path = path
        self.tags: dict = {}
        self.choices: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.tags = loaded.get("tags", {}) or {}
                self.choices = loaded.get("choice", {}) or {}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"tags": self.tags, "choice": self.choices}, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")

    def add(self, key: str, role_id: int, label: str, support: bool) -> None:
        key = (key or "").strip().lower()
        if not KEY.fullmatch(key) or key in RESERVED:
            raise TagError("A tag key is 1 to 12 letters or numbers, and can't be a command word like `none` or `owner`.")
        label = " ".join((label or "").split()) or key.title()
        if len(label) > 24:
            raise TagError("A tag label can be up to 24 characters.")
        self.tags[key] = {"role": int(role_id), "label": label, "support": bool(support)}
        self._save()

    def remove(self, key: str) -> bool:
        if (key or "").lower() not in self.tags:
            return False
        del self.tags[key.lower()]
        for uid in [u for u, c in self.choices.items() if c == key.lower()]:
            del self.choices[uid]
        self._save()
        return True

    def choice(self, uid: int) -> Optional[str]:
        return self.choices.get(str(int(uid)))

    def choose(self, uid: int, key: Optional[str]) -> None:
        """key is a tag key, 'none', or None for automatic."""
        if key is None:
            self.choices.pop(str(int(uid)), None)
        else:
            self.choices[str(int(uid))] = key
        self._save()
