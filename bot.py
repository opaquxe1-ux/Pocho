"""Discord layer for the Ppocho bot. Game rules live in game.py.

Environment variables:
  DISCORD_TOKEN  (required) your bot token
  GUILD_ID       (optional) a server ID, so slash commands appear there instantly
"""
import asyncio
import os
from collections import Counter

import discord
from discord import app_commands

from game import (
    COLOR_EMOJI,
    COLOR_NAMES,
    COLORS,
    MAX_PLAYERS,
    MIN_PLAYERS,
    Card,
    Game,
    GameError,
    sort_key,
)

TOKEN = os.environ.get("DISCORD_TOKEN")
GUILD_ID = os.environ.get("GUILD_ID")

EMBED_COLORS = {
    "R": discord.Color.red(),
    "Y": discord.Color.gold(),
    "G": discord.Color.green(),
    "B": discord.Color.blue(),
}

RULES_TEXT = (
    "**Ppocho rules**\n"
    "Match the top card by color or by number/symbol. Wilds can be played anytime.\n\n"
    "🚫 **Skip**: next player loses their turn.\n"
    "🔁 **Reverse**: flips direction (works like Skip with 2 players).\n"
    "➕ **Draw 2**: next player draws 2, unless they stack a Draw 2 or Wild Draw 4.\n"
    "🌈 **Wild**: choose the next color.\n"
    "🌈 **Wild Draw 4**: choose the color, next player draws 4, unless they stack another "
    "Wild Draw 4. Draw penalties stack up.\n\n"
    "Can't play? **Draw** a card. If it fits you may play it, otherwise **Pass**.\n"
    "When someone is down to one card, press **Ppocho!**. If it's you, you're safe. "
    "If it's someone else, they draw 2.\n"
    "First to empty their hand wins."
)


class Session:
    """One lobby or game per channel."""

    def __init__(self, host_id: int, channel_id: int):
        self.host = host_id
        self.channel_id = channel_id
        self.players = [host_id]
        self.game: Game | None = None
        self.message: discord.Message | None = None
        self.view: discord.ui.View | None = None
        self.lock = asyncio.Lock()


sessions: dict[int, Session] = {}


# ---------------------------------------------------------------------------
# Embeds and text
# ---------------------------------------------------------------------------

def lobby_embed(s: Session) -> discord.Embed:
    lines = "\n".join(
        f"• <@{p}>" + (" 👑" if p == s.host else "") for p in s.players
    )
    e = discord.Embed(
        title="🃏 Ppocho lobby",
        description=f"**Players ({len(s.players)}/{MAX_PLAYERS})**\n{lines}",
        color=discord.Color.blurple(),
    )
    e.set_footer(text=f"Press Join. The host presses Start (needs {MIN_PLAYERS}+ players).")
    return e


def table_embed(s: Session) -> discord.Embed:
    g = s.game
    e = discord.Embed(
        title="🏆 Ppocho: game over" if g.winner else "🃏 Ppocho",
        description=g.log,
        color=EMBED_COLORS[g.color],
    )
    e.add_field(name="Top card", value=g.top.text)
    e.add_field(name="Color", value=f"{COLOR_EMOJI[g.color]} {COLOR_NAMES[g.color]}")
    if not g.winner:
        arrow = "↻" if g.direction == 1 else "↺"
        e.add_field(name="Turn", value=f"<@{g.current}> {arrow}")
    rows = []
    for p in g.players:
        marker = "▶️" if (p == g.current and not g.winner) else "▫️"
        count = len(g.hands[p])
        rows.append(f"{marker} <@{p}>: {count} card{'s' if count != 1 else ''}")
    e.add_field(name="Players", value="\n".join(rows), inline=False)
    if g.pending and not g.winner:
        e.add_field(
            name="⚠️ Draw penalty",
            value=f"+{g.pending}. Stack a draw card or draw them.",
            inline=False,
        )
    return e


