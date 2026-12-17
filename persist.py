"""Remembers which channels have a live game, so a restart can tell people about it."""
import json
import os
import tempfile


class ActiveStore:
    def __init__(self, path: str):
        self.path = path
        self.data: dict[int, int] = {}  # channel id -> id of the game's current message
        try:
            with open(path, encoding="utf-8") as f:
                self.data = {int(c): int(m) for c, m in json.load(f).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as err:
            print(f"Couldn't read {path}: {err}.")

    def set(self, channel_id: int, message_id: int) -> None:
        channel_id, message_id = int(channel_id), int(message_id)
        if self.data.get(channel_id) != message_id:
            self.data[channel_id] = message_id
            self.save()

    def remove(self, channel_id: int) -> None:
        if self.data.pop(channel_id, None) is not None:
            self.save()

    def clear(self) -> None:
        self.data.clear()
        self.save()

    def save(self) -> None:
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({str(c): m for c, m in self.data.items()}, f)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")
