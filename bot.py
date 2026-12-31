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
  TICTACTOE_FILE / TICTACTOE_STATS_FILE / BATTLESHIP_FILE / BATTLESHIP_STATS_FILE (optional) Tic-Tac-Toe and Battleship games in progress / stats
  TICTACTOE_IDLE_MINUTES / BATTLESHIP_IDLE_MINUTES (optional) minutes a player may take per move before forfeiting (default 30 / 60)
  FOURROW_IDLE_MINUTES (optional) minutes a player may take per move in 4 in a Row before forfeiting (default 30)
  CHESS_IDLE_MINUTES (optional) minutes a player may take per move in untimed chess before forfeiting (default 30)
  GAMELOG_FILE   (optional) finished games kept for history and replays (default game_log.json)
  SUPPORT_GUILD_ID (optional) The support server's ID. Custom roles (`P role`) only work there; empty turns them off
  MAFIA_STATS_FILE (optional) Mafia results (default mafia_stats.json)
  COINS_FILE     (optional) Everyone's coins (default coins.json)
  PROFILES_FILE  (optional) How each player's profile looks (default profiles.json)
  PRICES_FILE    (optional) Prices changed with `P shop price` (default prices.json)
  PANEL_FILE     (optional) What the owner changed in `P panel` (default panel.json)
  PROFILE_DIR    (optional) Folder for uploaded profile pictures (default profile_pictures)
  MAFIA_ROOMS_FILE (optional) Each server's Mafia channel and who is muted there (default mafia_rooms.json)
  MAFIA_NIGHT_SECONDS, MAFIA_DAY_SECONDS, MAFIA_VOTE_SECONDS (optional) Mafia timers (default 45, 120, 45)
  ROLETAGS_FILE (optional) Role-based tags and who chose which (default role_tags.json)
  CUSTOMROLES_FILE (optional) Who owns, co-owns and wears the custom roles (default custom_roles.json)
  PERIODSTATS_FILE (optional) daily and weekly win counts for the boards (default period_stats.json)
  PUZZLE_FILE    (optional) who solved the daily puzzles, and streaks (default puzzle_stats.json)
  ERRORS_FILE    (optional) where the saved error log for `P debug` goes (default errors.json)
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
import roletags as rtg
import chess_ai as ca
import fourrow as fr
import winemojis as wl
import nuke as nk
import errorlog as errlog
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
COINS_PATH = os.environ.get("COINS_FILE", "coins.json")
PANEL_PATH = os.environ.get("PANEL_FILE", "panel.json")
PRICES_PATH = os.environ.get("PRICES_FILE", "prices.json")
PROFILES_PATH = os.environ.get("PROFILES_FILE", "profiles.json")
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


def _include(name: str) -> None:
    """Run one part of the bot that lives in its own file (bot_<name>.py) inside this module's namespace,
    so the part and bot.py share every name, exactly as if the code were written here."""
    path = os.path.join(APP_DIR, name + ".py")
    with open(path, encoding="utf-8") as f:
        code = compile(f.read(), path, "exec")
    exec(code, globals())
updater = Updater(
    os.environ.get("UPDATE_REPO", "opaquxe1-ux/Pocho"), os.environ.get("UPDATE_TOKEN"),
    os.environ.get("UPDATE_BRANCH", "main"), APP_DIR,
)
backup = Backup(
    os.environ.get("BACKUP_REPO"), os.environ.get("BACKUP_TOKEN"),
    [BLOCKLIST_PATH, ROLES_PATH, HISTORY_PATH, RATINGS_PATH, PREFIXES_PATH, FLAGS_PATH, MINES_PATH, MINES_SETTINGS_PATH, CHESS_PATH, CHESS_STATS_PATH, CHESS_SETTINGS_PATH, WINEMOJI_PATH, COSMETICS_PATH, FOURROW_PATH, FOURROW_STATS_PATH, WINEMOJI_LIB_PATH, os.environ.get("GAMELOG_FILE", "game_log.json"), os.environ.get("PERIODSTATS_FILE", "period_stats.json"), os.environ.get("PUZZLE_FILE", "puzzle_stats.json"), os.environ.get("CUSTOMROLES_FILE", "custom_roles.json"), os.environ.get("ROLETAGS_FILE", "role_tags.json"), os.environ.get("MAFIA_STATS_FILE", "mafia_stats.json"), os.environ.get("MAFIA_ROOMS_FILE", "mafia_rooms.json"), PROFILES_PATH, PRICES_PATH, PANEL_PATH, COINS_PATH,
     os.environ.get("TICTACTOE_FILE", "tictactoe_games.json"), os.environ.get("TICTACTOE_STATS_FILE", "tictactoe_stats.json"),
     os.environ.get("BATTLESHIP_FILE", "battleship_games.json"), os.environ.get("BATTLESHIP_STATS_FILE", "battleship_stats.json")],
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
    """[DEVELOPER] or [TESTER] label for replies to that person ('' for everyone else)."""
    if uid == OWNER_ID:
        if flags.get("tag_owner"):
            return f"{emo('pocho_owner', '👑')} **[OWNER]**"
        return f"{emo('pocho_developer', '💻')} **[DEVELOPER]**"
    if tag_suppressed(uid):
        return ""
    shown = shown_role_tag(uid)
    if shown:
        tag = role_tags.tags[shown]
        return f"{emo(rtg.slot_for(shown), '🏷️')} **[{tag['label']}]**"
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
        await note_member_roles(interaction.user, interaction.guild_id)
        msg = block_message(interaction.user.id)
        if msg:
            await interaction.response.send_message(msg, ephemeral=True)
            return False
        return True


class PochoTree(app_commands.CommandTree):
    """Same guard for slash commands."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        use_prefix_of(interaction.guild_id)
        await note_member_roles(interaction.user, interaction.guild_id)
        msg = block_message(interaction.user.id)
        if msg:
            await interaction.response.send_message(msg, ephemeral=True)
            return False
        return True

    async def on_error(self, interaction, error) -> None:
        if isinstance(error, app_commands.CheckFailure):
            return
        cmd = getattr(interaction, "command", None)
        name = getattr(cmd, "qualified_name", None)
        note_error(f"/{name}" if isinstance(name, str) else "slash command", getattr(error, "original", error), event_context([interaction]))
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
        self.solo_bot: Optional[int] = None  # solo mode: the bot's own seat (no stats, no rematch, no ranked)
        self.bot_task: Optional[asyncio.Task] = None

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
ERRORS_PATH = os.environ.get("ERRORS_FILE", "errors.json")
errorlog = errlog.ErrorLog(ERRORS_PATH)   # saved, so it survives restarts


def note_error(where: str, err: Optional[BaseException], ctx: str = "") -> None:
    """Remember that something failed, for the owner's `P debug`: the kind, a cleaned-up message (secrets
    blanked out), where in the code it happened and how often. `ctx` is where it came from, like a server id."""
    try:
        errorlog.record(where, err, ctx)
    except Exception as problem:   # the log must never cause an error of its own
        print("Couldn't log an error:", type(problem).__name__)


def event_context(args) -> str:
    """'server 123 channel 456' for an error that came from a message or button press."""
    for a in args:
        guild = getattr(getattr(a, "guild", None), "id", None) or getattr(a, "guild_id", None)
        channel = getattr(getattr(a, "channel", None), "id", None) or getattr(a, "channel_id", None)
        if isinstance(guild, int) or isinstance(channel, int):
            return " ".join(x for x in (f"server {guild}" if isinstance(guild, int) else "", f"channel {channel}" if isinstance(channel, int) else "") if x)
    return ""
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
    if s.solo_bot is not None and s.game.current == s.solo_bot:
        return  # the bot moves by itself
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
    if actor in g.hands and actor != s.solo_bot and len(g.hands[actor]) == 1 and actor not in s.call_pending:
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
        if not s.cross and s.solo_bot is None:  # cross-server and bot games have no rematch
            last_games[s.channel_id] = list(g.players)
            last_call_rule[s.channel_id] = s.call_rule
            last_ranked[s.channel_id] = s.ranked
        cancel_calls(s)
        await cancel_donation(s)
        if s.ranked:
            apply_ranked_result(s)
        if s.solo_bot is None:  # games against the bot don't count
            history.record(s.guild_id, s.channel_id, s.start_players or g.players, g.winner, s.started_at,
                           ranked=s.ranked)
            record_pocho_win(s.start_players or g.players, g.winner)
        coins_safely("pocho", coin_pocho, s)
    else:
        start_clock(s)  # sets the deadline shown on the table
    new_slots = []
    for index, (old_message, old_view) in enumerate(slots):
        if done:
            new_view = None if (s.cross or s.solo_bot is not None) else RematchView(s.channel_id)
        else:
            new_view = TableView(s)
        kwargs = {"embed": table_embed(s), "file": table_file(g)}
        if new_view is not None:
            kwargs["view"] = new_view
        # a real message mention, so the player gets a notification (in their own server)
        if not done and g.current != s.solo_bot and (not s.home or s.home.get(g.current) == old_message.channel.id):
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
    else:
        schedule_bot_turn(s)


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
            await maf_unmute_leftovers()
            loop_tasks["matchmaker"] = asyncio.create_task(matchmaker_loop())
            loop_tasks["chess"] = asyncio.create_task(chess_loop())
            loop_tasks["4row"] = asyncio.create_task(fr_loop())
            for key_, kit_ in MINI_KITS.items():
                loop_tasks[key_] = asyncio.create_task(kit_.loop())
            if backup.enabled:
                loop_tasks["backup"] = asyncio.create_task(backup_loop())
            else:
                print("Backups are off (set BACKUP_REPO and BACKUP_TOKEN to turn them on).")
        await self.change_presence(
            status=discord.Status.online, activity=discord.Game(name=STATUS_TEXT)
        )

    async def on_error(self, event_method: str, *args, **kwargs):
        note_error(event_method, sys.exc_info()[1], event_context(args))
        await super().on_error(event_method, *args, **kwargs)

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if message.guild is None:
            return await maf_dm_message(message)
        if await maf_hush(message):   # before the check for text, so pictures and stickers are caught too
            return
        if not message.content:
            return
        await coin_chat(message)
        if POCHO_WORD.fullmatch(message.content.strip()) and not block_message(message.author.id):
            if await call_pocho(message.channel.id, message.author.id):
                return
        if await chess_bare(message):
            return
        if await fr_bare(message):
            return
        for kit_ in MINI_KITS.values():
            if await kit_.bare(message):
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
            names += await asyncio.to_thread(backup_profile_pictures)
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


def market_embed() -> discord.Embed:
    """P market: the cosmetics market isn't open yet."""
    return discord.Embed(title="🛒 Market", description="**Coming soon!** A market for cosmetics is on its way. Keep an eye on "
                         f"`{PREFIX}whatsnew` to see when it opens.", color=discord.Color.gold())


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
    for extra in EXTRA_SLASH:   # defined in bot_slash.py
        client.tree.add_command(extra)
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