def hand_text(g: Game, uid: int) -> str:
    cards = g.hand(uid)
    text = (
        f"**Your hand ({len(cards)}):**\n"
        + "  ".join(c.text for c in cards)
        + f"\n\nTop card: {g.top.text} • Color: {COLOR_EMOJI[g.color]} {COLOR_NAMES[g.color]}"
    )
    if g.winner is None and g.current == uid:
        if g.drawn:
            text += f"\n\n🟢 Your turn. You drew {g.drawn.text}: play it below or press **Pass**."
        elif g.pending:
            text += f"\n\n🟢 Your turn. Stack a draw card or press **Draw** (+{g.pending})."
        else:
            text += "\n\n🟢 Your turn. Pick a card below or press **Draw**."
    return text


# ---------------------------------------------------------------------------
# Shared action runner
# ---------------------------------------------------------------------------

async def refresh(s: Session) -> None:
    g = s.game
    done = g.winner is not None
    try:
        await s.message.edit(embed=table_embed(s), view=None if done else s.view)
    except discord.HTTPException:
        pass
    if done:
        if s.view:
            s.view.stop()
        sessions.pop(s.channel_id, None)


async def act(s: Session, interaction: discord.Interaction, fn, reply=None) -> bool:
    """Run a game action under the session lock, then update the table message.

    `reply` (optional) is a function(game) -> kwargs used to edit the private
    message the player clicked in. Without it, the click is just acknowledged.
    """
    async with s.lock:
        if sessions.get(s.channel_id) is not s or s.game is None:
            await interaction.response.send_message("This game has ended.", ephemeral=True)
            return False
        try:
            fn(s.game)
        except GameError as err:
            await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return False
        if reply is not None:
            await interaction.response.edit_message(**reply(s.game))
        else:
            await interaction.response.defer()
        await refresh(s)
        return True


# ---------------------------------------------------------------------------
# Lobby
# ---------------------------------------------------------------------------

