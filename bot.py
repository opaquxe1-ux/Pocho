"""Discord layer for the Pocho bot. Game rules live in game.py, card pictures in cards.py.

Environment variables:
  DISCORD_TOKEN  (required) your bot token
  GUILD_ID       (optional) a server ID, so slash commands appear there instantly
  OWNER_ID       (optional) Discord user ID with owner powers (default: the built-in owner)
  STATUS_TEXT    (optional) the bot's "Playing ..." status (default: Pocho | p rules)
  TURN_SECONDS   (optional) seconds a player has to move before auto-draw (default 120, 0 = off)
  BACKUP_REPO    (optional) private GitHub repo for backups, like yourname/pocho-backup
  BACKUP_TOKEN   (optional) fine-grained token with Contents read+write on that repo
  BACKUP_MINUTES (optional) how often to back up changed files (default 10)
  UPDATE_REPO    (optional) repo to update the code from (default opaquxe1-ux/Pocho)
  UPDATE_TOKEN   (optional) fine-grained token with Contents READ on that repo; turns on P update
  RESTART_FILE   (optional) where a pending restart is remembered (default restart.json)
  MINES_FILE     (optional) Minesweeper stats (default mines.json)
  MINES_SETTINGS_FILE (optional) Minesweeper settings per player (default mines_settings.json)
  WINEMOJI_LIBRARY_FILE (optional) Approved and waiting community victory emojis (default winemoji_library.json)
  WINEMOJI_FILE (optional) Each player's chosen victory emoji (default winemoji.json)
  COSMETICS_FILE (optional) Who owns, shares and wears which cosmetics (default cosmetics.json)
  CHESS_FILE / CHESS_STATS_FILE / CHESS_SETTINGS_FILE (optional) chess games in progress / stats / saved timed settings
  FOURROW_FILE / FOURROW_STATS_FILE (optional) 4 in a Row games in progress / stats
  FOURROW_IDLE_MINUTES (optional) minutes a player may take per move in 4 in a Row before forfeiting (default 30)
  CHESS_IDLE_MINUTES (optional) minutes a player may take per move in untimed chess before forfeiting (default 30)
  FLAGS_FILE     (optional) where small on/off settings (owner no-prefix mode) are saved (default flags.json)
  PREFIXES_FILE  (optional) where each server's custom prefix is saved (default prefixes.json)
  RATINGS_FILE   (optional) where ranked Elo is saved (default ratings.json)
  HISTORY_FILE   (optional) where finished games are logged (default game_history.jsonl)
  POCHO_SECONDS  (optional) seconds a player has to say Pocho at one card left (default 30)
  ACTIVE_FILE    (optional) where live games are remembered for the restart notice
  ROLES_FILE     (optional) where the emoji and tester roles are saved (default roles.json)
  BLOCKLIST_FILE (optional) where bans and the blacklist are saved (default blocklist.json)
"""
import asyncio
import types
import contextvars
import io
import os
import random
import re
import sys
import time
from collections import Counter, deque
from typing import Optional

import discord
from discord import app_commands

from cards import table_png
from backup import Backup, BackupError
from updater import UpdateError, Updater
import minesweeper as ms
import chessgame as cg
import chess_render as cr
import chess_skins as skins
import cosmetics as cos
import chess_ai as ca
import fourrow as fr
import winemojis as wl
import nuke as nk
import fourrow_ai as fr_ai
import fourrow_render as fr_render
import whatsnew
import minescomp as mc
from mines_render import board_png
from history import GameHistory
from persist import ActiveStore
from prefixes import DEFAULT_PREFIX, Prefixes, check_prefix, command_regex, spaced
from matchmaking import START_AFTER, Entry, Queue
from ranked import (
    DONATE_SECONDS, RANKED_DECKS, RANKED_HAND_SIZE, RANKED_MAX_PLAYERS, RANKED_MIN_PLAYERS,
    RANKED_POCHO_PENALTY, RANKED_POCHO_SECONDS, RANKED_TURN_SECONDS, RANKS, RATING_NAME,
    START_ELO, Ratings, penalty_split, tier_for,
)
from moderation import Flags, Blocklist, Roles, format_duration, parse_duration
from game import (
    COLOR_EMOJI,
    COLOR_NAMES,
    COLORS,
    KIND_LABELS,
    MAX_PLAYERS,
    MIN_PLAYERS,
    Card,
    Game,
    GameError,
    build_deck,
    parse_card,
    sort_key,
)

TOKEN = os.environ.get("DISCORD_TOKEN")
GUILD_ID = os.environ.get("GUILD_ID")
STATUS_TEXT = os.environ.get("STATUS_TEXT", "Pocho | p rules")
OWNER_ID = int(os.environ.get("OWNER_ID", "1535614224850624554"))
BLOCKLIST_PATH = os.environ.get("BLOCKLIST_FILE", "blocklist.json")
ROLES_PATH = os.environ.get("ROLES_FILE", "roles.json")
HISTORY_PATH = os.environ.get("HISTORY_FILE", "game_history.jsonl")
RATINGS_PATH = os.environ.get("RATINGS_FILE", "ratings.json")
PREFIXES_PATH = os.environ.get("PREFIXES_FILE", "prefixes.json")
FLAGS_PATH = os.environ.get("FLAGS_FILE", "flags.json")
BACKUP_MINUTES = int(os.environ.get("BACKUP_MINUTES", "10"))
RESTART_PATH = os.environ.get("RESTART_FILE", "restart.json")
WHATSNEW_PATH = os.environ.get("WHATSNEW_FILE", "whatsnew_seen.json")
MINES_PATH = os.environ.get("MINES_FILE", "mines.json")
MINES_SETTINGS_PATH = os.environ.get("MINES_SETTINGS_FILE", "mines_settings.json")
CHESS_PATH = os.environ.get("CHESS_FILE", "chess_games.json")
CHESS_STATS_PATH = os.environ.get("CHESS_STATS_FILE", "chess_stats.json")
CHESS_SETTINGS_PATH = os.environ.get("CHESS_SETTINGS_FILE", "chess_settings.json")
WINEMOJI_PATH = os.environ.get("WINEMOJI_FILE", "winemoji.json")
COSMETICS_PATH = os.environ.get("COSMETICS_FILE", "cosmetics.json")
WINEMOJI_LIB_PATH = os.environ.get("WINEMOJI_LIBRARY_FILE", "winemoji_library.json")
FOURROW_PATH = os.environ.get("FOURROW_FILE", "fourrow_games.json")
FOURROW_STATS_PATH = os.environ.get("FOURROW_STATS_FILE", "fourrow_stats.json")
FR_IDLE_SECONDS = float(os.environ.get("FOURROW_IDLE_MINUTES", "30")) * 60
CHESS_IDLE_SECONDS = float(os.environ.get("CHESS_IDLE_MINUTES", "30")) * 60
APP_DIR = os.path.dirname(os.path.abspath(__file__))
updater = Updater(
    os.environ.get("UPDATE_REPO", "opaquxe1-ux/Pocho"), os.environ.get("UPDATE_TOKEN"),
    os.environ.get("UPDATE_BRANCH", "main"), APP_DIR,
)
backup = Backup(
    os.environ.get("BACKUP_REPO"), os.environ.get("BACKUP_TOKEN"),
    [BLOCKLIST_PATH, ROLES_PATH, HISTORY_PATH, RATINGS_PATH, PREFIXES_PATH, FLAGS_PATH, MINES_PATH, MINES_SETTINGS_PATH, CHESS_PATH, CHESS_STATS_PATH, CHESS_SETTINGS_PATH, WINEMOJI_PATH, COSMETICS_PATH, FOURROW_PATH, FOURROW_STATS_PATH, WINEMOJI_LIB_PATH],
)
if backup.enabled:  # bring back files the host lost, before they are read below
    try:
        restored = backup.restore_missing()
        if restored:
            print("Restored from backup:", ", ".join(restored))
    except Exception as err:  # never stop the bot from starting
        print("Backup restore failed:", type(err).__name__)
blocklist = Blocklist(BLOCKLIST_PATH)
TURN_SECONDS = int(os.environ.get("TURN_SECONDS", "120"))
POCHO_SECONDS = int(os.environ.get("POCHO_SECONDS", "30"))  # time to say Pocho at one card (0 = rule off)
POCHO_WORD = re.compile(r"\W*pocho\W*", re.IGNORECASE)
MAX_IDLE = 2  # missed turns in a row before a player is removed
history = GameHistory(HISTORY_PATH)
ratings = Ratings(RATINGS_PATH)
prefixes = Prefixes(PREFIXES_PATH)
flags = Flags(FLAGS_PATH)
mine_stats = ms.MineStats(MINES_PATH)
mine_settings = ms.MineSettings(MINES_SETTINGS_PATH)
chess_store = cg.ChessStore(CHESS_PATH)
fr_store = fr.FourRowStore(FOURROW_PATH)
fr_stats = cg.ChessStats(FOURROW_STATS_PATH)
chess_stats = cg.ChessStats(CHESS_STATS_PATH)
chess_settings = cg.ChessSettings(CHESS_SETTINGS_PATH)
win_emoji = mc.WinEmoji(WINEMOJI_PATH)
wm_lib = wl.WinEmojiLibrary(WINEMOJI_LIB_PATH)
cosmetic_store = cos.Cosmetics(COSMETICS_PATH, OWNER_ID, has_badge=lambda badge, uid: roles.has(badge, uid))
active = ActiveStore(os.environ.get("ACTIVE_FILE", "active_games.json"))
roles = Roles(ROLES_PATH)

ALL_CARDS = set(build_deck())

EMBED_COLORS = {
    "R": discord.Color.red(),
    "Y": discord.Color.gold(),
    "G": discord.Color.green(),
    "B": discord.Color.blue(),
}

_current_prefix: contextvars.ContextVar = contextvars.ContextVar("prefix", default=DEFAULT_PREFIX)


class _DynamicPrefix:
    """Stands for the command prefix of the server being answered. Written inside help text as
    {PREFIX} and shown as "P " (letters need a space after them) or "!" (symbols don't)."""

    @property
    def bare(self) -> str:
        return _current_prefix.get()

    def __format__(self, spec: str) -> str:
        return spaced(_current_prefix.get())

    __str__ = __repr__ = lambda self: spaced(_current_prefix.get())


PREFIX = _DynamicPrefix()


def use_prefix_of(guild_id) -> None:
    """Make the help text in this task use that server's prefix."""
    _current_prefix.set(prefixes.get(guild_id))
prefix_enabled = False  # set at startup, depending on the Message Content intent


def typed_commands_text() -> str:
    return (
        f"`{PREFIX}start` opens a lobby; once 2 to {MAX_PLAYERS} have joined (`{PREFIX}join`), "
        f"the host types it again to begin.\n"
        f"`{PREFIX}hand` (sent to your DMs), `{PREFIX}draw`, `{PREFIX}leave`, `{PREFIX}rematch`, "
        f"`{PREFIX}end`\n"
        f"`{PREFIX}play red 5`, `{PREFIX}play blue skip`, `{PREFIX}play red +2`, "
        f"`{PREFIX}play wild green`\n"
        f"Admins can change the prefix with `{PREFIX}prefix`."
    )


def rules_embed() -> discord.Embed:
    e = discord.Embed(
        title=f"{emo('pocho_title', '🃏')} How to play Pocho",
        description=(
            "Be the first to get rid of all your cards. On your turn, play a card that matches "
            "the top card by **color** or by **number/symbol**. Wilds can be played anytime."
        ),
        color=discord.Color.blurple(),
    )
    e.add_field(
        name="Special cards",
        value=(
            "🚫 **Skip**: next player loses their turn\n"
            "🔁 **Reverse**: flips direction (like Skip with 2 players)\n"
            "➕ **Draw 2**: next player draws 2\n"
            "🌈 **Wild**: you choose the next color\n"
            "🌈 **Wild Draw 4**: you choose the color and the next player draws 4"
        ),
        inline=False,
    )
    e.add_field(
        name="Draw cards stack",
        value=(
            "A Draw 2 or a Wild Draw 4 can be answered with another Draw 2 or Wild Draw 4, in any "
            "order. Whoever can't answer draws the whole pile and loses their turn."
        ),
        inline=False,
    )
    e.add_field(
        name="Can't play?",
        value="**Draw** a card. Drawing ends your turn, and you can't play it right away.",
        inline=False,
    )
    e.add_field(
        name="Last card call (optional)",
        value=(
            f"If the host leaves it on, the moment you play your second-to-last card you have "
            f"**{POCHO_SECONDS} seconds** to say **Pocho** in the channel. Just typing `pocho` is "
            f"enough (`{PREFIX}pocho` works too). The game keeps going meanwhile. Forget, and you "
            f"draw **2 cards**. The host switches it on or off in the lobby, before the game starts."
        ),
        inline=False,
    )
    e.add_field(
        name=f"Ranked ({RATING_NAME} and ranks)",
        value=(
            f"Open one with `{PREFIX}ranked` or `/pocho ranked`. The rules are fixed:\n"
            + RANKED_RULES_TEXT
            + f"\n**Ranks** (each is 5 to 1, 100 {RATING_NAME} per division; Diamond is 3 to 1): "
            + ", ".join(name for name, _low in RANKS)
            + f" (from {RANKS[-1][1]}, numbered). A win gives 20 to 110 {RATING_NAME}: more at lower ranks "
            f"and with a higher win rate. A loss or leaving costs at most 15. See yours with "
            f"`{PREFIX}rank`, the top with `{PREFIX}rlb`."
        ),
        inline=False,
    )
    e.add_field(
        name="Cross-server matchmaking",
        value=(
            f"`{PREFIX}queue` (or `/pocho queue`) in any channel. Players from any server with a "
            f"similar {RATING_NAME} are matched, 2 to {RANKED_MAX_PLAYERS}. Everyone sees the same live "
            f"table in their own channel and plays from there. `{PREFIX}unqueue` cancels."
        ),
        inline=False,
    )
    e.add_field(
        name="Taking your turn",
        value=(
            "Use the buttons under the table, or `/pocho hand`, `/pocho play` and `/pocho draw`."
            + (f"\n\n**Typed commands**\n{typed_commands_text()}" if prefix_enabled else "")
        ),
        inline=False,
    )
    e.set_footer(text="First to empty their hand wins!")
    return e


# The bot's own emojis (added with `P addemoji pocho_draw` and so on) replace the built-in ones.
custom_emojis: dict[str, discord.Emoji] = {}
COLOR_SLOT = {"R": "pocho_red", "Y": "pocho_yellow", "G": "pocho_green", "B": "pocho_blue"}
BUTTON_EMOJI = {
    "Join": ("pocho_join", "➕"),
    "Start": ("pocho_start", "▶️"),
    "My hand": ("pocho_hand", "🃏"),
    "Draw": ("pocho_draw", "📥"),
}


def emo(slot: str, default: str) -> str:
    """Text for an emoji slot: the bot's custom emoji if it has one, else the default."""
    e = custom_emojis.get(slot)
    return str(e) if e else default


def color_emo(color: str) -> str:
    return emo(COLOR_SLOT[color], COLOR_EMOJI[color])


async def load_custom_emojis(client: discord.Client) -> None:
    try:
        found = await client.fetch_application_emojis()
    except discord.HTTPException:
        return
    custom_emojis.clear()
    custom_emojis.update({e.name.lower(): e for e in found if e.name.lower().startswith("pocho_")})


def badge(uid: int) -> str:
    """[OWNER] or [TESTER] label for replies to that person ('' for everyone else)."""
    if uid == OWNER_ID:
        return f"{emo('pocho_owner', '👑')} **[OWNER]**"
    if roles.has("tester", uid):
        return f"{emo('pocho_tester', '🧪')} **[TESTER]**"
    return ""


def block_message(uid: int) -> Optional[str]:
    """Text to show a banned or blacklisted user, or None if they may play."""
    if uid == OWNER_ID:
        return None
    hit = blocklist.check(uid)
    if hit is None:
        return None
    kind, left = hit
    if kind == "blacklist":
        return f"{emo('pocho_blacklist', '🚫')} You're blacklisted from using Pocho."
    return f"{emo('pocho_ban', '⏳')} You're banned from using Pocho for another {format_duration(left)}."


class GuardedView(discord.ui.View):
    """Base for every button view: banned and blacklisted users can't press anything.
    Also swaps in the bot's custom emojis on the main buttons."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for item in self.children:
            if isinstance(item, discord.ui.Button) and item.label in BUTTON_EMOJI:
                slot, default = BUTTON_EMOJI[item.label]
                item.emoji = custom_emojis.get(slot) or default

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        use_prefix_of(interaction.guild_id)
        msg = block_message(interaction.user.id)
        if msg:
            await interaction.response.send_message(msg, ephemeral=True)
            return False
        return True


class PochoTree(app_commands.CommandTree):
    """Same guard for slash commands."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        use_prefix_of(interaction.guild_id)
        msg = block_message(interaction.user.id)
        if msg:
            await interaction.response.send_message(msg, ephemeral=True)
            return False
        return True

    async def on_error(self, interaction, error) -> None:
        if isinstance(error, app_commands.CheckFailure):
            return
        note_error("slash command", getattr(error, "original", error))
        await super().on_error(interaction, error)


class Session:
    """One lobby or game per channel."""

    def __init__(self, host_id: int, channel_id: int):
        self.host = host_id
        self.channel_id = channel_id
        self.players = [host_id]
        self.game: Optional[Game] = None
        self.message: Optional[discord.Message] = None
        self.view: Optional[discord.ui.View] = None
        self.lock = asyncio.Lock()
        self.where = ""  # "Server #channel", for the owner's game list
        self.guild_id = 0
        self.start_players: list[int] = []  # everyone who started the game (leavers included)
        self.started_at = 0.0
        self.call_rule = True  # last card call (say Pocho), set in the lobby
        self.call_pending: dict[int, tuple[float, asyncio.Task]] = {}  # player -> (deadline, timer)
        self.timer: Optional[asyncio.Task] = None
        self.deadline = 0.0  # unix time the current player runs out of time
        self.turn_no = 0
        self.idle: dict[int, int] = {}  # consecutive missed turns per player
        self.ranked = False  # ranked lobbies and games have fixed rules
        self.cross = False  # a cross-server match: the table is mirrored in several channels
        self.mirror_slots: list[tuple[discord.Message, Optional[discord.ui.View]]] = []  # other channels
        self.home: dict[int, int] = {}  # cross-server: player -> channel they queued from
        self.names: dict[int, str] = {}  # cross-server: player -> display name
        self.excused: set[int] = set()  # removed by the owner: no Elo change
        self.donation: Optional["Donation"] = None  # a missed-Pocho card donation in progress
        self.rating_result: dict[int, tuple[int, int]] = {}  # user -> (old Elo, new Elo)

    @property
    def max_players(self) -> int:
        return RANKED_MAX_PLAYERS if self.ranked else MAX_PLAYERS

    @property
    def turn_seconds(self) -> int:
        return RANKED_TURN_SECONDS if self.ranked else TURN_SECONDS

    @property
    def call_seconds(self) -> int:
        return RANKED_POCHO_SECONDS if self.ranked else POCHO_SECONDS


class Donation:
    """Ranked missed-Pocho penalty: the other players may each give one card, or keep theirs."""

    def __init__(self, offender: int, donors: list[int], deck_cards: int):
        self.offender = offender
        self.pending: set[int] = set(donors)
        self.donors = list(donors)
        self.deck_cards = deck_cards  # already taken from the deck
        self.declined = 0  # cards the offender takes from the deck instead
        self.given: list[int] = []
        self.deadline = time.time() + DONATE_SECONDS
        self.task: Optional[asyncio.Task] = None
        self.message: Optional[discord.Message] = None
        self.view: Optional[discord.ui.View] = None
        self.slots: list[tuple[discord.Message, discord.ui.View]] = []  # one per channel


sessions: dict[int, Session] = {}
last_call_rule: dict[int, bool] = {}  # channel -> last game's call setting, kept for rematches
last_ranked: dict[int, bool] = {}  # channel -> was the last game ranked
last_games: dict[int, list[int]] = {}  # channel -> players of the last finished game
bot_client: Optional[discord.Client] = None
BOOT_TIME = time.time()
loop_tasks: dict = {}   # background loops, so `P debug` can tell if one has died
recent_errors: deque = deque(maxlen=5)  # (time, where, error type): never the error text


def note_error(where: str, err: Optional[BaseException]) -> None:
    """Remember that something failed, for the owner's debug command. Only the kind of error is
    kept, since error messages could contain private details."""
    recent_errors.append((time.time(), where, type(err).__name__ if err else "Error"))
queue = Queue()  # the cross-server ranked queue
MENTION = re.compile(r"<@!?(\d+)>")


def all_slots(s: Session) -> list[tuple[discord.Message, Optional[discord.ui.View]]]:
    """The table message in every channel the game is shown in (just one, unless cross-server)."""
    return [(s.message, s.view)] + list(s.mirror_slots)


def unregister(s: Session) -> None:
    """Forget a finished or closed session in every channel it was registered in."""
    for cid in [k for k, v in sessions.items() if v is s]:
        sessions.pop(cid, None)
        active.remove(cid)
    active.remove(s.channel_id)


def slot_text(s: Session, text: str, channel_id) -> str:
    """Cross-server: mention only players whose server this is; show names for the rest."""
    if not s.cross:
        return text

    def swap(m):
        uid = int(m.group(1))
        if s.home.get(uid) == channel_id:
            return m.group(0)
        return f"**{s.names.get(uid, 'a player')}**"

    return MENTION.sub(swap, text)


def slot_users(s: Session, ids, channel_id) -> list:
    return [discord.Object(id=i) for i in ids if not s.cross or s.home.get(i) == channel_id]


# ---------------------------------------------------------------------------
# Pictures, embeds and text
# ---------------------------------------------------------------------------

def _file(png: bytes, name: str) -> discord.File:
    return discord.File(io.BytesIO(png), filename=name)


def table_file(g: Game) -> discord.File:
    return _file(table_png(g.top, g.color, g.pending), "table.png")


RANKED_RULES_TEXT = (
    f"• {RANKED_DECKS} decks, {RANKED_HAND_SIZE} cards each, random first player\n"
    f"• {RANKED_TURN_SECONDS}s per turn. Idle twice in a row and you're removed and lose {RATING_NAME}\n"
    f"• Pocho call is always on, and you have {RANKED_POCHO_SECONDS}s. A miss costs "
    f"{RANKED_POCHO_PENALTY} cards: some from the deck, the rest asked from the other players, "
    f"who can each say no\n"
    f"• You can't win by playing a +2 or +4\n"
    f"• Leaving mid-game counts as a loss and costs {RATING_NAME}\n"
    f"• {RANKED_MIN_PLAYERS} to {RANKED_MAX_PLAYERS} players. These rules can't be changed"
)


def lobby_embed(s: Session) -> discord.Embed:
    lines = "\n".join(
        f"• <@{p}>" + (f" {emo('pocho_crown', '👑')}" if p == s.host else "")
        + (f" ({ratings.rank_name(p)}, {ratings.elo(p)})" if s.ranked else "")
        for p in s.players
    )
    if s.ranked:
        text = f"**Players ({len(s.players)}/{s.max_players})**\n{lines}\n\n**Ranked rules**\n{RANKED_RULES_TEXT}"
    else:
        text = (
            f"**Players ({len(s.players)}/{s.max_players})**\n{lines}\n\n"
            f"**Pocho call:** {'on' if s.call_rule else 'off'}"
        )
    e = discord.Embed(
        title=f"{emo('pocho_title', '🃏')} Pocho " + ("ranked lobby" if s.ranked else "lobby"),
        description=text,
        color=discord.Color.gold() if s.ranked else discord.Color.blurple(),
    )
    e.set_footer(
        text=(
            f"Join with the button or `{PREFIX}join`. The host starts with the button or by typing "
            f"`{PREFIX}start` again (needs {MIN_PLAYERS}+ players)."
        ).replace("`", "")
    )
    return e


def table_embed(s: Session) -> discord.Embed:
    g = s.game
    e = discord.Embed(
        title=(
            f"{emo('pocho_trophy', '🏆')} Pocho: game over"
            if g.winner
            else f"{emo('pocho_title', '🃏')} Pocho" + (" (ranked)" if s.ranked else "")
        ),
        description=g.log,
        color=EMBED_COLORS[g.color],
    )
    e.set_image(url="attachment://table.png")
    e.add_field(name="Color", value=f"{color_emo(g.color)} {COLOR_NAMES[g.color]}")
    if not g.winner:
        arrow = "↻" if g.direction == 1 else "↺"
        e.add_field(name="Turn", value=f"<@{g.current}> {arrow}")
    rows = []
    for p in g.players:
        marker = emo("pocho_turn", "▶️") if (p == g.current and not g.winner) else "▫️"
        count = len(g.hands[p])
        rows.append(f"{marker} <@{p}>: {count} card{'s' if count != 1 else ''}")
    e.add_field(name="Players", value="\n".join(rows), inline=False)
    if s.donation is not None and not g.winner:
        d = s.donation
        e.add_field(
            name="⏸ Paused",
            value=(
                f"<@{d.offender}> missed Pocho. Waiting for "
                + ", ".join(f"<@{p}>" for p in sorted(d.pending))
                + f" to give a card or keep theirs (<t:{int(d.deadline)}:R>)."
            ),
            inline=False,
        )
    if s.deadline and not g.winner:
        e.add_field(name="Time", value=f"Auto-draw <t:{int(s.deadline)}:R>")
    if s.call_pending and not g.winner:
        e.add_field(
            name="Say Pocho!",
            value="\n".join(
                f"<@{uid}> has one card left. Type `pocho` before <t:{int(dl)}:R> or draw "
                f"{RANKED_POCHO_PENALTY if s.ranked else 2}."
                for uid, (dl, _task) in s.call_pending.items()
            ),
            inline=False,
        )
    if s.call_rule and not g.winner and s.call_seconds > 0:
        e.set_footer(text=f"Down to one card? Say Pocho within {s.call_seconds} seconds.")
    if g.winner and s.rating_result:
        rows = []
        for uid, (old, new) in sorted(s.rating_result.items(), key=lambda kv: -kv[1][1]):
            diff = new - old
            before, after = tier_for(old), ratings.rank_name(uid, None)
            move = f" {before} → {after}" if tier_for(old) != tier_for(new) else f" {after}"
            left = " (left)" if uid not in g.players else ""
            rows.append(f"<@{uid}>:{move}, {new} {RATING_NAME} ({'+' if diff >= 0 else ''}{diff}){left}")
        e.add_field(name="Ranked results", value="\n".join(rows), inline=False)
    if g.pending and not g.winner:
        e.add_field(
            name=f"{emo('pocho_warning', '⚠️')} Draw penalty",
            value=f"+{g.pending}. Stack a draw card or draw them.",
            inline=False,
        )
    if s.cross:  # players from other servers may not show as mentions, so use their names
        e.description = slot_text(s, e.description or "", None)
        for i, f in enumerate(list(e.fields)):
            e.set_field_at(i, name=f.name, value=slot_text(s, f.value, None), inline=f.inline)
    return e


def card_names(cards) -> str:
    """Cards as text, grouped by color: "Red: 5, 9, Skip, Draw 2 ×2"."""
    counts = Counter(cards)
    lines = []
    for color in COLORS + [None]:
        group = sorted((c for c in counts if c.color == color), key=sort_key)
        if not group:
            continue
        names = ", ".join(
            KIND_LABELS.get(c.kind, c.kind) + (f" ×{counts[c]}" if counts[c] > 1 else "")
            for c in group
        )
        title = f"**{COLOR_NAMES[color]}:**" if color else "**Wild:**"
        lines.append(f"{title} {names}")
    return "\n".join(lines) or "(no cards)"


def hand_text(g: Game, uid: int) -> str:
    cards = g.hand(uid)
    count = len(cards)
    text = f"**Your hand ({count} card{'s' if count != 1 else ''})**\n{card_names(cards)}"
    if g.winner is None and g.current == uid:
        playable = [c for c in sorted(set(cards), key=sort_key) if g.can_play(c, uid)]
        names = ", ".join(c.name for c in playable) or "none, so you'll have to Draw"
        text += f"\n\n**Your turn.** Playable now: {names}"
        if g.pending:
            text += f"\nA +{g.pending} penalty is active: stack a draw card or **Draw**."
        else:
            text += "\nPick a card below, use `/pocho play`, or **Draw** (ends your turn)."
    elif g.winner is None:
        text += "\n\nWaiting for your turn."
    return text


def hand_reply(prefix: str, uid: int):
    """Builds (content, view) for the private message shown after an action."""

    def build(g: Game):
        return f"{prefix}\n\n{hand_text(g, uid)}", None

    return build


def private_send(g: Game, uid: int, content: str, view=None) -> dict:
    kwargs = {"content": content, "ephemeral": True}
    if view is not None:
        kwargs["view"] = view
    return kwargs


def private_edit(g: Game, uid: int, content: str, view=None) -> dict:
    return {"content": content, "view": view}


async def send_hand(s: Session, interaction: discord.Interaction) -> None:
    g = s.game
    uid = interaction.user.id
    if uid not in g.hands:
        return await interaction.response.send_message("You're not in this game.", ephemeral=True)
    view = HandView(s, uid) if (g.current == uid and g.winner is None) else None
    await interaction.response.send_message(**private_send(g, uid, hand_text(g, uid), view))


# ---------------------------------------------------------------------------
# Shared action runner
# ---------------------------------------------------------------------------

def cancel_clock(s: Session) -> None:
    if s.timer is not None and s.timer is not asyncio.current_task():
        s.timer.cancel()
    s.timer = None
    s.deadline = 0.0


def start_clock(s: Session) -> None:
    """(Re)start the turn timer for whoever is up now."""
    cancel_clock(s)
    if s.turn_seconds <= 0 or s.game is None or s.game.winner is not None or s.donation is not None:
        return
    s.turn_no += 1
    s.deadline = time.time() + s.turn_seconds
    s.timer = asyncio.create_task(turn_clock(s, s.turn_no))