GAME_ALIASES = {"pocho": "pocho", "chess": "chess", "4row": "4row", "fourrow": "4row", "four": "4row", "connect4": "4row", "c4": "4row", "ttt": "ttt", "tictactoe": "ttt", "tic": "ttt", "tictac": "ttt", "bs": "bs", "battleship": "bs", "ships": "bs", "minesweeper": "mines", "mines": "mines", "mine": "mines", "ms": "mines", "mafia": "mafia"}
GAME_LABELS = {"pocho": "Pocho", "chess": "Chess", "mines": "Minesweeper", "4row": "4 in a Row", "ttt": "Tic-Tac-Toe", "bs": "Battleship", "mafia": "Mafia"}


def is_disabled(game: str, cid: int) -> bool:
    return flags.get(f"off:{game}:{cid}") or panel_off_text(game) is not None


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
    for kit in MINI_KITS.values():
        if kit.end_in_channel(cid):
            ended.append(kit.label)
    if cid in mafia_tables:
        maf_stop_later(mafia_tables[cid], "The bot owner ended this game. It doesn't count in anyone's stats.")
        ended.append("Mafia")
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
    for key, kit in MINI_KITS.items():
        if kit.running_in(cid):
            return key
    if cid in mafia_tables:
        return "mafia"
    sweep_mines()
    if any(g.channel_id == cid for g in mine_games.values()):
        return "mines"
    return None


def channel_block(cid: int, game: str) -> Optional[str]:
    """An error text when `game` can't start in this channel (turned off, or another game is running)."""
    if panel_off_text(game):
        return panel_off_text(game)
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
        if s.game is not None and s.game.winner is None and s.solo_bot is None:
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
    return count + await maf_remove_everywhere(uid)


@pocho.command(
    name="start",
    description="Open a lobby, or (as the host) start the game once 2 to 8 players have joined",
)
@app_commands.describe(bot="Play a solo game against the bot instead")
async def start_cmd(interaction: discord.Interaction, bot: bool = False):
    await interaction.response.defer(ephemeral=True)
    if bot:
        error = await start_solo(interaction.channel, interaction.user.id)
        return await interaction.followup.send(error or "Game started against the bot!", ephemeral=True)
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
    for kit in MINI_KITS.values():
        kit_lines = kit.stats_lines(uid)
        if kit_lines:
            lines.append(f"\n{kit.emoji} **{kit.label}**")
            lines.extend(kit_lines)
    maf = mafia_stats.get(uid)
    if maf["games"]:
        lines.append(f"\n🔪 **Mafia**\n{maf['wins']} won, {maf['games'] - maf['wins']} lost")
        sides = [f"{maf[k][1]} of {maf[k][0]} as {k}" for k in ("town", "mafia", "jester") if maf[k][0]]
        lines.append("Won " + ", ".join(sides))
    solved, streak = puzzle_stats.data["players"].get(str(int(uid)), {}).get("solved", 0), puzzle_stats.streak(uid)
    if solved:
        lines.append(f"\n🧩 **Puzzles**\n{solved} solved" + (f", {streak}-day streak" if streak else ""))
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


_include("bot_mines")

_include("bot_fun")


_include("bot_cosmetics")


_include("bot_chess")


_include("bot_fourrow")
_include("bot_minigames")
_include("bot_history")
_include("bot_profile")
_include("bot_puzzle")
_include("bot_pochobot")
_include("bot_roles")
_include("bot_mafia")
_include("bot_coins")
_include("bot_shop")
_include("bot_panel")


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
    app_commands.Choice(name="my game history", value="history"), app_commands.Choice(name="replay my last game", value="replay"),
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
    app_commands.Choice(name="my game history", value="history"), app_commands.Choice(name="replay my last game", value="replay"),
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


