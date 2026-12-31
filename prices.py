"""Prices the owner changed with a command (no Discord code). Anything not in here costs what the code says.

data = {"icon:ghost": 900, "profile:gif": 5000}
"""
from __future__ import annotations

import json
import os
import tempfile


class Prices:
    def __init__(self, path: str):
        self.path = path
        self.data: dict[str, int] = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.data = {str(k): max(0, int(v)) for k, v in dict(json.load(f)).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError) as err:
            print(f"Couldn't read {path}: {err}. Using the normal prices.")

    def set(self, item: str, price) -> None:
        """None goes back to the normal price."""
        if price is None:
            self.data.pop(item, None)
        else:
            self.data[item] = int(price)
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")
