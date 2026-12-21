"""Minesweeper race helpers: the random emoji a winner fills their board with (no Discord code).

The emoji is drawn from the host's colour-emoji font when there is one, otherwise from Twemoji pictures
fetched once (and kept in memory), otherwise a simple drawn smiley stands in.
"""
import io
import json
import os
import random
import re
import tempfile
import unicodedata
import urllib.request
from typing import Optional

from PIL import Image, ImageDraw, ImageFont, features

# Plain single emoji only: no flags, no digits or keycaps, no skin-tone or joined sequences.
EMOJIS = [
    "😀", "😎", "🤩", "🥳", "😺", "🐶", "🐱", "🐭", "🐹", "🐰", "🦊", "🐻", "🐼", "🐨", "🐯", "🦁", "🐮", "🐷", "🐸", "🐵",
    "🐔", "🐧", "🐦", "🦆", "🦉", "🦄", "🐝", "🦋", "🐢", "🐙", "🐬", "🐳", "🦀", "🍎", "🍊", "🍋", "🍌", "🍉", "🍇", "🍓",
    "🍒", "🍑", "🥑", "🍕", "🍔", "🍟", "🌮", "🍩", "🍪", "🍰", "🍦", "⚽", "🏀", "🎲", "🎯", "🎸", "🚀", "🚗", "⭐", "🌈",
    "🌻", "🌸", "🍀", "🔥", "💎", "🎈", "🎁", "👑", "🏆", "🍭", "🥨", "🧁", "🪁", "🛸", "🦖", "🐞",
]
FONT_PATHS = [
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", "/usr/share/fonts/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/google-noto-emoji/NotoColorEmoji.ttf", "NotoColorEmoji.ttf",
]
TWEMOJI = "https://cdn.jsdelivr.net/gh/twitter/twemoji@14.0.2/assets/72x72/{code}.png"

_cache: dict = {}   # emoji -> RGBA picture (or None when it couldn't be drawn)


def pick_emoji(rng: Optional[random.Random] = None) -> str:
    return (rng or random).choice(EMOJIS)


def _from_font(emoji: str) -> Optional[Image.Image]:
    plain = emoji.replace("\ufe0f", "")
    if len(plain) > 1 and not features.check("raqm"):
        return None   # without the text-layout library a flag or family would draw as separate pieces
    for path in FONT_PATHS:
        try:
            font = ImageFont.truetype(path, 109)   # colour-emoji fonts only come in this one size
            img = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((0, 0), emoji, font=font, embedded_color=True)
            box = img.getbbox()
            if box:
                return img.crop(box)
        except (OSError, ValueError):
            continue
    return None


def _from_web(emoji: str) -> Optional[Image.Image]:
    try:
        url = TWEMOJI.format(code="-".join(f"{ord(ch):x}" for ch in emoji if ord(ch) != 0xFE0F))
        with urllib.request.urlopen(url, timeout=4) as resp:  # noqa: S310 (fixed https URL)
            return Image.open(io.BytesIO(resp.read())).convert("RGBA")
    except Exception:
        return None


CUSTOM_EMOJI = re.compile(r"<a?:\w{2,32}:(\d{15,25})>")


def _from_custom(token: str) -> Optional[Image.Image]:
    """A custom Discord emoji's picture (still image) from Discord's CDN."""
    m = CUSTOM_EMOJI.fullmatch(token)
    if not m:
        return None
    try:
        url = f"https://cdn.discordapp.com/emojis/{m.group(1)}.png?size=128"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; PochoBot/1.0)"})
        with urllib.request.urlopen(req, timeout=6) as resp:  # noqa: S310 (fixed https host, numeric id)
            return Image.open(io.BytesIO(resp.read(512 * 1024))).convert("RGBA")
    except Exception:
        return None


def load_emoji(emoji: str) -> Optional[Image.Image]:
    """Blocking (may touch the network once): call it in a thread before drawing. Result is remembered."""
    if emoji not in _cache:
        if CUSTOM_EMOJI.fullmatch(emoji):
            img = _from_custom(emoji)
            if img is None:
                return None   # not remembered: the next win tries the download again
            _cache[emoji] = img
        else:
            _cache[emoji] = _from_font(emoji) or _from_web(emoji)
    return _cache[emoji]


def _smiley(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((1, 1, size - 2, size - 2), fill=(255, 205, 60), outline=(200, 140, 20), width=max(1, size // 18))
    e = size // 5
    d.ellipse((size * 0.3 - e / 2, size * 0.35, size * 0.3 + e / 2, size * 0.35 + e), fill=(60, 40, 20))
    d.ellipse((size * 0.7 - e / 2, size * 0.35, size * 0.7 + e / 2, size * 0.35 + e), fill=(60, 40, 20))
    d.arc((size * 0.25, size * 0.3, size * 0.75, size * 0.78), 20, 160, fill=(60, 40, 20), width=max(2, size // 14))
    return img


def tile_image(emoji: str, size: int) -> Image.Image:
    """The emoji drawn to fit a tile; uses what load_emoji found, else a smiley."""
    src = _cache.get(emoji)
    if src is None:
        return _smiley(size)
    img = src.copy()
    img.thumbnail((size, size), Image.LANCZOS)
    return img


def blank_cells(board) -> list:
    """Opened tiles with no number: the ones the winner's emoji can fill."""
    return sorted(cell for cell in board.revealed if board.count(*cell) == 0)


_UNIT = (r"(?:[\U0001F1E6-\U0001F1FF]{2}|[0-9#*]\ufe0f?\u20e3|\U0001F3F4[\U000E0020-\U000E007E]+\U000E007F"
         r"|[^\x00-\x7f\s\U0001F1E6-\U0001F1FF](?:\ufe0f|[\U0001F3FB-\U0001F3FF])?)")
_EMOJI = re.compile(rf"{_UNIT}(?:\u200d{_UNIT})*")


def clean_emoji(text: str) -> Optional[str]:
    """One emoji of any kind (flags, keycaps, skin tones and joined families included), or None."""
    text = (text or "").strip()
    if not text or len(text) > 30 or not _EMOJI.fullmatch(text):
        return None
    for ch in text:
        if ch.isascii() or ch in "\ufe0f\u200d\u20e3" or 0x1F3FB <= ord(ch) <= 0x1F3FF or 0xE0020 <= ord(ch) <= 0xE007F:
            continue
        if unicodedata.category(ch) not in ("So", "Sk", "Sm"):   # letters and the like are not emoji
            return None
    return text


class WinEmoji:
    """Each player's chosen victory emoji, per game ('ms', 'chess' and '4row'). Nothing saved means a random one."""

    GAMES = ("ms", "chess", "4row", "think")   # think = the reaction the bot adds to your typed chess move

    def __init__(self, path: str):
        self.path = path
        self.data: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            print(f"Couldn't read {path}: {err}. Starting empty.")

    def get(self, uid: int, game: str) -> Optional[str]:
        return self.data.get(str(int(uid)), {}).get(game)

    def set(self, uid: int, game: str, emoji: Optional[str]) -> None:
        mine = self.data.setdefault(str(int(uid)), {})
        if emoji is None:
            mine.pop(game, None)
        else:
            mine[game] = emoji
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as err:
            print(f"Couldn't save {self.path}: {err}")


def empty_squares(board) -> list:
    """Chess squares with no piece on them (what a winner's emoji fills)."""
    return [sq for sq in range(64) if board.piece_at(sq) is None]