class LobbyView(discord.ui.View):
    def __init__(self, s: Session):
        super().__init__(timeout=None)
        self.s = s

    @discord.ui.button(label="Join", emoji="➕", style=discord.ButtonStyle.success)
    async def join(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        uid = interaction.user.id
        if uid in s.players:
            return await interaction.response.send_message("You're already in.", ephemeral=True)
        if len(s.players) >= MAX_PLAYERS:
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
            sessions.pop(s.channel_id, None)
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
        s.game = Game(list(s.players))
        self.stop()
        s.view = TableView(s)
        s.message = interaction.message
        await interaction.response.edit_message(embed=table_embed(s), view=s.view)


# ---------------------------------------------------------------------------
# Table (public message) and private hand
# ---------------------------------------------------------------------------

class TableView(discord.ui.View):
    def __init__(self, s: Session):
        super().__init__(timeout=None)
        self.s = s

    @discord.ui.button(label="My hand", emoji="🃏", style=discord.ButtonStyle.primary)
    async def my_hand(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        g = s.game
        uid = interaction.user.id
        if uid not in g.hands:
            return await interaction.response.send_message("You're not in this game.", ephemeral=True)
        kwargs = {"content": hand_text(g, uid), "ephemeral": True}
        if g.current == uid and g.winner is None:
            kwargs["view"] = HandView(s, uid)
        await interaction.response.send_message(**kwargs)

    @discord.ui.button(label="Draw", emoji="📥", style=discord.ButtonStyle.secondary)
    async def draw(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        await act(self.s, interaction, lambda g: g.draw(uid))

    @discord.ui.button(label="Pass", style=discord.ButtonStyle.secondary)
    async def pass_turn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        await act(self.s, interaction, lambda g: g.pass_turn(uid))

    @discord.ui.button(label="Ppocho!", emoji="🔔", style=discord.ButtonStyle.danger)
    async def pocho(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        await act(self.s, interaction, lambda g: g.call_pocho(uid))


class HandView(discord.ui.View):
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
                label = c.text + (f"  ×{counts[c]}" if counts[c] > 1 else "")
                options.append(
                    discord.SelectOption(
                        label=label,
                        value=c.code,
                        description="✅ playable" if g.can_play(c) else None,
                    )
                )
            name = f"{COLOR_EMOJI[color]} {COLOR_NAMES[color]}" if color else "🌈 Wild"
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

        def reply(g: Game):
            return {"content": f"✅ You played {card.text}.\n\n{hand_text(g, uid)}", "view": None}

        if card.color is None:
            # Wild: validate first, then ask for a color.
            try:
                s.game.check_play(uid, card)
            except GameError as err:
                return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return await interaction.response.edit_message(
                content=f"Pick a color for your {card.text}:",
                view=ColorView(s, uid, card),
            )
        await act(s, interaction, lambda g: g.play(uid, card), reply=reply)


class ColorView(discord.ui.View):
    def __init__(self, s: Session, uid: int, card: Card):
        super().__init__(timeout=120)
        self.s = s
        self.uid = uid
        self.card = card
        for color in COLORS:
            button = discord.ui.Button(
                label=COLOR_NAMES[color], emoji=COLOR_EMOJI[color], style=discord.ButtonStyle.secondary
            )
            button.callback = self._make_callback(color)
            self.add_item(button)

    def _make_callback(self, color: str):
        async def callback(interaction: discord.Interaction):
            uid, card = self.uid, self.card

            def reply(g: Game):
                return {
                    "content": f"✅ You played {card.text} and chose {COLOR_NAMES[color]}.\n\n"
                    + hand_text(g, uid),
                    "view": None,
                }

            await act(self.s, interaction, lambda g: g.play(uid, card, color), reply=reply)

        return callback


# ---------------------------------------------------------------------------
# Bot and slash commands
# ---------------------------------------------------------------------------

class PpochoBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        print(f"Logged in as {self.user} ({self.user.id})")


client = PpochoBot()
pocho = app_commands.Group(
    name="pocho", description="Play Ppocho, an Uno-style card game", guild_only=True
)
client.tree.add_command(pocho)


@pocho.command(name="start", description="Open a lobby for a new Ppocho game in this channel")
async def start_cmd(interaction: discord.Interaction):
    cid = interaction.channel_id
    if cid in sessions:
        return await interaction.response.send_message(
            "There's already a lobby or game in this channel. Use /pocho end to close it.",
            ephemeral=True,
        )
    s = Session(interaction.user.id, cid)
    sessions[cid] = s
    await interaction.response.defer(ephemeral=True)
    try:
        s.view = LobbyView(s)
        s.message = await interaction.channel.send(embed=lobby_embed(s), view=s.view)
    except discord.HTTPException:
        sessions.pop(cid, None)
        return await interaction.followup.send(
            "I couldn't post in this channel. Give me Send Messages and Embed Links here.",
            ephemeral=True,
        )
    await interaction.followup.send("Lobby created! 🎉", ephemeral=True)


@pocho.command(name="end", description="End the current lobby or game in this channel")
async def end_cmd(interaction: discord.Interaction):
    s = sessions.get(interaction.channel_id)
    if s is None:
        return await interaction.response.send_message(
            "There's no Ppocho lobby or game here.", ephemeral=True
        )
    if interaction.user.id != s.host and not interaction.permissions.manage_messages:
        return await interaction.response.send_message(
            "Only the host or a moderator can end it.", ephemeral=True
        )
    async with s.lock:
        sessions.pop(interaction.channel_id, None)
        if s.view:
            s.view.stop()
        try:
            await s.message.edit(content="🛑 Ppocho game ended.", embed=None, view=None)
        except discord.HTTPException:
            pass
    await interaction.response.send_message("Ended.", ephemeral=True)


@pocho.command(name="rules", description="Show the Ppocho rules")
async def rules_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(RULES_TEXT, ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Set the DISCORD_TOKEN environment variable first.")
    client.run(TOKEN)
