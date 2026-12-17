"""Cross-server ranked queue (no Discord code). Players with similar Elo are grouped."""
from dataclasses import dataclass, field
from typing import Any, Optional

from ranked import RANKED_MAX_PLAYERS, RANKED_MIN_PLAYERS

START_AFTER = 20  # seconds the longest-waiting player waits for a fuller match
MAX_WAIT = 600  # seconds before a search is cancelled
BASE_WINDOW = 150  # how far apart Elo can be at first
WINDOW_STEP = 50  # the window grows by this much every 10 seconds of waiting


@dataclass
class Entry:
    uid: int
    elo: int
    channel: Any
    channel_id: int
    name: str
    joined: float
    extra: dict = field(default_factory=dict)


def window(waited: float) -> int:
    return BASE_WINDOW + int(max(0, waited) // 10) * WINDOW_STEP


class Queue:
    def __init__(self) -> None:
        self.entries: list[Entry] = []

    def __len__(self) -> int:
        return len(self.entries)

    def get(self, uid: int) -> Optional[Entry]:
        return next((e for e in self.entries if e.uid == uid), None)

    def add(self, entry: Entry) -> bool:
        if self.get(entry.uid) is not None:
            return False
        self.entries.append(entry)
        return True

    def remove(self, uid: int) -> bool:
        entry = self.get(uid)
        if entry is None:
            return False
        self.entries.remove(entry)
        return True

    def expired(self, now: float) -> list[Entry]:
        """Take out (and return) searches that have waited too long."""
        gone = [e for e in self.entries if now - e.joined >= MAX_WAIT]
        for e in gone:
            self.entries.remove(e)
        return gone

    def find_match(self, now: float) -> Optional[list[Entry]]:
        """The longest-waiting player picks the closest-rated others. Starts at once with a full
        match, or once that player has waited START_AFTER seconds with at least 2 players."""
        for anchor in sorted(self.entries, key=lambda e: e.joined):
            waited = now - anchor.joined
            reach = window(waited)
            near = sorted(
                (e for e in self.entries if e is not anchor and abs(e.elo - anchor.elo) <= reach),
                key=lambda e: (abs(e.elo - anchor.elo), e.joined),
            )
            group = [anchor] + near[: RANKED_MAX_PLAYERS - 1]
            if len(group) >= RANKED_MIN_PLAYERS and (
                len(group) == RANKED_MAX_PLAYERS or waited >= START_AFTER
            ):
                return group
        return None
