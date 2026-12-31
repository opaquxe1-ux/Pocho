"""What the owner changed in `P panel` (no Discord code).

data = {"values": {setting: number}, "off": {game: message for players},
        "items": {"icon:foxy": {"name", "price", "file": picture or None, "saved": in the backup repo already}}, "hidden": ["icon:ghost"]}
"""
from __future__ import annotations

import json
import os
import tempfile


class PanelStore:
    def __init__(self, path: str):
        self.path = path
        self.values: dict[str, int] = {}
        self.off: dict[str, str] = {}
        self.items: dict[str, dict] = {}
        self.hidden: list[str] = []
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.values = {str(k): int(v) for k, v in (data.get("values") or {}).items()}
            self.off = {str(k): str(v) for k, v in (data.get("off") or {}).items()}
            self.items = {k: v for k, v in (data.get("items") or {}).items() if ":" in k and {"name", "price"} <= set(v)}
            self.hidden = [str(x) for x in data.get("hidden") or []]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as err:
            print(f"Couldn't read {path}: {err}. Using the normal settings.")

    def save(self) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"values": self.values, "off": self.off, "items": self.items, "hidden": self.hidden}, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")