def cancel_call(s: Session, uid: int) -> None:
    entry = s.call_pending.pop(uid, None)
    if entry is not None and entry[1] is not asyncio.current_task():
        entry[1].cancel()


def cancel_calls(s: Session) -> None:
    for uid in list(s.call_pending):
        cancel_call(s, uid)


def sync_calls(s: Session, actor: Optional[int] = None) -> None:
    """Keep the "say Pocho" timers in step with the game. Call after every change to hands.
    `actor` is the player who just played: reaching one card starts their 30 seconds."""
    g = s.game
    if g is None or g.winner is not None or not s.call_rule or s.call_seconds <= 0:
        cancel_calls(s)
        return
    for uid in list(s.call_pending):
        if uid not in g.hands or len(g.hands[uid]) != 1:
            cancel_call(s, uid)
    if actor in g.hands and len(g.hands[actor]) == 1 and actor not in s.call_pending:
        s.call_pending[actor] = (
            time.time() + s.call_seconds,
            asyncio.create_task(pocho_clock(s, actor)),
        )


async def edit_table(s: Session) -> None:
    for message, _view in all_slots(s):
        try:
            await message.edit(embed=table_embed(s))
        except discord.HTTPException:
            pass


async def announce(s: Session, text: str, ping: Optional[int] = None) -> None:
    for message, _view in all_slots(s):
        cid = message.channel.id if s.cross else None
        users = slot_users(s, [ping], cid) if ping else []
        mentions = discord.AllowedMentions(users=users) if users else discord.AllowedMentions.none()
        try:
            await message.channel.send(slot_text(s, text, cid), allowed_mentions=mentions)
        except discord.HTTPException:
            pass


async def pocho_clock(s: Session, uid: int) -> None:
    """Runs alongside the game. If the player still has one card and never said Pocho: +2."""
    try:
        await asyncio.sleep(s.call_seconds)
    except asyncio.CancelledError:
        return
    async with s.lock:
        g = s.game
        entry = s.call_pending.get(uid)
        if (
            sessions.get(s.channel_id) is not s or g is None or g.winner is not None
            or entry is None or entry[1] is not asyncio.current_task()
            or uid not in g.hands or len(g.hands[uid]) != 1
        ):
            return
        s.call_pending.pop(uid, None)
        if s.ranked and s.donation is None:
            await ranked_penalty(s, uid)
            return
        drawn = g.penalize(uid, RANKED_POCHO_PENALTY if s.ranked else 2)
        await edit_table(s)
        await announce(
            s, f"<@{uid}> didn't say **Pocho** in time and draws {drawn} cards!", ping=uid
        )


async def call_pocho(channel_id: int, uid: int) -> bool:
    """The player says Pocho. Returns True if a call was actually due."""
    s = sessions.get(channel_id)
    if s is None or s.game is None:
        return False
    async with s.lock:
        if uid not in s.call_pending:
            return False
        cancel_call(s, uid)
        await edit_table(s)
        await announce(s, f"<@{uid}> called **Pocho**!")
    return True


async def ranked_penalty(s: Session, uid: int) -> None:
    """Ranked missed Pocho (called with the session lock held): 4 cards, part from the deck and
    part asked from the other players, who can each say no."""
    g = s.game
    others = [p for p in g.players if p != uid]
    deck_n, donor_n = penalty_split(len(others))
    asked = [p for p in others[:donor_n] if len(g.hands[p]) > 1]  # nobody gives away their last card
    deck_n += donor_n - len(asked)
    g.penalize(uid, deck_n)
    if not asked:
        await edit_table(s)
        return await announce(
            s, f"<@{uid}> didn't say **Pocho** in time and draws {deck_n} cards!", ping=uid
        )
    cancel_clock(s)  # the game is paused until the other players answer
    d = Donation(uid, asked, deck_n)
    s.donation = d
    text = (
        f"<@{uid}> didn't say **Pocho** in time! They draw {deck_n} card{'s' if deck_n != 1 else ''} "
        f"from the deck.\n"
        + ", ".join(f"<@{p}>" for p in asked)
        + f": you can each give them **one card of your choice**, or keep your cards and they "
        f"draw from the deck instead. You have {DONATE_SECONDS} seconds. The game is paused."
    )
    for message, _view in all_slots(s):
        cid = message.channel.id if s.cross else None
        view = DonateView(s, d)
        try:
            sent = await message.channel.send(
                slot_text(s, text, cid), view=view,
                allowed_mentions=discord.AllowedMentions(users=slot_users(s, [uid] + asked, cid)),
            )
        except discord.HTTPException:
            view.stop()
            continue
        d.slots.append((sent, view))
    if not d.slots:
        s.donation = None
        g.penalize(uid, len(asked))  # couldn't ask anyone: all from the deck
        await edit_table(s)
        return
    d.message, d.view = d.slots[0]
    d.task = asyncio.create_task(donation_timeout(s, d))
    await edit_table(s)


async def donation_timeout(s: Session, d: Donation) -> None:
    try:
        await asyncio.sleep(DONATE_SECONDS)
    except asyncio.CancelledError:
        return
    async with s.lock:
        if s.donation is not d:
            return
        d.declined += len(d.pending)
        d.pending.clear()
        await finish_donation(s, d, True)


async def finish_donation(s: Session, d: Donation, do_refresh: bool) -> None:
    """Everyone has answered (or time ran out). Called with the lock held."""
    if s.donation is not d:
        return
    s.donation = None
    if d.task is not None and d.task is not asyncio.current_task():
        d.task.cancel()
    g = s.game
    if g is not None and d.offender in g.hands and d.declined:
        g.penalize(d.offender, d.declined)
    deck_total = d.deck_cards + d.declined
    text = f"<@{d.offender}> missed **Pocho** and draws {deck_total} card{'s' if deck_total != 1 else ''} from the deck"
    if d.given:
        text += " plus a card from " + ", ".join(f"<@{p}>" for p in d.given)
    text += "."
    await close_donation_message(d, slot_text(s, text, None) if s.cross else text)
    if do_refresh and g is not None and g.winner is None:
        sync_calls(s)
        await refresh(s)