GAME_CHOICES = [app_commands.Choice(name=n, value=v) for n, v in (("Pocho", "pocho"), ("Chess", "chess"), ("Minesweeper", "mines"), ("4 in a Row", "4row"), ("Tic-Tac-Toe", "ttt"), ("Battleship", "bs"), ("Mafia", "mafia"))]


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
    "queue", "unqueue", "mines", "ms", "reveal", "flag", "chess", "4row", "fourrow", "move", "whatsnew", "changelog", "timed", "disable", "enable", "disabled", "winemoji", "nuke", "ttt", "tictactoe", "bs", "battleship",
    "inv", "inventory", "equip", "unequip", "share", "unshare", "access", "owned", "purge", "market", "profile", "puzzle", "role", "roles", "tag", "mafia", "coins", "coin", "bal", "balance", "pay", "shop", "buy",
}
OWNER_COMMANDS = {
    "owner", "oc", "ban", "unban", "blacklist", "remove", "bans", "games", "skip", "kick",
    "delemoji", "give", "take", "make", "unmake", "backup", "coown", "uncoown",
    "addwin", "addloss", "resetstats", "as", "setelo", "addelo", "debug", "noprefix", "restart", "update", "rollback", "panel",
    "server", "servers", "tagrole",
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
    The owner gets a laptop and a [DEVELOPER] tag. `seconds` is ignored and only kept so old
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
    """'Requested by [DEVELOPER] Name' (plain text, no emoji for the owner: footers can't show custom emojis)."""
    uid = getattr(user, "id", 0)
    if uid == OWNER_ID:
        tag = "[OWNER] " if flags.get("tag_owner") else "[DEVELOPER] "
    elif tag_suppressed(uid):
        tag = ""
    elif shown_role_tag(uid):
        tag = f"[{role_tags.tags[shown_role_tag(uid)]['label']}] "
    else:
        tag = "🧪 [TESTER] " if roles.has("tester", uid) else ""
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


MYID = re.compile(r"(?<!\S)myid(?!\S)", re.IGNORECASE)


def fill_myid(command: str, rest: str, uid: int) -> str:
    """`myid` works anywhere a command takes @user or a user ID, and means the person writing."""
    first = rest.split()[0].lower() if rest.split() else ""
    if command == "as" or (command == "role" and first in ("name", "rename")):
        return rest             # `P as @user stats myid` means them; a role may be named anything
    return MYID.sub(f"<@{uid}>", rest, count=1 if command == "role" and first == "create" else 0)


def parse_user(text: str) -> Optional[int]:
    """'<@123>', '<@!123>' or '123456789012345678' -> the user id."""
    m = USER_TOKEN.fullmatch(text.strip())
    return int(m.group(1) or m.group(2)) if m else None


COMMAND_PAGES = [
    ("pocho", "Pocho", ("pocho", "uno", "cards", "card")),
    ("ms", "Minesweeper", ("ms", "mines", "minesweeper")),
    ("chess", "Chess", ("chess",)),
    ("4row", "4 in a Row", ("4row", "fourrow", "4", "c4")),
    ("ttt", "Tic-Tac-Toe", ("ttt", "tictactoe", "tic", "tictac")),
    ("bs", "Battleship", ("bs", "battleship", "ships")),
    ("mafia", "Mafia", ("mafia", "maf", "werewolf")),
    ("profile", "Profile", ("profile", "profiles")),
    ("shop", "P shop", ("shop", "buy", "store")),
    ("coins", "P coins", ("coins", "coin", "money", "balance")),
    ("other", "Settings & more", ("other", "settings", "more", "setting", "misc")),
]


def command_page_key(word: str) -> Optional[str]:
    word = word.lower().strip()
    for key, _label, names in COMMAND_PAGES:
        if word == key or word in names:
            return key
    return None


def commands_page(uid: int, key: str = "pocho") -> str:
    """One page of the `P commands` help."""
    P = PREFIX
    if key == "pocho":
        return (
            f"**Commands** (start them with `{P.bare}`, like `{P}draw`)\n"
            f"`{P}start`: open a lobby in this channel. Once 2 to {MAX_PLAYERS} players have "
            f"joined, the host types it again to begin\n"
            f"`{P}start bot`: play a solo game against the bot (it doesn't count in stats)\n"
            f"`{P}join`: join the lobby\n"
            f"`{P}hand`: your cards, sent to your DMs\n"
            f"`{P}play red 5`: play a card (`{P}play blue skip`, `{P}play red +2`, "
            f"`{P}play wild green`)\n"
            f"`{P}draw`: draw a card (ends your turn)\n"
            f"`{P}leave`: leave the lobby or game\n"
            f"Down to one card? Just type `pocho` (or `{P}pocho`) within {POCHO_SECONDS} seconds, or draw 2. "
            f"The host turns this on or off in the lobby with the button or `{P}call on` / `{P}call off`.\n"
            f"`{P}stats` (or `{P}stats @user`): casual and ranked stats, shown separately\n"
            f"`{P}leaderboard` (`{P}lb`): casual top players here; `{P}lb ranked` for the ranked board. `{P}lb weekly` / `{P}lb daily`: this week's or today's top winners across all games\n"
            f"`{P}history`: recent games\n"
            f"`{P}ranked`: open a ranked lobby (fixed rules, {RATING_NAME} and ranks)\n"
            f"`{P}queue`: search for a ranked match against players from any server (`{P}unqueue` cancels)\n"
            f"`{P}rank` (or `{P}rank @user`), `{P}rlb` (same as `{P}lb ranked`): your rank, and the global ranked leaderboard\n"
            f"`{P}rematch`: after a game, open a lobby with the same players\n"
            f"`{P}end`: end the game (host or moderator)\n"
            f"`{P}rules`: show the rules\n"
            "Slash commands: `/pocho start`, `/pocho join`, `/pocho play`, `/pocho draw`, `/pocho hand`, "
            "`/pocho leave`, `/pocho pocho`, `/pocho call`, `/pocho rematch`, `/pocho ranked`, `/pocho queue`, `/pocho unqueue`, `/pocho rank`, `/pocho rankedlb`, `/pocho stats`, `/pocho leaderboard`, `/pocho history`, `/pocho rules`, `/pocho end`.\n"
            f"Other games and settings: `{P}commands ms`, `chess`, `4row`, `ttt`, `bs`, `mafia`, `profile`, `coins`, `shop`, `more` (or use the menu below)"
        )
    if key == "ms":
        return (
            "**Minesweeper**\n"
            f"`{P}ms` (or `{P}mines`): start an easy board. `{P}ms medium` and `{P}ms hard` are bigger\n"
            "Then type a tile like `b4` to open it, or `f b4` to flag it. You can send several: `b4 c5 d6`\n"
            "Chording: type an opened number whose mines are flagged to open the rest around it. Chord flagging: `f` on an opened number flags its certain mines\n"
            f"`{P}ms settings`: turn chording and chord flagging on or off\n"
            f"`{P}reveal b4` and `{P}flag b4`: the same as typing tiles\n"
            f"`{P}ms quit`: give up and see the mines\n"
            f"`{P}ms comp @user [easy|medium|hard]`: race a friend on your own boards; first to clear wins, a mine loses (no user = open race)\n"
            f"`{P}lb mines`: fastest times (`{P}lb mines hard` for another level), `{P}lb mines wins`: most wins\n"
            f"`{P}disable minesweeper`, `{P}enable minesweeper`: server admins turn it off or on\n"
            "`/pocho mines`: the slash version"
        )
    if key == "chess":
        return (
            "**Chess**\n"
            f"`{P}chess @user`: challenge someone (or `{P}chess` for an open game anyone can accept)\n"
            "Then type your move on your turn: `e4`, `Nf3`, `exd5`, `O-O`, `e8=Q` (or `e2e4`). "
            f"`{P}move e4` works too\n"
            f"`{P}timed chess @user`: timed game with your saved settings (default 15 min, +15s)\n"
            f"`{P}chess timed settings`: change your timed settings\n"
            f"`{P}chess @user timed 15 30 15`: a one-off timed game (minutes, seconds, increment; 0 means no bonus)\n"
            f"`{P}chess bot [easy|medium|hard|expert]`: play against the bot (doesn't count in stats)\n"
            f"`{P}chess resign`, `{P}chess draw` (offer or accept), `{P}chess decline`, `{P}chess board` (show it again)\n"
            f"`{P}lb chess`: most wins (`{P}lb chess weekly` or `daily` for this week or today)\n"
            f"`{P}chess history`: your last games. `{P}chess replay [number]`: watch one as a GIF\n"
            f"`{P}equip chess galaxy`: wear a board theme (see `{P}inv`)\n"
            f"`{P}winemoji think 🧠`: the bot's reaction to your typed move\n"
            f"`{P}disable chess`, `{P}enable chess`: server admins turn it off or on\n"
            "`/pocho chess`: the slash version"
        )
    if key == "4row":
        return (
            "**4 in a Row**\n"
            f"`{P}4row @user`: challenge someone (or `{P}4row` for an open game)\n"
            f"`{P}4row bot [easy|medium|hard|expert]`: play the bot\n"
            "On your turn press a column button or type 1 to 7\n"
            f"`{P}4row resign`: give up\n"
            f"`{P}4row board`: show the board again\n"
            f"`{P}lb 4row`: most wins (`{P}lb 4row weekly` or `daily`)\n"
            f"`{P}4row history`, `{P}4row replay [number]`: your last games, and a GIF replay\n"
            f"`{P}disable 4row`, `{P}enable 4row`: server admins turn it off or on\n"
            "`/pocho fourrow`: the slash version"
        )
    if key == "ttt":
        return (
            "**Tic-Tac-Toe**\n"
            f"`{P}ttt @user`: challenge someone (or `{P}ttt` for an open game anyone can accept)\n"
            f"`{P}ttt bot [easy|medium|hard]`: play the bot (hard never loses)\n"
            "On your turn press a cell, or type its number from 1 to 9 (left to right, top to bottom)\n"
            f"`{P}ttt resign`: give up. `{P}ttt board`: show the game again\n"
            f"`{P}lb ttt`: most wins (`{P}lb ttt weekly` or `daily`)\n"
            f"`{P}ttt history`, `{P}ttt replay [number]`: your last games, and a GIF replay\n"
            f"`{P}disable ttt`, `{P}enable ttt`: server admins turn it off or on\n"
            "`/tictactoe`: the slash version"
        )
    if key == "bs":
        return (
            "**Battleship**\n"
            f"`{P}bs @user`: challenge someone (or `{P}bs` for an open game anyone can accept)\n"
            f"`{P}bs bot [easy|medium|hard]`: play the bot\n"
            "Your five ships are placed at random. Press **My fleet** to see them privately, and **Reshuffle** until the first shot\n"
            "On your turn type a spot like `B4` (A1 to J10), or press **Fire**. Sink all five of their ships to win\n"
            f"`{P}bs resign`: give up. `{P}bs board`: show the game again\n"
            f"`{P}lb bs`: most wins (`{P}lb bs weekly` or `daily`)\n"
            f"`{P}bs history`, `{P}bs replay [number]`: your last games, and a GIF replay\n"
            f"`{P}disable bs`, `{P}enable bs`: server admins turn it off or on\n"
            "`/battleship`: the slash version"
        )
    if key == "shop":
        return (f"**P shop**\n`{P}shop`: buy backgrounds, icons and titles for your profile with P coins. You see each one on your own profile before you pay\n"
                f"`{P}shop backgrounds`, `{P}shop icons`, `{P}shop titles`: open one part of it\n"
                f"`{P}shop profiles`: get a custom profile, for your own pictures\n"
                f"`{P}shop prices`: every price in one list\n"
                f"`{P}shop ghost` (or `{P}buy ghost`): go straight to one thing\n"
                f"`{P}profile background ocean`, `{P}profile icon ghost`, `{P}profile title night owl`: use something you own. `{P}profile edit` has menus for them too\n"
                f"`{P}inv profiles`: everything you own for your profile\n"
                + (f"`{P}shop give @user ghost`, `{P}shop take @user ghost`: hand something out for free, or take it away (bot owner only)\n"
                   f"`{P}shop price ghost 900`: change a price. Also for `profile`, `edit` and `gif` (bot owner only)\n" if uid == OWNER_ID else "")
                + f"`/shop`: the slash version\n\n`{P}coins help` tells you how to earn P coins. `{P}profile prices` shows what custom profiles cost.")
    if key == "coins":
        return (f"**P coins**\n`{P}coins` (or `{P}coins @user`): how many you have, and what you earned today\n"
                f"`{P}pay @user 100`: send someone P coins, up to {cn.DAILY_PAY:,} a day. It asks first from {cn.PAY_ASK}\n"
                f"`{P}coins top`: the richest players\n`{P}coins help`: how to earn them\n"
                + (f"`{P}coins add @user 500`, `{P}coins take @user 500`: give or take P coins (bot owner only)\n" if uid == OWNER_ID else "")
                + "`/coins`, `/pay`: the slash versions\n\n" + coins_help_text().replace("**How to earn P coins**", "**💰 How to earn them**"))
    if key == "profile":
        parts = ", ".join(f"`{p}`" for p in profilecard.PARTS)
        text = (
            "**Profile**\n"
            f"`{P}profile` (or `{P}profile @user`): a picture with your results, badges and rank\n"
            f"`{P}profile edit`: a menu to change everything, with a live picture\n"
            "\n**🖼️ Pictures**\n"
            f"`{P}profile background` with a picture or GIF attached: your own background\n"
            f"`{P}profile background midnight`, `{P}profile background meadow`, `{P}profile background neon`: the built-in ones\n"
            f"`{P}profile background mine`: back to the one you uploaded\n"
            f"`{P}profile background ocean`, `{P}profile icon ghost`: use one you bought in `{P}shop`\n"
            f"`{P}profile title night owl`: a title you bought. `{P}profile title default`: back to the one you earned\n"
            f"`{P}profile icon` with a picture or GIF attached: your own icon in the middle. GIFs play their first {profilecard.TICK * profilecard.MAX_FRAMES // 1000} seconds\n"
            f"`{P}profile icon avatar`: back to your Discord picture\n"
            "\n**🎨 Colours and style**\n"
            f"`{P}profile color outline #ff8800`: change one colour. Parts: {parts}. Names like `red` work, and `default` undoes it\n"
            f"`{P}profile opacity 40`: how solid the panels are, from 0 to 100\n"
            f"`{P}profile box on`, `{P}profile box off`: your name and title in a box or not\n"
            f"`{P}profile reset`: put the profile you're using back to normal\n"
            "\n**🗂️ Several profiles**\n"
            f"`{P}profile new My name`: make a custom profile, up to {profilestore.MAX_CUSTOM}. They're all kept\n"
            f"`{P}profile list`: see them and switch with a menu. `{P}profile use My name` switches too, and `{P}profile use normal` goes back\n"
            f"`{P}inv profiles`: your profiles and everything you bought for them\n"
            f"`{P}profile rename New name`: rename the one you're using. `{P}profile delete My name`: remove one\n"
            f"`{P}profile prices`: what custom profiles cost" + ("" if profile_charging() else " (free right now)") + "\n"
        )
        if uid == OWNER_ID:
            text += f"`{P}profile prices on`, `{P}profile prices off`: charge P coins for custom profiles or not (bot owner only)\n"
        if uid == OWNER_ID or roles.has("profiles", uid):
            text += (
                "\n**🧹 For profile moderators**\n"
                f"`{P}profile clear @user`: remove their uploaded pictures\n"
                f"`{P}profile block @user`, `{P}profile unblock @user`: stop or allow their uploads\n"
            )
        return text + "\n**🏅 Badges**\n" + "\n".join(f"• {about}" for about, _c, _d in profilecard.BADGES.values()) + "\n`/profile`: the slash version"
    if key == "mafia":
        return (
            "**Mafia**\n"
            f"`{P}mafia`: open a lobby ({mfa.MIN_PLAYERS} to {mfa.MAX_PLAYERS} players). Press **Join**, then the host presses **Start game**\n"
            f"`{P}mafia join`, `{P}mafia leave`: join the lobby, or leave the lobby or game (leaving a game counts as a loss)\n"
            f"`{P}mafia start`: the host starts the game. `{P}mafia end`: the host or a moderator ends it\n"
            "Press **My role & night action** to see your role and act at night. Only you can see it\n"
            "From 7 players the mafia can also press **Message team** there. The mafia talk anonymously, in the channel or by DM, and nobody else sees it\n"
            f"`{P}mafia rules`: how to play, every role and the timers\n"
            f"`{P}mafia stats` (or `{P}mafia stats @user`): wins as town, mafia and jester\n"
            f"`{P}mafia history` (or `{P}mafia history @user`): the last games\n"
            f"`{P}mafia top`: most wins (`{P}mafia top weekly` or `daily`)\n"
            f"`{P}mafia channel #channel`: server admins pick the only channel Mafia is played in. People who die are muted there until the game ends (`{P}mafia channel off` turns it off)\n"
            f"`{P}disable mafia`, `{P}enable mafia`: server admins turn it off or on\n"
            "`/mafia`: the slash version"
        )
    text = (
        "**Settings & more**\n"
        "\n**🏆 Fun**\n"
        f"`{P}winemoji 🦊`: the emoji your boards fill with after a win (`{P}winemoji ms|chess|4row 🦊` for one game, `random` resets)\n"
        f"`{P}winemoji list`, `{P}winemoji <name>`: community victory emojis. `{P}winemoji submit <custom emoji> name`: suggest one (the owner approves it)\n"
        f"`{P}nuke <country>`: send a joke cartoon blast GIF at a country\n"
        "\n**🎨 Cosmetics**\n"
        f"`{P}inv`: your cosmetics, with a page for your profiles (`{P}inv profiles`). `{P}equip chess galaxy` / `{P}unequip chess`: wear or remove one. `{P}owned`: what you own. Owners and co-owners also have `{P}share`, `{P}unshare`, `{P}purge`, `{P}access`\n"
        "\n**🧩 Daily puzzle**\n"
        f"`{P}puzzle`: today's chess puzzle (mate in 2). Answer with the button so nobody sees it. `{P}puzzle top`: today's solvers and the all-time board\n"
        "\n**🎭 Custom roles (support server only, `x` is the role's shortcut)**\n"
        f"`{P}role @user x`: give the role, or take it off if they already wear it\n"
        f"`{P}role coown @user x`, `{P}role uncoown @user x`: add or remove a co-owner (they can give, remove, rename and recolour the role)\n"
        f"`{P}role name x New Name`, `{P}role color x #ff8800`: change its name or colour (owner and co-owners)\n"
        f"`{P}role transfer @user x`: hand over ownership (they press Accept)\n"
        f"`{P}role purge x`: take the role off everyone. `{P}role delete x`: delete the role (both ask first, owner only)\n"
        f"`{P}role create @owner x Role Name #ff8800`: make a role (bot owner only)\n"
        f"`{P}roles`: the roles you own or co-own. `{P}roles @user`: someone else's (bot owner only)\n"
        f"`{P}server roles`: every role in the server with its position, `(H)` if hoisted\n"
        "\n**🏷️ Tags**\n"
        f"`{P}tag`: see the tags your support server roles give you\n"
        f"`{P}tag <name>`: show one of them. `{P}tag none` hides your tag, `{P}tag auto` goes back to your highest role's\n"
        "\n**👤 Yourself**\n"
        f"Write `myid` instead of @user in any command to mean yourself, like `{P}role myid x`\n"
        "\n**⚙️ Server settings**\n"
        f"`{P}ms settings`: chording and chord flagging. `{P}chess timed settings`: your timed chess settings\n"
        f"`{P}disable pocho|chess|minesweeper|4row|ttt|bs|mafia [#channel ...]`, `{P}enable ...`: server admins turn a game off or on. `{P}disabled` lists what's off\n"
        f"`{P}prefix`: see or change the command prefix\n"
        "\n**ℹ️ Info**\n"
        f"`{P}whatsnew`: what changed in the latest update\n"
        f"`{P}market`: the cosmetics market (coming soon)\n"
        f"`{P}commands [pocho|ms|chess|4row|ttt|bs|mafia|profile|coins|shop|more]`: this help\n"
        "Slash versions: `/cosmetics` (inventory, equip, unequip, owned), `/winemoji` (set, show, list, submit), `/tictactoe`, `/battleship`, `/mafia`, `/top` (daily or weekly boards), `/profile`, `/coins`, `/pay`, `/shop`, `/puzzle`, `/nuke`, `/commands`, `/whatsnew`"
    )
    if uid == OWNER_ID or roles.has("emojis", uid):
        text += (
            f"\nYou can add emojis: `{P}addemoji name` with an image attached, "
            f"and `{P}emojis` lists them."
        )
    return text


def commands_text(uid: int) -> str:
    """Every page of the help in one text (the pages are what people normally see)."""
    return "\n\n".join(commands_page(uid, key) for key, _l, _n in COMMAND_PAGES)


class CommandsView(GuardedView):
    """The menu under `P commands`: pick a page. The person who asked changes the message; anyone else gets the page privately."""

    PAGES = COMMAND_PAGES

    def page_text(self, uid: int, key: str) -> str:
        return commands_page(uid, key)

    def __init__(self, owner_id: int, key: str):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.message = None
        select = discord.ui.Select(
            placeholder="Pick a page",
            options=[discord.SelectOption(label=label, value=k, default=(k == key)) for k, label, _n in self.PAGES],
        )
        select.callback = self.pick
        self.add_item(select)

    async def pick(self, interaction: discord.Interaction):
        key = interaction.data["values"][0]
        text = self.page_text(interaction.user.id, key)
        embeds = info_embeds(text, None, footer_for(interaction.user))
        if interaction.user.id == self.owner_id:
            self.children[0].options = [
                discord.SelectOption(label=label, value=k, default=(k == key)) for k, label, _n in self.PAGES
            ]
            await interaction.response.edit_message(embed=embeds[0], view=self)
        else:
            await interaction.response.send_message(embed=embeds[0], ephemeral=True)

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


async def send_commands(message: discord.Message, uid: int, rest: str = "") -> None:
    """`P commands [page]`: one page of the help, with a menu to switch pages."""
    word = rest.split()[0] if rest.split() else "pocho"
    key = command_page_key(word)
    if key is None:
        names = ", ".join(f"`{k}`" for k, _l, _n in COMMAND_PAGES)
        return await send_info(message, f"❌ I don't have that page. Pages: {names}", "Commands")
    embeds = info_embeds(commands_page(uid, key), None, footer_for(message.author))
    view = CommandsView(uid, key)
    try:
        view.message = await message.channel.send(embed=embeds[0], view=view)
    except discord.HTTPException:
        pass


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
    f"`{PREFIX}addemoji name`: attach an image (or paste a custom emoji) to add it to the bot. `pocho_coin` is the P coin emoji\n"
    f"`{PREFIX}emojis`: list the bot's emojis, `{PREFIX}delemoji name` removes one\n"
    f"`{PREFIX}give @user emojis`: let them add emojis (`{PREFIX}take @user emojis` removes it)\n"
    f"`{PREFIX}give @user profiles`, `{PREFIX}take @user profiles`: let someone remove bad profile pictures\n"
    f"`{PREFIX}profile clear @user`: remove their uploaded pictures. `{PREFIX}profile block @user` also stops new ones, `{PREFIX}profile unblock @user` undoes that\n"
    f"`{PREFIX}make @user tester`: give them the TESTER badge (`{PREFIX}unmake @user tester` removes it)\n"
    f"`{PREFIX}as @user play red 5`: run any normal command as that player (their hand is sent to you)\n"
    f"`{PREFIX}addwin @user 3`, `{PREFIX}addloss @user 2`: add wins or losses (negative numbers remove them)\n"
    f"`{PREFIX}resetstats @user`: wipe their stats in this server\n"
    f"`{PREFIX}noprefix on|off`: use every command without the prefix (just you)\n"
    f"`{PREFIX}tagrole add @role key [support] Label`: give a role a tag (add `support` to show it only in the support server). `{PREFIX}tagrole remove key`, `{PREFIX}tagrole list`. Emoji slot: `pocho_tag_<key>`\n"
    f"`{PREFIX}mafia test [players] [role] [reveal]`: a practice Mafia game alone against fake players, like `{PREFIX}mafia test 10 jester`. Doesn't count in stats\n"
    f"`{PREFIX}profile prices on`, `{PREFIX}profile prices off`: charge P coins for custom profiles or not\n"
    f"`{PREFIX}coins add @user 500`, `{PREFIX}coins take @user 500`: give someone P coins out of nowhere, or take them away\n"
    f"`{PREFIX}shop give @user ghost`, `{PREFIX}shop take @user ghost`: hand out something from the shop for free, or take it away\n"
    f"`{PREFIX}shop price ghost 900`: change a price. `{PREFIX}shop price profile 3000` (a new custom profile), `edit` (changing one later) and `gif` work too, and `default` instead of a number goes back. `{PREFIX}shop prices` lists them all\n"
    f"`{PREFIX}shop add title 500 Big Boss`: sell something new. For `background` and `icon`, attach a picture. `{PREFIX}shop remove ghost` stops selling something, `{PREFIX}shop restore ghost` brings it back\n"
    f"`{PREFIX}coins @user`: how many P coins they have, and what they earned today. `{PREFIX}coins top` lists the richest\n"
    f"`{PREFIX}coins pay @user 500`: send your own P coins (or `{PREFIX}pay`). You have no daily limit\n"
    f"`{PREFIX}mafia testchat @user`: test only the secret mafia chat, you and one other person\n"
    f"`{PREFIX}tag owner|developer`: switch your tag between 👑 [OWNER] and 💻 [DEVELOPER] (custom emojis: `pocho_owner`, `pocho_developer`, `pocho_tester`)\n"
    f"`{PREFIX}restart`: restart the bot (add `force` to restart while games are running)\n"
    f"`{PREFIX}update`: download the latest code from GitHub, then restart\n"
    f"`{PREFIX}rollback`: an update broke something? This puts the code from before it back, then restarts\n"
    f"`{PREFIX}panel`: a menu to switch games off everywhere, and change coins, Mafia times, prices and more\n"
    f"`{PREFIX}disable pocho|chess|minesweeper|4row|ttt|bs|mafia [#channel #channel...]`: turn a game off in this channel or the channels you name (server admins can do this in their own server too)\n"
    f"`{PREFIX}enable pocho|chess|minesweeper|4row|ttt|bs|mafia [#channel #channel...]`: turn it back on. `{PREFIX}disabled` lists what's off\n"
    f"`{PREFIX}servers`: every server the bot is in, with its ID\n"
    f"`{PREFIX}server [id]`: one server's setup: prefix, turned-off games, games running, and the bot's permissions (this server if no ID)\n"
    f"`{PREFIX}debug`: bot health: ping, uptime, servers, games, queue, backups and the saved error log (with messages and where in the code). `{PREFIX}debug clear` empties it\n"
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


OWNER_PAGES = [
    ("mod", "Bans & stats", ("mod", "bans", "ban", "stats")),
    ("games", "Games & ranked", ("games", "game", "ranked", "elo")),
    ("emoji", "Emojis & badges", ("emoji", "emojis", "badges", "roles")),
    ("cos", "Cosmetics", ("cos", "cosmetics", "skins")),
    ("coins", "P coins & profiles", ("coins", "coin", "profile", "profiles", "money", "shop")),
    ("bot", "Bot & servers", ("bot", "servers", "server", "restart")),
]
OWNER_PAGE_OF = {
    "ban": "mod", "unban": "mod", "blacklist": "mod", "remove": "mod", "bans": "mod", "resetstats": "mod", "addwin": "mod", "addloss": "mod",
    "games": "games", "end": "games", "skip": "games", "kick": "games", "as": "games", "addelo": "games", "setelo": "games",
    "addemoji": "emoji", "emojis": "emoji", "give": "emoji", "make": "emoji",
    "coown": "cos", "share": "cos", "owned": "cos", "purge": "cos", "shop": "coins", "coins": "coins", "profile": "coins",
}


def owner_page_key(word: str) -> Optional[str]:
    word = word.lower().strip()
    for key, _label, names in OWNER_PAGES:
        if word == key or word in names:
            return key
    return None


def owner_help_page(key: str = "mod") -> str:
    """One page of the owner help (the lines of OWNER_HELP, grouped by command)."""
    lines = OWNER_HELP.split("\n")
    label = next((l for k, l, _n in OWNER_PAGES if k == key), "")
    prefix = str(PREFIX)
    picked = []
    for line in lines[1:]:
        if not line.startswith("`"):
            continue
        word = line[1:].removeprefix(prefix).split()[0].strip("`:,") if line[1:].startswith(prefix) else ""
        if OWNER_PAGE_OF.get(word, "bot") == key:
            picked.append(line)
    pages = ", ".join(f"`{k}`" for k, _l, _n in OWNER_PAGES)
    body = "\n".join(picked) if picked else "Nothing here."
    return (f"**Owner commands: {label}**\n{body}\nYou can use a mention or a plain user ID everywhere. "
            f"Other pages: use the menu, `{PREFIX}oc <page>` ({pages}) or `{PREFIX}oc all` for everything.")


class OwnerHelpView(CommandsView):
    PAGES = OWNER_PAGES

    def page_text(self, uid: int, key: str) -> str:
        return owner_help_page(key)


async def send_owner_help(message, args, say) -> None:
    """P oc [page]: DM the owner the list. P oc v [page]: post it here. P oc dm @user: DM it to them. P oc all: everything."""
    words = [a.lower() for a in args]
    page = "mod"
    show_all = False
    for w in list(words):
        if w == "all":
            show_all = True
            words.remove(w)
        elif owner_page_key(w) is not None and w not in ("v", "dm"):
            page = owner_page_key(w)
            words.remove(w)
    args = [a for a in args if a.lower() in words]
    mode = args[0].lower() if args else "me"
    embeds = info_embeds(OWNER_HELP) if show_all else info_embeds(owner_help_page(page))
    if mode in ("v", "visible", "here", "show"):
        for e in embeds:
            try:
                view = None if show_all else OwnerHelpView(message.author.id, page)
                sent = await message.channel.send(embed=e, view=view) if view else await message.channel.send(embed=e)
                if view:
                    view.message = sent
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
            if show_all:
                await user.send(embed=e)
            else:
                view = OwnerHelpView(target, page)
                view.message = await user.send(embed=e, view=view)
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
    for kit_ in MINI_KITS.values():
        for g_ in kit_.unique():
            if channel_guild_id(g_.channel_id) == gid:
                running.append(f"{kit_.label} in <#{g_.channel_id}>: {who(g_.first)} vs {who(g_.second)}")
                channels.append(g_.channel_id)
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
        *[kit.debug_line() for kit in MINI_KITS.values()],
        f"Minesweeper: {len(mine_games)} running   Background loops: "
        + (", ".join(f"{n} {'running' if not t.done() else 'STOPPED'}" for n, t in sorted(loop_tasks.items())) or "none yet"),
        f"Typed commands (Message Content Intent): {'on' if prefix_enabled else 'OFF, slash only'}",
        f"Backups: {'on' if backup.enabled else 'off'}",
        f"Banned or blacklisted: {len(blocklist.blacklisted) + len(blocklist.active_bans())}",
        f"Python {sys.version.split()[0]}   discord.py {discord.__version__}",
    ]
    if errorlog.entries:
        shown = errorlog.entries[-6:]
        lines.append(f"Recent errors (newest last, {len(shown)} of {len(errorlog.entries)}; `{PREFIX}debug clear` empties the list):")
        for e in shown:
            head = f"• <t:{int(e['t'])}:R> **{e['where']}**: {e['kind']}" + (f" ×{e['n']}" if e.get("n", 1) > 1 else "")
            lines.append(head)
            detail = " · ".join(x for x in (f"`{e['msg']}`" if e.get("msg") else "", f"in `{e['loc']}`" if e.get("loc") else "", e.get("ctx", "")) if x)
            if detail:
                lines.append(f"  {detail}")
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
    live.update({id(x): x for x in mafia_tables.values() if x.game is not None})
    if command in ("update", "rollback"):
        back = command == "rollback"
        try:
            names = await asyncio.to_thread(updater.rollback_sync if back else updater.update_sync)
        except UpdateError as err:
            return await say(f"❌ {err}")
        except Exception as err:
            note_error(command, err)
            return await say(f"❌ That failed ({type(err).__name__}). Nothing was changed.")
        if not names:
            return await say("✅ Already up to date. Nothing to install.")
        if live and not force:
            return await say(
                f"✅ {'Put back' if back else 'Installed'} {', '.join(names)}, but {len(live)} game(s) are running. "
                f"Send `{PREFIX}restart force` when you want it to go live."
            )
        notes = ", ".join(names)
        if "requirements.txt" in names:
            notes += " (requirements.txt changed: a new library needs a real deploy on the host)"
        await say(f"✅ Put back {notes}. Restarting... Don't run `{PREFIX}update` until the problem is fixed on GitHub, or it comes right back." if back else f"✅ Installed {notes}. Restarting...")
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
    """`P disable|enable pocho|chess|minesweeper|4row|ttt|bs|mafia [#channel ...]` for server admins (and the owner), `P disabled` for all."""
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
        return await reply_temp(message, f"❌ Say which game: `{PREFIX}{command} pocho`, `chess`, `minesweeper`, `4row`, `ttt` or `bs` (add #channels to pick other channels).")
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
        for kit_ in MINI_KITS.values():
            for g in kit_.unique():
                lines.append(f"`{g.channel_id}` {kit_.label.lower()}: {who(g.first)} vs {who(g.second)}, move {len(g.moves) + 1}")
        for t_ in mafia_tables.values():
            lines.append(f"`{t_.channel_id}` mafia: " + (f"{len(t_.game.alive)} of {len(t_.players)} alive" if t_.game else f"lobby, {len(t_.players)} joined"))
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
        if rest.strip().lower() == "clear":
            return await say(f"🧹 Cleared {errorlog.clear()} logged errors.")
        return await send_info(message, debug_text())

    if command == "tagrole":
        return await tagrole_command(message, tokens)

    if command == "tag":
        word = rest.strip().lower()
        if word in ("dev", "developer"):
            flags.set("tag_owner", False)
        elif word == "owner":
            flags.set("tag_owner", True)
        elif word:
            return await message.channel.send(embed=tag_embed(f"❌ Use `{PREFIX}tag owner` or `{PREFIX}tag developer`.", "bad"))
        shown = (f"{emo('pocho_owner', '👑')} [OWNER]" if flags.get("tag_owner")
                 else f"{emo('pocho_developer', '💻')} [DEVELOPER]")
        return await message.channel.send(embed=tag_embed(
            f"Your tag is {shown}. Switch it with `{PREFIX}tag owner` or `{PREFIX}tag developer`.\n"
            f"Custom emojis, added with `{PREFIX}addemoji`: `pocho_owner` (owner tag), `pocho_developer` (developer tag), "
            f"`pocho_tester` (tester tag). `{PREFIX}delemoji name` removes one so you can add a new image."), allowed_mentions=NO_PINGS)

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

    if command == "panel":
        return await panel_prefix(message, rest)

    if command in ("restart", "update", "rollback"):
        return await handle_restart(message, command, tokens, say)

    if command == "backup":
        try:
            names = await asyncio.to_thread(backup.backup_sync, True)
            names += await asyncio.to_thread(backup_profile_pictures)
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
            if command in ("give", "take") and role == "profile":
                changed = roles.add("profiles", target) if command == "give" else roles.remove("profiles", target)
                if command == "give":
                    return await say(f"✅ <@{target}> can now remove people's profile pictures (`{PREFIX}profile clear @user`, `block`, `unblock`)." if changed else f"<@{target}> already has that.")
                return await say(f"✅ <@{target}> can't moderate profiles anymore." if changed else f"<@{target}> doesn't have that.")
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
    "play", "panel", "inv", "inventory", "stats", "rank", "call", "prefix", "history", "lb", "leaderboard", "ban", "unban", "blacklist", "remove",
    "kick", "give", "take", "make", "unmake", "as", "addwin", "addloss", "resetstats", "setelo",
    "addelo", "addemoji", "delemoji", "owner", "oc", "noprefix", "tag", "tagrole", "debug", "skip", "end", "restart", "mines", "ms", "reveal", "flag", "chess", "4row", "fourrow", "move", "winemoji", "nuke", "ttt", "tictactoe", "bs", "battleship",
    "disable", "enable", "timed", "server", "commands", "equip", "unequip", "share", "unshare", "access", "coown", "uncoown", "owned", "purge", "start", "profile", "puzzle", "role", "roles", "mafia", "coins", "coin", "bal", "balance", "pay", "shop", "buy",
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
    rest = fill_myid(command, parts[1].strip(), message.author.id) if len(parts) > 1 else ""
    if command not in PREFIX_COMMANDS | OWNER_COMMANDS | EMOJI_COMMANDS:
        return None
    if rest and command not in NOPREFIX_WITH_ARGS and command not in EMOJI_COMMANDS:
        return None
    if command == "end" and rest and not rest.isdigit():  # "end of the day" is just chat
        return None
    if command == "debug" and rest and rest.lower() != "clear":
        return None  # "debug this" is just chat
    if command == "panel" and rest and rest.lower() not in PANEL_PAGES:
        return None   # "panel discussion" is just chat
    if command == "restart" and rest and rest.lower() != "force":
        return None  # "restart soon" is just chat
    if rest and command in ("stats", "rank") and not USER_TOKEN.fullmatch(rest.split()[0]):
        return None  # "stats are cool" is just chat
    if rest and command in ("lb", "leaderboard"):
        words = rest.lower().split()
        ok = words in (["ranked"], ["rank"], ["r"], ["chess"], ["4row"], ["fourrow"], ["ttt"], ["tictactoe"], ["bs"], ["battleship"], ["mafia"]) or parse_period_board(rest) is not None or (
            words[0] in ("mines", "ms") and len(words) <= 2 and (len(words) == 1 or words[1] in ("easy", "medium", "hard", "wins"))
        )
        if not ok:
            return None
    if rest and command == "history":
        return None
    if rest and command in ("inv", "inventory") and rest.lower() not in INVENTORY_WORDS:
        return None   # "inventory check please" is just chat
    if command in ("mines", "ms") and rest and rest.lower().split()[0] not in (
        "easy", "medium", "hard", "quit", "top", "best", "settings", "comp", "race", "vs"
    ):
        return None
    if command in ("reveal", "flag") and not (rest and ms.looks_like_cells(rest)):
        return None
    if command == "move" and not (rest and cg.looks_like_move(rest)):
        return None
    if command == "commands" and rest and command_page_key(rest.split()[0]) is None:
        return None   # "commands are fun" is just chat
    if command == "owned" and rest and not all(USER_TOKEN.fullmatch(w) for w in rest.split()):
        return None   # "owned that game" is just chat
    if command in COSMETIC_ARG_COMMANDS and rest and not looks_like_cosmetic_args(rest):
        return None   # "share the news" is just chat
    if command == "start" and rest and rest.lower() != "bot":
        return None   # "start the game" is just chat
    if command == "profile" and rest and not (USER_TOKEN.fullmatch(rest.split()[0]) and len(rest.split()) == 1) and not profile_words_ok(rest.lower().split(), bool(message.attachments)):
        return None   # "profile pics are nice" is just chat
    if command == "puzzle" and rest and rest.lower() not in ("top", "lb", "leaderboard", "board", "boards"):
        return None   # "puzzle me this" is just chat
    if command == "role" and not (rest and (rest.split()[0].lower() in ROLE_SUBCOMMANDS or USER_TOKEN.fullmatch(rest.split()[0]))):
        return None   # "role models are great" is just chat
    if command == "role" and rest.split()[0].lower() in ("name", "rename", "color", "colour") and not (
        len(rest.split()) > 2 and custom_roles.find_any(rest.split()[1])
    ):
        return None   # "role name ideas anyone" is just chat
    if command == "roles" and rest and not USER_TOKEN.fullmatch(rest.split()[0]):
        return None   # "roles are fun" is just chat
    if command == "tag" and rest and rest.lower() not in ("owner", "developer", "dev", "none", "auto") and rest.lower() not in role_tags.tags:
        return None   # "tag me" is just chat
    if command == "nuke" and not (rest and nk.find_country(rest)):
        return None   # "nuke it" is just chat
    if command in ("shop", "buy") and not shop_words_ok(command, rest):
        return None   # "buy me a coffee" is just chat
    if command == "pay" and rest and not (len(rest.split()) == 2 and USER_TOKEN.fullmatch(rest.split()[0]) and rest.split()[1].replace(",", "").isdigit()):
        return None   # "pay attention" is just chat
    if command in ("coins", "coin", "bal", "balance") and rest:
        w = rest.lower().split()
        if not (len(w) == 1 and (USER_TOKEN.fullmatch(w[0]) or w[0] in COIN_WORDS - {"add", "take", "pay"}) or len(w) == 3 and w[0] in ("add", "take", "pay") and USER_TOKEN.fullmatch(w[1])):
            return None   # "coins are cool" is just chat
    if command == "mafia" and rest.lower().split()[:1] == ["test"]:
        return (command, rest) if maf_test_args(rest.split()[1:]) is not None else None
    if command == "mafia" and rest and not (rest.lower().split()[0] in MAFIA_WORDS and len(rest.split()) <= 2
                                             and (len(rest.split()) == 1 or USER_TOKEN.fullmatch(rest.split()[1]) or period_word(rest.split()[1])
                                                  or (rest.lower().split()[0] == "channel" and re.fullmatch(r"<#\d+>|\d{15,25}|off", rest.lower().split()[1])))):
        return None   # "mafia is fun" is just chat
    if command == "server" and rest and rest.lower() != "roles" and not re.fullmatch(r"\d{15,25}", rest):
        return None   # "server is down" is just chat
    if command == "timed" and not (rest and rest.lower().split()[0] == "chess" and len(rest.split()) <= 3):
        return None
    if command in ("disable", "enable") and not (rest and rest.lower().split()[0] in GAME_ALIASES and len(rest.split()) <= 11):
        return None
    if command in MINI_COMMANDS and rest and not (
        (USER_TOKEN.fullmatch(rest.split()[0]) and len(rest.split()) <= 2)
        or rest.lower() in ("resign", "board", "show", "top", "lb")
        or (rest.lower().split()[0] in ("history", "replay") and len(rest.split()) <= 2)
        or (rest.lower().split()[0] in ("bot", "ai") and len(rest.split()) <= 2)
        or MINI_COMMANDS[command].parse_move(rest) is not None
    ):
        return None
    if command in ("4row", "fourrow") and rest and not (
        (USER_TOKEN.fullmatch(rest.split()[0]) and len(rest.split()) <= 2)
        or rest.lower() in ("resign", "board", "show", "top", "lb")
        or (rest.lower().split()[0] in ("history", "replay") and len(rest.split()) <= 2)
        or (rest.lower().split()[0] in ("bot", "ai") and len(rest.split()) <= 2)
        or rest in ("1", "2", "3", "4", "5", "6", "7")
    ):
        return None
    if command == "chess" and rest and not (
        (USER_TOKEN.fullmatch(rest.split()[0]) or rest.lower().split()[0] in ("timed", "settings")) and len(rest.split()) <= 5
        or rest.lower() in ("resign", "draw", "accept", "decline", "board", "show", "top", "lb")
        or (rest.lower().split()[0] in ("history", "replay") and len(rest.split()) <= 2)
        or (rest.lower().split()[0] in ("bot", "ai") and len(rest.split()) <= 2)
    ):
        return None
    return command, rest


def cant_embed(message) -> bool:
    """True when the bot surely lacks Embed Links in this channel (unknown counts as fine)."""
    me = getattr(message.guild, "me", None)
    try:
        perms = message.channel.permissions_for(me) if me is not None else None
    except Exception:
        return False
    return getattr(perms, "embed_links", None) is False


async def handle_prefix(message: discord.Message) -> bool:
    """Run a prefix command if the message is one. Returns True if it was handled."""
    gid = getattr(message.guild, "id", None)
    use_prefix_of(gid)
    await note_member_roles(message.author, gid)
    parsed = match_command(message, gid) or match_noprefix(message)
    if parsed is None:
        return False
    uid = message.author.id
    command, rest = parsed[0], fill_myid(parsed[0], parsed[1], uid)
    if command in EMOJI_COMMANDS and uid != OWNER_ID and not roles.has("emojis", uid):
        await reply_temp(message, "❌ You don't have permission to add emojis.")
        return True
    if command == "server" and rest.strip().lower() == "roles":
        blocked = None if (getattr(message, "owner_proxy", False) is True) else block_message(uid)
        if blocked:
            await reply_temp(message, blocked)
        else:
            await server_roles_prefix(message)
        return True
    if command in OWNER_COMMANDS:
        if uid != OWNER_ID:
            await reply_temp(message, "hahahahaha loser")
            return True
    elif command not in PREFIX_COMMANDS and command not in EMOJI_COMMANDS:
        return False

    if command != "profile" and cant_embed(message):
        try:            # plain text on purpose: without this permission every normal answer fails silently
            await message.channel.send("❌ I can't answer in this channel because I'm missing the **Embed Links** permission here. "
                                       "A server admin can turn it on for me in this channel's permission settings.")
        except discord.HTTPException:
            pass
        return True

    # Command messages stay in the channel (they used to be deleted).

    cid = message.channel.id

    blocked = None if (getattr(message, "owner_proxy", False) is True) else block_message(uid)
    if blocked:
        await reply_temp(message, blocked)
    elif command in ("disable", "enable", "disabled"):
        await handle_game_switch(message, command, rest)
    elif command == "tag" and uid != OWNER_ID:
        await tag_prefix(message, uid, rest)
    elif command in OWNER_COMMANDS or command in EMOJI_COMMANDS or command == "tag":
        await handle_owner(message, command, rest)
    elif command == "commands":
        await send_commands(message, uid, rest)
    elif command in ("stats", "leaderboard", "lb", "history"):
        gid = getattr(message.guild, "id", 0)
        if command == "stats":
            target = parse_user(rest.split()[0]) if rest.split() else uid
            if not target:
                return await reply_temp(message, "❌ Say who: a mention or a user ID, or leave it empty for yourself.") or True
            text = stats_text(gid, target)
        elif command == "history":
            text = history_text(gid)
        elif parse_period_board(rest) is not None:
            text = period_board_text(*parse_period_board(rest))
        elif rest.lower() in ("ranked", "rank", "r"):
            text = ranked_leaderboard_text()
        elif rest.lower().split()[:1] == ["chess"]:
            text = chess_board_text()
        elif rest.lower().split()[:1] in (["4row"], ["fourrow"]):
            text = fr_board_text()
        elif rest.lower().split()[:1] and rest.lower().split()[0] in MINI_COMMANDS:
            text = MINI_COMMANDS[rest.lower().split()[0]].board_text()
        elif rest.lower().split()[:1] == ["mafia"]:
            text = maf_board_text()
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
    elif command == "start" and rest.strip().lower() == "bot":
        error = await start_solo(message.channel, uid)
        if error:
            await reply_temp(message, error)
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
    elif command == "market":
        await message.channel.send(embed=market_embed())
    elif command == "profile":
        await profile_prefix(message, uid, rest)
    elif command == "puzzle":
        await puzzle_prefix(message, uid, rest)
    elif command in ("shop", "buy"):
        await shop_prefix(message, uid, rest)
    elif command == "pay":
        await pay_prefix(message, uid, rest)
    elif command in ("coins", "coin", "bal", "balance"):
        await coins_prefix(message, uid, rest)
    elif command == "mafia":
        await mafia_prefix(message, uid, rest)
    elif command == "role":
        await role_prefix(message, uid, rest)
    elif command == "roles":
        await roles_prefix(message, uid, rest)
    elif command in ("inv", "inventory"):
        await inventory_open(message.guild, uid, message.author, message.channel.send, INVENTORY_WORDS.get(rest.lower().strip(), "boards"))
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
    elif command in MINI_COMMANDS:
        error = await MINI_COMMANDS[command].command(message.channel, uid, rest)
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

_include("bot_slash")   # the extra slash commands (needs everything above, so it comes last)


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