async def close_donation_message(d: Donation, text: str) -> None:
    for message, view in d.slots or [(d.message, d.view)]:
        if view is not None:
            view.stop()
        if message is not None:
            try:
                await message.edit(content=text, view=None, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass


async def cancel_donation(s: Session, text: str = "The card donation was cancelled.") -> None:
    d = s.donation
    if d is None:
        return
    s.donation = None
    if d.task is not None and d.task is not asyncio.current_task():
        d.task.cancel()
    await close_donation_message(d, text)


async def donation_player_left(s: Session, uid: int) -> None:
    """A player was removed while a donation was open (called with the lock held)."""
    d = s.donation
    if d is None:
        return
    if s.game.winner is not None or uid == d.offender:
        return await cancel_donation(s)
    if uid in d.pending:
        d.pending.discard(uid)
        d.declined += 1
        if not d.pending:
            await finish_donation(s, d, False)  # the caller refreshes the table


async def donor_answer(s: Session, d: Donation, uid: int, card: Optional[Card]) -> str:
    async with s.lock:
        if s.donation is not d or uid not in d.pending:
            return "This isn't waiting on you."
        if card is not None:
            try:
                s.game.give_card(uid, d.offender, card)
            except GameError as err:
                return f"❌ {err}"
            d.given.append(uid)
            text = f"You gave {card.name} to <@{d.offender}>."
        else:
            d.declined += 1
            text = "You kept your cards. They'll draw from the deck instead."
        d.pending.discard(uid)
        if not d.pending:
            await finish_donation(s, d, True)
        return text


class DonateView(GuardedView):
    def __init__(self, s: Session, d: Donation):
        super().__init__(timeout=None)
        self.s = s
        self.d = d

    @discord.ui.button(label="Give a card", style=discord.ButtonStyle.danger)
    async def give(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if self.s.donation is not self.d or uid not in self.d.pending:
            return await interaction.response.send_message("This isn't waiting on you.", ephemeral=True)
        counts = Counter(self.s.game.hands.get(uid, []))
        options = [
            discord.SelectOption(label=c.name + (f"  ×{n}" if n > 1 else ""), value=c.code)
            for c, n in sorted(counts.items(), key=lambda kv: sort_key(kv[0]))[:25]
        ]
        await interaction.response.send_message(
            "Pick the card to give away:", view=GiveCardView(self.s, self.d, uid, options), ephemeral=True
        )

    @discord.ui.button(label="Keep my cards", style=discord.ButtonStyle.secondary)
    async def keep(self, interaction: discord.Interaction, button: discord.ui.Button):
        text = await donor_answer(self.s, self.d, interaction.user.id, None)
        await interaction.response.send_message(text, ephemeral=True)


class GiveCardView(GuardedView):
    def __init__(self, s: Session, d: Donation, uid: int, options: list):
        super().__init__(timeout=DONATE_SECONDS)
        self.s, self.d, self.uid = s, d, uid
        select = discord.ui.Select(placeholder="Choose a card", options=options)

        async def picked(interaction: discord.Interaction):
            text = await donor_answer(s, d, uid, Card.from_code(select.values[0]))
            await interaction.response.edit_message(content=text, view=None)

        select.callback = picked
        self.add_item(select)


async def turn_clock(s: Session, turn_no: int) -> None:
    try:
        await asyncio.sleep(s.turn_seconds)
    except asyncio.CancelledError:
        return
    async with s.lock:
        g = s.game
        if (
            sessions.get(s.channel_id) is not s or g is None or g.winner is not None
            or s.turn_no != turn_no or s.donation is not None
        ):
            return
        uid = g.current
        s.idle[uid] = s.idle.get(uid, 0) + 1
        if s.idle[uid] >= MAX_IDLE:
            g.remove_player(uid, "ran out of time twice in a row and was removed.")
            sync_calls(s)
        else:
            g.draw(uid)
            g.log = f"⏰ <@{uid}> ran out of time. {g.log}"
        sync_calls(s)
        await refresh(s)


class RematchView(GuardedView):
    """Shown under the final table: players press it to open a lobby with the same people."""

    def __init__(self, channel_id: int):
        super().__init__(timeout=None)
        self.channel_id = channel_id

    @discord.ui.button(label="Rematch", emoji="🔁", style=discord.ButtonStyle.success)
    async def rematch(self, interaction: discord.Interaction, button: discord.ui.Button):
        error = await start_rematch(interaction.channel, interaction.user.id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(view=None)


def apply_ranked_result(s: Session) -> None:
    """Rate a finished ranked game. Leavers (and idle removals) lose extra; players the owner
    removed are left out."""
    g = s.game
    started = [p for p in s.start_players if p not in s.excused]
    if len(started) < 2 or g.winner not in started:
        return
    leavers = {p for p in started if p not in g.players}
    s.rating_result = ratings.apply_game(started, g.winner, leavers)


async def refresh(s: Session) -> None:
    """Post a fresh table message at the bottom of the channel and remove the old one,
    so nobody has to scroll up to find the game. Cross-server games do this in every channel."""
    g = s.game
    done = g.winner is not None
    slots = all_slots(s)
    if done:
        cancel_clock(s)
        if not s.cross:  # cross-server matches have no rematch
            last_games[s.channel_id] = list(g.players)
            last_call_rule[s.channel_id] = s.call_rule
            last_ranked[s.channel_id] = s.ranked
        cancel_calls(s)
        await cancel_donation(s)
        if s.ranked:
            apply_ranked_result(s)
        history.record(s.guild_id, s.channel_id, s.start_players or g.players, g.winner, s.started_at,
                       ranked=s.ranked)
    else:
        start_clock(s)  # sets the deadline shown on the table
    new_slots = []
    for index, (old_message, old_view) in enumerate(slots):
        if done:
            new_view = None if s.cross else RematchView(s.channel_id)
        else:
            new_view = TableView(s)
        kwargs = {"embed": table_embed(s), "file": table_file(g)}
        if new_view is not None:
            kwargs["view"] = new_view
        # a real message mention, so the player gets a notification (in their own server)
        if not done and (not s.home or s.home.get(g.current) == old_message.channel.id):
            kwargs["content"] = f"<@{g.current}> it's your turn."
            kwargs["allowed_mentions"] = discord.AllowedMentions(users=[discord.Object(id=g.current)])
        try:
            sent = await old_message.channel.send(**kwargs)
            if not done:
                active.set(s.channel_id if index == 0 else old_message.channel.id, sent.id)
            if old_view:
                old_view.stop()
            try:
                await old_message.delete()
            except discord.HTTPException:
                pass
            new_slots.append((sent, new_view))
        except discord.HTTPException:
            # Couldn't post a new message: fall back to updating the old one.
            if not done and new_view is not None:
                new_view.stop()
            try:
                await old_message.edit(
                    embed=table_embed(s), attachments=[table_file(g)],
                    view=new_view if done else old_view,
                )
            except discord.HTTPException:
                pass
            if done and old_view:
                old_view.stop()
            new_slots.append((old_message, new_view if done else old_view))
    s.message, s.view = new_slots[0]
    s.mirror_slots = new_slots[1:]
    if done:
        unregister(s)


async def act(s: Session, interaction: discord.Interaction, fn, reply=None, followup=False) -> bool:
    """Run a game action under the session lock, then update the table message.

    `reply(game)` returns (content, view) for a private message to the player.
      * slash command: sent as a private reply
      * button on the public table with followup=True: sent as a private follow-up
      * button inside a private message: that private message is edited
      * button on the public table without reply: just acknowledged
    """
    async with s.lock:
        if sessions.get(s.channel_id) is not s or s.game is None:
            await interaction.response.send_message("This game has ended.", ephemeral=True)
            return False
        if s.donation is not None:
            await interaction.response.send_message(
                "⏸ The game is paused while the other players decide whether to give a card.",
                ephemeral=True,
            )
            return False
        try:
            fn(s.game)
        except GameError as err:
            await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return False

        g = s.game
        uid = interaction.user.id
        s.idle.pop(uid, None)
        sync_calls(s, uid)
        if isinstance(interaction, PrefixContext):
            pass  # typed command: the reposted table is the only feedback
        elif interaction.type is discord.InteractionType.application_command:
            content, view = reply(g) if reply else ("Done.", None)
            await interaction.response.send_message(**private_send(g, uid, content, view))
        elif followup and reply is not None:
            await interaction.response.defer()
            content, view = reply(g)
            await interaction.followup.send(**private_send(g, uid, content, view))
        elif reply is not None:
            content, view = reply(g)
            await interaction.response.edit_message(**private_edit(g, uid, content, view))
        else:
            await interaction.response.defer()
        await refresh(s)
        return True


# ---------------------------------------------------------------------------
# Lobby
# ---------------------------------------------------------------------------

def make_game(s: Session, seats: list[int]) -> Game:
    if s.ranked:
        return Game(seats, decks=RANKED_DECKS, hand_size=RANKED_HAND_SIZE, strict_finish=True)
    return Game(seats)


class LobbyView(GuardedView):
    def __init__(self, s: Session):
        super().__init__(timeout=None)
        self.s = s
        self.call_toggle.label = f"Pocho call: {'On' if s.call_rule else 'Off'}"
        if s.ranked:
            self.remove_item(self.call_toggle)  # ranked rules can't be changed

    @discord.ui.button(label="Pocho call: On", style=discord.ButtonStyle.secondary, row=1)
    async def call_toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        if interaction.user.id not in (s.host, OWNER_ID):
            return await interaction.response.send_message(
                "Only the host can change this.", ephemeral=True
            )
        if s.game is not None:
            return await interaction.response.send_message(
                "It can only be changed before the game starts.", ephemeral=True
            )
        s.call_rule = not s.call_rule
        button.label = f"Pocho call: {'On' if s.call_rule else 'Off'}"
        await interaction.response.edit_message(embed=lobby_embed(s), view=self)

    @discord.ui.button(label="Join", emoji="➕", style=discord.ButtonStyle.success)
    async def join(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        uid = interaction.user.id
        if uid in s.players:
            return await interaction.response.send_message("You're already in.", ephemeral=True)
        if len(s.players) >= s.max_players:
            return await interaction.response.send_message("The lobby is full.", ephemeral=True)
        s.players.append(uid)
        await interaction.response.edit_message(embed=lobby_embed(s))

    @discord.ui.button(label="Leave", style=discord.ButtonStyle.secondary)
    async def leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        uid = interaction.user.id
        if uid not in s.players:
            return await interaction.response.send_message("You're not in the lobby.", ephemeral=True)
        s.players.remove(uid)
        if not s.players:
            unregister(s)
            self.stop()
            return await interaction.response.edit_message(
                content="Lobby closed.", embed=None, view=None
            )
        if s.host == uid:
            s.host = s.players[0]
        await interaction.response.edit_message(embed=lobby_embed(s))

    @discord.ui.button(label="Start", emoji="▶️", style=discord.ButtonStyle.primary)
    async def start(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        if interaction.user.id != s.host:
            return await interaction.response.send_message(
                "Only the host can start the game.", ephemeral=True
            )
        if len(s.players) < MIN_PLAYERS:
            return await interaction.response.send_message(
                f"Need at least {MIN_PLAYERS} players.", ephemeral=True
            )
        if s.game is not None:
            return await interaction.response.send_message(
                "The game has already started.", ephemeral=True
            )
        seats = list(s.players)
        random.shuffle(seats)  # random first player and turn order
        s.game = make_game(s, seats)
        s.start_players = list(seats)
        s.started_at = time.time()
        s.message = interaction.message
        start_clock(s)
        table_view = TableView(s)
        try:
            await interaction.response.edit_message(
                embed=table_embed(s), attachments=[table_file(s.game)], view=table_view
            )
        except discord.HTTPException:
            # Most likely the bot is missing Attach Files / Embed Links here.
            # Undo the start so the lobby keeps working and players can try again.
            cancel_clock(s)
            s.game = None
            table_view.stop()
            warning = (
                "❌ I couldn't post the game table. Give me **Attach Files** and "
                "**Embed Links** in this channel, then press Start again."
            )
            if interaction.response.is_done():
                return await interaction.followup.send(warning, ephemeral=True)
            return await interaction.response.send_message(warning, ephemeral=True)
        s.view = table_view
        active.set(s.channel_id, s.message.id)
        self.stop()
        try:
            await interaction.channel.send(
                f"<@{s.game.current}> you go first.",
                allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=s.game.current)]),
            )
        except discord.HTTPException:
            pass


# ---------------------------------------------------------------------------
# Table (public message) and private hand
# ---------------------------------------------------------------------------

class TableView(GuardedView):
    def __init__(self, s: Session):
        super().__init__(timeout=None)
        self.s = s

    @discord.ui.button(label="My hand", emoji="🃏", style=discord.ButtonStyle.primary)
    async def my_hand(self, interaction: discord.Interaction, button: discord.ui.Button):
        await send_hand(self.s, interaction)

    @discord.ui.button(label="Draw", emoji="📥", style=discord.ButtonStyle.secondary)
    async def draw(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        await act(
            self.s, interaction, lambda g: g.draw(uid),
            reply=hand_reply("📥 You drew.", uid), followup=True,
        )


class HandView(GuardedView):
    """Private dropdowns, one per color (max 13 options each, under Discord's 25 limit)."""

    def __init__(self, s: Session, uid: int):
        super().__init__(timeout=600)
        self.s = s
        self.uid = uid
        g = s.game
        counts = Counter(g.hands[uid])
        for color in COLORS + [None]:
            cards = sorted((c for c in counts if c.color == color), key=sort_key)
            if not cards:
                continue
            options = []
            for c in cards:
                label = c.name + (f"  ×{counts[c]}" if counts[c] > 1 else "")
                options.append(
                    discord.SelectOption(
                        label=label,
                        value=c.code,
                        description="Playable" if g.can_play(c, uid) else None,
                    )
                )
            name = COLOR_NAMES[color] if color else "Wild"
            select = discord.ui.Select(placeholder=f"{name} cards", options=options)
            select.callback = self._make_callback(select)
            self.add_item(select)

    def _make_callback(self, select: discord.ui.Select):
        async def callback(interaction: discord.Interaction):
            await self.picked(interaction, select.values[0])

        return callback

    async def picked(self, interaction: discord.Interaction, code: str):
        s = self.s
        uid = self.uid
        card = Card.from_code(code)
        reply = hand_reply(f"You played {card.name}.", uid)

        if card.color is None:
            # Wild: validate first, then ask for a color.
            try:
                s.game.check_play(uid, card)
            except GameError as err:
                return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return await interaction.response.edit_message(
                content=f"Pick a color for your {card.name}:",
                view=ColorView(s, uid, card),
            )
        await act(s, interaction, lambda g: g.play(uid, card), reply=reply)


class ColorView(GuardedView):
    def __init__(self, s: Session, uid: int, card: Card):
        super().__init__(timeout=120)
        self.s = s
        self.uid = uid
        self.card = card
        for color in COLORS:
            button = discord.ui.Button(
                label=COLOR_NAMES[color], style=discord.ButtonStyle.secondary
            )
            button.callback = self._make_callback(color)
            self.add_item(button)

    def _make_callback(self, color: str):
        async def callback(interaction: discord.Interaction):
            uid, card = self.uid, self.card
            reply = hand_reply(f"You played {card.name} and chose {COLOR_NAMES[color]}.", uid)
            await act(self.s, interaction, lambda g: g.play(uid, card, color), reply=reply)

        return callback


# ---------------------------------------------------------------------------
# Bot and slash commands
# ---------------------------------------------------------------------------

class PochoBot(discord.Client):
    def __init__(self, message_content: bool = False):
        intents = discord.Intents.default()
        intents.message_content = message_content  # needed for prefix commands
        super().__init__(intents=intents)
        self.tree = PochoTree(self)
        self._restart_notice_done = False

    async def setup_hook(self):
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        print(f"Logged in as {self.user} ({self.user.id})")
        await load_custom_emojis(self)
        if not self._restart_notice_done:
            self._restart_notice_done = True
            await notify_restart(self)
            await announce_back_online(self)
            loop_tasks["matchmaker"] = asyncio.create_task(matchmaker_loop())
            loop_tasks["chess"] = asyncio.create_task(chess_loop())
            loop_tasks["4row"] = asyncio.create_task(fr_loop())
            if backup.enabled:
                loop_tasks["backup"] = asyncio.create_task(backup_loop())
            else:
                print("Backups are off (set BACKUP_REPO and BACKUP_TOKEN to turn them on).")
        await self.change_presence(
            status=discord.Status.online, activity=discord.Game(name=STATUS_TEXT)
        )

    async def on_error(self, event_method: str, *args, **kwargs):
        note_error(event_method, sys.exc_info()[1])
        await super().on_error(event_method, *args, **kwargs)

    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None or not message.content:
            return
        if POCHO_WORD.fullmatch(message.content.strip()) and not block_message(message.author.id):
            if await call_pocho(message.channel.id, message.author.id):
                return
        if await chess_bare(message):
            return
        if await fr_bare(message):
            return
        if await mines_bare(message):
            return
        await handle_prefix(message)


pocho = app_commands.Group(
    name="pocho", description="Play Pocho, an Uno-style card game", guild_only=True
)


async def backup_loop() -> None:
    """Every few minutes, upload any data file that changed."""
    while True:
        try:
            names = await asyncio.to_thread(backup.backup_sync)
            if names:
                print("Backed up:", ", ".join(names))
        except BackupError as err:
            note_error("backup", err)
            print("Backup failed:", err)
        except Exception as err:
            note_error("backup", err)
            print("Backup failed:", type(err).__name__)
        await asyncio.sleep(max(BACKUP_MINUTES, 1) * 60)


async def announce_back_online(client: discord.Client) -> None:
    """After `P restart` / `P update`, say so in the channel where it was asked."""
    try:
        with open(RESTART_PATH, encoding="utf-8") as f:
            cid = int(f.read().strip())
        os.remove(RESTART_PATH)
    except (OSError, ValueError):
        return
    channel = client.get_channel(cid)
    if channel is not None:
        try:
            await channel.send("✅ Back online.")
        except discord.HTTPException:
            pass
        await post_whatsnew(channel)


def whatsnew_embeds(entries: list[dict]) -> list[discord.Embed]:
    """One embed per release: a heading per area, a bullet per change (kept inside Discord's size limits)."""
    embeds = []
    for entry in entries:
        e = discord.Embed(
            title=f"🆕 What's new in Pocho {entry['version']}: {entry['title']}",
            color=discord.Color.green(),
        )
        for heading, lines in entry["sections"][:25]:
            text = "\n".join(f"• {line}" for line in lines)
            e.add_field(name=heading[:256], value=text if len(text) <= 1024 else text[:1020] + "…", inline=False)
        e.set_footer(text=f"{PREFIX}commands lists everything you can do. {PREFIX}whatsnew shows this again.")
        embeds.append(e)
    return embeds


async def post_whatsnew(channel) -> None:
    """After an update, tell this channel what changed (once per version)."""
    entries = whatsnew.new_entries(whatsnew.load_seen(WHATSNEW_PATH))
    if not entries:
        return
    try:
        await channel.send(embeds=whatsnew_embeds(entries))
    except discord.HTTPException:
        return
    whatsnew.save_seen(WHATSNEW_PATH, whatsnew.ENTRIES[0]["version"])


async def notify_restart(client: discord.Client) -> None:
    """Games don't survive a restart. Tell the channels that had one, and clear the dead buttons."""
    for cid, mid in list(active.data.items()):
        if cid in sessions:
            continue
        try:
            channel = client.get_channel(cid) or await client.fetch_channel(cid)
            try:
                old = await channel.fetch_message(mid)
                await old.edit(
                    content="🔄 This game ended because the bot restarted.",
                    embed=None, attachments=[], view=None,
                )
            except discord.HTTPException:
                pass
            await channel.send(
                "🔄 The bot restarted, so the game here ended. "
                f"Start a new one with `/pocho start` or `{PREFIX}start`."
            )
        except discord.HTTPException:
            continue
    active.clear()


def make_client(message_content: bool) -> PochoBot:
    global bot_client
    client = PochoBot(message_content)
    bot_client = client
    client.tree.add_command(pocho)
    return client


def running_game_in(channel_id: int) -> Optional[Session]:
    s = sessions.get(channel_id)
    return s if (s is not None and s.game is not None) else None


def running_game(interaction: discord.Interaction) -> Optional[Session]:
    return running_game_in(interaction.channel_id)


async def no_game(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(
        "No game is running in this channel. Start one with `/pocho start`.", ephemeral=True
    )


GAME_ALIASES = {"pocho": "pocho", "chess": "chess", "4row": "4row", "fourrow": "4row", "four": "4row", "connect4": "4row", "c4": "4row", "minesweeper": "mines", "mines": "mines", "mine": "mines", "ms": "mines"}
GAME_LABELS = {"pocho": "Pocho", "chess": "Chess", "mines": "Minesweeper", "4row": "4 in a Row"}


def is_disabled(game: str, cid: int) -> bool:
    return flags.get(f"off:{game}:{cid}")


def disabled_list() -> list[tuple[str, int]]:
    out = []
    for key, on in flags.data.items():
        if on and key.startswith("off:"):
            _, game, cid = key.split(":", 2)
            if game in GAME_LABELS and cid.isdigit():
                out.append((game, int(cid)))
    return sorted(out)


def end_other_games(cid: int) -> str:
    """Owner tool: quietly end the chess, 4 in a Row or Minesweeper game(s) in a channel (no stats are recorded).
    Returns what was ended, like "chess", or "" when there was nothing."""
    ended = []
    for g in [g for g in chess_unique() if g.channel_id == cid and not g.over]:
        for u in g.players:
            if chess_games.get(u) is g:
                chess_games.pop(u, None)
        chess_save()
        ended.append("chess")
    for g in [g for g in fr_unique() if g.channel_id == cid and not g.over]:
        for u in g.players:
            if fr_games.get(u) is g:
                fr_games.pop(u, None)
        fr_save()
        ended.append("4 in a Row")
    for g in [g for g in mine_games.values() if g.channel_id == cid]:
        drop_mine_game(g)
        ended.append("Minesweeper")
    return " and ".join(dict.fromkeys(ended))


def channel_busy(cid: int, game: str = "") -> Optional[str]:
    """Which game is using this channel right now (only one at a time), or None.
    Players searching for a ranked match from here count too, except when it's more Pocho players joining them."""
    if cid in sessions or (game != "pocho" and any(e.channel_id == cid for e in queue.entries)):
        return "pocho"
    if any(not g.over and g.channel_id == cid for g in chess_unique()):
        return "chess"
    if any(not g.over and g.channel_id == cid for g in fr_unique()):
        return "4row"
    sweep_mines()
    if any(g.channel_id == cid for g in mine_games.values()):
        return "mines"
    return None


def channel_block(cid: int, game: str) -> Optional[str]:
    """An error text when `game` can't start in this channel (turned off, or another game is running)."""
    if is_disabled(game, cid):
        return f"🚫 {GAME_LABELS[game]} is turned off in this channel."
    busy = channel_busy(cid, game)
    if busy is not None:
        return (f"❌ A {GAME_LABELS[busy]} game is already running in this channel. "
                "Wait for it to finish, or play in another channel.")
    return None


async def open_lobby(
    channel, user_id: int, players: Optional[list[int]] = None, call_rule: bool = True,
    ranked: bool = False,
) -> Optional[str]:
    """Open a lobby in `channel`. Returns an error message, or None on success."""
    cid = channel.id
    if cid in sessions:
        return f"There's already a lobby or game in this channel. Use /pocho end to close it."
    if is_disabled("pocho", cid):
        return channel_block(cid, "pocho")
    if channel_busy(cid, "pocho") is not None:
        return channel_block(cid, "pocho")
    if queue.get(user_id):
        return f"You're in the ranked queue. Leave it first with `{PREFIX}unqueue`."
    s = Session(user_id, cid)
    s.ranked = ranked
    s.call_rule = True if ranked else (call_rule and POCHO_SECONDS > 0)
    if players:
        s.players = list(players)[: s.max_players]
    guild = getattr(channel, "guild", None)
    s.guild_id = getattr(guild, "id", 0)
    s.where = f"{getattr(guild, 'name', '?')} #{getattr(channel, 'name', cid)}"
    sessions[cid] = s
    try:
        s.view = LobbyView(s)
        s.message = await channel.send(embed=lobby_embed(s), view=s.view)
        active.set(cid, s.message.id)
    except discord.HTTPException:
        sessions.pop(cid, None)
        return (
            "I couldn't post in this channel. Give me Send Messages, Embed Links and "
            "Attach Files here."
        )
    return None


async def end_session(s: Session) -> None:
    async with s.lock:
        unregister(s)
        cancel_clock(s)
        cancel_calls(s)
        await cancel_donation(s)
        if s.game is not None and s.game.winner is None:
            history.record(s.guild_id, s.channel_id, s.start_players, None, s.started_at, ranked=s.ranked)
        for message, view in all_slots(s):
            if view:
                view.stop()
            try:
                await message.edit(content="🛑 Pocho game ended.", embed=None, attachments=[], view=None)
            except discord.HTTPException:
                pass


async def remove_from_session(
    s: Session, uid: int, why: Optional[str] = None, excused: bool = False
) -> bool:
    """Take a player out of a lobby or running game. Returns True if they were in it."""
    async with s.lock:
        if sessions.get(s.channel_id) is not s:
            return False
        if s.game is None:
            if uid not in s.players:
                return False
            s.players.remove(uid)
            try:
                if not s.players:
                    unregister(s)
                    if s.view:
                        s.view.stop()
                    await s.message.edit(content="Lobby closed.", embed=None, view=None)
                else:
                    if s.host == uid:
                        s.host = s.players[0]
                    await s.message.edit(embed=lobby_embed(s))
            except discord.HTTPException:
                pass
            return True
        try:
            if why:
                s.game.remove_player(uid, why)
            else:
                s.game.remove_player(uid)
        except GameError:
            return False
        s.idle.pop(uid, None)
        if excused:
            s.excused.add(uid)
        if s.donation is not None:
            await donation_player_left(s, uid)
        sync_calls(s)
        await refresh(s)
        return True


async def remove_everywhere(uid: int) -> int:
    count = 0
    queue.remove(uid)
    for s in list({id(x): x for x in sessions.values()}.values()):
        if await remove_from_session(s, uid, excused=True):
            count += 1
    return count


@pocho.command(
    name="start",
    description="Open a lobby, or (as the host) start the game once 2 to 8 players have joined",
)
async def start_cmd(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    error, what = await start_or_open(interaction.channel, interaction.user.id)
    if error:
        text = error
    elif what == "started":
        text = "Game started!"
    else:
        text = "Lobby created! Others join with /pocho join. When 2 or more are in, run /pocho start again."
    await interaction.followup.send(text, ephemeral=True)


@pocho.command(name="join", description="Join the lobby in this channel")
async def join_cmd(interaction: discord.Interaction):
    error = await join_lobby(interaction.channel_id, interaction.user.id)
    await interaction.response.send_message(error or "You joined the lobby!", ephemeral=True)


@pocho.command(name="end", description="End the current lobby or game in this channel")
async def end_cmd(interaction: discord.Interaction):
    s = sessions.get(interaction.channel_id)
    if s is None:
        return await interaction.response.send_message(
            "There's no Pocho lobby or game here.", ephemeral=True
        )
    if s.cross and interaction.user.id != OWNER_ID:
        return await interaction.response.send_message(
            "A cross-server match can't be ended from one server. Leave it with /pocho leave.", ephemeral=True
        )
    if (
        interaction.user.id not in (s.host, OWNER_ID)
        and not interaction.permissions.manage_messages
    ):
        return await interaction.response.send_message(
            "Only the host or a moderator can end it.", ephemeral=True
        )
    await end_session(s)
    await interaction.response.send_message("Ended.", ephemeral=True)


def stats_text(guild_id: int, uid: int) -> str:
    """Casual stats (this server) and ranked stats (all servers), kept apart."""
    st = history.stats(guild_id, uid)
    lines = [f"**Pocho stats**\n<@{uid}>\n", "🃏 **Casual** (this server)"]
    if st["games"]:
        lines.append(f"Games: {st['games']}, wins: {st['wins']}, win rate: {st['rate']}%")
        last = st["last"]
        if last is not None:
            result = "won" if last["winner"] == uid else "lost"
            lines.append(f"Last game: {result} <t:{last['end']}:R>")
    else:
        lines.append("No finished casual games here yet.")
    rk = ratings.stats(uid)
    lines.append(f"\n🏆 **Ranked** (all servers)")
    if rk["games"]:
        rate = round(100 * rk["wins"] / rk["games"])
        lines.append(f"{ratings.rank_name(uid)}, {rk['elo']} {RATING_NAME} (best: {rk['peak']})")
        lines.append(f"Games: {rk['games']}, wins: {rk['wins']}, losses: {rk['losses']}, win rate: {rate}%")
    else:
        lines.append("No ranked games yet.")
    mine_lines = mines_stats_lines(uid)
    if mine_lines:
        lines.append("\n💣 **Minesweeper**")
        lines.extend(mine_lines)
    chess_lines = chess_stats_lines(uid)
    if chess_lines:
        lines.append("\n♟️ **Chess**")
        lines.extend(chess_lines)
    fr_lines = fr_stats_lines(uid)
    if fr_lines:
        lines.append("\n🔴 **4 in a Row**")
        lines.extend(fr_lines)
    return "\n".join(lines)


def leaderboard_text(guild_id: int) -> str:
    rows = history.leaderboard(guild_id)
    tip = f"\n\nRanked board: `{PREFIX}lb ranked`"
    if not rows:
        return "**Casual leaderboard**\nNo finished casual games here yet. Play one!" + tip
    lines = [
        f"{n}. <@{uid}>: {wins} win{'s' if wins != 1 else ''} in {games} game{'s' if games != 1 else ''}"
        f" ({round(100 * wins / games)}%)"
        for n, (uid, wins, games) in enumerate(rows, 1)
    ]
    return "**Casual leaderboard** (this server)\n" + "\n".join(lines) + tip


def history_text(guild_id: int) -> str:
    games = history.recent(guild_id)
    if not games:
        return "No games have been played here yet."
    lines = []
    for g in games:
        others = len(g["players"]) - 1
        tag = " 🏆 ranked" if g.get("ranked") else ""
        if g["winner"] is None:
            lines.append(f"<t:{g['end']}:R>{tag}: ended without a winner ({len(g['players'])} players)")
        else:
            lines.append(
                f"<t:{g['end']}:R>{tag}: <@{g['winner']}> won against {others} other player{'s' if others != 1 else ''}"
            )
    return "**Recent games**\n" + "\n".join(lines)


# ---------------------------------------------------------------- Minesweeper
MINE_IDLE_SECONDS = 30 * 60


class MineMatch:
    """A race: two players, each on their own board; the first to clear theirs wins."""

    def __init__(self, a: int, b: int, level: str, channel_id: int):
        self.players = (a, b)
        self.level = level
        self.channel_id = channel_id
        self.winner: Optional[int] = None

    def other(self, uid: int) -> int:
        return self.players[1] if uid == self.players[0] else self.players[0]


class MineGame:
    def __init__(self, uid: int, channel_id: int, board: "ms.Board", match: Optional[MineMatch] = None):
        self.uid = uid
        self.channel_id = channel_id
        self.board = board
        self.match = match
        self.msg_id: Optional[int] = None
        self.msg_channel: Optional[int] = None
        self.last = time.time()
        self.fill: dict = {}          # a race winner's emoji on blank tiles: (row, col) -> emoji
        self.final: Optional[str] = None
        self.final_note = ""


mine_games: dict[int, MineGame] = {}


def drop_mine_game(game: MineGame) -> None:
    """Remove a game; a race ends for both players (nobody is left racing a ghost)."""
    for uid in (game.match.players if game.match else (game.uid,)):
        mine_games.pop(uid, None)


def mine_game_of(uid: int) -> Optional[MineGame]:
    game = mine_games.get(uid)
    if game and time.time() - game.last > MINE_IDLE_SECONDS:
        drop_mine_game(game)
        return None
    return game


def sweep_mines() -> None:
    now = time.time()
    for g in [g for g in mine_games.values() if now - g.last > MINE_IDLE_SECONDS]:
        drop_mine_game(g)


def mines_view(game: MineGame, note: str = "", final: Optional[str] = None) -> tuple[discord.Embed, discord.File]:
    """The board picture and its caption. `final` is 'won', 'lost' or 'quit' for a finished game."""
    b = game.board
    colors = {"won": discord.Color.green(), "lost": discord.Color.red(), "quit": discord.Color.dark_grey(),
              "raced": discord.Color.red(), "raced_win": discord.Color.green()}
    title = {"won": "🎉 You cleared the board!", "lost": "💥 Boom! You hit a mine.", "quit": "Game over.",
             "raced": "🏁 Too slow! Your opponent finished first.", "raced_win": "🏆 You win the race!"}.get(
        final, f"⚔️ Minesweeper race ({b.level})" if game.match else f"💣 Minesweeper ({b.level})"
    )
    e = discord.Embed(title=title, description=note or None, color=colors.get(final, discord.Color.blurple()))
    if game.match and final is None:
        rival = game.match.other(game.uid)
        rg = mine_games.get(rival)
        e.add_field(name="Your opponent", value=f"<@{rival}>: {race_progress(rg)}% cleared" if rg else f"<@{rival}>", inline=True)
    e.add_field(name="Mines left", value=str(b.flags_left), inline=True)
    e.add_field(name="Time", value=ms.format_time(b.seconds()), inline=True)
    e.add_field(name="Level", value=f"{b.level.title()} ({b.cols}×{b.rows}, {b.mine_count} mines)", inline=True)
    if final is None:
        e.set_footer(text=f"Type a tile like b4 to open it, or f b4 to flag it. {PREFIX}ms quit to stop.")
    e.set_image(url="attachment://minesweeper.png")
    pics = {cell: mc.tile_image(emoji, 34) for cell, emoji in game.fill.items()} if game.fill else None
    return e, _file(board_png(b, pics), "minesweeper.png")


def race_progress(game: Optional[MineGame]) -> int:
    """How much of the safe part of a board is open, in percent."""
    if game is None or game.board.mines is None:
        return 0
    b = game.board
    safe = b.rows * b.cols - b.mine_count
    return min(100, int(100 * len(b.revealed) / safe)) if safe else 100


def mines_start(uid: int, channel_id: int, level_text: str = "") -> tuple[Optional[str], Optional[MineGame], str]:
    """Returns (error, game, note). An existing game is just shown again."""
    sweep_mines()
    level = level_text.strip().lower()
    game = mine_game_of(uid)
    if game is not None:
        if game.channel_id != channel_id:
            return f"Your Minesweeper game is in <#{game.channel_id}>. Play it there, or `{PREFIX}mines quit` first.", None, ""
        if game.match is not None and level:
            return f"You're in a race right now. Finish it or `{PREFIX}mines quit` (that counts as giving up).", None, ""
        if level and level != game.board.level:
            return (f"You're already in a {game.board.level} game. Finish it or `{PREFIX}mines quit` first.", None, "")
        return None, game, "Here's your board again."
    if level and level not in ms.LEVELS:
        return "Pick a level: `easy`, `medium` or `hard`.", None, ""
    blocked = channel_block(channel_id, "mines")
    if blocked:
        return blocked, None, ""
    game = MineGame(uid, channel_id, ms.Board(level or "easy"))
    mine_games[uid] = game
    return None, game, "Tiles are named like **b4** (letter, number). Your first tile is always safe."


def mines_move(uid: int, action: str, text: str) -> tuple[Optional[str], Optional[MineGame], str, Optional[str]]:
    """Open or flag tiles. Returns (error, game, note, final) where final is won/lost when it ended.

    Tiles that can't be played (already open, flagged) are skipped with a note; the rest still go through.
    When nothing at all changed, the notes come back as the `error` so no new board is posted.
    """
    game = mine_game_of(uid)
    if game is None:
        return f"You have no game running. Start one with `{PREFIX}mines`.", None, "", None
    b = game.board
    settings = mine_settings.get(uid)
    notes: list[str] = []
    try:
        cells = ms.parse_cells(text, b)
        before = (len(b.revealed), len(b.flags), b.status)
        for r, c in cells:
            if action == "flag":
                note = b.toggle_flag(r, c, chordflag=settings["chordflag"])
            else:
                note = b.reveal(r, c, chord=settings["chording"])
            if note:
                notes.append(note)
            if b.status != "playing":
                break
    except ms.MineError as err:
        return f"❌ {err}", None, "", None
    game.last = time.time()
    extra = "\n".join(f"ℹ️ {n}" for n in notes)
    if (len(b.revealed), len(b.flags), b.status) == before:
        return (extra or "ℹ️ Nothing changed."), None, "", None
    if b.status == "playing":
        return None, game, extra, None
    if game.match is not None:   # a race: race_finish decides who won and posts both boards
        return None, game, extra, b.status
    mine_games.pop(uid, None)
    seconds = b.seconds()
    won = b.status == "won"
    new_best = mine_stats.record(uid, b.level, won, seconds)
    note = f"Cleared in **{ms.format_time(seconds)}**." + (" 🏅 New personal best!" if new_best else "") if won else (
        f"You hit a mine at **{ms.name(b.hit)}** after {ms.format_time(seconds)}."
    )
    return None, game, (note + ("\n" + extra if extra else "")), b.status


async def post_mines(channel, game: MineGame, note: str = "", final: Optional[str] = None, interaction=None,
                     view=None, content: Optional[str] = None) -> None:
    """Show the board at the bottom of the channel and remove the previous picture."""
    embed, file = mines_view(game, note, final)
    old_channel, old_id = game.msg_channel, game.msg_id
    kwargs: dict = dict(embed=embed, file=file)
    if view is not None:
        kwargs["view"] = view
    if content:
        kwargs["content"] = content
        kwargs["allowed_mentions"] = discord.AllowedMentions(users=[discord.Object(game.uid)])
    if interaction is not None:
        await interaction.response.send_message(**kwargs)
        sent = await interaction.original_response()
    else:
        sent = await channel.send(**kwargs)
    game.msg_id, game.msg_channel = sent.id, getattr(sent.channel, "id", game.channel_id)
    if old_id and bot_client is not None:
        try:
            await bot_client.get_partial_messageable(old_channel).get_partial_message(old_id).delete()
        except (discord.HTTPException, AttributeError):
            pass


def race_new(a: int, b: int, level: str, channel_id: int) -> tuple[Optional[str], Optional[MineMatch]]:
    sweep_mines()
    if a == b:
        return "❌ You can't race yourself.", None
    for uid in (a, b):
        if mine_game_of(uid) is not None:
            return (f"❌ {'You are' if uid == a else f'<@{uid}> is'} already in a Minesweeper game."), None
    blocked = channel_block(channel_id, "mines")
    if blocked:
        return blocked, None
    match = MineMatch(a, b, level, channel_id)
    for uid in (a, b):
        mine_games[uid] = MineGame(uid, channel_id, ms.Board(level), match)   # each player's own random board
    return None, match


async def race_start(channel, match: MineMatch, interaction=None) -> None:
    b = ms.LEVELS[match.level]
    for uid in match.players:
        game = mine_games[uid]
        await post_mines(
            channel, game,
            f"Race on **{match.level}** ({b[1]}×{b[0]}, {b[2]} mines): your own board, first to clear it wins. "
            f"Hit a mine and you lose. Tiles are named like **b4**; your first tile is always safe. Go!",
            None, None, content=f"<@{uid}>",
        )


def race_challenge_text(challenger: int, target: Optional[int], level: str) -> str:
    rows, cols, mines = ms.LEVELS[level]
    who_ = f"challenges <@{target}> to" if target is not None else "wants"
    tail = "" if target is not None else " Anyone can accept!"
    return (f"💣 <@{challenger}> {who_} a Minesweeper race on **{level}** ({cols}×{rows}, {mines} mines). "
            f"Each of you gets your own board; the first to clear theirs wins. Hit a mine and you lose.{tail}")


class MineRaceView(GuardedView):
    def __init__(self, challenger: int, target: Optional[int], level: str):
        super().__init__(timeout=300)
        self.challenger, self.target, self.level = challenger, target, level
        self.pick.options = [discord.SelectOption(label=lv.title(), value=lv, default=lv == level) for lv in ms.LEVELS]

    @discord.ui.select(placeholder="Board size", options=[discord.SelectOption(label="Easy", value="easy")])
    async def pick(self, interaction: discord.Interaction, select: discord.ui.Select):
        if interaction.user.id not in (self.challenger, self.target) and self.target is not None:
            return await interaction.response.send_message("Only the two players can change this.", ephemeral=True)
        if interaction.user.id == self.challenger or self.target is not None:
            self.level = select.values[0]
            for opt in select.options:
                opt.default = opt.value == self.level
            return await interaction.response.edit_message(content=race_challenge_text(self.challenger, self.target, self.level), view=self)
        await interaction.response.send_message("Only the challenger can change an open challenge.", ephemeral=True)

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, match = race_new(self.challenger, uid, self.level, interaction.channel_id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted! Race on **{self.level}**.", view=None)
        await race_start(interaction.channel, match)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content="Challenge " + ("cancelled." if uid == self.challenger else "declined."), view=None)


async def mines_race_command(channel, uid: int, text: str, interaction=None) -> Optional[str]:
    """`P ms comp [@user] [easy|medium|hard]`: post a race challenge."""
    level, target = "easy", None
    for token in text.split():
        if token.lower() in ms.LEVELS:
            level = token.lower()
        elif target is None and USER_TOKEN.fullmatch(token):
            target = parse_user(token)
        else:
            return f"❌ Try `{PREFIX}ms comp @user hard` (levels: easy, medium, hard). Leave out the user for an open race."
    sweep_mines()
    if mine_game_of(uid) is not None:
        return "❌ You're already in a Minesweeper game."
    blocked = channel_block(channel.id, "mines")
    if blocked:
        return blocked
    if target is not None:
        if target == uid:
            return "❌ You can't race yourself."
        if block_message(target):
            return "❌ They can't play right now."
        if mine_game_of(target) is not None:
            return f"❌ <@{target}> is already in a Minesweeper game."
    view = MineRaceView(uid, target, level)
    mentions = discord.AllowedMentions(users=[discord.Object(target)]) if target is not None else discord.AllowedMentions.none()
    text_ = race_challenge_text(uid, target, level)
    if interaction is not None:
        await interaction.response.send_message(text_, view=view, allowed_mentions=mentions)
    else:
        await channel.send(text_, view=view, allowed_mentions=mentions)
    return None


class MineFillView(GuardedView):
    """The winner's emoji button: each click fills one more blank tile on their board and on the opponent's."""

    def __init__(self, game: MineGame, emoji: str, rival: Optional[MineGame] = None):
        super().__init__(timeout=1800)
        self.game, self.rival, self.emoji = game, rival, emoji
        self.cells = [c for c in mc.blank_cells(game.board) if c not in game.fill]
        random.shuffle(self.cells)
        self.rcells = [c for c in mc.blank_cells(rival.board) if c not in rival.fill] if rival else []
        random.shuffle(self.rcells)
        self.total = len(self.cells) + len(game.fill)
        self.button = discord.ui.Button(emoji=emoji, label=f"{len(game.fill)}/{self.total}", style=discord.ButtonStyle.success,
                                        disabled=not (self.cells or self.rcells))
        self.button.callback = self.click
        self.add_item(self.button)

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.game.uid:
            return await interaction.response.send_message("Only the winner can use this button.", ephemeral=True)
        if self.cells:
            self.game.fill[self.cells.pop()] = self.emoji
        rival_changed = False
        if self.rival is not None and self.rcells:
            self.rival.fill[self.rcells.pop()] = self.emoji
            rival_changed = True
        self.button.label = f"{len(self.game.fill)}/{self.total}"
        if not self.cells and not self.rcells:
            self.button.disabled = True
            self.button.label = f"All filled 🎉"
        embed, file = mines_view(self.game, self.game.final_note, self.game.final)
        await interaction.response.edit_message(embed=embed, attachments=[file], view=self)
        if rival_changed and self.rival.msg_id and bot_client is not None:
            try:
                e2, f2 = mines_view(self.rival, self.rival.final_note, self.rival.final)
                await bot_client.get_partial_messageable(self.rival.msg_channel).get_partial_message(self.rival.msg_id).edit(
                    embed=e2, attachments=[f2])
            except (discord.HTTPException, AttributeError):
                pass


async def race_finish(channel, game: MineGame, final: str, extra: str, interaction=None) -> None:
    """A racer cleared their board, hit a mine or gave up: pick the winner and show both final boards."""
    match = game.match
    me = game.uid
    rival = match.other(me)
    winner = me if final == "won" else rival
    match.winner = winner
    rg = mine_games.get(rival)
    drop_mine_game(game)
    seconds = game.board.seconds()
    if final == "won":
        mine_note = f"🏁 Cleared in **{ms.format_time(seconds)}**. You win the race against <@{rival}>!"
        rival_note = f"<@{me}> cleared their board first. Here's where your mines were."
        mine_final, rival_final = "won", "raced"
    elif final == "lost":
        mine_note = f"You hit a mine at **{ms.name(game.board.hit)}**. <@{rival}> wins the race."
        rival_note = f"<@{me}> hit a mine, so you win the race!"
        mine_final, rival_final = "lost", "raced_win"
    else:
        mine_note = f"You gave up. <@{rival}> wins the race."
        rival_note = f"<@{me}> gave up, so you win the race!"
        mine_final, rival_final = "quit", "raced_win"
    if extra:
        mine_note += "\n" + extra
    if rg is not None and rg.board.status == "playing":
        rg.board.status, rg.board.ended, rg.board.hit = "lost", time.time(), None   # shows where the mines were
    boards = [(game, mine_note, mine_final, interaction), (rg, rival_note, rival_final, None)]
    for g, note, fin, inter_ in boards:
        if g is None:
            continue
        g.final, g.final_note = fin, note
        view = None
        if g.uid == winner:
            emoji = win_emoji.get(g.uid, "ms") or mc.pick_emoji()
            other = rg if g is game else game
            if mc.blank_cells(g.board) or (other is not None and mc.blank_cells(other.board)):
                await asyncio.to_thread(mc.load_emoji, emoji)   # may fetch the picture once; never blocks the bot
                view = MineFillView(g, emoji, other)
                g.final_note = note + f"\nTap {emoji} to fill both boards with it!"
                note = g.final_note
        await post_mines(channel, g, note, fin, inter_, view=view, content=f"<@{g.uid}>")


def winemoji_text(uid: int) -> str:
    def show(game):
        return win_emoji.get(uid, game) or "random"
    return (f"🎉 Your victory emoji: Minesweeper {show('ms')}, chess {show('chess')}, 4 in a Row {show('4row')}\n"
            f"Change it: `{PREFIX}winemoji 🦊` (all games), `{PREFIX}winemoji ms 🦊`, `{PREFIX}winemoji chess 🦊`, `{PREFIX}winemoji 4row 🦊`. "
            f"`{PREFIX}winemoji random` goes back to a random one.\n"
            f"🤔 Chess bot reaction (added to your typed move while it thinks): {win_emoji.get(uid, 'think') or CHESS_THINKING_EMOJI}\n"
            f"Change it: `{PREFIX}winemoji think 🧠`. `{PREFIX}winemoji think default` resets it.\n"
            f"✨ Community emojis: `{PREFIX}winemoji list`, then `{PREFIX}winemoji <name>`. Submit your own: `{PREFIX}winemoji submit <custom emoji> name` (the owner approves it).")


def winemoji_command(uid: int, text: str) -> str:
    """`P winemoji [ms|chess] <emoji|random>`: pick the emoji you fill the boards with after a win."""
    words = text.split()
    if not words:
        return winemoji_text(uid)
    games = ["ms", "chess", "4row"]
    if words[0].lower() in ("think", "thinking", "react", "reaction"):
        games, words = ["think"], words[1:]
    elif words[0].lower() in ("ms", "mines", "minesweeper"):
        games, words = ["ms"], words[1:]
    elif words[0].lower() == "chess":
        games, words = ["chess"], words[1:]
    elif words[0].lower() in ("4row", "fourrow", "c4"):
        games, words = ["4row"], words[1:]
    if len(words) != 1:
        return f"❌ Try `{PREFIX}winemoji 🦊` or `{PREFIX}winemoji chess random`."
    if words[0].lower() in ("random", "reset", "none", "default"):
        emoji = None
    elif wm_lib.token(words[0]) is not None:   # an approved community emoji, by name
        emoji = wm_lib.token(words[0])
    elif wl.parse_custom(words[0]) is not None:
        if words[0] not in wm_lib.approved_tokens() and uid != OWNER_ID:
            return (f"❌ That custom emoji isn't approved yet. Submit it with `{PREFIX}winemoji submit {words[0]} name` "
                    f"and the owner will review it. `{PREFIX}winemoji list` shows the approved ones.")
        emoji = words[0]
    else:
        emoji = mc.clean_emoji(words[0])
        if emoji is None:
            return (f"❌ Send one emoji like 🦊 or 🇵🇰, or the name of an approved one (`{PREFIX}winemoji list`). "
                    f"Want your own custom emoji? `{PREFIX}winemoji submit <emoji> name`.")
    for g in games:
        win_emoji.set(uid, g, emoji)
    return "✅ Done.\n" + winemoji_text(uid)


NUKE_COOLDOWN = 30.0
nuke_last: dict[int, float] = {}


async def nuke_command(message: discord.Message, uid: int, rest: str) -> None:
    """`P nuke <country>`: a harmless cartoon blast GIF. Only country names work."""
    country = nk.find_country(rest) if rest.strip() else None
    if country is None:
        return await reply_temp(message, f"❌ Pick a real country, like `{PREFIX}nuke Japan`." if rest.strip()
                                else f"❌ Which country? Try `{PREFIX}nuke Japan`.")
    left = NUKE_COOLDOWN - (time.time() - nuke_last.get(uid, 0.0))
    if left > 0:
        return await reply_temp(message, f"⏳ The launch codes are recharging. Try again in {int(left) + 1}s.")
    nuke_last[uid] = time.time()
    data = await asyncio.to_thread(nk.render_gif)
    e = discord.Embed(title="☢️ NUKE LAUNCHED", description=f"<@{uid}> sent a cartoon nuke at **{country}**!", color=discord.Color.orange())
    e.set_image(url="attachment://nuke.gif")
    e.set_footer(text="Just a joke. Nobody was harmed.")
    await message.channel.send(embed=e, file=_file(data, "nuke.gif"), allowed_mentions=NO_PINGS)


WM_REVIEW_COLOR = discord.Color.orange()


def wm_request_embed(rid: int, req: dict, note: str = "") -> tuple[discord.Embed, str]:
    e = discord.Embed(title=f"Winemoji request #{rid}", color=WM_REVIEW_COLOR,
                      description=f"<@{req['by']}> wants **{req['name']}** as a victory emoji.\n"
                                  f"Source emoji ID `{req['emoji_id']}`" + (" (animated, shown as a still)" if req["animated"] else "") + (f"\n{note}" if note else ""))
    e.set_image(url="attachment://emoji.png")
    return e, f"`{PREFIX}winemoji approve {rid}` or `{PREFIX}winemoji reject {rid}`"


async def wm_approve(rid: int) -> str:
    """Add the requested emoji to the bot and make it pickable. Returns a message for the owner."""
    req = wm_lib.request(rid)
    if req is None:
        return f"❌ There's no waiting request #{rid}."
    if bot_client is None:
        return "❌ The bot isn't ready yet."
    try:
        data = await asyncio.to_thread(wl.fetch_image, req["emoji_id"], req["animated"])
        created = await bot_client.create_application_emoji(name=f"win_{req['name']}", image=data)
    except ValueError as err:
        return f"❌ {err}"
    except discord.HTTPException as err:
        return f"❌ Discord said no: {err.text or err}"
    token = f"<{'a' if created.animated else ''}:{created.name}:{created.id}>"
    wm_lib.approve(rid, token, created.id)
    await load_custom_emojis(bot_client)
    await wm_tell(req["by"], f"✅ Your victory emoji **{req['name']}** was approved! Use it with `{PREFIX}winemoji {req['name']}`. {token}")
    return f"✅ Approved **{req['name']}** {token}. Everyone can use it with `{PREFIX}winemoji {req['name']}`."


async def wm_reject(rid: int) -> str:
    req = wm_lib.reject(rid)
    if req is None:
        return f"❌ There's no waiting request #{rid}."
    await wm_tell(req["by"], f"Your victory emoji request **{req['name']}** wasn't approved.")
    return f"🗑️ Rejected request #{rid} ({req['name']})."


async def wm_tell(uid: int, text: str) -> None:
    """Best-effort private message (people can have DMs closed)."""
    if bot_client is None:
        return
    try:
        user = await bot_client.fetch_user(uid)
        await user.send(text, allowed_mentions=NO_PINGS)
    except (discord.HTTPException, AttributeError):
        pass


class WmReviewView(GuardedView):
    def __init__(self, rid: int):
        super().__init__(timeout=None)
        self.rid = rid

    async def _check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != OWNER_ID:
            await interaction.response.send_message("Only the owner can decide this.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check(interaction):
            return
        await interaction.response.defer()
        text = await wm_approve(self.rid)
        await interaction.edit_original_response(content=None, embed=wm_reply_embed(text), view=None)

    @discord.ui.button(label="Reject", style=discord.ButtonStyle.danger)
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check(interaction):
            return
        await interaction.response.defer()
        text = await wm_reject(self.rid)
        await interaction.edit_original_response(content=None, embed=wm_reply_embed(text), view=None)


async def wm_notify_owner(rid: int, req: dict, data: bytes) -> bool:
    """Send the owner the picture with Approve / Reject buttons. False if their DMs are closed."""
    if bot_client is None:
        return False
    embed, footer = wm_request_embed(rid, req)
    try:
        owner = await bot_client.fetch_user(OWNER_ID)
        await owner.send(content=footer, embed=embed, file=_file(data, "emoji.png"), view=WmReviewView(rid), allowed_mentions=NO_PINGS)
        return True
    except (discord.HTTPException, AttributeError):
        return False


def wm_reply_embed(text: str) -> discord.Embed:
    """A winemoji answer as an embed: red for errors, green when something worked, blurple for plain info."""
    first = text.lstrip()[:2]
    color = discord.Color.red() if first.startswith("❌") else \
        discord.Color.green() if first[:1] in ("✅", "📨", "🗑") else discord.Color.blurple()
    return discord.Embed(title="🎉 Victory emoji", description=text[:4000], color=color)


def wm_list_text() -> str:
    names = wm_lib.names()
    if not names:
        return "No community victory emojis yet. Submit one: `winemoji submit <custom emoji> name`."
    return "\n".join(f"{wm_lib.token(n)} `{n}`" for n in names)


async def winemoji_async(message: discord.Message, uid: int, rest: str) -> None:
    """`P winemoji ...`: the sync picker, plus submit / list for everyone and requests / approve / reject / remove for the owner."""
    words = rest.split()
    word = words[0].lower() if words else ""
    owner = uid == OWNER_ID

    async def say(text: str) -> None:
        await message.channel.send(embed=wm_reply_embed(text), allowed_mentions=NO_PINGS)

    if word in ("list", "emojis", "community"):
        return await send_info(message, wm_list_text(), "Community victory emojis")
    if word in ("submit", "suggest", "request"):
        if len(words) < 2 or wl.parse_custom(words[1]) is None:
            return await say(f"❌ Paste a custom emoji and give it a name: `{PREFIX}winemoji submit <:fox:123456789012345678> fox`. "
                             "The owner reviews it before anyone can use it.")
        animated, src_name, src_id = wl.parse_custom(words[1])
        name = (words[2] if len(words) > 2 else src_name).lower()
        error, rid = wm_lib.submit(uid, name, src_id, animated)
        if error:
            return await say(f"❌ {error}")
        req = wm_lib.request(rid)
        try:
            data = await asyncio.to_thread(wl.fetch_image, src_id, animated)
        except ValueError as err:
            wm_lib.reject(rid)
            return await say(f"❌ {err}")
        delivered = await wm_notify_owner(rid, req, data)
        return await say(f"📨 Sent **{name}** to the owner for approval (request #{rid})."
                         + ("" if delivered else " The owner will see it in their request list."))
    if word in ("requests", "pending", "approve", "reject", "remove", "delete"):
        if not owner:
            return await say("❌ Only the owner can do that.")
        if word in ("requests", "pending"):
            rows = [f"#{rid} **{r['name']}** by <@{r['by']}>: `{PREFIX}winemoji approve {rid}` / `reject {rid}`" for rid, r in wm_lib.pending()]
            return await send_info(message, "\n".join(rows) if rows else "No requests are waiting.", "Winemoji requests")
        if len(words) < 2:
            return await say(f"❌ Say which one: `{PREFIX}winemoji {word} <number or name>`.")
        if word in ("approve", "reject"):
            if not words[1].isdigit():
                return await say("❌ Give the request number from `winemoji requests`.")
            return await say(await (wm_approve if word == "approve" else wm_reject)(int(words[1])))
        entry = wm_lib.remove(words[1])
        if entry is None:
            return await say("❌ There's no approved emoji with that name.")
        for u, games in list(win_emoji.data.items()):   # nobody keeps a victory emoji that no longer exists
            for game, value in list(games.items()):
                if value == entry["token"]:
                    win_emoji.set(int(u), game, None)
        try:
            if bot_client is not None:
                for e in await bot_client.fetch_application_emojis():
                    if e.id == entry["id"]:
                        await e.delete()
                await load_custom_emojis(bot_client)
        except discord.HTTPException:
            pass
        return await say(f"🗑️ Removed **{words[1].lower()}**.")
    await say(winemoji_command(uid, rest))


# ---------------------------------------------------------------------------
# Cosmetics: P inv, P equip, P unequip, P share, P unshare, P coown, P uncoown, P access
# ---------------------------------------------------------------------------

ROLE_LABEL = {"owner": "👑 owner", "coowner": "🤝 co-owner", "access": "🔑 access", "free": "free for everyone", "badge": "🧪 tester badge"}
NO_PINGS = discord.AllowedMentions.none()


def cos_inventory_embed(uid: int) -> discord.Embed:
    e = discord.Embed(title="🎒 Your inventory", color=discord.Color.blurple())
    for game, (emoji, name) in cos.GAMES.items():
        items = cosmetic_store.owned_by(uid, game)
        worn = cosmetic_store.equipped(uid, game)
        lines = []
        for item in items:
            info = cos.ITEMS[item]
            mark = "✅" if item == worn else "▫️"
            tag = ROLE_LABEL[cosmetic_store.role(uid, item)]
            anim = " 🎞️ animated" if info["animated"] else ""
            lines.append(f"{mark} **{info['name']}** ({tag}){anim}\n{info['desc']}")
        e.add_field(name=f"{emoji} {name}", value="\n".join(lines) or "No cosmetics yet.", inline=False)
    e.set_footer(text=f"{PREFIX}equip chess galaxy: wear one · {PREFIX}unequip chess: back to the normal board")
    return e


def cos_split_words(rest: str) -> tuple[list[int], Optional[str], list[str]]:
    """Pull the @mentions out of a command; return (user ids, game if one was named first, other words)."""
    users, words = [], []
    for token in rest.split():
        m = USER_TOKEN.fullmatch(token)
        if m:
            users.append(int(m.group(1) or m.group(2)))
        else:
            words.append(token)
    game = None
    if words and words[0].lower() in cos.GAME_ALIASES:
        game, words = cos.GAME_ALIASES[words[0].lower()], words[1:]
    return list(dict.fromkeys(users)), game, words


def cos_items_named(uid: int, game: Optional[str], words: list[str], need_share: bool) -> tuple[list[str], Optional[str]]:
    """The cosmetics a command is about ('all' = every one you may share), or (those, an error text)."""
    name = " ".join(words)
    if not name:
        return [], "❌ Say which cosmetic, like `galaxy` (or `all`)."
    if name.lower() == "all":
        items = [i for i, info in cos.ITEMS.items()
                 if not info["default"] and (game is None or info["game"] == game) and cosmetic_store.can_share(uid, i)]
        return items, None if items else "❌ You don't have any cosmetics you can share."
    item = cos.find_item(name, game)
    if item is None:
        return [], f"❌ There's no cosmetic called `{name}`. `{PREFIX}inv` shows yours."
    if cos.ITEMS[item]["default"]:
        return [], f"❌ **{cos.ITEMS[item]['name']}** is free for everyone, nothing to share."
    if need_share and not cosmetic_store.can_share(uid, item):
        return [], f"❌ You can't share **{cos.ITEMS[item]['name']}**: only the owner and co-owners can."
    return [item], None


def equip_command(uid: int, rest: str) -> str:
    _, game, words = cos_split_words(rest)
    name = " ".join(words)
    if not name:
        return f"❌ Try `{PREFIX}equip chess galaxy`. `{PREFIX}inv` shows what you have."
    item = cos.find_item(name, game)
    if item is None:
        return f"❌ There's no cosmetic called `{name}`. `{PREFIX}inv` shows what you have."
    info = cos.ITEMS[item]
    if not cosmetic_store.can_use(uid, item):
        return f"❌ You don't have **{info['name']}**. Ask the owner or a co-owner for access."
    cosmetic_store.equip(uid, item)
    emoji, game_name = cos.GAMES[info["game"]]
    extra = ""
    if info["game"] == "chess":
        extra = " On your turn the board shows your skin (against the bot it always matches yours)."
    return f"✅ You're wearing **{info['name']}** in {game_name}.{extra}"


def unequip_command(uid: int, rest: str) -> str:
    _, game, words = cos_split_words(rest)
    if game is None and words and words[0].lower() in ("all", "everything"):
        for g in cos.GAMES:
            cosmetic_store.unequip(uid, g)
        return "✅ Back to the normal look everywhere."
    if game is None and words:
        item = cos.find_item(" ".join(words))
        game = cos.ITEMS[item]["game"] if item else None
    if game is None:
        return f"❌ Try `{PREFIX}unequip chess`."
    had = cosmetic_store.unequip(uid, game)
    return f"✅ Back to the normal {cos.GAMES[game][1]} look." if had else f"You weren't wearing anything in {cos.GAMES[game][1]}."


def owned_lines(uid: int) -> str:
    suffix = {"owner": " (owner)", "coowner": " (co)", "access": "", "badge": ""}
    lines = []
    for game, (emoji, name) in cos.GAMES.items():
        for item in cosmetic_store.owned_by(uid, game):
            if cos.ITEMS[item]["default"]:
                continue
            worn = " ✅ wearing" if cosmetic_store.equipped(uid, game) == item else ""
            lines.append(f"{emoji} {cos.ITEMS[item]['name']}{suffix[cosmetic_store.role(uid, item)]}{worn}")
    return "\n".join(lines)


def owned_command(uid: int, rest: str) -> str:
    """P owned: your own cosmetics, with (co) next to the ones you co-own. The bot owner can add names (P owned @user)
    to see theirs."""
    if not rest.strip():
        return owned_lines(uid) or "You don't own any cosmetics yet."
    if uid != OWNER_ID:
        return f"❌ `{PREFIX}owned` only shows your own cosmetics. Send it on its own."
    users = []
    for token in rest.split():
        m = USER_TOKEN.fullmatch(token)
        if m is None:
            return f"❌ Try `{PREFIX}owned @user @user2`."
        users.append(int(m.group(1) or m.group(2)))
    users = list(dict.fromkeys(users))
    if len(users) > 10:
        return "❌ Up to 10 people at a time."
    return "\n\n".join(f"**<@{u}>**\n" + (owned_lines(u) or "Doesn't own any cosmetics yet.") for u in users)


def share_command(uid: int, rest: str, grant: bool) -> str:
    users, game, words = cos_split_words(rest)
    verb = "share" if grant else "unshare"
    if not users:
        return f"❌ Say who: `{PREFIX}{verb} galaxy @user` (or `all` instead of a name)."
    if len(users) > 10:
        return "❌ Up to 10 people at a time."
    items, error = cos_items_named(uid, game, words, need_share=True)
    if error:
        return error
    lines = []
    for item in items:
        name = cos.ITEMS[item]["name"]
        for target in users:
            if target == cosmetic_store.owner_id:
                lines.append(f"<@{target}> is the owner of **{name}**.")
            elif grant:
                lines.append(f"🔑 <@{target}> can now use **{name}**." if cosmetic_store.grant(item, target)
                             else f"<@{target}> already has **{name}**.")
            else:
                was = cosmetic_store.revoke(item, target, remove_coowner=uid == OWNER_ID)
                if was == "coowner-protected":
                    lines.append(f"❌ <@{target}> is a co-owner of **{name}**: only the owner can remove that.")
                elif was is None:
                    lines.append(f"<@{target}> didn't have **{name}**.")
                else:
                    lines.append(f"✅ <@{target}> no longer has **{name}**.")
    return "\n".join(lines)


def purge_command(uid: int, rest: str) -> str:
    """P purge galaxy: take access from everyone except co-owners. Owner and co-owners of the cosmetic only."""
    users, game, words = cos_split_words(rest)
    if users:
        return f"❌ `{PREFIX}purge` removes everybody, no names needed. To remove one person use `{PREFIX}unshare`."
    items, error = cos_items_named(uid, game, words, need_share=True)
    if error:
        return error
    lines = []
    for item in items:
        name = cos.ITEMS[item]["name"]
        removed = cosmetic_store.purge(item)
        if not removed:
            lines.append(f"Nobody had plain access to **{name}**.")
            continue
        shown = ", ".join(f"<@{u}>" for u in removed[:15]) + (f" and {len(removed) - 15} more" if len(removed) > 15 else "")
        lines.append(f"🧹 Removed access to **{name}** from **{len(removed)}** {'person' if len(removed) == 1 else 'people'}: {shown}")
    note = "\nCo-owners kept their access. People with the tester badge keep Tester until the badge is removed."
    return "\n".join(lines) + (note if any("Removed" in ln for ln in lines) else "")


COS_TITLES = {"equip": "🎨 Equip", "unequip": "🎨 Unequip", "share": "🔑 Share", "unshare": "🔑 Unshare",
              "coown": "🤝 Co-owner", "uncoown": "🤝 Co-owner", "access": "🔐 Access", "owned": "🎒 Your cosmetics",
              "purge": "🧹 Purge"}


def cos_reply_embed(command: str, text: str) -> discord.Embed:
    """A command's answer as an embed: red when it all failed, orange when some did, green for success."""
    lines = [ln for ln in text.split("\n") if ln.strip()]
    bad = [ln for ln in lines if ln.startswith("❌")]
    if command in ("access", "owned"):
        color = discord.Color.red() if lines and len(bad) == len(lines) else discord.Color.blurple()
    elif lines and len(bad) == len(lines):
        color = discord.Color.red()
    elif bad:
        color = discord.Color.orange()
    else:
        color = discord.Color.green()
    return discord.Embed(title=COS_TITLES.get(command, "🎨 Cosmetics"), description=text[:4000], color=color)


def coown_command(uid: int, rest: str, add: bool) -> str:
    if uid != OWNER_ID:
        return "hahahahaha loser"
    users, game, words = cos_split_words(rest)
    verb = "coown" if add else "uncoown"
    if not users:
        return f"❌ Say who: `{PREFIX}{verb} galaxy @user` (or `all`)."
    if len(users) > 10:
        return "❌ Up to 10 people at a time."
    items, error = cos_items_named(uid, game, words, need_share=True)
    if error:
        return error
    lines = []
    for item in items:
        name = cos.ITEMS[item]["name"]
        for target in users:
            if target == OWNER_ID:
                lines.append("You already own everything.")
            elif add:
                lines.append(f"🤝 <@{target}> is now a co-owner of **{name}**." if cosmetic_store.make_coowner(item, target)
                             else f"<@{target}> is already a co-owner of **{name}**.")
            else:
                lines.append(f"✅ <@{target}> is no longer a co-owner of **{name}** (they keep access; `{PREFIX}unshare` removes that too)."
                             if cosmetic_store.remove_coowner(item, target)
                             else f"<@{target}> isn't a co-owner of **{name}**.")
    return "\n".join(lines)


def access_command(uid: int, rest: str) -> str:
    _, game, words = cos_split_words(rest)
    items, error = cos_items_named(uid, game, words, need_share=True)
    if error:
        return error
    lines = []
    for item in items:
        co = cosmetic_store.coowners(item)
        plain = [u for u in cosmetic_store.users(item) if u not in co]
        lines.append(
            f"**{cos.ITEMS[item]['name']}**\n"
            f"👑 Owner: <@{cosmetic_store.owner_id}>\n"
            f"🤝 Co-owners: {', '.join(f'<@{u}>' for u in co) or 'nobody'}\n"
            f"🔑 Access: {', '.join(f'<@{u}>' for u in plain) or 'nobody'}"
        )
    return "\n\n".join(lines)


def mines_best_text(level: str) -> str:
    rows = mine_stats.best_times(level)
    head = f"**Fastest {level} times**"
    if not rows:
        return head + f"\nNobody has cleared a {level} board yet."
    lines = [f"{n}. <@{uid}>: {ms.format_time(best)} ({wins} win{'s' if wins != 1 else ''})" for n, (uid, best, wins) in enumerate(rows, 1)]
    return head + "\n" + "\n".join(lines) + (
        f"\n\nOther levels: `{PREFIX}lb mines easy|medium|hard`. Most wins: `{PREFIX}lb mines wins`"
    )


def mines_wins_text() -> str:
    rows = mine_stats.most_wins()
    head = "**Most Minesweeper wins**"
    if not rows:
        return head + "\nNobody has won a board yet."
    lines = []
    for n, (uid, wins, games, per) in enumerate(rows, 1):
        detail = ", ".join(f"{lv} {per[lv]}" for lv in ms.LEVELS if lv in per)
        lines.append(f"{n}. <@{uid}>: {wins} win{'s' if wins != 1 else ''} in {games} game{'s' if games != 1 else ''} ({detail})")
    return head + "\n" + "\n".join(lines) + f"\n\nFastest times: `{PREFIX}lb mines easy|medium|hard`"


def mines_stats_lines(uid: int) -> list[str]:
    data = mine_stats.get(uid)
    lines = []
    for level in ms.LEVELS:
        e = data.get(level)
        if e and e["games"]:
            best = f", best {ms.format_time(e['best'])}" if e.get("best") is not None else ""
            lines.append(f"{level.title()}: {e['wins']} won of {e['games']}{best}")
    return lines


async def mines_command(channel, uid: int, arg: str, interaction=None) -> Optional[str]:
    """`P mines [easy|medium|hard|quit|top [level]]`. Returns an error text, or None when it posted."""
    word, _, extra = arg.strip().partition(" ")
    word = word.lower()
    if word in ("settings", "setting", "options"):
        return await mines_settings(channel, uid, extra, interaction)
    if word in ("quit", "stop", "end", "giveup"):
        game = mine_game_of(uid)
        if game is None:
            return "You have no game running."
        if game.match is not None:
            game.board.status, game.board.ended, game.board.hit = "lost", time.time(), None
            await race_finish(channel, game, "quit", "", interaction)
            return None
        mine_games.pop(uid, None)
        mine_stats.record(uid, game.board.level, False, game.board.seconds())
        game.board.status, game.board.ended = "lost", time.time()
        game.board.hit = None
        await post_mines(channel, game, "You gave up. Here's where the mines were.", "quit", interaction)
        return None
    if word in ("top", "best", "lb"):
        level = (extra.strip().lower() or "easy")
        if level not in ms.LEVELS and level != "wins":
            return "Pick a level (`easy`, `medium`, `hard`) or `wins`."
        text = mines_wins_text() if level == "wins" else mines_best_text(level)
        embeds = info_embeds(text)
        if interaction is not None:
            await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        else:
            await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        return None
    if word in ("comp", "vs", "race", "versus", "compete"):
        return await mines_race_command(channel, uid, extra, interaction)
    error, game, note = mines_start(uid, channel.id, arg)
    if error:
        return error
    await post_mines(channel, game, note, None, interaction)
    return None


def mines_settings_text(uid: int) -> str:
    cur = mine_settings.get(uid)
    on = lambda v: "**ON**" if v else "**off**"
    return (
        "**Minesweeper settings**\n"
        f"Chording: {on(cur['chording'])}\n"
        "Typing an opened number whose flags match it opens the other tiles around it.\n\n"
        f"Chord flagging: {on(cur['chordflag'])}\n"
        "`f` on an opened number flags all the tiles around it, when they must all be mines "
        "(as many hidden tiles as the number).\n\n"
        f"Change them with `{PREFIX}ms settings chording off` or `{PREFIX}ms settings chordflag on`. "
        "Leave out on/off to switch it the other way."
    )


async def mines_settings(channel, uid: int, text: str, interaction=None) -> Optional[str]:
    parts = text.lower().split()
    if parts:
        key = ms.SETTING_NAMES.get(parts[0])
        if key is None:
            return "Settings are `chording` and `chordflag`, like `ms settings chording off`."
        if len(parts) > 1:
            word = parts[1]
            if word in ("on", "true", "yes", "enable", "1"):
                value = True
            elif word in ("off", "false", "no", "disable", "0"):
                value = False
            else:
                return "Say `on` or `off`."
        else:
            value = not mine_settings.get(uid)[key]
        mine_settings.set(uid, key, value)
    embeds = info_embeds(mines_settings_text(uid))
    if interaction is not None:
        await interaction.response.send_message(embed=embeds[0], ephemeral=True)
    else:
        await channel.send(embed=embeds[0])
    return None


async def mines_play(channel, uid: int, action: str, text: str, interaction=None) -> Optional[str]:
    mine = mine_game_of(uid)
    if mine is not None and mine.channel_id != channel.id:
        return f"Your Minesweeper game is in <#{mine.channel_id}>. Play it there."
    error, game, note, final = mines_move(uid, action, text)
    if error:
        return error
    if game.match is not None and final is not None:
        await race_finish(channel, game, final, note, interaction)
        return None
    await post_mines(channel, game, note, final, interaction)
    return None


async def mines_bare(message: discord.Message) -> bool:
    """While you have a game in this channel, typing just `b4` (or `f b4`) plays it."""
    game = mine_game_of(message.author.id)
    if game is None or game.channel_id != message.channel.id:
        return False
    text = message.content.strip()
    action, _, rest = text.partition(" ")
    if action.lower() in ("f", "flag") and rest and ms.looks_like_cells(rest):
        action, cells = "flag", rest
    elif action.lower() in ("r", "reveal", "open") and rest and ms.looks_like_cells(rest):
        action, cells = "reveal", rest
    elif ms.looks_like_cells(text):
        action, cells = "reveal", text
    else:
        return False
    if block_message(message.author.id):
        return False
    error = await mines_play(message.channel, message.author.id, action, cells)
    if error:
        await reply_temp(message, error)
    else:
        try:
            await message.delete()
        except (discord.HTTPException, AttributeError):
            pass
    return True


# ---------------------------------------------------------------- Chess
chess_games: dict[int, "cg.ChessGame"] = {}   # user id -> game (both players point at the same game)
for _g in chess_store.load():
    for _u in _g.players:
        if not ca.is_bot(_u):
            chess_games[_u] = _g


def chess_unique() -> list:
    return list({id(g): g for g in chess_games.values()}.values())


def chess_save() -> None:
    chess_store.save(chess_unique())


def who(uid: int) -> str:
    """A player as shown in chess messages: a mention, or the bot's name."""
    return ca.bot_name(uid) if ca.is_bot(uid) else f"<@{uid}>"


def chess_humans(game: "cg.ChessGame") -> list[int]:
    return [u for u in game.players if not ca.is_bot(u)]


def chess_name(game: "cg.ChessGame", uid: int) -> str:
    return "White" if uid == game.white else "Black"


def chess_result_text(game: "cg.ChessGame") -> str:
    if game.result == "draw":
        return f"It's a draw by {game.reason}."
    winner = game.winner
    loser = game.opponent(winner)
    side = chess_name(game, winner)
    if game.reason == "checkmate":
        return f"Checkmate! **{side}** ({who(winner)}) wins."
    if game.reason == "resignation":
        return f"{who(loser)} resigned. **{side}** ({who(winner)}) wins."
    return f"{who(loser)} lost by {game.reason}. **{side}** ({who(winner)}) wins."


def chess_finish(game: "cg.ChessGame") -> None:
    for uid in game.players:
        if chess_games.get(uid) is game:
            chess_games.pop(uid, None)
    if not any(ca.is_bot(u) for u in game.players):   # games against the bot never count in stats
        chess_stats.record(game.white, game.black, game.result)
    chess_save()


def chess_new(a: int, b: int, channel_id: int, clock: Optional[dict] = None) -> tuple[Optional[str], Optional["cg.ChessGame"]]:
    if not cg.AVAILABLE:
        return "❌ Chess needs a library the host doesn't have yet. Redeploy the bot once on the host.", None
    if a == b:
        return "❌ You can't play yourself.", None
    for uid in (a, b):
        if uid in chess_games:
            name = "You're" if uid == a else f"<@{uid}> is"
            return f"❌ {name} already in a chess game.", None
    blocked = channel_block(channel_id, "chess")
    if blocked:
        return blocked, None
    white, black = (a, b) if random.random() < 0.5 else (b, a)
    game = cg.ChessGame(white, black, channel_id, clock=clock)
    for uid in chess_humans(game):
        chess_games[uid] = game
    chess_save()
    return None, game


def chess_skin(game: "cg.ChessGame") -> str:
    """The board skin shown: whoever's turn it is gets their own skin. On the bot's turn it matches the human
    playing it; when the game is over it is the winner's (or the last mover's if nobody won)."""
    humans = chess_humans(game)
    if not humans:
        return cos.default_for("chess")
    if game.over:
        who_ = game.winner if game.winner in humans else (game.to_move if game.to_move in humans else humans[0])
    else:
        who_ = game.to_move if game.to_move in humans else humans[0]
    return cosmetic_store.equipped(who_, "chess")


def chess_fill_pics(game: "cg.ChessGame"):
    fill = getattr(game, "fill", None)
    return {sq: mc.tile_image(emoji, 46) for sq, emoji in fill.items()} if fill else None


async def chess_embed_async(game: "cg.ChessGame", note: str = "") -> tuple[discord.Embed, discord.File]:
    """chess_embed, with the board drawn in a thread (an animated skin takes a moment)."""
    snapshot = types.SimpleNamespace(board=game.board.copy(), moves=list(game.moves))
    board = await asyncio.to_thread(skins.render, chess_skin(game), snapshot, not game.view_white, chess_fill_pics(game))
    return chess_embed(game, note, board)


def chess_embed(game: "cg.ChessGame", note: str = "", board=None) -> tuple[discord.Embed, discord.File]:
    if game.over:
        color = discord.Color.gold() if game.result != "draw" else discord.Color.dark_grey()
        title = "♚ Game over"
    else:
        color = discord.Color.blurple()
        title = ("⏱ Timed chess" if game.timed else "♟️ Chess") + (" (check!)" if game.in_check else "")
    lines = [f"⬜ {who(game.white)} vs ⬛ {who(game.black)}"]
    if note:
        lines.append(note)
    if game.draw_offer is not None and not game.over:
        lines.append(f"🤝 {who(game.draw_offer)} offered a draw. {PREFIX}chess draw accepts, or just keep playing to decline.")
    e = discord.Embed(title=title, description="\n".join(lines), color=color)
    if not game.over:
        e.add_field(name="To move", value=f"{chess_name(game, game.to_move)} ({who(game.to_move)})", inline=True)
        e.add_field(name="Move", value=str(game.board.fullmove_number), inline=True)
    if game.timed:
        e.add_field(
            name="Clocks",
            value=f"⬜ {cg.format_clock(game.remaining(True))}   ⬛ {cg.format_clock(game.remaining(False))}\n"
                  + (f"⏳ {who(game.to_move)} runs out <t:{int(time.time() + game.remaining(game.board.turn))}:R>"
                     if not game.over else ""),
            inline=False,
        )
        e.add_field(name="Time rules", value=cg.clock_text(game.clock), inline=False)
    if game.moves:
        e.add_field(name="Moves", value=game.move_list() or "-", inline=False)
        e.set_footer(text="Type a move like e4, Nf3 or O-O. Buttons below to resign or offer a draw." if not game.over else "Good game!")
    else:
        e.set_footer(text="White moves first. Type a move like e4 or Nf3.")
    if board is None:
        board = skins.render(chess_skin(game), game, not game.view_white, chess_fill_pics(game))
    data, ext = board
    e.set_image(url=f"attachment://chess.{ext}")
    return e, _file(data, f"chess.{ext}")


class ChessFillView(GuardedView):
    """The winner's emoji button: each click fills one more empty square with it."""

    def __init__(self, game: "cg.ChessGame", emoji: str):
        super().__init__(timeout=1800)
        self.game, self.emoji = game, emoji
        game.fill = getattr(game, "fill", {})
        self.squares = [sq for sq in mc.empty_squares(game.board) if sq not in game.fill]
        random.shuffle(self.squares)
        self.total = len(self.squares) + len(game.fill)
        self.button = discord.ui.Button(emoji=emoji, label=f"{len(game.fill)}/{self.total}", style=discord.ButtonStyle.success,
                                        disabled=not self.squares)
        self.button.callback = self.click
        self.add_item(self.button)

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.game.winner:
            return await interaction.response.send_message("Only the winner can use this button.", ephemeral=True)
        if self.squares:
            self.game.fill[self.squares.pop()] = self.emoji
        self.button.label = f"{len(self.game.fill)}/{self.total}"
        if not self.squares:
            self.button.disabled = True
            self.button.label = "All filled 🎉"
        await interaction.response.defer()
        embed, file = await chess_embed_async(self.game, self.game.fill_note)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)


class ChessBoardView(GuardedView):
    def __init__(self, game: "cg.ChessGame"):
        super().__init__(timeout=None)
        self.game = game

    def _mine(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id in self.game.players and not self.game.over and chess_games.get(interaction.user.id) is self.game

    @discord.ui.button(label="Resign", style=discord.ButtonStyle.danger)
    async def resign(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._mine(interaction):
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        await interaction.response.send_message(
            "Really resign? This counts as a loss.", view=ChessResignConfirm(self.game), ephemeral=True
        )

    @discord.ui.button(label="Offer draw", style=discord.ButtonStyle.secondary)
    async def draw(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._mine(interaction):
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        error, game, note = chess_draw_action(interaction.user.id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        if game.over:
            return await post_chess(interaction.channel, game, note, interaction=interaction)
        await interaction.response.send_message(
            f"🤝 <@{interaction.user.id}> offers a draw. <@{game.opponent(interaction.user.id)}>, do you accept?",
            view=ChessDrawView(game, interaction.user.id),
            allowed_mentions=discord.AllowedMentions(users=[discord.Object(game.opponent(interaction.user.id))]),
        )


class ChessResignConfirm(GuardedView):
    def __init__(self, game: "cg.ChessGame"):
        super().__init__(timeout=60)
        self.game = game

    @discord.ui.button(label="Yes, resign", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        error, game, note = chess_resign_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="You resigned.", view=None)
        await post_chess(interaction.channel, game, note)


class ChessDrawView(GuardedView):
    def __init__(self, game: "cg.ChessGame", offered_by: int):
        super().__init__(timeout=300)
        self.game, self.offered_by = game, offered_by

    @discord.ui.button(label="Accept draw", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.game.opponent(self.offered_by) or self.game.over:
            return await interaction.response.send_message("This offer isn't for you.", ephemeral=True)
        error, game, note = chess_draw_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="🤝 Draw accepted.", view=None)
        await post_chess(interaction.channel, game, note)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.game.opponent(self.offered_by) or self.game.over:
            return await interaction.response.send_message("This offer isn't for you.", ephemeral=True)
        self.game.decline_draw(interaction.user.id)
        chess_save()
        await interaction.response.edit_message(content="Draw declined. Play on!", view=None)


def chess_settings_embed(uid: int, note: str = "") -> discord.Embed:
    c = chess_settings.get(uid)
    e = discord.Embed(
        title="⏱ Your timed chess settings",
        description=(note + "\n\n" if note else "")
        + f"Start a timed game with `{PREFIX}timed chess @user` (or `{PREFIX}chess @user timed`). "
          "A move made faster than the **seconds** earns the **increment**. Set either to 0 for no bonus.",
        color=discord.Color.blurple(),
    )
    e.add_field(name="Minutes", value=f"{c['minutes']}\nper player for the whole game", inline=True)
    e.add_field(name="Seconds", value=f"{c['window']}\nmove faster than this earns the bonus", inline=True)
    e.add_field(name="Increment", value=f"{c['increment']}\nbonus seconds", inline=True)
    e.set_footer(text="You can change these any time you're not in a game.")
    return e


class ChessSettingsModal(discord.ui.Modal, title="Timed chess settings"):
    minutes = discord.ui.TextInput(label="Minutes per player (1 or more)", max_length=3, required=True)
    window = discord.ui.TextInput(label="Seconds: a move faster than this earns the bonus", max_length=3, required=True)
    increment = discord.ui.TextInput(label="Increment: bonus seconds (0 = none)", max_length=3, required=True)

    def __init__(self, uid: int):
        super().__init__()
        self.uid = uid
        c = chess_settings.get(uid)
        self.minutes.default, self.window.default, self.increment.default = str(c["minutes"]), str(c["window"]), str(c["increment"])

    async def on_submit(self, interaction: discord.Interaction):
        if self.uid in chess_games:
            return await interaction.response.send_message("❌ Finish your chess game before changing these.", ephemeral=True)
        try:
            chess_settings.set(self.uid, int(str(self.minutes)), int(str(self.window)), int(str(self.increment)))
        except ValueError:
            return await interaction.response.send_message("❌ Use whole numbers only.", ephemeral=True)
        except cg.ChessError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        await interaction.response.edit_message(embed=chess_settings_embed(self.uid, "✅ Saved."), view=ChessSettingsView(self.uid))


class ChessSettingsView(GuardedView):
    def __init__(self, uid: int):
        super().__init__(timeout=300)
        self.uid = uid

    def _ok(self, interaction: discord.Interaction) -> Optional[str]:
        if interaction.user.id != self.uid:
            return "These are someone else's settings. Use the command to see yours."
        if self.uid in chess_games:
            return "❌ Finish your chess game before changing these."
        return None

    @discord.ui.button(label="Change", style=discord.ButtonStyle.primary)
    async def change(self, interaction: discord.Interaction, button: discord.ui.Button):
        problem = self._ok(interaction)
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        await interaction.response.send_modal(ChessSettingsModal(self.uid))

    @discord.ui.button(label="Reset", style=discord.ButtonStyle.secondary)
    async def reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        problem = self._ok(interaction)
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        chess_settings.reset(self.uid)
        await interaction.response.edit_message(embed=chess_settings_embed(self.uid, "✅ Back to the defaults."), view=ChessSettingsView(self.uid))


async def chess_show_settings(channel, uid: int, interaction=None) -> Optional[str]:
    if uid in chess_games:
        return "❌ Finish your chess game before changing your timed settings."
    embed, view = chess_settings_embed(uid), ChessSettingsView(uid)
    if interaction is not None:
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
    else:
        await channel.send(embed=embed, view=view)
    return None


def chess_challenge_text(challenger: int, target: Optional[int], clock: Optional[dict]) -> str:
    if target is not None:
        text = f"♟️ <@{challenger}> challenges <@{target}> to chess! Colors are picked at random."
    else:
        text = f"♟️ <@{challenger}> wants a game of chess. Anyone can accept!"
    return text + (f"\n⏱ **Timed:** {cg.clock_text(clock)}" if clock else "\nNo clock.")


class ChessClockModal(discord.ui.Modal, title="Chess time settings"):
    minutes = discord.ui.TextInput(label="Minutes per player (0 = no clock)", max_length=3, required=True)
    window = discord.ui.TextInput(label="Seconds: a move faster than this earns the bonus", max_length=3, required=True)
    increment = discord.ui.TextInput(label="Increment: bonus seconds (0 = none)", max_length=3, required=True)

    def __init__(self, view: "ChessChallengeView"):
        super().__init__()
        self.owner_view = view
        c = view.clock or {"minutes": 15, "window": 30, "increment": 15}
        self.minutes.default = str(view.clock["minutes"]) if view.clock else "0"
        self.window.default = str(c["window"])
        self.increment.default = str(c["increment"])

    async def on_submit(self, interaction: discord.Interaction):
        try:
            clock = cg.make_clock(int(str(self.minutes)), int(str(self.window)), int(str(self.increment)))
        except ValueError:
            return await interaction.response.send_message("❌ Use whole numbers only.", ephemeral=True)
        except cg.ChessError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        v = self.owner_view
        v.clock = clock
        await interaction.response.edit_message(content=chess_challenge_text(v.challenger, v.target, clock), view=v)


class ChessChallengeView(GuardedView):
    def __init__(self, challenger: int, target: Optional[int], clock: Optional[dict] = None):
        super().__init__(timeout=300)
        self.challenger, self.target, self.clock = challenger, target, clock

    @discord.ui.button(label="Time settings", style=discord.ButtonStyle.secondary)
    async def settings(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.challenger, self.target):
            return await interaction.response.send_message("Only the two players can change this.", ephemeral=True)
        await interaction.response.send_modal(ChessClockModal(self))

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, game = chess_new(self.challenger, uid, interaction.channel_id, self.clock)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted the challenge!", embed=None, view=None)
        await post_chess(interaction.channel, game, "Game on! Colors were picked at random."
                         + (f"\n⏱ {cg.clock_text(game.clock)}. White's clock is running." if game.timed else ""))

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        word = "cancelled" if uid == self.challenger else "declined"
        await interaction.response.edit_message(content=f"Challenge {word}.", embed=None, view=None)


def chess_move_action(uid: int, text: str) -> tuple[Optional[str], Optional["cg.ChessGame"], str]:
    game = chess_games.get(uid)
    if game is None:
        return f"You have no chess game running. Start one with `{PREFIX}chess @user`.", None, ""
    try:
        shown = game.move(uid, text)
    except cg.ChessTimeout:
        note = chess_result_text(game)
        chess_finish(game)
        return None, game, "⏰ " + note
    except cg.ChessError as err:
        return f"❌ {err}", None, ""
    note = f"{who(uid)} played **{shown}**."
    if game.over:
        note += "\n" + chess_result_text(game)
        chess_finish(game)
    else:
        chess_save()
    return None, game, note


def chess_resign_action(uid: int) -> tuple[Optional[str], Optional["cg.ChessGame"], str]:
    game = chess_games.get(uid)
    if game is None:
        return "You have no chess game running.", None, ""
    try:
        game.resign(uid)
    except cg.ChessError as err:
        return f"❌ {err}", None, ""
    note = chess_result_text(game)
    chess_finish(game)
    return None, game, note


def chess_draw_action(uid: int) -> tuple[Optional[str], Optional["cg.ChessGame"], str]:
    game = chess_games.get(uid)
    if game is None:
        return "You have no chess game running.", None, ""
    if ca.is_bot(game.opponent(uid)):
        return "🤖 The bot doesn't accept draws. Keep playing, or resign.", None, ""
    if game.flag_if_out_of_time():
        note = chess_result_text(game)
        chess_finish(game)
        return None, game, "⏰ " + note
    try:
        kind = game.offer_draw(uid)
    except cg.ChessError as err:
        return f"❌ {err}", None, ""
    if kind == "accepted":
        note = chess_result_text(game)
        chess_finish(game)
        return None, game, note
    chess_save()
    return None, game, f"🤝 <@{uid}> offers a draw."


async def post_chess(channel, game: "cg.ChessGame", note: str = "", interaction=None) -> None:
    """Show the board at the bottom of the channel (pinging whoever is to move) and drop the old picture."""
    fill_view = None
    if game.over and game.result != "draw" and game.winner is not None and not ca.is_bot(game.winner):
        emoji = win_emoji.get(game.winner, "chess") or mc.pick_emoji()
        await asyncio.to_thread(mc.load_emoji, emoji)   # may fetch the picture once; never blocks the bot
        game.fill_note = note + f"\nTap {emoji} to fill the empty squares with it!"
        note = game.fill_note
        fill_view = ChessFillView(game, emoji)
    embed, file = await chess_embed_async(game, note)
    kwargs: dict = dict(embed=embed, file=file, allowed_mentions=discord.AllowedMentions.none())
    if fill_view is not None:
        kwargs["view"] = fill_view
    if not game.over:
        kwargs["view"] = ChessBoardView(game)
        if not ca.is_bot(game.to_move):
            kwargs["content"] = f"<@{game.to_move}>"
            kwargs["allowed_mentions"] = discord.AllowedMentions(users=[discord.Object(game.to_move)])
    old_channel, old_id = game.msg_channel, game.msg_id
    if interaction is not None and interaction.response.is_done() is True:
        sent = await interaction.followup.send(wait=True, **kwargs)
    elif interaction is not None:
        await interaction.response.send_message(**kwargs)
        sent = await interaction.original_response()
    else:
        sent = await channel.send(**kwargs)
    game.msg_id, game.msg_channel = sent.id, getattr(sent.channel, "id", game.channel_id)
    if old_id and bot_client is not None:
        try:
            await bot_client.get_partial_messageable(old_channel).get_partial_message(old_id).delete()
        except (discord.HTTPException, AttributeError):
            pass


async def chess_challenge(channel, uid: int, target: Optional[int], interaction=None,
                          clock: Optional[dict] = None) -> Optional[str]:
    if not cg.AVAILABLE:
        return "❌ Chess needs a library the host doesn't have yet. Redeploy the bot once on the host."
    if uid in chess_games:
        return "❌ You're already in a chess game."
    blocked = channel_block(channel.id, "chess")
    if blocked:
        return blocked
    if target is not None:
        if target == uid:
            return "❌ You can't play yourself."
        if target in chess_games:
            return f"❌ <@{target}> is already in a chess game."
        if block_message(target):
            return "❌ They can't play right now."
        mentions = discord.AllowedMentions(users=[discord.Object(target)])
    else:
        mentions = discord.AllowedMentions.none()
    text = chess_challenge_text(uid, target, clock)
    view = ChessChallengeView(uid, target, clock)
    if interaction is not None:
        await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
    else:
        await channel.send(text, view=view, allowed_mentions=mentions)
    return None


def chess_stats_lines(uid: int) -> list[str]:
    e = chess_stats.get(uid)
    if not (e["wins"] or e["losses"] or e["draws"]):
        return []
    return [f"{e['wins']} won, {e['losses']} lost, {e['draws']} drawn"]


def chess_board_text() -> str:
    rows = chess_stats.leaderboard()
    if not rows:
        return "**Chess leaderboard**\nNobody has finished a chess game yet."
    lines = [f"{n}. <@{uid}>: {w} win{'s' if w != 1 else ''} ({l} lost, {d} drawn)" for n, (uid, w, l, d) in enumerate(rows, 1)]
    return "**Chess leaderboard**\n" + "\n".join(lines)


async def chess_command(channel, uid: int, arg: str, interaction=None) -> Optional[str]:
    """`P chess [@user | resign | draw | decline | board | top]`. Returns an error text, or None when handled."""
    word, _, extra = arg.strip().partition(" ")
    word = word.lower()
    if word in ("resign", "quit", "forfeit", "draw", "accept", "decline", "no", "board", "show"):
        game = chess_games.get(uid)
        if game is not None and game.channel_id != channel.id:
            return f"Your chess game is in <#{game.channel_id}>. Play it there."
    if word in ("resign", "quit", "forfeit"):
        error, game, note = chess_resign_action(uid)
        if error:
            return error
        return await post_chess(channel, game, note, interaction)
    if word in ("draw", "accept"):
        error, game, note = chess_draw_action(uid)
        if error:
            return error
        if game.over:
            return await post_chess(channel, game, note, interaction)
        text = f"🤝 <@{uid}> offers a draw. <@{game.opponent(uid)}>, accept with the button or `{PREFIX}chess draw`."
        view = ChessDrawView(game, uid)
        mentions = discord.AllowedMentions(users=[discord.Object(game.opponent(uid))])
        if interaction is not None:
            await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
        else:
            await channel.send(text, view=view, allowed_mentions=mentions)
        return None
    if word in ("decline", "no"):
        game = chess_games.get(uid)
        if game is None or not game.decline_draw(uid):
            return "Nobody has offered you a draw."
        chess_save()
        text = f"<@{uid}> declined the draw. Play on!"
        if interaction is not None:
            await interaction.response.send_message(text)
        else:
            await channel.send(text)
        return None
    if word in ("board", "show"):
        game = chess_games.get(uid)
        if game is None:
            return "You have no chess game running."
        return await post_chess(channel, game, "Here's your board again.", interaction)
    if word in ("top", "lb", "leaderboard"):
        embeds = info_embeds(chess_board_text())
        if interaction is not None:
            await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        else:
            await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        return None
    if word in ("bot", "ai", "computer", "cpu"):
        return await chess_start_bot(channel, uid, extra.strip().split(" ")[0] if extra.strip() else "", interaction)
    tokens = arg.split()
    if [t.lower() for t in tokens] in (["timed", "settings"], ["settings"]):
        return await chess_show_settings(channel, uid, interaction)
    target = None
    if tokens and tokens[0].lower() != "timed":
        target = parse_user(tokens[0])
        if target is None:
            return f"❌ Say who to challenge: `{PREFIX}chess @user`, or `{PREFIX}chess` for an open game."
        tokens = tokens[1:]
    clock = None
    if tokens:
        if tokens[0].lower() != "timed" or not all(t.isdigit() for t in tokens[1:4]) or len(tokens) > 4:
            return f"❌ For a timed game: `{PREFIX}chess @user timed 15 30 15` (minutes, seconds, increment)."
        nums = [int(t) for t in tokens[1:4]]
        try:
            clock = cg.make_clock(*(nums + [0] * (3 - len(nums)))) if nums else chess_settings.get(uid)
        except cg.ChessError as err:
            return f"❌ {err}"
    return await chess_challenge(channel, uid, target, interaction, clock)


async def chess_bot_move(game: "cg.ChessGame") -> str:
    """Let the bot play its move (searching in a thread so the bot stays responsive). Returns a note."""
    bot_id = game.to_move
    level = ca.BOT_IDS[bot_id]
    game.thinking = True   # the background loop must not start a second search for the same turn
    try:
        move = await asyncio.to_thread(ca.choose_move, game.board, level)
    finally:
        game.thinking = False
    shown = game.move(bot_id, move.uci())
    note = f"{ca.bot_name(bot_id)} played **{shown}**."
    if game.over:
        note += "\n" + chess_result_text(game)
        chess_finish(game)
    else:
        chess_save()
    return note


async def chess_play(channel, uid: int, text: str, interaction=None, ack=None) -> Optional[str]:
    mine = chess_games.get(uid)
    if mine is not None and mine.channel_id != channel.id:
        return f"Your chess game is in <#{mine.channel_id}>. Play your moves there."
    error, game, note = chess_move_action(uid, text)
    if error:
        return error
    if not game.over and ca.is_bot(game.to_move):
        # show your move right away, then let the bot think and post its reply
        if ack is not None:
            await ack()   # e.g. react to the typed move so the player knows it was received
        await post_chess(channel, game, note + f"\n{ca.bot_name(game.to_move)} is thinking...", interaction)
        try:
            note += "\n" + await chess_bot_move(game)
        except Exception as err:
            note_error("chess bot", err)
            note += "\n⚠️ The bot hit a problem; it will try again shortly."
        await post_chess(channel, game, note, interaction)
        return None
    await post_chess(channel, game, note, interaction)
    return None


async def chess_start_bot(channel, uid: int, level: str, interaction=None) -> Optional[str]:
    level = level.lower() or "medium"
    if level not in ca.LEVEL_ID:
        return f"❌ Pick a level: easy, medium, hard or expert. Example: `{PREFIX}chess bot expert`."
    error, game = chess_new(uid, ca.LEVEL_ID[level], channel.id)
    if error:
        return error
    note = f"Game on! You play {chess_name(game, uid)} against {ca.bot_name(ca.LEVEL_ID[level])}. Games against the bot don't count in stats."
    if ca.is_bot(game.to_move):
        await post_chess(channel, game, note + f"\n{ca.bot_name(game.to_move)} is thinking...", interaction)
        try:
            note += "\n" + await chess_bot_move(game)
        except Exception as err:
            note_error("chess bot", err)
        await post_chess(channel, game, note, interaction)
        return None
    await post_chess(channel, game, note, interaction)
    return None


CHESS_THINKING_EMOJI = "♟️"   # added to a typed move while the bot thinks


async def chess_bare(message: discord.Message) -> bool:
    """While it's your turn in a chess game in this channel, typing just `e4` or `Nf3` plays it."""
    game = chess_games.get(message.author.id)
    if game is None or game.over or game.channel_id != message.channel.id or game.to_move != message.author.id:
        return False
    text = message.content.strip()
    if not cg.looks_like_move(text) or block_message(message.author.id):
        return False
    async def ack():
        try:
            await message.add_reaction(win_emoji.get(message.author.id, "think") or CHESS_THINKING_EMOJI)
        except Exception:
            pass   # no Add Reactions permission or the message is gone: the board post still follows
    error = await chess_play(message.channel, message.author.id, text, ack=ack)
    if error:
        await reply_temp(message, error)
    else:
        try:
            await message.delete()
        except (discord.HTTPException, AttributeError):
            pass
    return True


async def chess_loop() -> None:
    """Flags players whose clock ran out, and forfeits players who went quiet in untimed games."""
    while True:
        await asyncio.sleep(5 if any(g.timed for g in chess_unique()) else 30)
        try:
            for game in chess_unique():
                if not game.over and ca.is_bot(game.to_move):   # e.g. the bot restarted while it was the bot's turn
                    if getattr(game, "thinking", False):
                        continue   # a search for this turn is already running
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_chess(channel, game, await chess_bot_move(game))
                    continue
                if game.flag_if_out_of_time() or (not game.timed and game.forfeit_idle(CHESS_IDLE_SECONDS)):
                    note = chess_result_text(game)
                    chess_finish(game)
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_chess(channel, game, note)
        except Exception as err:
            note_error("chess", err)
            print("Chess loop error:", type(err).__name__)


# ---------------------------------------------------------------- 4 in a Row
fr_games: dict[int, "fr.FourRowGame"] = {}   # user id -> game (both players point at the same game)
for _g in fr_store.load():
    for _u in _g.players:
        if not ca.is_bot(_u):
            fr_games[_u] = _g


def fr_unique() -> list:
    return list({id(g): g for g in fr_games.values()}.values())


def fr_save() -> None:
    fr_store.save(fr_unique())


def fr_humans(game: "fr.FourRowGame") -> list[int]:
    return [u for u in game.players if not ca.is_bot(u)]


def fr_side(game: "fr.FourRowGame", uid: int) -> str:
    return f"{fr.COLOR_EMOJI[game.color_of(uid)]} {fr.COLOR_NAMES[game.color_of(uid)]}"


def fr_result_text(game: "fr.FourRowGame") -> str:
    if game.result == "draw":
        return "It's a draw: the board is full."
    winner = game.winner
    loser = game.opponent(winner)
    side = fr_side(game, winner)
    if game.reason == "resignation":
        return f"{who(loser)} resigned. **{side}** ({who(winner)}) wins."
    if game.reason == "running out of time":
        return f"{who(loser)} took too long. **{side}** ({who(winner)}) wins."
    return f"Four in a row! **{side}** ({who(winner)}) wins."


def fr_finish(game: "fr.FourRowGame") -> None:
    for uid in game.players:
        if fr_games.get(uid) is game:
            fr_games.pop(uid, None)
    if not any(ca.is_bot(u) for u in game.players):   # games against the bot never count in stats
        fr_stats.record(game.red, game.yellow, {"red": "white", "yellow": "black"}.get(game.result, "draw"))
    fr_save()


def fr_new(a: int, b: int, channel_id: int, level: str = "", swap_from=None) -> tuple[Optional[str], Optional["fr.FourRowGame"]]:
    if a == b:
        return "❌ You can't play yourself.", None
    for uid in (a, b):
        if uid in fr_games:
            return f"❌ {'You are' if uid == a else f'<@{uid}> is'} already in a 4 in a Row game.", None
    blocked = channel_block(channel_id, "4row")
    if blocked:
        return blocked, None
    red, yellow = (a, b) if random.random() < 0.5 else (b, a)
    if swap_from is not None:   # a rematch: the old second player goes first
        red, yellow = swap_from.yellow, swap_from.red
    game = fr.FourRowGame(red, yellow, channel_id)
    game.level = level
    for uid in fr_humans(game):
        fr_games[uid] = game
    fr_save()
    return None, game


def fr_embed(game: "fr.FourRowGame", note: str = "") -> tuple[discord.Embed, discord.File]:
    if game.over:
        color = discord.Color.gold() if game.result != "draw" else discord.Color.dark_grey()
        title = "🔴🟡 Game over"
    else:
        color = discord.Color.red() if game.to_move == game.red else discord.Color.gold()
        title = "🔴🟡 4 in a Row"
    lines = [f"🔴 {who(game.red)} vs 🟡 {who(game.yellow)}"]
    if note:
        lines.append(note)
    e = discord.Embed(title=title, description="\n".join(lines), color=color)
    if not game.over:
        e.add_field(name="To move", value=f"{fr_side(game, game.to_move)} ({who(game.to_move)})", inline=True)
        e.add_field(name="Move", value=str(len(game.moves) + 1), inline=True)
    if game.moves:
        e.add_field(name="Columns played", value=game.move_list(), inline=False)
    e.set_footer(text="Good game!" if game.over else "Type a column number (1-7) or press a button. Red moves first.")
    data = fr_render.render(game, game.fill or None)
    e.set_image(url="attachment://fourrow.png")
    return e, _file(data, "fourrow.png")


async def fr_embed_async(game: "fr.FourRowGame", note: str = "") -> tuple[discord.Embed, discord.File]:
    return await asyncio.to_thread(fr_embed, game, note)


class FrFillView(GuardedView):
    """After a win: the winner's emoji button (each click fills one more empty hole) and a Rematch button."""

    def __init__(self, game: "fr.FourRowGame", emoji: Optional[str]):
        super().__init__(timeout=1800)
        self.game, self.emoji = game, emoji
        self.cells = [c for c in game.empty_cells() if c not in game.fill]
        random.shuffle(self.cells)
        self.total = len(self.cells) + len(game.fill)
        self.button = None
        if emoji and self.total:
            self.button = discord.ui.Button(emoji=emoji, label=f"{len(game.fill)}/{self.total}", style=discord.ButtonStyle.success,
                                            disabled=not self.cells)
            self.button.callback = self.click
            self.add_item(self.button)
        if fr_humans(game):
            rematch = discord.ui.Button(label="Rematch", style=discord.ButtonStyle.primary)
            rematch.callback = self.rematch
            self.add_item(rematch)

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.game.winner:
            return await interaction.response.send_message("Only the winner can use this button.", ephemeral=True)
        if self.cells:
            self.game.fill[self.cells.pop()] = self.emoji
        self.button.label = f"{len(self.game.fill)}/{self.total}"
        if not self.cells:
            self.button.disabled = True
            self.button.label = "All filled 🎉"
        await interaction.response.defer()
        embed, file = await fr_embed_async(self.game, self.game.fill_note)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def rematch(self, interaction: discord.Interaction):
        game = self.game
        humans = fr_humans(game)
        if interaction.user.id not in humans:
            return await interaction.response.send_message("Only the players can start a rematch.", ephemeral=True)
        me = interaction.user.id
        other = game.opponent(me)
        error, new = fr_new(me, other, game.channel_id, game.level, swap_from=game)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        await fr_after_start(interaction.channel, new, "Rematch! The colors swapped.")


class FrBoardView(GuardedView):
    """Seven column buttons and Resign."""

    def __init__(self, game: "fr.FourRowGame"):
        super().__init__(timeout=None)
        self.game = game
        full = set(range(fr.COLS)) - set(game.open_columns())
        for c in range(fr.COLS):
            b = discord.ui.Button(label=str(c + 1), style=discord.ButtonStyle.secondary, row=0 if c < 5 else 1,
                                  disabled=c in full)
            b.callback = self._drop(c)
            self.add_item(b)
        r = discord.ui.Button(label="Resign", style=discord.ButtonStyle.danger, row=1)
        r.callback = self.resign
        self.add_item(r)

    def _drop(self, col: int):
        async def callback(interaction: discord.Interaction):
            uid = interaction.user.id
            if uid not in self.game.players or fr_games.get(uid) is not self.game or self.game.over:
                return await interaction.response.send_message("This isn't your game.", ephemeral=True)
            if self.game.to_move != uid:
                return await interaction.response.send_message("It's not your turn.", ephemeral=True)
            await fr_play(interaction.channel, uid, col, interaction=interaction)
        return callback

    async def resign(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if uid not in self.game.players or fr_games.get(uid) is not self.game or self.game.over:
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        await interaction.response.send_message("Really resign? This counts as a loss.", view=FrResignConfirm(self.game), ephemeral=True)


class FrResignConfirm(GuardedView):
    def __init__(self, game: "fr.FourRowGame"):
        super().__init__(timeout=60)
        self.game = game

    @discord.ui.button(label="Yes, resign", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        error, game, note = fr_resign_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="You resigned.", view=None)
        await post_fr(interaction.channel, game, note)


def fr_challenge_text(challenger: int, target: Optional[int]) -> str:
    if target is not None:
        return f"🔴🟡 <@{challenger}> challenges <@{target}> to 4 in a Row! Colors are picked at random."
    return f"🔴🟡 <@{challenger}> wants a game of 4 in a Row. Anyone can accept!"


class FrChallengeView(GuardedView):
    def __init__(self, challenger: int, target: Optional[int]):
        super().__init__(timeout=300)
        self.challenger, self.target = challenger, target

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, game = fr_new(self.challenger, uid, interaction.channel_id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted the challenge!", embed=None, view=None)
        await fr_after_start(interaction.channel, game, "Game on! Colors were picked at random.")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        word = "cancelled" if uid == self.challenger else "declined"
        await interaction.response.edit_message(content=f"Challenge {word}.", embed=None, view=None)


async def fr_after_start(channel, game: "fr.FourRowGame", note: str, interaction=None) -> None:
    """Post a new game's board; if the bot goes first, let it play."""
    if ca.is_bot(game.to_move):
        await post_fr(channel, game, note + f"\n{ca.bot_name(game.to_move)} is thinking...", interaction)
        try:
            note += "\n" + await fr_bot_move(game)
        except Exception as err:
            note_error("4row bot", err)
        return await post_fr(channel, game, note)
    await post_fr(channel, game, note, interaction)


def fr_move_action(uid: int, col: int) -> tuple[Optional[str], Optional["fr.FourRowGame"], str]:
    game = fr_games.get(uid)
    if game is None:
        return f"You have no 4 in a Row game running. Start one with `{PREFIX}4row @user`.", None, ""
    try:
        game.drop(uid, col)
    except fr.FourRowError as err:
        return f"❌ {err}", None, ""
    note = f"{who(uid)} dropped a disc in column **{col + 1}**."
    if game.over:
        note += "\n" + fr_result_text(game)
        fr_finish(game)
    else:
        fr_save()
    return None, game, note


def fr_resign_action(uid: int) -> tuple[Optional[str], Optional["fr.FourRowGame"], str]:
    game = fr_games.get(uid)
    if game is None:
        return "You have no 4 in a Row game running.", None, ""
    try:
        game.resign(uid)
    except fr.FourRowError as err:
        return f"❌ {err}", None, ""
    note = fr_result_text(game)
    fr_finish(game)
    return None, game, note


async def post_fr(channel, game: "fr.FourRowGame", note: str = "", interaction=None) -> None:
    """Show the board at the bottom of the channel (pinging whoever is to move) and drop the old picture."""
    view = None
    if game.over and game.result != "draw" and game.winner is not None and not ca.is_bot(game.winner):
        emoji = win_emoji.get(game.winner, "4row") or mc.pick_emoji()
        await asyncio.to_thread(mc.load_emoji, emoji)
        game.fill_note = note + f"\nTap {emoji} to fill the empty holes with it!"
        note = game.fill_note
        view = FrFillView(game, emoji)
    elif game.over:
        view = FrFillView(game, None)
    embed, file = await fr_embed_async(game, note)
    kwargs: dict = dict(embed=embed, file=file, allowed_mentions=discord.AllowedMentions.none())
    if view is not None:
        kwargs["view"] = view
    if not game.over:
        kwargs["view"] = FrBoardView(game)
        if not ca.is_bot(game.to_move):
            kwargs["content"] = f"<@{game.to_move}>"
            kwargs["allowed_mentions"] = discord.AllowedMentions(users=[discord.Object(game.to_move)])
    old_channel, old_id = game.msg_channel, game.msg_id
    if interaction is not None and interaction.response.is_done() is True:
        sent = await interaction.followup.send(wait=True, **kwargs)
    elif interaction is not None:
        await interaction.response.send_message(**kwargs)
        sent = await interaction.original_response()
    else:
        sent = await channel.send(**kwargs)
    game.msg_id, game.msg_channel = sent.id, getattr(sent.channel, "id", game.channel_id)
    if old_id and bot_client is not None:
        try:
            await bot_client.get_partial_messageable(old_channel).get_partial_message(old_id).delete()
        except (discord.HTTPException, AttributeError):
            pass


async def fr_bot_move(game: "fr.FourRowGame") -> str:
    """Let the bot play its disc (searching in a thread so the bot stays responsive). Returns a note."""
    bot_id = game.to_move
    level = ca.BOT_IDS[bot_id]
    game.thinking = True   # the background loop must not start a second search for the same turn
    try:
        col = await asyncio.to_thread(fr_ai.choose_column, game, level)
    finally:
        game.thinking = False
    game.drop(bot_id, col)
    note = f"{ca.bot_name(bot_id)} dropped a disc in column **{col + 1}**."
    if game.over:
        note += "\n" + fr_result_text(game)
        fr_finish(game)
    else:
        fr_save()
    return note


async def fr_play(channel, uid: int, col: int, interaction=None, ack=None) -> Optional[str]:
    mine = fr_games.get(uid)
    if mine is not None and mine.channel_id != channel.id:
        return f"Your 4 in a Row game is in <#{mine.channel_id}>. Play your moves there."
    error, game, note = fr_move_action(uid, col)
    if error:
        return error
    if not game.over and ca.is_bot(game.to_move):
        if ack is not None:
            await ack()
        await post_fr(channel, game, note + f"\n{ca.bot_name(game.to_move)} is thinking...", interaction)
        try:
            note += "\n" + await fr_bot_move(game)
        except Exception as err:
            note_error("4row bot", err)
            note += "\n⚠️ The bot hit a problem; it will try again shortly."
        await post_fr(channel, game, note)
        return None
    await post_fr(channel, game, note, interaction)
    return None


async def fr_start_bot(channel, uid: int, level: str, interaction=None) -> Optional[str]:
    level = level.lower() or "medium"
    if level not in ca.LEVEL_ID:
        return f"❌ Pick a level: easy, medium, hard or expert. Example: `{PREFIX}4row bot hard`."
    error, game = fr_new(uid, ca.LEVEL_ID[level], channel.id, level)
    if error:
        return error
    note = f"Game on! You play {fr_side(game, uid)} against {ca.bot_name(ca.LEVEL_ID[level])}. Games against the bot don't count in stats."
    await fr_after_start(channel, game, note, interaction)
    return None


async def fr_challenge(channel, uid: int, target: Optional[int], interaction=None) -> Optional[str]:
    if uid in fr_games:
        return "❌ You're already in a 4 in a Row game."
    blocked = channel_block(channel.id, "4row")
    if blocked:
        return blocked
    if target is not None:
        if target == uid:
            return "❌ You can't play yourself."
        if target in fr_games:
            return f"❌ <@{target}> is already in a 4 in a Row game."
        if block_message(target):
            return "❌ They can't play right now."
        mentions = discord.AllowedMentions(users=[discord.Object(target)])
    else:
        mentions = discord.AllowedMentions.none()
    text, view = fr_challenge_text(uid, target), FrChallengeView(uid, target)
    if interaction is not None:
        await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
    else:
        await channel.send(text, view=view, allowed_mentions=mentions)
    return None


def fr_stats_lines(uid: int) -> list[str]:
    e = fr_stats.get(uid)
    if not (e["wins"] or e["losses"] or e["draws"]):
        return []
    return [f"{e['wins']} won, {e['losses']} lost, {e['draws']} drawn"]


def fr_board_text() -> str:
    rows = fr_stats.leaderboard()
    if not rows:
        return "**4 in a Row leaderboard**\nNobody has finished a 4 in a Row game yet."
    lines = [f"{n}. <@{uid}>: {w} win{'s' if w != 1 else ''} ({l} lost, {d} drawn)" for n, (uid, w, l, d) in enumerate(rows, 1)]
    return "**4 in a Row leaderboard**\n" + "\n".join(lines)


async def fr_command(channel, uid: int, arg: str, interaction=None) -> Optional[str]:
    """`P 4row [@user | bot [level] | resign | board | top | <column>]`. Returns an error text, or None when handled."""
    word, _, extra = arg.strip().partition(" ")
    word = word.lower()
    if word in ("resign", "quit", "forfeit", "board", "show") or word.isdigit():
        game = fr_games.get(uid)
        if game is not None and game.channel_id != channel.id:
            return f"Your 4 in a Row game is in <#{game.channel_id}>. Play it there."
    if word in ("resign", "quit", "forfeit"):
        error, game, note = fr_resign_action(uid)
        if error:
            return error
        return await post_fr(channel, game, note, interaction)
    if word in ("board", "show"):
        game = fr_games.get(uid)
        if game is None:
            return "You have no 4 in a Row game running."
        return await post_fr(channel, game, "Here's your board again.", interaction)
    if word in ("top", "lb", "leaderboard"):
        embeds = info_embeds(fr_board_text())
        if interaction is not None:
            await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        else:
            await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        return None
    if word in ("bot", "ai", "computer", "cpu"):
        return await fr_start_bot(channel, uid, extra.strip().split(" ")[0] if extra.strip() else "", interaction)
    if word.isdigit():
        if not 1 <= int(word) <= fr.COLS:
            return "❌ Pick a column from 1 to 7."
        return await fr_play(channel, uid, int(word) - 1, interaction)
    target = None
    if arg.strip():
        target = parse_user(arg.split()[0])
        if target is None:
            return f"❌ Say who to challenge: `{PREFIX}4row @user`, or `{PREFIX}4row` for an open game."
    return await fr_challenge(channel, uid, target, interaction)


async def fr_bare(message: discord.Message) -> bool:
    """While it's your turn in a 4 in a Row game in this channel, typing just a number from 1 to 7 plays it."""
    game = fr_games.get(message.author.id)
    if game is None or game.over or game.channel_id != message.channel.id or game.to_move != message.author.id:
        return False
    text = message.content.strip()
    if text not in ("1", "2", "3", "4", "5", "6", "7") or block_message(message.author.id):
        return False
    async def ack():
        try:
            await message.add_reaction(win_emoji.get(message.author.id, "think") or "🔴")
        except Exception:
            pass
    error = await fr_play(message.channel, message.author.id, int(text) - 1, ack=ack)
    if error:
        await reply_temp(message, error)
    else:
        try:
            await message.delete()
        except (discord.HTTPException, AttributeError):
            pass
    return True


async def fr_loop() -> None:
    """Restarts a bot turn that was interrupted, and forfeits players who went quiet."""
    while True:
        await asyncio.sleep(30)
        try:
            for game in fr_unique():
                if not game.over and ca.is_bot(game.to_move):
                    if game.thinking:
                        continue
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_fr(channel, game, await fr_bot_move(game))
                    continue
                if game.forfeit_idle(FR_IDLE_SECONDS):
                    note = fr_result_text(game)
                    fr_finish(game)
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_fr(channel, game, note)
        except Exception as err:
            note_error("4row", err)
            print("4 in a Row loop error:", type(err).__name__)


def fr_debug_line() -> str:
    games = fr_unique()
    vs_bot = sum(1 for g in games if any(ca.is_bot(u) for u in g.players))
    return f"4 in a Row: {len(games)} running ({vs_bot} vs bot)   idle forfeit {int(FR_IDLE_SECONDS // 60)} min"


async def join_lobby(channel_id: int, uid: int) -> Optional[str]:
    """Add `uid` to the lobby in this channel. Returns an error message, or None on success."""
    s = sessions.get(channel_id)
    if s is None:
        return f"There's no lobby here. Open one with `{PREFIX}start`."
    async with s.lock:
        if sessions.get(channel_id) is not s:
            return "That lobby was just closed."
        if s.game is not None:
            return "A game is already running here. Wait for it to finish, then join the next lobby."
        if uid in s.players:
            return "You're already in the lobby."
        if queue.get(uid):
            return f"You're in the ranked queue. Leave it first with `{PREFIX}unqueue`."
        if len(s.players) >= s.max_players:
            return "The lobby is full."
        s.players.append(uid)
        try:
            await s.message.edit(embed=lobby_embed(s))
        except discord.HTTPException:
            pass
    return None


async def start_game_from_command(s: Session, uid: int) -> Optional[str]:
    """The host types start again: begin the game with everyone in the lobby.
    Returns an error message, or None once the game has started."""
    async with s.lock:
        if sessions.get(s.channel_id) is not s:
            return "That lobby was just closed."
        if s.game is not None:
            return "The game has already started."
        if len(s.players) < MIN_PLAYERS:
            return (
                f"Need at least {MIN_PLAYERS} players. Others can join with "
                f"`{PREFIX}join` or the Join button."
            )
        seats = list(s.players)
        random.shuffle(seats)  # random first player and turn order
        s.game = make_game(s, seats)
        s.start_players = list(seats)
        s.started_at = time.time()
        start_clock(s)
        view = TableView(s)
        first = s.game.current
        try:
            new_message = await s.message.channel.send(
                content=f"<@{first}> you go first.",
                embed=table_embed(s),
                file=table_file(s.game),
                view=view,
                allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=first)]),
            )
        except discord.HTTPException:
            cancel_clock(s)  # most likely missing Attach Files / Embed Links: keep the lobby usable
            s.game = None
            view.stop()
            return (
                "I couldn't post the game table. Give me **Attach Files** and **Embed Links** "
                f"in this channel, then type `{PREFIX}start` again."
            )
        old_message, old_view = s.message, s.view
        s.message, s.view = new_message, view
        if old_view:
            old_view.stop()
        active.set(s.channel_id, new_message.id)
        try:
            await old_message.delete()
        except discord.HTTPException:
            pass
    return None


async def open_ranked(channel, uid: int) -> Optional[str]:
    """`P ranked`: open a lobby with the fixed ranked rules."""
    if channel.id in sessions:
        return "There's already a lobby or game in this channel. Use the end command to close it."
    return await open_lobby(channel, uid, ranked=True)


def rank_text(uid: int) -> str:
    st = ratings.stats(uid)
    if not st["games"]:
        return (
            f"<@{uid}> hasn't played ranked yet: **{tier_for(START_ELO)}**, {START_ELO} {RATING_NAME}. "
            f"Open a ranked lobby with `{PREFIX}ranked`."
        )
    return (
        f"**<@{uid}>: {ratings.rank_name(uid)}**, {st['elo']} {RATING_NAME}\n"
        f"Ranked games: {st['games']}, wins: {st['wins']}, losses: {st['losses']}, "
        f"best: {st['peak']} {RATING_NAME}"
    )


def ranked_leaderboard_text() -> str:
    rows = ratings.leaderboard(10)
    if not rows:
        return f"Nobody has played ranked yet. Open a lobby with `{PREFIX}ranked`."
    lines = []
    for n, (uid, elo) in enumerate(rows, 1):
        st = ratings.stats(uid)
        lines.append(
            f"{n}. <@{uid}>: **{ratings.rank_name(uid)}**, {elo} {RATING_NAME}"
            f" ({st['wins']}W / {st['losses']}L)"
        )
    ladder = " → ".join(f"{name} {low}+" if low else name for name, low in RANKS)
    return "**Ranked leaderboard (all servers)**\n" + "\n".join(lines) + f"\n\nRanks: {ladder}"


@pocho.command(name="ranked", description="Open a ranked lobby (fixed rules, Elo and ranks)")
async def ranked_cmd(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    error = await open_ranked(interaction.channel, interaction.user.id)
    await interaction.followup.send(error or "Ranked lobby opened! Others join, then run /pocho start.", ephemeral=True)


@pocho.command(name="rank", description="Show a player's ranked rank and Elo")
@app_commands.describe(user="Leave empty for yourself")
async def rank_cmd(interaction: discord.Interaction, user: Optional[discord.User] = None):
    target = user.id if user else interaction.user.id
    await respond_info(interaction, rank_text(target))


@pocho.command(name="rankedlb", description="The global ranked leaderboard")
async def rankedlb_cmd(interaction: discord.Interaction):
    await respond_info(interaction, ranked_leaderboard_text())


def in_any_session(uid: int) -> bool:
    return any(uid in x.players for x in {id(v): v for v in sessions.values()}.values())


def join_queue(channel, uid: int, name: str) -> str:
    """Add a player to the cross-server ranked queue. Returns the message to show."""
    if channel.id in sessions:
        return "❌ There's already a lobby or game in this channel. Search from another channel."
    if is_disabled("pocho", channel.id):
        return channel_block(channel.id, "pocho")
    if channel_busy(channel.id, "pocho") is not None:
        return channel_block(channel.id, "pocho")
    if in_any_session(uid):
        return "❌ You're already in a lobby or game."
    if queue.get(uid):
        return f"❌ You're already searching. Cancel with `{PREFIX}unqueue`."
    elo = ratings.elo(uid)
    queue.add(Entry(uid, elo, channel, channel.id, name, time.time()))
    return (
        f"🔎 <@{uid}> is searching for a ranked match ({ratings.rank_name(uid)}, {elo} {RATING_NAME}). "
        f"{len(queue)} in the queue. It starts when 2+ players with a similar rating are found "
        f"(after {START_AFTER}s, or at once with {RANKED_MAX_PLAYERS}). Cancel with `{PREFIX}unqueue`."
    )


def leave_queue(uid: int) -> str:
    return "✅ You left the ranked queue." if queue.remove(uid) else "You're not in the ranked queue."


async def notify_entry(entry: Entry, text: str) -> None:
    try:
        await entry.channel.send(text, allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=entry.uid)]))
    except (discord.HTTPException, AttributeError):
        pass


async def start_cross_match(group: list[Entry]) -> Optional[Session]:
    """Start a ranked match for players found by the queue; the table is shown in each of their
    channels. Returns the session, or None if it couldn't start."""
    ready = []
    for e in group:
        if e.channel_id in sessions or in_any_session(e.uid):
            await notify_entry(e, f"<@{e.uid}> your ranked search was cancelled because this channel or you are busy with a game. Search again with `{PREFIX}queue`.")
        else:
            ready.append(e)
    if len(ready) < 2:
        for e in ready:
            queue.add(e)
        return None
    seats = [e.uid for e in ready]
    random.shuffle(seats)  # random first player and turn order
    s = Session(0, ready[0].channel_id)  # nobody is the host of a cross-server match
    s.ranked = s.cross = s.call_rule = True
    s.players = list(seats)
    s.where = "Cross-server match"
    s.names = {e.uid: e.name for e in ready}
    s.home = {e.uid: e.channel_id for e in ready}
    s.game = make_game(s, seats)
    s.start_players = list(seats)
    s.started_at = time.time()
    channels = {}
    for e in ready:
        channels.setdefault(e.channel_id, e.channel)
    for cid in channels:
        sessions[cid] = s
    start_clock(s)
    posted: list[tuple[discord.Message, discord.ui.View]] = []
    first = s.game.current
    try:
        for cid, channel in channels.items():
            here = [e.uid for e in ready if e.channel_id == cid]
            view = TableView(s)
            content = (
                "**Ranked match found!** " + " ".join(f"<@{u}>" for u in here)
                + f" you're playing {len(seats)} players across servers. "
                + slot_text(s, f"<@{first}> goes first.", cid)
            )
            sent = await channel.send(
                content=content, embed=table_embed(s), file=table_file(s.game), view=view,
                allowed_mentions=discord.AllowedMentions(users=slot_users(s, here, cid)),
            )
            posted.append((sent, view))
    except discord.HTTPException:
        cancel_clock(s)
        unregister(s)
        for sent, view in posted:
            view.stop()
            try:
                await sent.delete()
            except discord.HTTPException:
                pass
        worked = {m.channel.id for m, _ in posted}
        for e in ready:
            if e.channel_id in worked:
                queue.add(e)
        return None
    s.message, s.view = posted[0]
    s.mirror_slots = posted[1:]
    for sent, _view in posted:
        active.set(sent.channel.id, sent.id)
    return s


async def matchmaker_tick(now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    for e in queue.expired(now):
        await notify_entry(e, f"<@{e.uid}> no match was found, so your ranked search ended. Search again with `{PREFIX}queue`.")
    while True:
        group = queue.find_match(now)
        if not group:
            return
        for e in group:
            queue.remove(e.uid)
        await start_cross_match(group)
        if all(queue.get(e.uid) for e in group):  # nothing started and everyone is back: stop for now
            return


async def matchmaker_loop() -> None:
    while True:
        await asyncio.sleep(3)
        try:
            await matchmaker_tick()
        except Exception as err:  # keep matching no matter what
            note_error("matchmaking", err)
            print("Matchmaking error:", type(err).__name__)


@pocho.command(name="queue", description="Search for a ranked match against players from any server")
async def queue_cmd(interaction: discord.Interaction):
    text = join_queue(interaction.channel, interaction.user.id, interaction.user.display_name)
    await interaction.response.send_message(text, ephemeral=text.startswith("❌"))


@pocho.command(name="unqueue", description="Stop searching for a ranked match")
async def unqueue_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(leave_queue(interaction.user.id), ephemeral=True)


async def start_or_open(channel, uid: int) -> tuple[Optional[str], str]:
    """`start`: opens a lobby, or (when typed again by the host) starts the game.
    Returns (error, what_happened) where what_happened is "lobby" or "started"."""
    s = sessions.get(channel.id)
    if s is None:
        return await open_lobby(channel, uid), "lobby"
    if s.game is not None:
        return "A game is already running in this channel.", ""
    if uid not in (s.host, OWNER_ID):
        if uid in s.players:
            return f"Only the host (<@{s.host}>) can start the game.", ""
        return f"There's already a lobby here. Type `{PREFIX}join` to join it.", ""
    return await start_game_from_command(s, uid), "started"


async def set_call_rule_command(channel_id: int, uid: int, arg: str) -> tuple[Optional[str], str]:
    """`P call on|off`: the host switches the Pocho call before the game. Returns (error, ok text)."""
    s = sessions.get(channel_id)
    if s is None:
        return f"There's no lobby here. Open one with `{PREFIX}start`.", ""
    if s.ranked:
        return "Ranked rules can't be changed. The Pocho call is always on in ranked.", ""
    word = arg.strip().lower()
    state = f"The Pocho call is {'on' if s.call_rule else 'off'}."
    if word == "":
        return None, state + f" Change it with `{PREFIX}call on` or `{PREFIX}call off` before the game starts."
    if word not in ("on", "off", "yes", "no", "true", "false"):
        return f"Use `{PREFIX}call on` or `{PREFIX}call off`.", ""
    if s.game is not None:
        return "The Pocho call can only be changed before the game starts.", ""
    if uid not in (s.host, OWNER_ID):
        return "Only the host can change this.", ""
    value = word in ("on", "yes", "true")
    if value and POCHO_SECONDS <= 0:
        return "The Pocho call is switched off for this whole bot (POCHO_SECONDS is 0).", ""
    s.call_rule = value
    try:
        if s.view is not None and hasattr(s.view, "call_toggle"):
            s.view.call_toggle.label = f"Pocho call: {'On' if value else 'Off'}"
        await s.message.edit(embed=lobby_embed(s), view=s.view)
    except discord.HTTPException:
        pass
    return None, f"The Pocho call is now {'on' if value else 'off'}."


async def start_rematch(channel, uid: int) -> Optional[str]:
    """Open a lobby with the players of the last finished game. Returns an error or None."""
    players = last_games.get(channel.id)
    if not players:
        return "There's no finished game here to rematch."
    if uid not in players:
        return "Only players from that game can start a rematch."
    if channel.id in sessions:
        return "There's already a lobby or game in this channel."
    ordered = [uid] + [p for p in players if p != uid and block_message(p) is None]
    error = await open_lobby(
        channel, uid, ordered, last_call_rule.get(channel.id, True), ranked=last_ranked.get(channel.id, False)
    )
    if error is None:
        last_games.pop(channel.id, None)
    return error


async def leave_channel_game(channel_id: int, uid: int) -> Optional[str]:
    """Remove `uid` from this channel's lobby or game. Returns an error or None."""
    s = sessions.get(channel_id)
    if s is None:
        if queue.remove(uid):
            return None
        return "There's no Pocho lobby or game here."
    if not await remove_from_session(s, uid, "left the game."):
        return "You're not in this game."
    return None


@pocho.command(name="leave", description="Leave the lobby or game in this channel")
async def leave_cmd(interaction: discord.Interaction):
    error = await leave_channel_game(interaction.channel_id, interaction.user.id)
    await interaction.response.send_message(error or "You left.", ephemeral=True)


@pocho.command(name="rematch", description="Open a new lobby with the players of the last game")
async def rematch_cmd(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    error = await start_rematch(interaction.channel, interaction.user.id)
    await interaction.followup.send(error or "Rematch lobby opened!", ephemeral=True)


NO_PINGS = discord.AllowedMentions.none()


@pocho.command(name="stats", description="Win stats for you or another player")
@app_commands.describe(user="Whose stats (default: you)")
async def stats_cmd(interaction: discord.Interaction, user: Optional[discord.User] = None):
    target = user.id if user else interaction.user.id
    await respond_info(interaction, stats_text(interaction.guild_id, target))


@pocho.command(name="leaderboard", description="Top players: casual (this server) or ranked (all servers)")
@app_commands.describe(mode="casual (default) or ranked")
@app_commands.choices(mode=[app_commands.Choice(name="casual", value="casual"), app_commands.Choice(name="ranked", value="ranked")])
async def leaderboard_cmd(interaction: discord.Interaction, mode: Optional[str] = None):
    if mode == "ranked":
        return await respond_info(interaction, ranked_leaderboard_text())
    await respond_info(interaction, leaderboard_text(interaction.guild_id))


@pocho.command(name="history", description="The last games played in this server")
async def history_cmd(interaction: discord.Interaction):
    await respond_info(interaction, history_text(interaction.guild_id))


@pocho.command(name="mines", description="Minesweeper: start a board, open or flag tiles")
@app_commands.describe(action="What to do", tiles="A level to start or race on, tiles like b4 c5, a level or wins for fastest times, or a setting like: chording off",
                   opponent="Who to race (leave empty for an open race)")
@app_commands.choices(action=[
    app_commands.Choice(name="start", value="start"), app_commands.Choice(name="open tiles", value="reveal"),
    app_commands.Choice(name="flag tiles", value="flag"), app_commands.Choice(name="quit", value="quit"),
    app_commands.Choice(name="fastest times", value="top"), app_commands.Choice(name="settings", value="settings"),
    app_commands.Choice(name="race a player", value="race"),
])
async def mines_cmd(interaction: discord.Interaction, action: str, tiles: Optional[str] = None,
                    opponent: Optional[discord.User] = None):
    uid, text = interaction.user.id, tiles or ""
    if action == "race":
        who_ = f"<@{opponent.id}> " if opponent else ""
        error = await mines_race_command(interaction.channel, uid, f"{who_}{text}", interaction)
    elif action in ("reveal", "flag"):
        error = await mines_play(interaction.channel, uid, action, text, interaction)
    elif action == "quit":
        error = await mines_command(interaction.channel, uid, "quit", interaction)
    elif action == "top":
        error = await mines_command(interaction.channel, uid, f"top {text}", interaction)
    elif action == "settings":
        error = await mines_command(interaction.channel, uid, f"settings {text}", interaction)
    else:
        error = await mines_command(interaction.channel, uid, text, interaction)
    if error:
        await interaction.response.send_message(error, ephemeral=True)


@pocho.command(name="chess", description="Chess: challenge someone, move, resign or offer a draw")
@app_commands.describe(action="What to do", opponent="Who to challenge (leave empty for an open game)", move="Your move, like e4 or Nf3", level="Bot strength (when playing the bot)",
                   minutes="Timed game: minutes per player", seconds="Timed game: a move faster than this many seconds earns the increment",
                   increment="Timed game: bonus seconds")
@app_commands.choices(action=[
    app_commands.Choice(name="challenge", value="challenge"), app_commands.Choice(name="play the bot", value="bot"),
    app_commands.Choice(name="timed challenge (your saved settings)", value="timed"),
    app_commands.Choice(name="timed settings", value="settings"),
    app_commands.Choice(name="move", value="move"),
    app_commands.Choice(name="resign", value="resign"), app_commands.Choice(name="draw", value="draw"),
    app_commands.Choice(name="show board", value="board"), app_commands.Choice(name="leaderboard", value="top"),
])
@app_commands.choices(level=[app_commands.Choice(name=n, value=n) for n in ("easy", "medium", "hard", "expert")])
async def chess_cmd(interaction: discord.Interaction, action: str, opponent: Optional[discord.User] = None,
                    move: Optional[str] = None, level: Optional[str] = None, minutes: Optional[int] = None,
                    seconds: Optional[int] = None, increment: Optional[int] = None):
    uid = interaction.user.id
    if action == "settings":
        error = await chess_show_settings(interaction.channel, uid, interaction)
    elif action == "timed":
        error = await chess_challenge(interaction.channel, uid, opponent.id if opponent else None, interaction, chess_settings.get(uid))
    elif action == "bot":
        error = await chess_start_bot(interaction.channel, uid, level or "", interaction)
    elif action == "move":
        error = await chess_play(interaction.channel, uid, move or "", interaction)
    elif action == "challenge":
        try:
            clock = cg.make_clock(minutes, seconds or 0, increment or 0) if minutes else None
        except cg.ChessError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        error = await chess_challenge(interaction.channel, uid, opponent.id if opponent else None, interaction, clock)
    else:
        error = await chess_command(interaction.channel, uid, action, interaction)
    if error:
        await interaction.response.send_message(error, ephemeral=True)


@pocho.command(name="fourrow", description="4 in a Row: challenge someone or the bot, drop a disc, resign")
@app_commands.describe(action="What to do", opponent="Who to challenge (leave empty for an open game)", column="Column from 1 to 7",
                       level="Bot strength (when playing the bot)")
@app_commands.choices(action=[
    app_commands.Choice(name="challenge", value="challenge"), app_commands.Choice(name="play the bot", value="bot"),
    app_commands.Choice(name="drop a disc", value="move"), app_commands.Choice(name="resign", value="resign"),
    app_commands.Choice(name="show board", value="board"), app_commands.Choice(name="leaderboard", value="top"),
])
@app_commands.choices(level=[app_commands.Choice(name=n, value=n) for n in ("easy", "medium", "hard", "expert")])
async def fourrow_cmd(interaction: discord.Interaction, action: str, opponent: Optional[discord.User] = None,
                      column: Optional[app_commands.Range[int, 1, 7]] = None, level: Optional[str] = None):
    uid = interaction.user.id
    if action == "challenge":
        error = await fr_challenge(interaction.channel, uid, opponent.id if opponent else None, interaction)
    elif action == "bot":
        error = await fr_start_bot(interaction.channel, uid, level or "", interaction)
    elif action == "move":
        error = await fr_play(interaction.channel, uid, (column or 0) - 1, interaction) if column else "❌ Say which column (1 to 7)."
    else:
        error = await fr_command(interaction.channel, uid, action, interaction)
    if error:
        await interaction.response.send_message(error, ephemeral=True)


GAME_CHOICES = [app_commands.Choice(name=n, value=v) for n, v in (("Pocho", "pocho"), ("Chess", "chess"), ("Minesweeper", "mines"), ("4 in a Row", "4row"))]


async def game_switch_slash(interaction: discord.Interaction, command: str, game: str, channel):
    if not can_switch_games(interaction.user.id, interaction.permissions):
        return await interaction.response.send_message("❌ Only server admins (Manage Server) can turn games on or off.", ephemeral=True)
    cid = channel.id if channel is not None else interaction.channel_id
    await interaction.response.send_message(game_switch(command, game, [cid], interaction.user.id == OWNER_ID))


@pocho.command(name="disable", description="Server admins: turn a game off in a channel")
@app_commands.describe(game="Which game", channel="Which channel (this one if left empty)")
@app_commands.choices(game=GAME_CHOICES)
@app_commands.default_permissions(manage_guild=True)
async def disable_cmd(interaction: discord.Interaction, game: str, channel: Optional[discord.TextChannel] = None):
    await game_switch_slash(interaction, "disable", game, channel)


@pocho.command(name="enable", description="Server admins: turn a game back on in a channel")
@app_commands.describe(game="Which game", channel="Which channel (this one if left empty)")
@app_commands.choices(game=GAME_CHOICES)
@app_commands.default_permissions(manage_guild=True)
async def enable_cmd(interaction: discord.Interaction, game: str, channel: Optional[discord.TextChannel] = None):
    await game_switch_slash(interaction, "enable", game, channel)


@pocho.command(name="call", description="Host: switch the Pocho (last card) call on or off before the game")
@app_commands.describe(state="on or off")
@app_commands.choices(state=[app_commands.Choice(name="on", value="on"), app_commands.Choice(name="off", value="off")])
async def call_cmd(interaction: discord.Interaction, state: str):
    error, ok = await set_call_rule_command(interaction.channel_id, interaction.user.id, state)
    await interaction.response.send_message(error or ok, ephemeral=True)


@pocho.command(name="pocho", description="Say Pocho when you're down to one card")
async def pocho_cmd(interaction: discord.Interaction):
    if await call_pocho(interaction.channel_id, interaction.user.id):
        await interaction.response.send_message("Called!", ephemeral=True)
    else:
        await interaction.response.send_message("You don't need to call Pocho right now.", ephemeral=True)


@pocho.command(name="prefix", description="Show or change the typed-command prefix of this server")
@app_commands.describe(new="The new prefix, like ! or pc. Type reset to go back to P.")
async def prefix_cmd(interaction: discord.Interaction, new: Optional[str] = None):
    can = interaction.user.id == OWNER_ID or interaction.permissions.manage_guild
    await interaction.response.send_message(
        change_prefix(interaction.guild_id, can, new or ""), ephemeral=not new
    )


@pocho.command(name="rules", description="Show the Pocho rules")
async def rules_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=rules_embed())


@pocho.command(name="hand", description="Show your cards (only you can see them)")
async def hand_cmd(interaction: discord.Interaction):
    s = running_game(interaction)
    if s is None:
        return await no_game(interaction)
    await send_hand(s, interaction)


def card_label(c: Card) -> str:
    return f"{c.text} ({COLOR_NAMES[c.color] if c.color else 'Wild'})"


@pocho.command(name="play", description="Play a card from your hand")
@app_commands.describe(
    card="Start typing to pick a card from your hand",
    color="Color to choose (only for Wild cards)",
)
@app_commands.choices(
    color=[app_commands.Choice(name=COLOR_NAMES[c], value=c) for c in COLORS]
)
async def play_cmd(interaction: discord.Interaction, card: str, color: Optional[str] = None):
    s = running_game(interaction)
    if s is None:
        return await no_game(interaction)
    try:
        chosen = Card.from_code(card)
    except IndexError:
        chosen = None
    if chosen not in ALL_CARDS:
        return await interaction.response.send_message(
            "❌ Pick a card from the list that appears as you type.", ephemeral=True
        )
    if chosen.color is None and color not in COLORS:
        return await interaction.response.send_message(
            "❌ Wild cards need a color. Fill in the `color` option too.", ephemeral=True
        )
    uid = interaction.user.id
    await act(
        s, interaction, lambda g: g.play(uid, chosen, color),
        reply=hand_reply(f"You played {chosen.name}.", uid),
    )


@play_cmd.autocomplete("card")
async def play_card_autocomplete(interaction: discord.Interaction, current: str):
    s = running_game(interaction)
    if s is None:
        return []
    g = s.game
    uid = interaction.user.id
    if uid not in g.hands:
        return []
    mine = g.winner is None and g.current == uid
    choices = []
    for c in sorted(set(g.hands[uid]), key=sort_key):
        ok = mine and g.can_play(c, uid)
        label = ("✅ " if ok else "▫️ ") + card_label(c)
        if current.lower() in label.lower():
            choices.append((not ok, len(choices), label, c))
    choices.sort(key=lambda t: (t[0], t[1]))  # playable cards first
    return [
        app_commands.Choice(name=label[:100], value=c.code)
        for _, _, label, c in choices[:25]
    ]


@pocho.command(name="draw", description="Draw a card (or take the draw penalty)")
async def draw_cmd(interaction: discord.Interaction):
    s = running_game(interaction)
    if s is None:
        return await no_game(interaction)
    uid = interaction.user.id
    await act(s, interaction, lambda g: g.draw(uid), reply=hand_reply("📥 You drew.", uid))


# ---------------------------------------------------------------------------
# Prefix commands ("p draw", "p play red 5", ...). Needs the Message Content intent.
# ---------------------------------------------------------------------------

def match_command(message_or_text, guild_id) -> Optional[tuple[str, str]]:
    """Split "P play red 5" / "!play red 5" / "@Pocho play red 5" into (command, rest), or None.
    Uses the server's prefix; mentioning the bot always works too, so a wrong prefix can be fixed."""
    text = (message_or_text if isinstance(message_or_text, str) else message_or_text.content).strip()
    if bot_client is not None and getattr(bot_client, "user", None) is not None:
        mention = re.match(rf"^<@!?{bot_client.user.id}>\s*(\w+)\s*(.*)$", text, re.DOTALL)
        if mention:
            return mention.group(1).lower(), mention.group(2).strip()
    m = prefixes.regex(guild_id).match(text)
    return (m.group(1).lower(), m.group(2).strip()) if m else None


PREFIX_COMMANDS = {
    "start", "end", "rules", "help", "prefix", "hand", "play", "draw", "commands", "leave", "rematch",
    "stats", "leaderboard", "lb", "history", "join", "pocho", "call", "ranked", "rank", "rlb",
    "queue", "unqueue", "mines", "ms", "reveal", "flag", "chess", "4row", "fourrow", "move", "whatsnew", "changelog", "timed", "disable", "enable", "disabled", "winemoji", "nuke",
    "inv", "inventory", "equip", "unequip", "share", "unshare", "access", "owned", "purge",
}
OWNER_COMMANDS = {
    "owner", "oc", "ban", "unban", "blacklist", "remove", "bans", "games", "skip", "kick",
    "delemoji", "give", "take", "make", "unmake", "backup", "coown", "uncoown",
    "addwin", "addloss", "resetstats", "as", "setelo", "addelo", "debug", "noprefix", "restart", "update",
    "server", "servers",
}
EMOJI_COMMANDS = {"addemoji", "emojis"}  # the owner and anyone given the emoji role
EMOJI_NAME = re.compile(r"\w{2,32}")
MAX_EMOJI_BYTES = 256 * 1024
USER_TOKEN = re.compile(r"<@!?(\d+)>|(\d{15,25})")


class PrefixContext:
    """Lets a typed command reuse act(): it looks like a slash-command interaction.

    Errors are posted in the channel. The private reply that slash
    commands show after a move is skipped, since players can type `P hand`.
    """

    type = discord.InteractionType.application_command

    def __init__(self, message: discord.Message):
        self.message = message
        self.user = message.author
        self.channel_id = message.channel.id
        self.response = self

    async def send_message(self, content=None, **kwargs):
        await reply_temp(self.message, content or "")


async def reply_temp(message: discord.Message, text: str, seconds: Optional[int] = None) -> None:
    """Reply in the channel and @ the author. Replies stay (nothing auto-deletes).
    The owner gets a crown and an [OWNER] tag. `seconds` is ignored and only kept so old
    calls still work."""
    tag = badge(message.author.id)
    who = f"{tag} {message.author.mention}" if tag else message.author.mention
    try:
        await message.channel.send(
            f"{who} {text}", allowed_mentions=discord.AllowedMentions.none()
        )
    except discord.HTTPException:
        pass


class ProxyUser:
    """Stands in for a player when the owner runs a command as them (`P as @user ...`)."""

    def __init__(self, uid: int, owner):
        self.id = uid
        self.mention = f"<@{uid}>"
        self.bot = False
        self._owner = owner

    async def send(self, *args, **kwargs):
        return await self._owner.send(*args, **kwargs)  # DMs (like their hand) go to the owner


class ProxyMessage:
    owner_proxy = True  # skips bans and permission checks, because the owner is running it

    def __init__(self, real: discord.Message, uid: int, content: str):
        self.author = ProxyUser(uid, real.author)
        self.channel = real.channel
        self.guild = real.guild
        self.content = content
        self.attachments = []

    async def delete(self):
        pass


async def send_embed(message: discord.Message, embed: discord.Embed) -> None:
    try:
        await message.channel.send(embed=embed)
    except discord.HTTPException:
        pass


def info_embeds(text: str, title: Optional[str] = None, footer: Optional[str] = None) -> list[discord.Embed]:
    """Turn a text answer into one or more embeds. A leading **Bold** line becomes the title."""
    lines = text.strip().split("\n")
    if title is None:
        m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", lines[0])
        if m and "<@" not in m.group(1):
            title = m.group(1)
            lines[0] = m.group(2)
    body = "\n".join(lines).strip()
    chunks = split_message(body, 3900) if body else [""]
    out = []
    for i, chunk in enumerate(chunks):
        e = discord.Embed(description=chunk or None, color=discord.Color.blurple())
        if i == 0 and title:
            e.title = title[:256]
        if i == len(chunks) - 1 and footer:
            e.set_footer(text=footer[:2000])
        out.append(e)
    return out


def footer_for(user) -> str:
    """'Requested by 👑 [OWNER] Name' (plain text: footers can't show custom emojis)."""
    uid = getattr(user, "id", 0)
    tag = "👑 [OWNER] " if uid == OWNER_ID else ("🧪 [TESTER] " if roles.has("tester", uid) else "")
    name = getattr(user, "display_name", None)
    name = name if isinstance(name, str) else ""
    return f"Requested by {tag}{name}".strip()


async def send_info(message: discord.Message, text: str, title: Optional[str] = None) -> None:
    """Post an information answer (commands, stats, lists...) as an embed, like the rules."""
    embeds = info_embeds(text, title, footer_for(message.author))
    try:
        for e in embeds:
            await message.channel.send(embed=e)
    except discord.HTTPException:
        pass


async def respond_info(interaction: discord.Interaction, text: str, title: Optional[str] = None) -> None:
    embeds = info_embeds(text, title, footer_for(interaction.user))
    await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
    for e in embeds[1:]:
        await interaction.followup.send(embed=e, allowed_mentions=discord.AllowedMentions.none())


async def send_public(message: discord.Message, text: str) -> None:
    """A normal channel message that stays (everyone can read it)."""
    try:
        await message.channel.send(text, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass


def parse_user(text: str) -> Optional[int]:
    """'<@123>', '<@!123>' or '123456789012345678' -> the user id."""
    m = USER_TOKEN.fullmatch(text.strip())
    return int(m.group(1) or m.group(2)) if m else None


def commands_text(uid: int) -> str:
    text = (
        f"**Commands** (start them with `{PREFIX.bare}`, like `{PREFIX}draw`)\n"
        f"`{PREFIX}start`: open a lobby in this channel. Once 2 to {MAX_PLAYERS} players have "
        f"joined, the host types it again to begin\n"
        f"`{PREFIX}join`: join the lobby\n"
        f"`{PREFIX}hand`: your cards, sent to your DMs\n"
        f"`{PREFIX}play red 5`: play a card (`{PREFIX}play blue skip`, `{PREFIX}play red +2`, "
        f"`{PREFIX}play wild green`)\n"
        f"`{PREFIX}draw`: draw a card (ends your turn)\n"
        f"`{PREFIX}leave`: leave the lobby or game\n"
        f"Down to one card? Just type `pocho` (or `{PREFIX}pocho`) within {POCHO_SECONDS} seconds, or draw 2. "
        f"The host turns this on or off in the lobby with the button or `{PREFIX}call on` / `{PREFIX}call off`.\n"
        f"`{PREFIX}stats` (or `{PREFIX}stats @user`): casual and ranked stats, shown separately\n"
        f"`{PREFIX}leaderboard` (`{PREFIX}lb`): casual top players here; `{PREFIX}lb ranked` for the ranked board\n"
        f"`{PREFIX}history`: recent games\n"
        f"`{PREFIX}ranked`: open a ranked lobby (fixed rules, {RATING_NAME} and ranks)\n"
        f"`{PREFIX}queue`: search for a ranked match against players from any server (`{PREFIX}unqueue` cancels)\n"
        f"`{PREFIX}rank` (or `{PREFIX}rank @user`), `{PREFIX}rlb` (same as `{PREFIX}lb ranked`): your rank, and the global ranked leaderboard\n"
        f"`{PREFIX}rematch`: after a game, open a lobby with the same players\n"
        f"`{PREFIX}end`: end the game (host or moderator)\n"
        f"`{PREFIX}rules`: show the rules\n"
        f"`{PREFIX}commands`: show this list\n"
        f"`{PREFIX}whatsnew`: what changed in the latest update\n"
        f"`{PREFIX}nuke <country>`: send a joke cartoon blast GIF at a country\n"
        f"`{PREFIX}disable pocho|chess|minesweeper|4row [#channel ...]`, `{PREFIX}enable ...`: server admins turn a game off or on. `{PREFIX}disabled` lists what's off\n"
        "Slash commands: `/pocho start`, `/pocho join`, `/pocho play`, `/pocho draw`, `/pocho hand`, "
        "`/pocho leave`, `/pocho pocho`, `/pocho call`, `/pocho rematch`, `/pocho ranked`, `/pocho queue`, `/pocho unqueue`, `/pocho rank`, `/pocho rankedlb`, `/pocho stats`, `/pocho leaderboard`, `/pocho history`, `/pocho rules`, `/pocho end`."
    )
    if uid == OWNER_ID or roles.has("emojis", uid):
        text += (
            f"\n\nYou can add emojis: `{PREFIX}addemoji name` with an image attached, "
            f"and `{PREFIX}emojis` lists them."
        )
    text += (
        "\n\n**Minesweeper**\n"
        f"`{PREFIX}ms` (or `{PREFIX}mines`): start an easy board. `{PREFIX}ms medium` and `{PREFIX}ms hard` are bigger\n"
        "Then type a tile like `b4` to open it, or `f b4` to flag it. You can send several: `b4 c5 d6`\n"
        "Chording: type an opened number whose mines are flagged to open the rest around it. Chord flagging: `f` on an opened number flags its certain mines\n"
        f"`{PREFIX}ms settings`: turn chording and chord flagging on or off\n"
        f"`{PREFIX}reveal b4` and `{PREFIX}flag b4`: the same as typing tiles\n"
        f"`{PREFIX}ms quit`: give up and see the mines\n"
        f"`{PREFIX}winemoji 🦊`: the emoji you fill boards with after a win (`{PREFIX}winemoji ms|chess|4row 🦊` for one game, `random` resets). `{PREFIX}winemoji think 🧠`: the bot's reaction to your typed chess move\n"
        f"`{PREFIX}ms comp @user [easy|medium|hard]`: race a friend on your own boards; first to clear wins, a mine loses (no user = open race)\n"
        f"`{PREFIX}lb mines`: fastest times (`{PREFIX}lb mines hard` for another level), `{PREFIX}lb mines wins`: most wins\n"
        "`/pocho mines`: the slash version"
        "\n\n**Chess**\n"
        f"`{PREFIX}chess @user`: challenge someone (or `{PREFIX}chess` for an open game anyone can accept)\n"
        "Then type your move on your turn: `e4`, `Nf3`, `exd5`, `O-O`, `e8=Q` (or `e2e4`). "
        f"`{PREFIX}move e4` works too\n"
        f"`{PREFIX}timed chess @user`: timed game with your saved settings (default 15 min, +15s)\n"
        f"`{PREFIX}chess timed settings`: change your timed settings\n"
        f"`{PREFIX}chess @user timed 15 30 15`: a one-off timed game (minutes, seconds, increment; 0 means no bonus)\n"
        f"`{PREFIX}chess bot [easy|medium|hard|expert]`: play against the bot (doesn't count in stats)\n"
        f"`{PREFIX}chess resign`, `{PREFIX}chess draw` (offer or accept), `{PREFIX}chess decline`, `{PREFIX}chess board` (show it again)\n"
        f"`{PREFIX}lb chess`: most wins. `/pocho chess`: the slash version\n"
        "\n\n**4 in a Row**\n"
        f"`{PREFIX}4row @user`: challenge someone (or `{PREFIX}4row` for an open game). `{PREFIX}4row bot [easy|medium|hard|expert]`: play the bot\n"
        "On your turn press a column button or type 1 to 7\n"
        f"`{PREFIX}4row resign`, `{PREFIX}4row board`, `{PREFIX}lb 4row`, `/pocho fourrow`"
        "\n\n**Cosmetics**\n"
        f"`{PREFIX}inv`: your cosmetics. `{PREFIX}equip chess galaxy` / `{PREFIX}unequip chess`: wear or remove one. `{PREFIX}owned`: what you own. Owners and co-owners also have `{PREFIX}share`, `{PREFIX}unshare`, `{PREFIX}purge`, `{PREFIX}access`"
    )
    return text


OWNER_HELP = (
    "**Owner commands**\n"
    f"`{PREFIX}ban @user 60m`: temporary ban (s, m, h, d; like `30s`, `2h`, `3d`)\n"
    f"`{PREFIX}unban @user`: lift a temporary ban\n"
    f"`{PREFIX}blacklist @user`: permanent ban\n"
    f"`{PREFIX}remove @user f blacklist`: take someone off the blacklist\n"
    f"`{PREFIX}bans`: list bans and the blacklist\n"
    f"`{PREFIX}games`: list running games and lobbies\n"
    f"`{PREFIX}end 123456789`: end the game in any channel (or just `{PREFIX}end` here)\n"
    f"`{PREFIX}skip`: make a stuck player draw and pass (this channel)\n"
    f"`{PREFIX}kick @user`: remove a player from this channel's game\n"
    f"`{PREFIX}addemoji name`: attach an image (or paste a custom emoji) to add it to the bot\n"
    f"`{PREFIX}emojis`: list the bot's emojis, `{PREFIX}delemoji name` removes one\n"
    f"`{PREFIX}give @user emojis`: let them add emojis (`{PREFIX}take @user emojis` removes it)\n"
    f"`{PREFIX}make @user tester`: give them the TESTER badge (`{PREFIX}unmake @user tester` removes it)\n"
    f"`{PREFIX}as @user play red 5`: run any normal command as that player (their hand is sent to you)\n"
    f"`{PREFIX}addwin @user 3`, `{PREFIX}addloss @user 2`: add wins or losses (negative numbers remove them)\n"
    f"`{PREFIX}resetstats @user`: wipe their stats in this server\n"
    f"`{PREFIX}noprefix on|off`: use every command without the prefix (just you)\n"
    f"`{PREFIX}restart`: restart the bot (add `force` to restart while games are running)\n"
    f"`{PREFIX}update`: download the latest code from GitHub, then restart\n"
    f"`{PREFIX}disable pocho|chess|minesweeper|4row [#channel #channel...]`: turn a game off in this channel or the channels you name (server admins can do this in their own server too)\n"
    f"`{PREFIX}enable pocho|chess|minesweeper|4row [#channel #channel...]`: turn it back on. `{PREFIX}disabled` lists what's off\n"
    f"`{PREFIX}servers`: every server the bot is in, with its ID\n"
    f"`{PREFIX}server [id]`: one server's setup: prefix, turned-off games, games running, and the bot's permissions (this server if no ID)\n"
    f"`{PREFIX}debug`: bot health: ping, uptime, servers, games, queue, backups, recent errors\n"
    f"`{PREFIX}addelo @user 500`: give ranked {RATING_NAME} (a negative number removes it)\n"
    f"`{PREFIX}setelo @user 1500`: set someone's ranked {RATING_NAME} exactly\n"
    f"`{PREFIX}coown galaxy @user`: make them a co-owner of a cosmetic (they can share it and take the share back). `{PREFIX}uncoown galaxy @user` demotes them to access only. `all` works instead of a name\n"
    f"`{PREFIX}share galaxy @user`, `{PREFIX}unshare galaxy @user`: give or remove access (`{PREFIX}unshare` on a co-owner removes everything). `{PREFIX}access galaxy` lists who has it\n"
    f"`{PREFIX}owned @user`: see what cosmetics someone owns (several names work)\n"
    f"`{PREFIX}purge galaxy`: take access away from everyone at once; co-owners keep theirs (co-owners can purge too)\n"
    f"`{PREFIX}backup`: back up the bans, roles, game history and ranked ratings to GitHub right now\n"
    f"`{PREFIX}commands`: the normal commands (for everyone)\n"
    f"`{PREFIX}oc` (same as `{PREFIX}owner commands`): DM you this list\n"
    f"`{PREFIX}oc v`: show this list in the server for everyone to see\n"
    f"`{PREFIX}oc dm @user`: DM this list to someone else\n"
    "You can use a mention or a plain user ID everywhere."
)


def short_list(lines: list[str]) -> str:
    text = "\n".join(lines)
    return text if len(text) <= 1800 else text[:1800] + "\n…"


async def handle_emoji(message, command, tokens, say) -> None:
    """Owner: add, list or remove the bot's own emojis (they work in every server)."""
    client = bot_client
    if client is None:
        return await say("❌ The bot isn't ready yet.")
    try:
        if command == "emojis":
            emojis = await client.fetch_application_emojis()
            lines = [f"{e} `{e.name}`" for e in emojis]
            if not lines:
                return await say("The bot has no emojis yet.")
            return await send_info(message, short_list(lines), "Bot emojis")

        if command == "delemoji":
            if not tokens:
                return await say(f"❌ Say which one: `{PREFIX}delemoji name`.")
            for e in await client.fetch_application_emojis():
                if e.name.lower() == tokens[0].lower().strip(":"):
                    await e.delete()
                    await load_custom_emojis(client)
                    return await say(f"✅ Deleted `{e.name}`.")
            return await say("❌ I don't have an emoji with that name.")

        # addemoji: an attached image, or a custom emoji pasted in the message
        custom = discord.PartialEmoji.from_str(tokens[0]) if tokens and tokens[0].startswith("<") else None
        if custom is not None and custom.id:
            name = tokens[1] if len(tokens) > 1 else custom.name
            data = await custom.read()
        elif message.attachments and tokens:
            name = tokens[0].strip(":")
            att = message.attachments[0]
            if not (att.content_type or "").startswith("image/"):
                return await say("❌ That attachment isn't an image (PNG, JPG or GIF).")
            if att.size > MAX_EMOJI_BYTES:
                return await say("❌ Emoji images must be under 256 KB.")
            data = await att.read()
        else:
            return await say(
                f"❌ Attach an image and name it: `{PREFIX}addemoji wild`. "
                f"Or paste a custom emoji: `{PREFIX}addemoji <:wild:123456789012345678>`."
            )
        if not EMOJI_NAME.fullmatch(name):
            return await say("❌ Names can only use letters, numbers and underscores (2-32 characters).")
        if len(data) > MAX_EMOJI_BYTES:
            return await say("❌ Emoji images must be under 256 KB.")
        emoji = await client.create_application_emoji(name=name, image=data)
        await load_custom_emojis(client)
        await say(f"✅ Added {emoji} as `{emoji.name}`.")
    except discord.HTTPException as err:
        await say(f"❌ Discord said no: {err.text or err}")
    finally:
        try:  # the command message is removed after the image has been read
            await message.delete()
        except discord.HTTPException:
            pass


def split_message(text: str, limit: int = 1900) -> list[str]:
    """Cut text into Discord-sized pieces at line breaks."""
    chunks, current = [], ""
    for line in text.split("\n"):
        if current and len(current) + len(line) + 1 > limit:
            chunks.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


async def send_owner_help(message, args, say) -> None:
    """P oc: DM the owner the list. P oc v: post it here. P oc dm @user: DM it to them."""
    mode = args[0].lower() if args else "me"
    embeds = info_embeds(OWNER_HELP)
    if mode in ("v", "visible", "here", "show"):
        for e in embeds:
            try:
                await message.channel.send(embed=e)
            except discord.HTTPException:
                pass
        return
    if mode == "dm":
        target = OWNER_ID
        if len(args) > 1:
            target = parse_user(args[1])
            if target is None:
                return await say(f"❌ Say who: `{PREFIX}oc dm @user`, or `{PREFIX}oc dm` for yourself.")
    elif mode == "me":
        target = OWNER_ID
    else:
        return await say(f"❌ Use `{PREFIX}oc` (DM you), `{PREFIX}oc v` (show here) or `{PREFIX}oc dm @user`.")
    try:
        if target == message.author.id:
            user = message.author
        elif bot_client is not None:
            user = await bot_client.fetch_user(target)
        else:
            return await say("❌ The bot isn't ready yet.")
        for e in embeds:
            await user.send(embed=e)
    except discord.HTTPException:
        return await say(
            "❌ I couldn't DM that person. They need DMs from server members turned on, "
            f"or use `{PREFIX}oc v` to show it here."
        )
    await say("📬 Sent to your DMs." if target == message.author.id else f"📬 Sent to <@{target}>'s DMs.")


# What the bot needs in a channel to run games: (permission name, label, required)
CHANNEL_NEEDS = (
    ("view_channel", "View Channel", True), ("send_messages", "Send Messages", True),
    ("embed_links", "Embed Links", True), ("attach_files", "Attach Files (card and board pictures)", True),
    ("read_message_history", "Read Message History", True), ("manage_messages", "Manage Messages (tidies command messages)", False),
)


def missing_permissions(perms) -> list[str]:
    out = []
    for attr, label, required in CHANNEL_NEEDS:
        if getattr(perms, attr, False) is not True:
            out.append(label if required else f"{label}, optional")
    return out


def server_servers_text() -> str:
    guilds = sorted(bot_client.guilds if bot_client else [], key=lambda g: -(getattr(g, "member_count", 0) or 0))
    if not guilds:
        return "The bot isn't in any servers yet."
    lines = [f"**{len(guilds)} server{'s' if len(guilds) != 1 else ''}**"]
    for g in guilds[:40]:
        lines.append(f"{g.name}: `{g.id}`, {getattr(g, 'member_count', '?')} members")
    if len(guilds) > 40:
        lines.append(f"…and {len(guilds) - 40} more")
    return "\n".join(lines)


def server_info_text(guild) -> str:
    gid = guild.id
    lines = [
        f"**{guild.name}** (`{gid}`)",
        f"Members: {getattr(guild, 'member_count', '?')}   Server owner: <@{getattr(guild, 'owner_id', 0)}>   Prefix: `{prefixes.get(gid)}`",
    ]
    off = [(g, c) for g, c in disabled_list() if channel_guild_id(c) == gid]
    lines.append("**Turned off**")
    lines.append("\n".join(f"{GAME_LABELS[g]}: <#{c}>" for g, c in off) if off else "Nothing")
    running, channels = [], []
    for s_ in {id(x): x for x in sessions.values()}.values():
        if getattr(s_, "guild_id", None) == gid or channel_guild_id(s_.channel_id) == gid:
            running.append(f"Pocho in <#{s_.channel_id}>: " + ("playing" if s_.game is not None else "lobby")
                           + f", {len(s_.players)} players")
            channels.append(s_.channel_id)
    for g_ in chess_unique():
        if channel_guild_id(g_.channel_id) == gid:
            running.append(f"Chess in <#{g_.channel_id}>: {who(g_.white)} vs {who(g_.black)}" + (", timed" if g_.timed else ""))
            channels.append(g_.channel_id)
    for f_ in fr_unique():
        if channel_guild_id(f_.channel_id) == gid:
            running.append(f"4 in a Row in <#{f_.channel_id}>: {who(f_.red)} vs {who(f_.yellow)}")
            channels.append(f_.channel_id)
    for m_ in mine_games.values():
        if channel_guild_id(m_.channel_id) == gid:
            running.append(f"Minesweeper in <#{m_.channel_id}>: <@{m_.uid}>")
            channels.append(m_.channel_id)
    lines.append("**Running now**")
    lines.append("\n".join(running) if running else "No games")
    # permissions: server-wide, then the channels that have a game or a switch (a "not working" report is usually here)
    me = getattr(guild, "me", None)
    lines.append("**Bot permissions**")
    if me is None:
        lines.append("Can't tell (the bot's member isn't loaded).")
    else:
        server_missing = missing_permissions(getattr(me, "guild_permissions", None))
        lines.append("Server-wide: " + ("all needed permissions" if not server_missing else "missing " + ", ".join(server_missing)))
        seen = []
        for cid in channels + [c for _, c in off]:
            if cid in seen:
                continue
            seen.append(cid)
        for cid in seen[:10]:
            ch = guild.get_channel(cid) if hasattr(guild, "get_channel") else None
            if ch is None:
                continue
            miss = missing_permissions(ch.permissions_for(me))
            lines.append(f"<#{cid}>: " + ("ok" if not miss else "missing " + ", ".join(miss)))
    return "\n".join(lines)


def chess_debug_line() -> str:
    games = chess_unique()
    timed = sum(1 for g in games if g.timed)
    vs_bot = sum(1 for g in games if any(ca.is_bot(u) for u in g.players))
    return (f"Chess: {len(games)} running ({timed} timed, {vs_bot} vs bot)   "
            f"library {'ok' if cg.AVAILABLE else 'MISSING (redeploy)'}   idle forfeit {int(CHESS_IDLE_SECONDS // 60)} min")


def debug_text() -> str:
    client = bot_client
    unique = list({id(x): x for x in sessions.values()}.values())
    lobbies = sum(1 for x in unique if x.game is None)
    cross = sum(1 for x in unique if x.cross)
    ranked_n = sum(1 for x in unique if x.ranked and not x.cross)
    ping = f"{round(client.latency * 1000)} ms" if client and client.latency == client.latency else "n/a"
    up = format_duration(int(time.time() - BOOT_TIME))
    lines = [
        "**Debug** (owner only)",
        f"Ping: {ping}   Uptime: {up}",
        f"Servers: {len(client.guilds) if client else 'n/a'}",
        f"Games: {len(unique) - lobbies} running, {lobbies} lobbies "
        f"({ranked_n} ranked, {cross} cross-server)",
        f"Ranked queue: {len(queue)} searching",
        chess_debug_line(),
        fr_debug_line(),
        f"Minesweeper: {len(mine_games)} running   Background loops: "
        + (", ".join(f"{n} {'running' if not t.done() else 'STOPPED'}" for n, t in sorted(loop_tasks.items())) or "none yet"),
        f"Typed commands (Message Content Intent): {'on' if prefix_enabled else 'OFF, slash only'}",
        f"Backups: {'on' if backup.enabled else 'off'}",
        f"Banned or blacklisted: {len(blocklist.blacklisted) + len(blocklist.active_bans())}",
        f"Python {sys.version.split()[0]}   discord.py {discord.__version__}",
    ]
    if recent_errors:
        lines.append("Recent errors (newest last):")
        lines += [
            f"• <t:{int(t)}:R> {where}: {kind}" for t, where, kind in recent_errors
        ]
    else:
        lines.append("Recent errors: none")
    return "\n".join(lines)


_restarting = False


def restart_process() -> None:
    """Start the same program again in place. The host keeps seeing one running process."""
    argv = [sys.executable] + list(getattr(sys, "orig_argv", [sys.executable] + sys.argv)[1:])
    os.execv(sys.executable, argv)


async def handle_restart(message: discord.Message, command: str, tokens: list[str], say) -> None:
    """Owner: restart the bot without the host's restart button (update downloads new code first)."""
    global _restarting
    if _restarting:
        return await say("⏳ Already restarting.")
    force = tokens[:1] == ["force"]
    live = {id(x): x for x in sessions.values() if x.game is not None}
    if command == "update":
        try:
            names = await asyncio.to_thread(updater.update_sync)
        except UpdateError as err:
            return await say(f"❌ {err}")
        except Exception as err:
            note_error("update", err)
            return await say(f"❌ Update failed ({type(err).__name__}). Nothing was changed.")
        if not names:
            return await say("✅ Already up to date. Nothing to install.")
        if live and not force:
            return await say(
                f"✅ Installed {', '.join(names)}, but {len(live)} game(s) are running. "
                f"Send `{PREFIX}restart force` when you want it to go live."
            )
        notes = ", ".join(names)
        if "requirements.txt" in names:
            notes += " (requirements.txt changed: a new library needs a real deploy on the host)"
        await say(f"✅ Installed {notes}. Restarting...")
    else:
        if live and not force:
            return await say(
                f"⚠️ {len(live)} game(s) are running and would end. "
                f"Use `{PREFIX}restart force` if you really want that."
            )
        await say("🔄 Restarting...")
    _restarting = True
    try:
        with open(RESTART_PATH, "w", encoding="utf-8") as f:
            f.write(str(message.channel.id))
    except OSError:
        pass
    if backup.enabled:
        try:
            await asyncio.wait_for(asyncio.to_thread(backup.backup_sync), 20)
        except Exception as err:
            note_error("backup", err)
    try:
        if bot_client is not None:
            await asyncio.wait_for(bot_client.close(), 10)
    except Exception:
        pass
    try:
        restart_process()
    except OSError as err:
        # Couldn't relaunch; exit so a host that restarts crashed programs brings us back.
        print("Restart failed:", type(err).__name__)
        raise SystemExit(1)


def can_switch_games(uid: int, perms, proxy: bool = False) -> bool:
    """The owner, or a server admin (Manage Server), may turn games on and off."""
    return uid == OWNER_ID or proxy or getattr(perms, "manage_guild", False) is True


def channel_guild_id(cid: int) -> Optional[int]:
    ch = bot_client.get_channel(cid) if bot_client is not None else None
    return getattr(getattr(ch, "guild", None), "id", None) if ch is not None else None


def game_switch(command: str, game: str, cids: list[int], is_owner: bool) -> str:
    for cid in cids:
        flags.set(f"off:{game}:{cid}", command == "disable")
    places = ", ".join(f"<#{c}>" for c in cids)
    if command == "disable":
        return f"🚫 {GAME_LABELS[game]} is now turned off in {places}. Games already running there can finish."
    return f"✅ {GAME_LABELS[game]} is turned back on in {places}."


def disabled_text(guild_id: Optional[int], is_owner: bool) -> str:
    rows = [(g, c) for g, c in disabled_list() if is_owner or channel_guild_id(c) == guild_id]
    return "**Turned off**\n" + ("\n".join(f"{GAME_LABELS[g]}: <#{c}>" for g, c in rows) if rows else "Nothing is turned off.")


async def handle_game_switch(message: discord.Message, command: str, rest: str) -> None:
    """`P disable|enable pocho|chess|minesweeper|4row [#channel ...]` for server admins (and the owner), `P disabled` for all."""
    uid = message.author.id
    owner = uid == OWNER_ID or getattr(message, "owner_proxy", False) is True
    gid = getattr(message.guild, "id", None)
    if command == "disabled":
        return await send_info(message, disabled_text(gid, owner))
    if not can_switch_games(uid, getattr(message.author, "guild_permissions", None), owner):
        return await reply_temp(message, "❌ Only server admins (Manage Server) can turn games on or off.")
    words = rest.split()
    game = GAME_ALIASES.get(words[0].lower()) if words else None
    if game is None:
        return await reply_temp(message, f"❌ Say which game: `{PREFIX}{command} pocho`, `chess`, `minesweeper` or `4row` (add #channels to pick other channels).")
    cids = [message.channel.id]
    if len(words) > 1:
        cids = []
        for word in words[1:]:   # one or more channels: `disable chess #a #b`
            m = re.fullmatch(r"<#(\d+)>|(\d{15,25})", word)
            if not m:
                return await reply_temp(message, "❌ Name the channels like #general #games, or leave them out for this channel. Nothing was changed.")
            cid = int(m.group(1) or m.group(2))
            if bot_client is not None and bot_client.get_channel(cid) is None:
                return await reply_temp(message, f"❌ I can't see {word}. Nothing was changed.")
            if not owner and channel_guild_id(cid) != gid:
                return await reply_temp(message, f"❌ {word} isn't a channel in this server. Nothing was changed.")
            if cid not in cids:
                cids.append(cid)
    await reply_temp(message, game_switch(command, game, cids, owner))


async def handle_owner(message: discord.Message, command: str, rest: str) -> None:
    cid = message.channel.id
    tokens = rest.split()
    # Every reply stays in the channel.
    say = lambda text, seconds=None: reply_temp(message, text)  # noqa: E731

    if command == "oc" or command == "owner":
        args = tokens[1:] if (command == "owner" and tokens[:1] == ["commands"]) else tokens
        if command == "owner" and tokens[:1] != ["commands"] and tokens:
            return await say(f"❌ Did you mean `{PREFIX}owner commands`?")
        return await send_owner_help(message, args, say)

    if command in ("coown", "uncoown"):
        reply = coown_command(message.author.id, rest, add=command == "coown")
        return await message.channel.send(embed=cos_reply_embed(command, reply), allowed_mentions=NO_PINGS)

    if command == "bans":
        lines = []
        for uid in sorted(blocklist.blacklisted):
            lines.append(f"{emo('pocho_blacklist', '🚫')} <@{uid}> `{uid}`: blacklisted")
        for uid, left in sorted(blocklist.active_bans().items()):
            lines.append(f"{emo('pocho_ban', '⏳')} <@{uid}> `{uid}`: {format_duration(left)} left")
        if not lines:
            return await say("Nobody is banned or blacklisted.")
        return await send_info(message, short_list(lines), "Bans and blacklist")

    if command == "games":
        lines = []
        for s in {id(x): x for x in sessions.values()}.values():
            state = f"{len(s.game.players)} playing" if s.game else f"lobby, {len(s.players)} joined"
            lines.append(f"`{s.channel_id}` {s.where or 'unknown'}: {state}")
        for g in chess_unique():
            lines.append(f"`{g.channel_id}` chess: {who(g.white)} vs {who(g.black)}, move {g.board.fullmove_number}")
        for g in fr_unique():
            lines.append(f"`{g.channel_id}` 4row: {who(g.red)} vs {who(g.yellow)}, move {len(g.moves) + 1}")
        for m_ in mine_games.values():
            lines.append(f"`{m_.channel_id}` minesweeper: <@{m_.uid}>")
        if not lines:
            return await say("No games or lobbies are running.")
        return await send_info(message, short_list(lines) + f"\n\nEnd any of these with `{PREFIX}end <channel id>`.", "Games and lobbies")

    if command == "as":
        target = parse_user(tokens[0]) if tokens else None
        if target is None or len(tokens) < 2:
            return await say(f"❌ Use `{PREFIX}as @user play red 5` (any normal command).")
        inner = " ".join(tokens[1:])
        parsed = match_command(f"{PREFIX}{inner}", getattr(message.guild, "id", None))
        word = parsed[0] if parsed else ""
        if word in OWNER_COMMANDS or word in EMOJI_COMMANDS:
            return await say("❌ Run owner commands as yourself, not through another player.")
        proxy = ProxyMessage(message, target, f"{PREFIX}{inner}")
        if not await handle_prefix(proxy):
            await say(f"❌ `{inner}` isn't a command. Try `{PREFIX}commands`.")
        return

    if command in ("addwin", "addloss", "resetstats"):
        target = parse_user(tokens[0]) if tokens else None
        if target is None:
            return await say(f"❌ Say who: `{PREFIX}{command} @user" + ("" if command == "resetstats" else " 3") + "`.")
        gid = getattr(message.guild, "id", 0)
        if command == "resetstats":
            history.reset(gid, target)
            return await say(f"✅ Reset <@{target}>'s stats in this server.")
        try:
            amount = int(tokens[1]) if len(tokens) > 1 else 1
        except ValueError:
            return await say("❌ The amount has to be a whole number, like `3` or `-1`.")
        if not -1000 <= amount <= 1000 or amount == 0:
            return await say("❌ Use an amount between -1000 and 1000 (not 0).")
        if command == "addwin":
            history.adjust(gid, target, wins=amount)
        else:
            history.adjust(gid, target, losses=amount)
        st = history.stats(gid, target)
        one, many = ("win", "wins") if command == "addwin" else ("loss", "losses")
        verb = "Added" if amount > 0 else "Removed"
        return await say(
            f"✅ {verb} {abs(amount)} {one if abs(amount) == 1 else many} "
            f"{'to' if amount > 0 else 'from'} <@{target}>. Now: {st['wins']} wins in {st['games']} games."
        )

    if command == "servers":
        return await send_info(message, server_servers_text(), "Servers")
    if command == "server":
        guild = message.guild
        if tokens:
            m = re.fullmatch(r"\d{15,25}", tokens[0])
            guild = bot_client.get_guild(int(tokens[0])) if (m and bot_client is not None) else None
            if guild is None:
                return await say(f"❌ I'm not in a server with that ID. `{PREFIX}servers` lists the ones I'm in.")
        elif guild is None:
            return await say(f"❌ Give a server ID: `{PREFIX}server 123456789012345678`.")
        return await send_info(message, server_info_text(guild), "Server")

    if command == "debug":
        return await send_info(message, debug_text())

    if command == "noprefix":
        word = rest.strip().lower()
        if word not in ("", "on", "off"):
            return await say(f"❌ Use `{PREFIX}noprefix on` or `{PREFIX}noprefix off`.")
        if word:
            flags.set("noprefix", word == "on")
        state = "ON" if flags.get("noprefix") else "off"
        extra = (
            " Your messages that start with a command word (like `draw`, `play red 5`, `bans`) now "
            "run with no prefix. Turn it off with `noprefix off`."
        ) if flags.get("noprefix") else ""
        return await say(f"No-prefix mode is {state}.{extra}")

    if command == "addelo":
        target = parse_user(tokens[0]) if tokens else None
        try:
            amount = int(tokens[1]) if len(tokens) > 1 else None
        except ValueError:
            amount = None
        if target is None or not amount:
            return await say(f"❌ Use `{PREFIX}addelo @user 500` (a negative number removes {RATING_NAME}).")
        old = ratings.elo(target)
        new = ratings.add_elo(target, amount)
        return await say(
            f"✅ <@{target}>: {old} → {new} {RATING_NAME}, now **{ratings.rank_name(target)}**."
        )

    if command == "setelo":
        target = parse_user(tokens[0]) if tokens else None
        if target is None or len(tokens) < 2 or not tokens[1].isdigit():
            return await say(f"❌ Use `{PREFIX}setelo @user 1500`.")
        ratings.set_elo(target, int(tokens[1]))
        return await say(f"✅ <@{target}> is now {ratings.rank_name(target)}, {ratings.elo(target)} {RATING_NAME}.")

    if command in ("restart", "update"):
        return await handle_restart(message, command, tokens, say)

    if command == "backup":
        try:
            names = await asyncio.to_thread(backup.backup_sync, True)
        except BackupError as err:
            return await say(f"❌ {err}")
        return await say(f"✅ Backed up: {', '.join(names) if names else 'nothing to back up yet'}.")

    if command in ("addemoji", "emojis", "delemoji"):
        return await handle_emoji(message, command, tokens, say)

    if command == "skip":
        s = running_game_in(cid)
        if s is None:
            return await say("No game is running in this channel.")
        stuck = s.game.current
        if await act(s, PrefixContext(message), lambda g: g.draw(g.current)):
            await say(f"Made <@{stuck}> draw and pass.")
        return

    if command in ("ban", "unban", "blacklist", "kick", "remove", "give", "take", "make", "unmake"):
        target = parse_user(tokens[0]) if tokens else None
        if target is None:
            return await say(f"❌ Say who: a mention or a user ID. `{PREFIX}owner` lists the commands.")
        if target == OWNER_ID and command in ("ban", "blacklist", "kick"):
            return await say("❌ That's you.")

        if command in ("give", "take", "make", "unmake"):
            role = tokens[1].lower().rstrip("s") if len(tokens) > 1 else ""
            valid = {"give": "emoji", "take": "emoji", "make": "tester", "unmake": "tester"}[command]
            if role != valid:
                example = {"give": "emojis", "take": "emojis", "make": "tester", "unmake": "tester"}[command]
                return await say(f"❌ Use `{PREFIX}{command} @user {example}`.")
            name = "emojis" if valid == "emoji" else "tester"
            if command in ("give", "make"):
                new = roles.add(name, target)
                what = "can now add emojis" if name == "emojis" else "is now a **[TESTER]**"
                return await say(f"✅ <@{target}> {what}." if new else f"<@{target}> already has that.")
            gone = roles.remove(name, target)
            what = "can't add emojis anymore" if name == "emojis" else "is no longer a tester"
            return await say(f"✅ <@{target}> {what}." if gone else f"<@{target}> doesn't have that.")

        if command == "unban":
            ok = blocklist.unban(target)
            return await say(f"✅ <@{target}> can play again." if ok else f"<@{target}> has no temporary ban.")

        if command == "remove":
            # p remove <user> f blacklist   (also "from", and "ban" for temporary bans)
            words = [w.lower() for w in tokens[1:]]
            if len(words) != 2 or words[0] not in ("f", "from") or words[1] not in ("blacklist", "ban"):
                return await say(f"❌ Use `{PREFIX}remove @user f blacklist`.")
            if words[1] == "blacklist":
                ok = blocklist.unblacklist(target)
                return await say(
                    f"✅ <@{target}> is off the blacklist." if ok else f"<@{target}> isn't blacklisted."
                )
            ok = blocklist.unban(target)
            return await say(f"✅ <@{target}> can play again." if ok else f"<@{target}> has no temporary ban.")

        if command == "kick":
            s = sessions.get(cid)
            if s is None or not await remove_from_session(s, target, excused=True):
                return await say("That player isn't in a game or lobby here.")
            return await say(f"✅ Removed <@{target}>.")

        if command == "blacklist":
            new = blocklist.blacklist(target)
            blocklist.unban(target)
            removed = await remove_everywhere(target)
            note = f" (also removed from {removed} game{'s' if removed != 1 else ''})" if removed else ""
            return await say(
                (f"{emo('pocho_blacklist', '🚫')} <@{target}> is blacklisted{note}." if new else f"<@{target}> was already blacklisted{note}.")
            )

        # ban
        try:
            seconds = parse_duration("".join(tokens[1:]))
        except ValueError as err:
            return await say(f"❌ {err} Example: `{PREFIX}ban @user 60m`")
        blocklist.ban(target, seconds)
        removed = await remove_everywhere(target)
        note = f" (also removed from {removed} game{'s' if removed != 1 else ''})" if removed else ""
        await say(f"{emo('pocho_ban', '⏳')} <@{target}> is banned for {format_duration(seconds)}{note}.")


def change_prefix(guild_id: int, can_manage: bool, arg: str) -> str:
    """`P prefix` shows it, `P prefix !` changes it (Manage Server needed), `P prefix reset` undoes it."""
    current = prefixes.get(guild_id)
    mention = bot_client.user.mention if bot_client is not None and getattr(bot_client, "user", None) else "@Pocho"
    word = arg.strip()
    if not word:
        return (
            f"The prefix in this server is `{current}`, like `{spaced(current)}draw`. "
            f"Someone with Manage Server can change it with `{PREFIX}prefix <new>` "
            f"(or `{PREFIX}prefix reset`). {mention} works as a prefix too, even if you forget this one."
        )
    if not can_manage:
        return "❌ You need the Manage Server permission to change the prefix."
    if word.lower() == "reset":
        prefixes.reset(guild_id)
        _current_prefix.set(prefixes.get(guild_id))
        return f"✅ The prefix is back to `{DEFAULT_PREFIX}`. Try `{PREFIX}rules`."
    error, new = check_prefix(word)
    if error:
        return f"❌ {error}"
    prefixes.set(guild_id, new)
    _current_prefix.set(prefixes.get(guild_id))
    return f"✅ The prefix is now `{new}`. Try `{PREFIX}rules`. (`{PREFIX}prefix reset` goes back to `{DEFAULT_PREFIX}`.)"


# Commands that take extra words. In the owner's no-prefix mode every other command must be sent
# alone, so a normal sentence that happens to start with "end" or "draw" isn't taken as a command.
NOPREFIX_WITH_ARGS = {
    "play", "stats", "rank", "call", "prefix", "history", "lb", "leaderboard", "ban", "unban", "blacklist", "remove",
    "kick", "give", "take", "make", "unmake", "as", "addwin", "addloss", "resetstats", "setelo",
    "addelo", "addemoji", "delemoji", "owner", "oc", "noprefix", "skip", "end", "restart", "mines", "ms", "reveal", "flag", "chess", "4row", "fourrow", "move", "winemoji", "nuke",
    "disable", "enable", "timed", "server", "equip", "unequip", "share", "unshare", "access", "coown", "uncoown", "owned", "purge",
}


COSMETIC_ARG_COMMANDS = {"equip", "unequip", "share", "unshare", "access", "coown", "uncoown", "purge"}


def looks_like_cosmetic_args(rest: str) -> bool:
    """Only mentions, a game, 'all' and cosmetic names: so ordinary chat isn't taken as a command."""
    words = rest.split()
    if not words or len(words) > 14:
        return False
    named = False
    for w in words:
        if USER_TOKEN.fullmatch(w):
            continue
        if w.lower() in cos.GAME_ALIASES or w.lower() in ("all", "everything"):
            named = True
            continue
        if cos.find_item(w) is None:
            return False
        named = True
    return named


def match_noprefix(message) -> Optional[tuple[str, str]]:
    """The owner's no-prefix mode: "draw", "play red 5", "ban @user 10m" work as commands."""
    if message.author.id != OWNER_ID or not flags.get("noprefix"):
        return None
    parts = message.content.strip().split(None, 1)
    if not parts:
        return None
    command = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if command not in PREFIX_COMMANDS | OWNER_COMMANDS | EMOJI_COMMANDS:
        return None
    if rest and command not in NOPREFIX_WITH_ARGS and command not in EMOJI_COMMANDS:
        return None
    if command == "end" and rest and not rest.isdigit():  # "end of the day" is just chat
        return None
    if command == "restart" and rest and rest.lower() != "force":
        return None  # "restart soon" is just chat
    if rest and command in ("stats", "rank") and not USER_TOKEN.fullmatch(rest.split()[0]):
        return None  # "stats are cool" is just chat
    if rest and command in ("lb", "leaderboard"):
        words = rest.lower().split()
        ok = words in (["ranked"], ["rank"], ["r"], ["chess"], ["4row"], ["fourrow"]) or (
            words[0] in ("mines", "ms") and len(words) <= 2 and (len(words) == 1 or words[1] in ("easy", "medium", "hard", "wins"))
        )
        if not ok:
            return None
    if rest and command == "history":
        return None
    if command in ("mines", "ms") and rest and rest.lower().split()[0] not in (
        "easy", "medium", "hard", "quit", "top", "best", "settings", "comp", "race", "vs"
    ):
        return None
    if command in ("reveal", "flag") and not (rest and ms.looks_like_cells(rest)):
        return None
    if command == "move" and not (rest and cg.looks_like_move(rest)):
        return None
    if command == "owned" and rest and not all(USER_TOKEN.fullmatch(w) for w in rest.split()):
        return None   # "owned that game" is just chat
    if command in COSMETIC_ARG_COMMANDS and rest and not looks_like_cosmetic_args(rest):
        return None   # "share the news" is just chat
    if command == "nuke" and not (rest and nk.find_country(rest)):
        return None   # "nuke it" is just chat
    if command == "server" and rest and not re.fullmatch(r"\d{15,25}", rest):
        return None   # "server is down" is just chat
    if command == "timed" and not (rest and rest.lower().split()[0] == "chess" and len(rest.split()) <= 3):
        return None
    if command in ("disable", "enable") and not (rest and rest.lower().split()[0] in GAME_ALIASES and len(rest.split()) <= 11):
        return None
    if command in ("4row", "fourrow") and rest and not (
        (USER_TOKEN.fullmatch(rest.split()[0]) and len(rest.split()) <= 2)
        or rest.lower() in ("resign", "board", "show", "top", "lb")
        or (rest.lower().split()[0] in ("bot", "ai") and len(rest.split()) <= 2)
        or rest in ("1", "2", "3", "4", "5", "6", "7")
    ):
        return None
    if command == "chess" and rest and not (
        (USER_TOKEN.fullmatch(rest.split()[0]) or rest.lower().split()[0] in ("timed", "settings")) and len(rest.split()) <= 5
        or rest.lower() in ("resign", "draw", "accept", "decline", "board", "show", "top", "lb")
        or (rest.lower().split()[0] in ("bot", "ai") and len(rest.split()) <= 2)
    ):
        return None
    return command, rest


async def handle_prefix(message: discord.Message) -> bool:
    """Run a prefix command if the message is one. Returns True if it was handled."""
    gid = getattr(message.guild, "id", None)
    use_prefix_of(gid)
    parsed = match_command(message, gid) or match_noprefix(message)
    if parsed is None:
        return False
    command, rest = parsed
    uid = message.author.id
    if command in EMOJI_COMMANDS and uid != OWNER_ID and not roles.has("emojis", uid):
        await reply_temp(message, "❌ You don't have permission to add emojis.")
        return True
    if command in OWNER_COMMANDS:
        if uid != OWNER_ID:
            await reply_temp(message, "hahahahaha loser")
            return True
    elif command not in PREFIX_COMMANDS and command not in EMOJI_COMMANDS:
        return False

    if command not in EMOJI_COMMANDS | {"delemoji"}:  # emoji commands delete it themselves
        try:  # keep the channel tidy (needs Manage Messages; fine if it fails)
            await message.delete()
        except discord.HTTPException:
            pass

    cid = message.channel.id

    blocked = None if (getattr(message, "owner_proxy", False) is True) else block_message(uid)
    if blocked:
        await reply_temp(message, blocked)
    elif command in ("disable", "enable", "disabled"):
        await handle_game_switch(message, command, rest)
    elif command in OWNER_COMMANDS or command in EMOJI_COMMANDS:
        await handle_owner(message, command, rest)
    elif command == "commands":
        await send_info(message, commands_text(uid))
    elif command in ("stats", "leaderboard", "lb", "history"):
        gid = getattr(message.guild, "id", 0)
        if command == "stats":
            target = parse_user(rest.split()[0]) if rest.split() else uid
            if not target:
                return await reply_temp(message, "❌ Say who: a mention or a user ID, or leave it empty for yourself.") or True
            text = stats_text(gid, target)
        elif command == "history":
            text = history_text(gid)
        elif rest.lower() in ("ranked", "rank", "r"):
            text = ranked_leaderboard_text()
        elif rest.lower().split()[:1] == ["chess"]:
            text = chess_board_text()
        elif rest.lower().split()[:1] in (["4row"], ["fourrow"]):
            text = fr_board_text()
        elif rest.lower().split()[:1] in (["mines"], ["ms"]):
            level = (rest.lower().split()[1:] or ["easy"])[0]
            if level == "wins":
                text = mines_wins_text()
            else:
                text = mines_best_text(level) if level in ms.LEVELS else "❌ Pick a level (`easy`, `medium`, `hard`) or `wins`."
        else:
            text = leaderboard_text(gid)
        await send_info(message, text)
    elif command == "leave":
        error = await leave_channel_game(cid, uid)
        await reply_temp(message, error or "You left the game.")
    elif command == "rematch":
        error = await start_rematch(message.channel, uid)
        if error:
            await reply_temp(message, error)
    elif command in ("rules", "help"):
        await send_embed(message, rules_embed())
    elif command == "start":
        error, what = await start_or_open(message.channel, uid)
        if error:
            await reply_temp(message, error)
        elif what == "lobby":
            await reply_temp(
                message,
                f"Lobby opened! Others type `{PREFIX}join`. When 2 to {MAX_PLAYERS} are in, "
                f"the host types `{PREFIX}start` again.",
            )
    elif command in ("mines", "ms"):
        error = await mines_command(message.channel, uid, rest)
        if error:
            await reply_temp(message, error)
    elif command == "timed":
        words = rest.split()
        if not words or words[0].lower() != "chess":
            await reply_temp(message, f"❌ Try `{PREFIX}timed chess @user`, or `{PREFIX}timed chess settings`.")
        else:
            tail = words[1:]
            if tail[:1] == ["settings"]:
                error = await chess_command(message.channel, uid, "timed settings")
            elif tail and USER_TOKEN.fullmatch(tail[0]) is None:
                error = f"❌ Try `{PREFIX}timed chess @user`, or `{PREFIX}timed chess settings`."
            else:
                error = await chess_command(message.channel, uid, " ".join(tail[:1] + ["timed"] + tail[1:]))
            if error:
                await reply_temp(message, error)
    elif command == "nuke":
        await nuke_command(message, uid, rest)
    elif command == "winemoji":
        await winemoji_async(message, uid, rest)
    elif command in ("inv", "inventory"):
        await message.channel.send(embed=cos_inventory_embed(uid))
    elif command == "owned":
        await message.channel.send(embed=cos_reply_embed("owned", owned_command(uid, rest)), allowed_mentions=NO_PINGS)
    elif command in ("equip", "unequip", "share", "unshare", "access", "purge"):
        if command == "equip":
            reply = equip_command(uid, rest)
        elif command == "unequip":
            reply = unequip_command(uid, rest)
        elif command in ("share", "unshare"):
            reply = share_command(uid, rest, grant=command == "share")
        elif command == "purge":
            reply = purge_command(uid, rest)
        else:
            reply = access_command(uid, rest)
        await message.channel.send(embed=cos_reply_embed(command, reply), allowed_mentions=NO_PINGS)
    elif command in ("whatsnew", "changelog"):
        await message.channel.send(embeds=whatsnew_embeds(whatsnew.ENTRIES[:1]))
    elif command == "chess":
        error = await chess_command(message.channel, uid, rest)
        if error:
            await reply_temp(message, error)
    elif command in ("4row", "fourrow"):
        error = await fr_command(message.channel, uid, rest)
        if error:
            await reply_temp(message, error)
    elif command == "move":
        error = await chess_play(message.channel, uid, rest)
        if error:
            await reply_temp(message, error)
    elif command in ("reveal", "flag"):
        error = await mines_play(message.channel, uid, command, rest)
        if error:
            await reply_temp(message, error)
    elif command == "ranked":
        error = await open_ranked(message.channel, uid)
        await reply_temp(
            message,
            error or (
                f"Ranked lobby opened! Others type `{PREFIX}join`. When 2 to {RANKED_MAX_PLAYERS} "
                f"are in, the host types `{PREFIX}start` again."
            ),
        )
    elif command == "queue":
        await send_public(message, join_queue(message.channel, uid, getattr(message.author, "display_name", str(uid))))
    elif command == "unqueue":
        await reply_temp(message, leave_queue(uid))
    elif command == "rank":
        target = parse_user(rest.split()[0]) if rest.split() else uid
        if target:
            await send_info(message, rank_text(target))
        else:
            await reply_temp(message, "❌ Say who: a mention or a user ID, or leave it empty for yourself.")
    elif command == "rlb":
        await send_info(message, ranked_leaderboard_text())
    elif command == "prefix":
        can = (
            uid == OWNER_ID or getattr(message, "owner_proxy", False) is True
            or getattr(getattr(message.author, "guild_permissions", None), "manage_guild", False) is True
        )
        await reply_temp(message, change_prefix(getattr(message.guild, "id", 0), can, rest))
    elif command == "pocho":
        if not await call_pocho(cid, uid):
            await reply_temp(message, "You don't need to call Pocho right now.")
    elif command == "call":
        error = await set_call_rule_command(cid, uid, rest)
        await reply_temp(message, error[0] if error[0] else error[1])
    elif command == "join":
        error = await join_lobby(cid, uid)
        s = sessions.get(cid)
        await reply_temp(
            message,
            error or f"You joined the lobby ({len(s.players)}/{MAX_PLAYERS}).",
        )
    elif command == "end":
        target = int(rest) if (uid == OWNER_ID and rest.isdigit()) else cid
        s = sessions.get(target)
        if s is None and uid == OWNER_ID and (other := end_other_games(target)):
            await reply_temp(message, f"✅ Ended {other} in <#{target}>. It didn't count in anyone's stats.")
        elif s is None:
            await reply_temp(message, "There's no Pocho lobby or game there." if target != cid else "There's no Pocho lobby or game here.")
        elif s.cross and uid != OWNER_ID and not (getattr(message, "owner_proxy", False) is True):
            await reply_temp(message, f"A cross-server match can't be ended from one server. Leave it with `{PREFIX}leave`.")
        elif (
            uid not in (s.host, OWNER_ID)
            and not (getattr(message, "owner_proxy", False) is True)
            and not message.channel.permissions_for(message.author).manage_messages
        ):
            await reply_temp(message, "Only the host or a moderator can end it.")
        else:
            await end_session(s)
    else:
        s = running_game_in(cid)
        if s is None:
            await reply_temp(message, "No game is running in this channel. Start one with `/pocho start`.")
        elif command == "hand":
            await prefix_hand(message, s)
        elif command == "draw":
            await act(s, PrefixContext(message), lambda g: g.draw(uid))
        else:  # play
            try:
                card, color = parse_card(rest)
                if card.color is None and color is None:
                    raise GameError("Wild cards need a color, like `P play wild green` or `.play wild green`.")
            except GameError as err:
                await reply_temp(message, f"❌ {err}")
            else:
                await act(s, PrefixContext(message), lambda g: g.play(uid, card, color))
    return True


async def prefix_hand(message: discord.Message, s: Session) -> None:
    g = s.game
    uid = message.author.id
    if uid not in g.hands:
        return await reply_temp(message, "❌ You're not in this game.")
    try:
        await message.author.send(hand_text(g, uid))
    except discord.HTTPException:
        return await reply_temp(
            message,
            "❌ I couldn't DM you. Open your DMs from this server, or use the **My hand** "
            "button or `/pocho hand`.",
        )
    await reply_temp(message, "📬 I sent your hand to your DMs.")


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

def main() -> None:
    global prefix_enabled
    if not TOKEN:
        raise SystemExit("Set the DISCORD_TOKEN environment variable first.")
    try:
        prefix_enabled = True
        make_client(message_content=True).run(TOKEN)
    except discord.PrivilegedIntentsRequired:
        print(
            "Message Content Intent is switched off, so prefix commands are disabled. "
            "Slash commands still work. To enable them, switch on Message Content Intent "
            "in the Developer Portal (Bot tab, Privileged Gateway Intents) and restart."
        )
        prefix_enabled = False
        make_client(message_content=False).run(TOKEN)


if __name__ == "__main__":
    main()
