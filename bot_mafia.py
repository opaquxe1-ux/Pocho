# Mafia: `P mafia` and `/mafia`. The rules live in mafia.py; this file is the lobby, buttons, timers and embeds.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
#
# Everything secret goes through private ("only you can see this") replies. The mafia chat works that way too: a message
# is shown to each teammate through the last button they pressed (Discord allows that for 15 minutes), or by DM if that's too long ago.
# A thread or channel would be open to server admins.
# Games live in memory only: a restart ends them.

import mafia as mfa

MAFIA_NIGHT = int(os.environ.get("MAFIA_NIGHT_SECONDS", "45"))
MAFIA_DAY = int(os.environ.get("MAFIA_DAY_SECONDS", "120"))
MAFIA_VOTE = int(os.environ.get("MAFIA_VOTE_SECONDS", "45"))
MAFIA_MIN_NIGHT = 12            # a night never ends faster than this, so nobody can guess who had something to do
MAFIA_LOBBY_SECONDS = 900
MAFIA_TICK = 1.0
mafia_stats = mfa.MafiaStats(os.environ.get("MAFIA_STATS_FILE", "mafia_stats.json"))
mafia_tables: dict[int, "MafiaTable"] = {}      # channel id -> lobby or running game
mafia_rooms = mfa.MafiaRooms(os.environ.get("MAFIA_ROOMS_FILE", "mafia_rooms.json"))
MAFIA_ROOM_NEEDS = (("view_channel", "View Channel"), ("send_messages", "Send Messages"), ("embed_links", "Embed Links"),
                    ("manage_roles", "Manage Permissions (to mute people who are out)"), ("manage_messages", "Manage Messages (to delete their messages)"))
MAFIA_WINS = {
    "town": ("🏘️ The town wins!", "Every mafia member is out.", discord.Color.green()),
    "mafia": ("🔪 The mafia wins!", "They're at least half of who's left, so nobody can stop them.", discord.Color.dark_red()),
    "jester": ("🃏 The jester wins!", "You voted them out, which is exactly what they wanted.", discord.Color.purple()),
}


MAFIA_TEST_DAY = 20             # seconds of talking in a test game (nobody is there to talk)


def maf_is_fake(uid: int) -> bool:
    return 0 < uid < 1000       # real Discord IDs are huge


class MafiaTable:
    """One lobby or game in one channel."""

    def __init__(self, channel, guild_id: int, host: int, name: str):
        self.channel, self.channel_id, self.guild_id = channel, channel.id, guild_id
        self.host = host
        self.names: dict[int, str] = {host: name}
        self.players: list[int] = [host]
        self.game: Optional[mfa.MafiaGame] = None
        self.message = None             # the message with the live buttons
        self.view = None
        self.team_chat = False          # the mafia can talk in secret (only with two or more of them)
        self.missed: set[int] = set()   # mafia members the last message couldn't reach; never said in public, since it would give them away
        self.how: dict[int, str] = {}   # how each mafia member wants team messages: "channel" (when missing), "dm" or "both"
        self.last_said: dict[int, float] = {}
        self.chat: list[str] = []       # the last few team messages, only in memory
        self.live: dict[int, tuple] = {}   # uid -> (their last button press, when): the way to show them something in private
        self.task: Optional[asyncio.Task] = None
        self.ends = 0                   # when this phase is over (unix seconds)
        self.dirty = False              # the vote list changed and the message needs an update
        self.closed = False
        self.room = mafia_rooms.channel(guild_id) == channel.id     # the server's Mafia channel: only living players may talk there
        self.reveal = False             # show a player's role when they go out (the host's choice in the lobby)
        self.doctor_notes: dict[int, str] = {}     # doctor -> how last night's treatment went, shown only to them
        self.test = False               # the owner's practice game with fake players: never counts
        self.fake_at: dict[int, float] = {}     # when each fake player does something in this phase

    def tag(self, uid: int) -> str:
        """A player in a public text: a mention, or a plain name for a fake player."""
        return f"<@{uid}>" if not maf_is_fake(uid) else f"🤖 **{self.name(uid)}**"

    def name(self, uid: int) -> str:
        return self.names.get(uid) or client_name(uid) or f"Player {uid % 10000}"


# ---- the server's Mafia channel
def maf_room_missing(channel) -> list[str]:
    """Permissions Pocho lacks in the Mafia channel."""
    me = getattr(getattr(channel, "guild", None), "me", None)
    if me is None:
        return []
    perms = channel.permissions_for(me)
    return [label for attr, label in MAFIA_ROOM_NEEDS if getattr(perms, attr, True) is False]


async def maf_set_perms(cid: int, uid: int, pair: Optional[list]) -> None:
    """Set one person's own permissions in a channel to [allow, deny], or remove them (None). Works for people who left, too."""
    if pair is None:
        await bot_client.http.delete_channel_permissions(cid, uid, reason="Mafia game over")
    else:
        await bot_client.http.edit_channel_permissions(cid, uid, str(pair[0]), str(pair[1]), 1, reason="Mafia")


async def maf_mute(t: MafiaTable, uids) -> None:
    """Take away the right to talk in the Mafia channel from people who are out. Their old permissions are saved first."""
    if not t.room or bot_client is None:
        return
    for uid in uids:
        if maf_is_fake(uid):
            continue
        allow, deny = (p.value for p in t.channel.overwrites_for(discord.Object(uid)).pair())
        mafia_rooms.remember(t.channel_id, uid, [allow, deny] if allow or deny else None)
        for block in (discord.Permissions(send_messages=True, add_reactions=True, send_messages_in_threads=True), discord.Permissions(send_messages=True)):
            try:
                await maf_set_perms(t.channel_id, uid, [allow & ~block.value, deny | block.value])
                break
            except discord.HTTPException as err:     # the second try asks for less
                last = err
        else:
            mafia_rooms.forget(t.channel_id, uid)
            note_error("mafia mute", last, f"channel {t.channel_id}")


async def maf_unmute(cid: int, only=None) -> None:
    """Give everyone who was muted in this channel (or just the people in `only`) their old permissions back."""
    for uid, pair in mafia_rooms.muted(cid).items():
        if only is not None and uid not in only:
            continue
        try:
            await maf_set_perms(cid, uid, pair)
        except discord.NotFound:
            pass                    # the channel or the setting is gone already
        except Exception as err:    # kept in the file, so the next start tries again
            note_error("mafia unmute", err, f"channel {cid}")
            continue
        mafia_rooms.forget(cid, uid)


async def maf_unmute_leftovers() -> None:
    """After a restart no game is running, so nobody should still be muted."""
    for cid in mafia_rooms.muted_channels():
        if cid not in mafia_tables:
            await maf_unmute(cid)


async def maf_hush(message) -> bool:
    """During a game in the Mafia channel, delete what anyone but a living player writes. Admins can't be muted, so this is what stops them.
    True when the message was handled."""
    t = mafia_tables.get(message.channel.id)
    if t is None or not t.room or t.game is None or t.closed or t.game.is_alive(message.author.id):
        return False
    parsed = match_command(message, getattr(message.guild, "id", None)) or match_noprefix(message)
    if parsed and parsed[0] == "mafia" and parsed[1].strip().lower() == "end":
        return False                # the host and moderators can still stop the game
    try:
        await message.delete()
    except discord.NotFound:
        pass
    except discord.HTTPException as err:
        note_error("mafia hush", err, f"channel {t.channel_id}")
    return True


def maf_room_command(guild, uid: int, can: bool, arg: str) -> discord.Embed:
    """`P mafia channel [#channel | off]`"""
    gid = getattr(guild, "id", 0)
    title, bad = "🔪 Mafia channel", discord.Color.red()
    now = mafia_rooms.channel(gid)
    arg = arg.strip()
    if not arg:
        if now:
            return maf_embed(title, f"Mafia is played in <#{now}> on this server. `{PREFIX}mafia channel off` turns that off.")
        return maf_embed(title, f"No Mafia channel is set, so it can be played anywhere and nobody gets muted. Server admins can pick one with `{PREFIX}mafia channel #channel`.")
    if not can:
        return maf_embed(title, "❌ Only server admins (Manage Server) can change this.", bad)
    if any(t.guild_id == gid and t.game is not None for t in mafia_tables.values()):
        return maf_embed(title, "❌ A Mafia game is running. Change this when it's over.", bad)
    if arg.lower() in ("off", "none", "reset"):
        mafia_rooms.set_channel(gid, None)
        return maf_embed(title, "✅ Turned off. Mafia can be played in any channel again, and nobody gets muted.", discord.Color.green())
    m = re.fullmatch(r"<#(\d+)>|(\d{15,25})", arg)
    channel = guild.get_channel(int(m.group(1) or m.group(2))) if m and guild is not None else None
    if not isinstance(channel, discord.TextChannel):
        return maf_embed(title, f"❌ Name a text channel in this server, like `{PREFIX}mafia channel #mafia`.", bad)
    mafia_rooms.set_channel(gid, channel.id)
    for t in [t for t in mafia_tables.values() if t.guild_id == gid]:
        t.room = t.channel_id == channel.id
    text = (f"✅ Mafia is now played only in <#{channel.id}>. During a game, only living players can talk there: people who die are muted until it ends, "
            "and messages from admins who are out or anyone not playing are deleted.")
    missing = maf_room_missing(channel)
    if missing:
        text += "\n\n⚠️ I still need these in that channel, or it won't work:\n" + "\n".join(f"• {x}" for x in missing)
    return maf_embed(title, text, discord.Color.orange() if missing else discord.Color.green())


def maf_wrong_room(guild_id: int, cid: int) -> Optional[str]:
    room = mafia_rooms.channel(guild_id)
    return f"❌ Mafia is played in <#{room}> on this server." if room and room != cid else None


def maf_embed(title: str, text: str, color=None) -> discord.Embed:
    return discord.Embed(title=title, description=text[:4000], color=color or discord.Color.blurple())


def maf_role_text(role: str) -> str:
    name, emoji, _side, _about = mfa.ROLES[role]
    return f"{emoji} **{name}**"


def maf_in_use(uid: int) -> Optional[MafiaTable]:
    """The lobby or game this person is still part of, in any channel."""
    for t in mafia_tables.values():
        if (uid in t.game.alive) if t.game else (uid in t.players):
            return t
    return None


# ---- lobby
def maf_setup_text(n: int) -> str:
    """'2 × Mafia, 1 × Doctor...' for n players."""
    roles_ = mfa.role_list(n)
    return " · ".join(f"{mfa.ROLES[r][1]} {roles_.count(r)} {mfa.ROLES[r][0]}" for r in dict.fromkeys(roles_))


def maf_lobby_embed(t: MafiaTable) -> discord.Embed:
    n = len(t.players)
    lines = [f"Host: <@{t.host}>", "", f"**Players ({n}/{mfa.MAX_PLAYERS})**"] + [f"• <@{u}>" for u in t.players] + [""]
    if n < mfa.MIN_PLAYERS:
        lines.append(f"Needs {mfa.MIN_PLAYERS - n} more to start. It's best with 7 or more.")
    else:
        lines.append(f"**Roles for {n}:** {maf_setup_text(n)}\nThe host can press **Start game**.")
    lines.append(f"\n**Roles of dead players:** {'shown right away' if t.reveal else 'hidden until the end'}")
    e = maf_embed("🔪 Mafia lobby", "\n".join(lines))
    e.set_footer(text=f"New to it? {PREFIX}mafia rules")
    return e


class MafiaLobbyView(GuardedView):
    def __init__(self, t: MafiaTable):
        super().__init__(timeout=MAFIA_LOBBY_SECONDS)
        self.t = t

    async def _done(self, interaction: discord.Interaction, error: Optional[str]) -> None:
        if error:
            return await interaction.response.send_message(embed=maf_embed("🔪 Mafia", error, discord.Color.red()), ephemeral=True)
        if self.t.closed:
            return await interaction.response.edit_message(embed=maf_embed("🔪 Mafia lobby", "The lobby was closed."), view=None)
        await interaction.response.edit_message(embed=maf_lobby_embed(self.t), view=self)

    @discord.ui.button(label="Join", style=discord.ButtonStyle.success)
    async def join(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._done(interaction, maf_join(self.t, interaction.user.id, interaction.user.display_name))

    @discord.ui.button(label="Leave", style=discord.ButtonStyle.secondary)
    async def leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._done(interaction, maf_lobby_leave(self.t, interaction.user.id))

    @discord.ui.button(label="Start game", style=discord.ButtonStyle.primary)
    async def start(self, interaction: discord.Interaction, button: discord.ui.Button):
        error = maf_begin(self.t, interaction.user.id)
        if error:
            return await self._done(interaction, error)
        await interaction.response.edit_message(embed=maf_started_embed(self.t), view=None)

    @discord.ui.button(label="Dead players' roles: show/hide", style=discord.ButtonStyle.secondary, row=1)
    async def roles_shown(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.t.host, OWNER_ID):
            return await self._done(interaction, "❌ Only the host can change this.")
        self.t.reveal = not self.t.reveal
        await self._done(interaction, None)

    async def on_timeout(self):
        if self.t.game is None and not self.t.closed:
            maf_close(self.t)
            await maf_edit(self.t, embed=maf_embed("🔪 Mafia lobby", "Nobody started the game in time, so the lobby was closed."), view=None)


def maf_started_embed(t: MafiaTable) -> discord.Embed:
    return maf_embed("🔪 Mafia", f"The game has started with {len(t.players)} players. Good luck!")


def maf_join(t: MafiaTable, uid: int, name: str) -> Optional[str]:
    if t.closed:
        return "❌ This lobby is closed."
    if t.game is not None:
        return "❌ The game has already started. Catch the next one!"
    if uid in t.players:
        return "You're already in."
    other = maf_in_use(uid)
    if other is not None:
        return f"❌ You're already in a Mafia game in <#{other.channel_id}>. Leave it first."
    if len(t.players) >= mfa.MAX_PLAYERS:
        return f"❌ The lobby is full ({mfa.MAX_PLAYERS} players)."
    t.players.append(uid)
    t.names[uid] = name
    return None


def maf_lobby_leave(t: MafiaTable, uid: int) -> Optional[str]:
    if t.closed or t.game is not None:
        return f"❌ The game has already started. Use `{PREFIX}mafia leave` to walk out."
    if uid not in t.players:
        return "You're not in this lobby."
    t.players.remove(uid)
    if not t.players:
        maf_close(t)
    elif t.host == uid:
        t.host = t.players[0]
    return None


def maf_begin(t: MafiaTable, uid: int) -> Optional[str]:
    """The host starts the game. Returns an error text, or None."""
    if t.closed or t.game is not None:
        return "❌ That game has already started."
    if uid not in (t.host, OWNER_ID):
        return f"❌ Only the host (<@{t.host}>) can start."
    if len(t.players) < mfa.MIN_PLAYERS:
        return f"❌ Mafia needs at least {mfa.MIN_PLAYERS} players. You have {len(t.players)}."
    t.game = mfa.MafiaGame(t.players)
    if t.view is not None:
        t.view.stop()
    t.task = asyncio.create_task(maf_run(t))
    return None


def maf_close(t: MafiaTable) -> None:
    t.closed = True
    if mafia_tables.get(t.channel_id) is t:
        del mafia_tables[t.channel_id]
    if t.view is not None:
        t.view.stop()


async def maf_edit(t: MafiaTable, **kwargs) -> None:
    if t.message is not None:
        try:
            await t.message.edit(**kwargs)
        except discord.HTTPException:
            pass


# ---- private screens
def maf_secret_embed(t: MafiaTable, uid: int, note: str = "") -> discord.Embed:
    """What one player sees when they open their role."""
    g = t.game
    role = g.role(uid)
    name, emoji, side, about = mfa.ROLES[role]
    lines = [about]
    if role == "mafia":
        team = len(g.mafia(alive_only=False))
        lines.append(f"There were {team} mafia at the start, and you're **{g.alias(uid)}**. Nobody knows who the others are, not even you." if team > 1 else "You're the only mafia member.")
        if t.team_chat:
            lines.append(f"💬 **Message team** writes to the other mafia as {g.alias(uid)}. Nobody else can see it, not even server admins.")
            if t.chat:
                lines.append("**Team chat**\n" + "\n".join(t.chat[-6:]))
        if g.phase == "night":
            picks = [f"{g.alias(u)}{' (you)' if u == uid else ''} → **{t.name(g.picks[u])}**" for u in g.mafia() if u in g.picks]
            if picks:
                lines.append("Tonight's picks: " + ", ".join(picks))
    if role == "detective" and g.checks:
        lines.append("Your checks: " + ", ".join(f"{t.tag(u)} {'is 🔪 **mafia**' if bad else 'is not mafia'}" for u, bad in g.checks))
    if role == "detective" and g.is_alive(uid):
        lines.append("You've used your announcement." if g.announced else "📢 You can make one anonymous announcement this game.")
    if role == "doctor":
        if t.doctor_notes.get(uid):
            lines.append(f"**Last night:** {t.doctor_notes[uid]}")
        who_, nights = g.streaks.get(uid, (None, 0))
        if who_ is not None and g.is_alive(who_):
            lines.append(f"⚠️ You healed **{t.name(who_)}** {nights} night{'s' if nights != 1 else ''} in a row. Healing them again has a {round(100 * g.heal_risk(uid, who_))}% chance of killing them.")
        lines.append("✨ You've used your one revive." if uid in g.revive_used else "✨ You still have your one revive.")
        if g.overdosed.get(uid) and uid not in g.revive_used:
            lines.append(f"☠️ You've overdosed someone on purpose, so reviving an overdose victim only works {round(100 * mfa.REVIVE_CHANCE_GUILTY)}% of the time for you.")
    if role == "vigilante":
        lines.append("🔫 You still have your bullet." if g.bullet else "You've used your bullet.")
    if not g.is_alive(uid):
        lines.append("\n💀 You're out. Please don't tell anyone what you know.")
    elif g.can_act(uid):
        chosen = g.picks.get(uid)
        if chosen is not None and role == "doctor":
            verb = {"heal": "healing", "overdose": "giving a lethal overdose to", "revive": "trying to revive"}[g.treatments[uid]]
            lines.append(f"\n✅ Tonight you're {verb} **{t.name(chosen)}**. You can still change it.")
        elif chosen is not None and role != "detective":
            lines.append("\n✅ " + ("Holding your fire tonight." if chosen == mfa.SKIP else f"Tonight you picked **{t.name(chosen)}**.") + " You can still change it.")
        elif chosen is None:
            lines.append("\n" + {"mafia": "Who do you kill tonight?", "doctor": "What do you do tonight? Pick one, then pick a person.", "detective": "Who do you check?",
                                 "vigilante": "Shoot someone tonight?"}[role])
    elif g.phase == "night":
        lines.append("\n😴 Nothing to do tonight. Wait for morning.")
    if note:
        lines.append("\n" + note)
    color = {"mafia": discord.Color.dark_red(), "town": discord.Color.green(), "jester": discord.Color.purple()}[side]
    return maf_embed(f"{emoji} You are {'the ' if role not in ('mafia', 'villager') else 'a ' if role == 'villager' else ''}{name}", "\n".join(lines), color)


MAFIA_LIVE_SECONDS = 14 * 60     # Discord lets a bot answer a button press for 15 minutes


def maf_can_talk(t: MafiaTable, uid: int) -> bool:
    return t.team_chat and not t.closed and t.game.role(uid) == "mafia" and t.game.is_alive(uid)


class MafiaTalkButton(discord.ui.Button):
    """Opens a text box. Whatever is typed goes to the other mafia only."""

    def __init__(self, t: MafiaTable, label: str = "Message team"):
        super().__init__(label=label, emoji="💬", style=discord.ButtonStyle.secondary)
        self.t = t

    async def callback(self, interaction: discord.Interaction):
        if not maf_can_talk(self.t, interaction.user.id):
            return await interaction.response.send_message(embed=maf_embed("💬 Team chat", "You can't write to the team any more."), ephemeral=True)
        await interaction.response.send_modal(MafiaTalkModal(self.t))


class MafiaTalkModal(discord.ui.Modal, title="Message your team"):
    text = discord.ui.TextInput(label="Only the mafia will see this", style=discord.TextStyle.paragraph, max_length=500, placeholder="Who dies tonight?")

    def __init__(self, t: MafiaTable):
        super().__init__(timeout=MAFIA_LIVE_SECONDS)
        self.t = t

    async def on_submit(self, interaction: discord.Interaction):
        uid, text = interaction.user.id, str(self.text.value)
        await interaction.response.defer(ephemeral=True, thinking=True)     # reaching everyone can take a moment
        self.t.live[uid] = (interaction, time.monotonic())
        ok, note = await maf_say(self.t, uid, text)
        await interaction.followup.send(embed=maf_embed("", (f"💬 **You:** {text}\n\n" if ok else "") + note, discord.Color.dark_red()),
                                        view=MafiaTalkView(self.t), ephemeral=True)


MAFIA_HOW = {"channel": "in the channel", "dm": "in my DMs", "both": "both"}


class MafiaHowButton(discord.ui.Button):
    """Each mafia member picks where the team's messages reach them: channel -> DMs -> both -> channel."""

    def __init__(self, t: MafiaTable, uid: int):
        super().__init__(label=f"Get messages: {MAFIA_HOW[t.how.get(uid, 'channel')]}", emoji="📬", style=discord.ButtonStyle.secondary)
        self.t = t

    async def callback(self, interaction: discord.Interaction):
        t, uid = self.t, interaction.user.id
        if not maf_can_talk(t, uid):
            return await interaction.response.edit_message(embed=maf_embed("💬 Team chat", "You're not in the team chat any more."), view=None)
        steps = list(MAFIA_HOW)
        new = steps[(steps.index(t.how.get(uid, "channel")) + 1) % len(steps)]
        t.how[uid] = new
        note = {"channel": "📬 Team messages now show up **here in the channel**.", "dm": "📬 Team messages now come to **your DMs**. You can write to the team there too.",
                "both": "📬 Team messages now show up **here and in your DMs**."}[new]
        await interaction.response.edit_message(embed=maf_secret_embed(t, uid, note), view=maf_act_view(t, uid))
        t.live[uid] = (interaction, time.monotonic())
        if new == "dm" and not await maf_send_dm(t, uid, f"📬 You'll get your team's messages here. Write to me here and I'll pass it on. You're **{t.game.alias(uid)}**."):
            t.how[uid] = "channel"
            await interaction.edit_original_response(embed=maf_secret_embed(t, uid, "❌ I can't DM you, so messages stay in the channel. Turn on **Direct Messages** in this server's privacy settings, then try again."),
                                                     view=maf_act_view(t, uid))


def maf_can_announce(t: MafiaTable, uid: int) -> bool:
    return not t.closed and t.game.role(uid) == "detective" and t.game.is_alive(uid) and not t.game.announced


async def maf_announce(t: MafiaTable, uid: int, text: str) -> Optional[str]:
    """The detective's one anonymous message to everyone. Returns an error text, or None."""
    if not maf_can_announce(t, uid):
        return "❌ You can't make an announcement any more."
    if not text.strip():
        return "❌ Write something first. Your announcement isn't used up."
    t.game.announced = True             # before the first await, so it can't be sent twice
    try:
        await t.channel.send(embed=maf_embed("📢 Anonymous announcement", f"The detective says:\n\n>>> {text.strip()[:500]}", discord.Color.teal()), allowed_mentions=NO_PINGS)
    except discord.HTTPException:
        t.game.announced = False
        return "❌ I couldn't post that. Your announcement isn't used up, so try again."
    return None


class MafiaAnnounceButton(discord.ui.Button):
    def __init__(self, t: MafiaTable):
        super().__init__(label="Announce (once per game)", emoji="📢", style=discord.ButtonStyle.secondary)
        self.t = t

    async def callback(self, interaction: discord.Interaction):
        if not maf_can_announce(self.t, interaction.user.id):
            return await interaction.response.send_message(embed=maf_embed("📢 Announcement", "You can't make an announcement any more."), ephemeral=True)
        await interaction.response.send_modal(MafiaAnnounceModal(self.t))


class MafiaAnnounceModal(discord.ui.Modal, title="Anonymous announcement"):
    text = discord.ui.TextInput(label="Everyone sees this, without your name", style=discord.TextStyle.paragraph, max_length=500, placeholder="You only get one, so make it count.")

    def __init__(self, t: MafiaTable):
        super().__init__(timeout=MAFIA_LIVE_SECONDS)
        self.t = t

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        error = await maf_announce(self.t, interaction.user.id, str(self.text.value))
        await interaction.followup.send(embed=maf_embed("📢 Announcement", error or "✅ Posted without your name."), ephemeral=True)


def maf_extra_buttons(t: MafiaTable, uid: int) -> list:
    return ([MafiaTalkButton(t), MafiaHowButton(t, uid)] if maf_can_talk(t, uid) else []) + ([MafiaAnnounceButton(t)] if maf_can_announce(t, uid) else [])


class MafiaExtraView(GuardedView):
    """The role window when there's no one to pick right now, but still something to press."""

    def __init__(self, buttons: list):
        super().__init__(timeout=MAFIA_LIVE_SECONDS)
        for b in buttons:
            self.add_item(b)


class MafiaTalkView(GuardedView):
    def __init__(self, t: MafiaTable, label: str = "Message team"):
        super().__init__(timeout=MAFIA_LIVE_SECONDS)
        self.add_item(MafiaTalkButton(t, label))


MAFIA_TREATMENTS = (("heal", "Heal", "💉", discord.ButtonStyle.success), ("overdose", "Lethal overdose", "☠️", discord.ButtonStyle.danger),
                    ("revive", "Revive", "✨", discord.ButtonStyle.primary))


class MafiaActView(GuardedView):
    """Private buttons with one name each: who to kill, treat, check or shoot. A doctor picks what to do first, then who."""

    def __init__(self, t: MafiaTable, uid: int, treatment: Optional[str] = None):
        super().__init__(timeout=MAFIA_LIVE_SECONDS)
        self.t, self.uid, self.round, self.treatment = t, uid, t.game.round, treatment
        g, role = t.game, t.game.role(uid)
        if role == "doctor" and treatment is None:
            for key, label, emoji, style in MAFIA_TREATMENTS:
                self._button(label, style, self._open(key), emoji, disabled=not g.targets(uid, key))
        else:
            style = discord.ButtonStyle.danger if role in ("mafia", "vigilante") or treatment == "overdose" else discord.ButtonStyle.primary
            for target in g.targets(uid, treatment or "heal"):
                picked = g.picks.get(uid) == target and (role != "doctor" or g.treatments.get(uid) == treatment)
                label = t.name(target)[:32]
                if treatment == "heal" and g.heal_risk(uid, target):
                    label += f" ({round(100 * g.heal_risk(uid, target))}% risk)"
                elif treatment == "revive" and not g.is_alive(target):
                    label = "💀 " + label + ("" if g.revive_chance(uid, target) >= 1 else f" ({round(100 * g.revive_chance(uid, target))}%)")
                self._button(label, discord.ButtonStyle.success if picked else style, self._pick(target))
            if role == "vigilante":
                self._button("Hold fire", discord.ButtonStyle.secondary, self._pick(mfa.SKIP))
            if role == "doctor":
                self._button("Back", discord.ButtonStyle.secondary, self._open(None), "↩️")
        for extra in maf_extra_buttons(t, uid):
            self.add_item(extra)

    def _button(self, label: str, style, callback, emoji=None, disabled: bool = False) -> None:
        b = discord.ui.Button(label=label or "?", style=style, emoji=emoji, disabled=disabled)
        b.callback = callback
        self.add_item(b)

    def _pick(self, target: int):
        async def pressed(interaction: discord.Interaction):
            await self.choose(interaction, target)
        return pressed

    def _open(self, treatment: Optional[str]):
        async def pressed(interaction: discord.Interaction):
            if await self._late(interaction):
                return
            ask = {None: "", "heal": "💉 **Who do you heal?** They can't be killed tonight.", "overdose": "☠️ **Who gets the lethal overdose?**",
                   "revive": "✨ **Who do you revive?** Dead players have a 💀. You only get one revive in the whole game."}[treatment]
            await interaction.response.edit_message(embed=maf_secret_embed(self.t, self.uid, ask), view=MafiaActView(self.t, self.uid, treatment))
        return pressed

    async def _late(self, interaction: discord.Interaction) -> bool:
        t, g = self.t, self.t.game
        if t.closed or g.phase != "night" or g.round != self.round:
            await interaction.response.edit_message(embed=maf_embed("🌅 Too late", "That night is over.", discord.Color.greyple()), view=None)
            return True
        return False

    async def choose(self, interaction: discord.Interaction, target: int) -> None:
        t, g = self.t, self.t.game
        if await self._late(interaction):
            return
        before = g.picks.get(self.uid)
        try:
            found = g.pick(self.uid, target, self.treatment or "heal")
        except mfa.MafiaError as err:
            again = MafiaActView(t, self.uid, self.treatment) if g.can_act(self.uid) and self.treatment else maf_act_view(t, self.uid)
            return await interaction.response.edit_message(embed=maf_secret_embed(t, self.uid, f"❌ {err}"), view=again)
        note = ""
        if found is not None:
            note = f"🔍 **{t.name(target)}** {'is 🔪 **mafia**!' if found else 'is **not** mafia.'}"
        await interaction.response.edit_message(embed=maf_secret_embed(t, self.uid, note), view=maf_act_view(t, self.uid))
        t.live[self.uid] = (interaction, time.monotonic())
        if g.role(self.uid) == "mafia" and target != before:
            await maf_tell_team(t, self.uid, f"🔪 **{g.alias(self.uid)}** picks **{t.name(target)}** tonight.")


def maf_act_view(t: MafiaTable, uid: int):
    g = t.game
    if g.can_act(uid) and g.targets(uid) and not (g.role(uid) == "detective" and uid in g.picks):
        return MafiaActView(t, uid)
    extra = maf_extra_buttons(t, uid)
    return MafiaExtraView(extra) if extra else None


async def maf_show_secret(t: MafiaTable, interaction: discord.Interaction) -> None:
    uid = interaction.user.id
    if t.closed or t.game is None:
        return await interaction.response.send_message(embed=maf_embed("🔪 Mafia", "This game is over."), ephemeral=True)
    if t.game.role(uid) is None:
        return await interaction.response.send_message(embed=maf_embed("🔪 Mafia", "You're not in this game. Catch the next one!"), ephemeral=True)
    kwargs = {"embed": maf_secret_embed(t, uid), "ephemeral": True}
    view = maf_act_view(t, uid)
    if view is not None:
        kwargs["view"] = view
    await interaction.response.send_message(**kwargs)
    t.live[uid] = (interaction, time.monotonic())


# ---- public screens
class MafiaRoleView(GuardedView):
    """Under the night and day messages."""

    def __init__(self, t: MafiaTable, night: bool):
        super().__init__(timeout=None)
        self.t = t
        self.role_button.label = "My role & night action" if night else "My role"

    @discord.ui.button(label="My role", emoji="🎭", style=discord.ButtonStyle.primary)
    async def role_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await maf_show_secret(self.t, interaction)


class MafiaVoteView(GuardedView):
    def __init__(self, t: MafiaTable):
        super().__init__(timeout=None)
        self.t, self.round = t, t.game.round
        for uid in t.game.alive:
            self._add(t.name(uid), uid, discord.ButtonStyle.secondary)
        self._add("Skip", mfa.SKIP, discord.ButtonStyle.primary)
        role = discord.ui.Button(label="My role", emoji="🎭", style=discord.ButtonStyle.primary)

        async def show(interaction: discord.Interaction):
            await maf_show_secret(self.t, interaction)
        role.callback = show
        self.add_item(role)

    def _add(self, label: str, target: int, style) -> None:
        b = discord.ui.Button(label=(label or "?")[:32], style=style)

        async def pressed(interaction: discord.Interaction):
            await self.choose(interaction, target)
        b.callback = pressed
        self.add_item(b)

    async def choose(self, interaction: discord.Interaction, target: int) -> None:
        t = self.t
        try:
            if t.closed or t.game.round != self.round:
                raise mfa.MafiaError("That vote is over.")
            t.game.vote(interaction.user.id, target)
        except mfa.MafiaError as err:
            return await interaction.response.send_message(embed=maf_embed("🗳️ Vote", f"❌ {err}", discord.Color.red()), ephemeral=True)
        await interaction.response.edit_message(embed=maf_vote_embed(t))
        t.live[interaction.user.id] = (interaction, time.monotonic())


def maf_alive_text(t: MafiaTable) -> str:
    return f"**Alive ({len(t.game.alive)}):** " + ", ".join(f"{t.tag(u)}" for u in t.game.alive)


def maf_night_embed(t: MafiaTable) -> discord.Embed:
    return maf_embed(f"🌙 Night {t.game.round}", "The town goes to sleep. **Everyone** press the button below: it shows your role, "
                     "and your night action if you have one. Only you can see it.\n\n"
                     f"{maf_alive_text(t)}\n\nMorning <t:{t.ends}:R>.", discord.Color.dark_blue())


def maf_fate(t: MafiaTable, uid: int) -> str:
    """' They were 🔪 **Mafia**.' when the host turned that on, else nothing."""
    return f" They were {maf_role_text(t.game.role(uid))}." if t.reveal else ""


def maf_dawn_text(t: MafiaTable, result: dict) -> str:
    lines = [f"💀 {t.tag(u)} {'died of an overdose' if t.game.cause.get(u) == 'overdose' else 'was found dead'}.{maf_fate(t, u)}" for u in result["dead"]]
    if not lines:
        lines.append("🕊️ Nobody died last night.")
    if result["saved"]:
        lines.append("💉 A doctor saved someone" + (" else." if result["dead"] else "!"))
    lines += [f"✨ {t.tag(u)} was **revived** and is back in the game!" for u in result["revived"]]
    return "\n".join(lines)


def maf_doctor_notes(t: MafiaTable, result: dict, plans: dict) -> None:
    """Tell each doctor how their night went, the next time they open their role. plans: doctor -> (treatment, target)"""
    t.doctor_notes = {}
    for doctor, (what, target) in plans.items():
        name = t.name(target)
        if what == "heal":
            note = f"your heal went wrong, and **{name}** died of an overdose." if (doctor, target) in result["accidents"] else f"you healed **{name}**."
        elif what == "overdose":
            note = f"you overdosed **{name}**." if target in result["dead"] else f"another doctor saved **{name}** from your overdose."
        else:
            note = f"you revived **{name}**." if target in result["revived"] else f"reviving **{name}** didn't work."
        t.doctor_notes[doctor] = note


def maf_shame_embed(t: MafiaTable, side: str) -> Optional[discord.Embed]:
    """When the town loses, doctors who overdosed someone on purpose are named, even if the victim was revived later."""
    if side == "town" or not t.game.overdosed:
        return None
    lines = [f"🔔 {t.tag(d)} gave {' and '.join(t.tag(v) for v in dict.fromkeys(victims))} a **lethal overdose**, on purpose." for d, victims in t.game.overdosed.items()]
    return maf_embed("☠️ Shame! Shame! Shame!", "\n".join(lines) + "\n\nThe town lost, and it had a doctor like that. Everyone, point and stare.", discord.Color.dark_magenta())


def maf_day_embed(t: MafiaTable, news: str) -> discord.Embed:
    return maf_embed(f"☀️ Day {t.game.round}", f"{news}\n\n{maf_alive_text(t)}\n\nTalk it out! Voting opens <t:{t.ends}:R>. If you're out, please stay quiet.",
                     discord.Color.gold())


def maf_tally_text(t: MafiaTable) -> str:
    rows = []
    for target, voters in t.game.tally().items():
        who_ = "⏭️ Skip" if target == mfa.SKIP else f"{t.tag(target)}"
        rows.append(f"{who_}: **{len(voters)}** ({', '.join(t.name(v) for v in voters)})")
    return "\n".join(rows) or "No votes yet."


def maf_vote_embed(t: MafiaTable) -> discord.Embed:
    g = t.game
    return maf_embed(f"🗳️ Vote {g.round}", "Who's mafia? Tap a name. You can change your vote until time runs out. A tie means nobody goes.\n\n"
                     f"{maf_tally_text(t)}\n\n{len(g.votes)}/{len(g.alive)} voted. Closes <t:{t.ends}:R>.", discord.Color.orange())


def maf_end_embed(t: MafiaTable, side: str) -> discord.Embed:
    title, text, color = MAFIA_WINS[side]
    g = t.game
    won = set(g.winners(side))
    lines = [text, ""] if not t.test else [text, "🧪 Test game, so it doesn't count in anyone's stats.", ""]
    for uid in g.players:
        state = "🚪 left" if uid in g.left else "alive" if g.is_alive(uid) else "💀"
        lines.append(f"{'🏆' if uid in won else '▫️'} {t.tag(uid)} {maf_role_text(g.role(uid))} ({state})")
    e = maf_embed(title, "\n".join(lines), color)
    e.set_footer(text=f"{PREFIX}mafia plays again · {PREFIX}mafia top for the leaderboard")
    return e


# ---- running the game
async def maf_post(t: MafiaTable, embeds: list[discord.Embed], view=None, ping: bool = False) -> None:
    """Send the next screen and take the buttons off the last one."""
    old, old_view = t.message, t.view
    kwargs: dict = {"embeds": embeds, "allowed_mentions": discord.AllowedMentions(users=True) if ping else NO_PINGS}
    if ping:
        kwargs["content"] = " ".join(f"<@{u}>" for u in t.game.players if not maf_is_fake(u))
    if view is not None:
        kwargs["view"] = view
    t.message = await t.channel.send(**kwargs)
    t.view = view
    if old_view is not None:
        old_view.stop()
        try:
            await old.edit(view=None)
        except discord.HTTPException:
            pass


async def maf_fakes_play(t: MafiaTable, passed: float) -> None:
    """Test games: the fake players act and vote at random, a few seconds into each phase."""
    g = t.game
    for u, at in list(t.fake_at.items()):
        if passed < at or not g.is_alive(u) or g.phase == "day":
            continue
        del t.fake_at[u]
        if g.phase == "night":
            role, what = g.role(u), "heal"
            if role == "doctor":
                dead = [x for x in g.targets(u, "revive") if not g.is_alive(x)]
                what = "revive" if dead and random.random() < 0.5 else "overdose" if random.random() < 0.25 else "heal"
            options = dead if what == "revive" else g.targets(u, what)
            if role == "mafia":         # so test games don't end with the mafia killing each other
                options = [x for x in options if g.role(x) != "mafia"]
            if not options:
                continue
            target = mfa.SKIP if role == "vigilante" and random.random() < 0.5 else random.choice(options)
            found = g.pick(u, target, what)
            if role == "mafia":
                await maf_tell_team(t, u, f"🔪 **{g.alias(u)}** picks **{t.name(target)}** tonight.")
            elif found and maf_can_announce(t, u):
                await maf_announce(t, u, f"I checked {t.name(target)}. They're mafia!")
        else:
            leading = [x for x in g.tally() if x not in (u, mfa.SKIP)][:1]     # half follow the crowd, so votes don't always tie
            others = [x for x in g.alive if x != u]
            g.vote(u, leading[0] if leading and random.random() < 0.5 else random.choice(others + [mfa.SKIP]))
            t.dirty = True


async def maf_wait(t: MafiaTable, seconds: float, done=None, at_least: float = 0) -> bool:
    """Wait for the phase to run out, for done() to be true, or for the game to be decided. True when it's decided."""
    start = time.monotonic()
    t.fake_at = {u: random.uniform(2, 9) for u in t.game.alive if maf_is_fake(u)}
    while True:
        if t.game.winner():
            return True
        passed = time.monotonic() - start
        if passed >= seconds or (done is not None and passed >= at_least and done()):
            return False
        if t.test:
            await maf_fakes_play(t, passed)
        if t.dirty:
            t.dirty = False
            await maf_edit(t, embed=maf_vote_embed(t))
        await asyncio.sleep(min(MAFIA_TICK, max(0.01, seconds - passed)))


# ---- the mafia's secret chat (message texts are never logged or saved)
async def maf_show_live(t: MafiaTable, uid: int, text: str) -> bool:
    """Show something privately in the channel. Only works for someone who pressed a button in the last 14 minutes."""
    press, when = t.live.get(uid, (None, 0.0))
    if press is None or time.monotonic() - when >= MAFIA_LIVE_SECONDS:
        return False
    kwargs = {"view": MafiaTalkView(t, "Reply")} if maf_can_talk(t, uid) else {}
    try:
        await press.followup.send(embed=maf_embed("", text, discord.Color.dark_red()), ephemeral=True, **kwargs)
        return True
    except discord.HTTPException:
        t.live.pop(uid, None)
        return False


async def maf_send_dm(t: MafiaTable, uid: int, text: str) -> bool:
    try:
        user = bot_client.get_user(uid) or await bot_client.fetch_user(uid)
        await user.send(embed=maf_embed("", f"{text}\n\n-# Mafia in <#{t.channel_id}>. You can answer here.", discord.Color.dark_red()), allowed_mentions=NO_PINGS)
        return True
    except (discord.HTTPException, AttributeError):
        return False


async def maf_reach(t: MafiaTable, uid: int, text: str) -> bool:
    """Get something to one mafia member the way they picked: in the channel, by DM, or both. The other way is the backup."""
    if maf_is_fake(uid):
        return False
    how = t.how.get(uid, "channel")
    if how == "both":
        ok = any(await asyncio.gather(maf_show_live(t, uid, text), maf_send_dm(t, uid, text)))
    elif how == "dm":
        ok = await maf_send_dm(t, uid, text) or await maf_show_live(t, uid, text)
    else:
        ok = await maf_show_live(t, uid, text) or await maf_send_dm(t, uid, text)
    (t.missed.discard if ok else t.missed.add)(uid)
    return ok


async def maf_tell_team(t: MafiaTable, sender: int, text: str) -> int:
    """Send something to every other mafia member. Returns how many got it."""
    if not t.team_chat:
        return 0
    t.chat = (t.chat + [text[:300]])[-6:]
    others = [u for u in t.game.mafia(alive_only=False) if u != sender and u not in t.game.left]
    return sum(await asyncio.gather(*(maf_reach(t, u, text) for u in others)))


async def maf_say(t: MafiaTable, uid: int, text: str) -> tuple[bool, str]:
    """A mafia member writes to the team. Returns (sent, what to tell them)."""
    text = text.strip()
    if not t.team_chat or t.closed:
        return False, "That game is over."
    if not t.game.is_alive(uid):
        return False, "💀 You're out, so you can't talk to your team any more. You can still read along."
    if not text:
        return False, "I can only pass on text."
    if len(t.game.mafia(alive_only=False)) < 2:
        return False, "You're the only mafia member, so there's nobody to tell."
    others = [u for u in t.game.mafia() if u != uid]
    now = time.monotonic()
    if now - t.last_said.get(uid, -10.0) < 1.0:
        return False, "⏳ Slow down a little. That one wasn't sent."
    t.last_said[uid] = now
    await maf_tell_team(t, uid, f"💬 **{t.game.alias(uid)}:** {text[:1800]}")
    fakes = [u for u in others if maf_is_fake(u)]
    if fakes:                       # test games: a fake teammate answers, so both directions can be checked
        reply = f"💬 **{t.game.alias(fakes[0])}:** Got it! (test reply)"
        t.chat = (t.chat + [reply])[-6:]
        await maf_reach(t, uid, reply)
    missed = [u for u in others if u in t.missed]
    if missed:
        return True, ("⚠️ " + ", ".join(f"**{t.game.alias(u)}**" for u in missed) + " hasn't opened their role lately and has DMs closed. "
                      "They'll see it the next time they press the role button.")
    return True, "✅ Sent to the other mafia."      # the same text when they're all out, so it doesn't give that away


def maf_open_chat(t: MafiaTable) -> str:
    """Start the mafia chat (only when there are at least two). Returns a line about it for the first message."""
    if len(t.game.mafia()) < 2:
        return "There's only one mafia member with this many players, so there's no mafia chat. It starts at 7 players."
    t.team_chat = True
    return "💬 The mafia don't know who the others are, but they can message each other anonymously with the button below."


def maf_team_table(uid: int) -> Optional[MafiaTable]:
    """The running game where this person is mafia. One where they're alive comes first."""
    found = [t for t in mafia_tables.values() if t.game is not None and not t.closed and t.team_chat and t.game.role(uid) == "mafia" and uid not in t.game.left]
    return next((t for t in found if t.game.is_alive(uid)), found[0] if found else None)


async def maf_dm_message(message) -> None:
    """Someone wrote to the bot in DMs. If they're mafia in a running game, pass it to their team."""
    uid = message.author.id
    t = maf_team_table(uid)
    if t is None or block_message(uid):
        return
    ok, note = await maf_say(t, uid, message.content or "")
    try:
        if ok and note.startswith("✅"):
            await message.add_reaction("✅")
        else:
            await message.channel.send(embed=maf_embed("", note, discord.Color.greyple()))
    except discord.HTTPException:
        pass


async def maf_run(t: MafiaTable) -> None:
    """The whole game, from the first night to the winner."""
    g = t.game
    try:
        note = maf_open_chat(t)
        if t.room:
            missing = maf_room_missing(t.channel)
            note += "\n\n🤫 Only living players can talk here until the game ends." if not missing else (
                "\n\n⚠️ I can't fully silence people who are out. I need: " + ", ".join(missing) + ".")
            note = note.strip()
        report = [maf_embed("🎭 Roles are dealt", f"{maf_setup_text(len(g.players))}\n" + ("Roles are shown when someone goes out." if t.reveal else "Nobody's role is shown until the game ends.") + (f"\n\n{note}" if note else ""))]
        first = True
        while True:
            t.ends = int(time.time() + MAFIA_NIGHT)
            await maf_post(t, report + [maf_night_embed(t)], MafiaRoleView(t, night=True), ping=first)
            first = False
            if await maf_wait(t, MAFIA_NIGHT, g.night_done, MAFIA_MIN_NIGHT):
                break
            plans = {u: (g.treatments[u], g.picks[u]) for u in g.alive if g.role(u) == "doctor" and u in g.picks}
            result = g.end_night()
            maf_doctor_notes(t, result, plans)
            news = maf_dawn_text(t, result)
            if g.winner():
                report = [maf_embed(f"☀️ Day {g.round}", news, discord.Color.gold())]
                await maf_post(t, report)
                break
            day = min(MAFIA_DAY, MAFIA_TEST_DAY) if t.test else MAFIA_DAY
            await maf_mute(t, result["dead"])
            if t.room and result["revived"]:
                await maf_unmute(t.channel_id, result["revived"])
            t.ends = int(time.time() + day)
            await maf_post(t, [maf_day_embed(t, news)], MafiaRoleView(t, night=False))
            if await maf_wait(t, day):
                break
            g.start_vote()
            t.ends = int(time.time() + MAFIA_VOTE)
            await maf_post(t, [maf_vote_embed(t)], MafiaVoteView(t))
            if await maf_wait(t, MAFIA_VOTE, g.vote_done, 3 * MAFIA_TICK):
                break
            tally = maf_tally_text(t)
            out = g.end_vote()
            verdict = f"⚖️ {t.tag(out)} was voted out.{maf_fate(t, out)}" if out else "🤷 Nobody was voted out."
            report = [maf_embed("🗳️ The votes are in", f"{tally}\n\n{verdict}", discord.Color.orange())]
            if g.winner():
                await maf_post(t, report)
                break
            if out and not maf_is_fake(out):
                await maf_mute(t, [out])
            if g.quiet_rounds >= 2:
                maf_close(t)
                await maf_post(t, report + [maf_embed("🔪 Mafia", "Nobody has done anything for two rounds, so the game was ended. It doesn't count in anyone's stats.")])
                return
        side = g.winner()
        maf_close(t)
        shame = maf_shame_embed(t, side)
        await maf_post(t, [maf_end_embed(t, side)] + ([shame] if shame else []))
        if t.test:
            return
        try:
            mafia_stats.record(g, side)
            period_stats.record_team("mafia", g.players, g.winners(side))
        except Exception as err:
            note_error("mafia stats", err)
    except asyncio.CancelledError:
        raise
    except Exception as err:
        note_error("mafia", err, f"channel {t.channel_id}")
        try:
            await t.channel.send(embed=maf_embed("🔪 Mafia", "Something went wrong, so the game was ended. It doesn't count in anyone's stats.", discord.Color.red()))
        except discord.HTTPException:
            pass
    finally:
        maf_close(t)
        if t.room:
            await maf_unmute(t.channel_id)
        t.team_chat, t.chat, t.live = False, [], {}


async def maf_stop(t: MafiaTable, why: str) -> None:
    """End a lobby or game without a winner."""
    maf_close(t)
    if t.task is not None:
        t.task.cancel()
    await maf_edit(t, view=None)
    try:
        await t.channel.send(embed=maf_embed("🔪 Mafia", why), allowed_mentions=NO_PINGS)
    except discord.HTTPException:
        pass


maf_stopping: set = set()     # keeps the tasks below alive until they finish


def maf_stop_later(t: MafiaTable, why: str) -> None:
    """Same as maf_stop, for code that can't wait. The channel is free right away."""
    maf_close(t)
    task = asyncio.create_task(maf_stop(t, why))
    maf_stopping.add(task)
    task.add_done_callback(maf_stopping.discard)


async def maf_walk_out(t: MafiaTable, uid: int) -> Optional[str]:
    """Leave a lobby or a running game. Returns an error text, or None."""
    if t.game is None:
        error = maf_lobby_leave(t, uid)
        if error:
            return error
        if t.closed:
            await maf_edit(t, embed=maf_embed("🔪 Mafia lobby", "The lobby was closed."), view=None)
        else:
            await maf_edit(t, embed=maf_lobby_embed(t))
        return None
    if not t.game.leave(uid):
        return "❌ You're not playing (or you're already out)."
    t.dirty = t.game.phase == "vote"
    try:
        await t.channel.send(embed=maf_embed("🚪 Someone left", f"{t.tag(uid)} walked out.{maf_fate(t, uid)}", discord.Color.greyple()),
                             allowed_mentions=NO_PINGS)
    except discord.HTTPException:
        pass
    if not t.closed and not t.game.winner():
        await maf_mute(t, [uid])
        if t.closed:                # the game ended while we were muting them
            await maf_unmute(t.channel_id)
    return None


async def maf_remove_everywhere(uid: int) -> int:
    """Used when someone is banned from the bot."""
    t = maf_in_use(uid)
    return 1 if t is not None and await maf_walk_out(t, uid) is None else 0


# ---- text pages
def maf_rules_text() -> str:
    lines = [f"**Mafia rules**\n{mfa.MIN_PLAYERS} to {mfa.MAX_PLAYERS} players. A few are secretly mafia. Everyone else is town and has to find them.\n",
             f"🌙 **Night ({MAFIA_NIGHT}s):** special roles act in private.", f"☀️ **Day ({MAFIA_DAY}s):** see who died, then argue.",
             f"🗳️ **Vote ({MAFIA_VOTE}s):** tap a name or skip. Most votes is out, and a tie means nobody goes.\n", "**Roles**"]
    lines += [f"{emoji} **{name}**: {about}" for name, emoji, _s, about in mfa.ROLES.values()]
    risk = ", ".join(f"{round(100 * r)}%" for r in mfa.HEAL_RISK[1:])
    lines += [f"\n**The doctor**\n💉 Healing the same person several nights in a row can kill them: {risk} from the 2nd night on.\n"
              f"🪞 Healing yourself always has at least a {round(100 * mfa.SELF_HEAL_RISK)}% chance of killing you.\n"
              "✨ Reviving works on anyone who's out, but each doctor can only do it once per game. Picking someone who's alive doesn't use it up.\n"
              f"☠️ A doctor who overdosed someone on purpose only has a {round(100 * mfa.REVIVE_CHANCE_GUILTY)}% chance to revive overdose victims. If the town loses, they're named and shamed.",
              "\n**The mafia**\nEvery mafia member gets their own kill each night, so agree on different people. If two pick the same person, only that one dies. They don't know each other. From 7 players they can press **Message team** in their role window to talk as \"Mafia 1\", \"Mafia 2\"... "
              "Server admins can't see it. Each of them picks with **Get messages** if they want the messages in the channel, by DM or both, and they can write either way.",
              "\nThe host picks in the lobby if dead players' roles are shown or stay hidden.",
              "\n**Winning**", "Town wins when every mafia member is out. The mafia win when they're at least half of who's left. The jester wins by being voted out, and that ends the game.",
              "\n**Who's in the game**"]
    lines += [f"{a}-{b} players: {maf_setup_text(a).split(' · 🧑')[0]}" for a, b in ((5, 6), (7, 9), (10, 12), (13, 15))]
    lines.append("Everyone else is a villager.")
    return "\n".join(lines)


def maf_board_text() -> str:
    rows = mafia_stats.board()
    if not rows:
        return "**Mafia leaderboard**\nNo finished games yet. Start one with `" + f"{PREFIX}mafia`."
    return "**Mafia leaderboard**\n" + "\n".join(f"{n}. <@{u}>: {w} win{'s' if w != 1 else ''} in {g} game{'s' if g != 1 else ''} ({round(100 * w / g)}%)"
                                                for n, (u, w, g) in enumerate(rows, 1))


def maf_stats_text(uid: int) -> str:
    s = mafia_stats.get(uid)
    if not s["games"]:
        return f"**Mafia stats**\n<@{uid}> hasn't finished a Mafia game yet."
    lines = [f"**Mafia stats**\n<@{uid}>: {s['wins']} wins in {s['games']} games ({round(100 * s['wins'] / s['games'])}%)"]
    for key, label in (("town", "🏘️ As town"), ("mafia", "🔪 As mafia"), ("jester", "🃏 As jester")):
        games_, wins_ = s[key]
        if games_:
            lines.append(f"{label}: {wins_} won of {games_}")
    return "\n".join(lines)


def maf_history_text(uid: int) -> str:
    rows = mafia_stats.for_user(uid)
    if not rows:
        return f"**Mafia history**\n<@{uid}> hasn't finished a Mafia game yet."
    lines = []
    for r in rows:
        side = {"town": "town won", "mafia": "mafia won", "jester": "the jester won"}[r["winner"]]
        lines.append(f"<t:{r['t']}:R> {'✅ Won' if uid in r['won'] else '❌ Lost'} as {maf_role_text(r['roles'][str(uid)])} ({side}, {len(r['roles'])} players)")
    return f"**Mafia history**\n<@{uid}>'s last {len(rows)} games:\n" + "\n".join(lines)


# ---- commands
MAFIA_WORDS = {"join", "leave", "start", "end", "rules", "top", "lb", "leaderboard", "stats", "history", "test", "testchat", "channel"}


async def maf_command(channel, guild_id: int, uid: int, name: str, rest: str, is_mod: bool = False) -> Optional[discord.Embed]:
    """Everything `P mafia ...` does. Returns the embed to answer with, or None when the lobby itself is the answer."""
    words = rest.split()
    word = words[0].lower() if words else ""
    bad = discord.Color.red()
    t = mafia_tables.get(channel.id)
    if word in ("rules", "top", "lb", "leaderboard", "stats", "history"):
        if word in ("stats", "history"):
            target = parse_user(words[1]) if len(words) > 1 else uid
            if target is None:
                return maf_embed("🔪 Mafia", f"❌ Say whose: `{PREFIX}mafia {word} @user`, or leave it empty for yours.", bad)
            text = maf_stats_text(target) if word == "stats" else maf_history_text(target)
        elif word == "rules":
            text = maf_rules_text()
        else:
            period = period_word(words[1]) if len(words) > 1 else None
            text = period_board_text("mafia", period) if period else maf_board_text()
        return info_embeds(text)[0]
    if word == "testchat":
        return await maf_test_chat(channel, guild_id, uid, name, words[1:])
    if word == "test":
        return await maf_test(channel, guild_id, uid, name, words[1:])
    if word == "":
        if t is not None:
            return maf_embed("🔪 Mafia", "A game is already running here." if t.game else f"There's already a lobby here. Press **Join** on it or type `{PREFIX}mafia join`.")
        error = maf_wrong_room(guild_id, channel.id) or channel_block(channel.id, "mafia")
        other = maf_in_use(uid)
        if error is None and other is not None:
            error = f"❌ You're already in a Mafia game in <#{other.channel_id}>. Leave it first."
        if error:
            return maf_embed("🔪 Mafia", error, bad)
        t = MafiaTable(channel, guild_id, uid, name)
        mafia_tables[channel.id] = t      # taken before the first await, so two people can't open two lobbies
        t.view = MafiaLobbyView(t)
        try:
            t.message = await channel.send(embed=maf_lobby_embed(t), view=t.view, allowed_mentions=NO_PINGS)
        except discord.HTTPException:
            maf_close(t)
            raise
        return None
    if word not in MAFIA_WORDS:
        return maf_embed("🔪 Mafia", f"❌ I don't know that one. `{PREFIX}commands mafia` lists the Mafia commands.", bad)
    if t is None:
        return maf_embed("🔪 Mafia", f"There's no Mafia lobby or game here. Open one with `{PREFIX}mafia`.", bad)
    if word == "join":
        error = maf_join(t, uid, name)
        if error is None:
            await maf_edit(t, embed=maf_lobby_embed(t))
            return maf_embed("🔪 Mafia", f"<@{uid}> joined ({len(t.players)}/{mfa.MAX_PLAYERS}).", discord.Color.green())
    elif word == "leave":
        started = t.game is not None
        error = await maf_walk_out(t, uid)
        if error is None:
            return None if started else maf_embed("🔪 Mafia", f"<@{uid}> left the lobby.")
    elif word == "start":
        error = maf_begin(t, uid)
        if error is None:
            await maf_edit(t, embed=maf_started_embed(t), view=None)
            return None
    else:  # end
        if uid not in (t.host, OWNER_ID) and not is_mod:
            error = "❌ Only the host or a moderator can end it."
        else:
            await maf_stop(t, f"<@{uid}> ended the game. It doesn't count in anyone's stats." if t.game else f"<@{uid}> closed the lobby.")
            return None
    return maf_embed("🔪 Mafia", error, bad)


def maf_test_args(words: list[str]) -> Optional[tuple[int, Optional[str], bool]]:
    """`test [players] [your role] [reveal]` in any order -> (players, role, reveal), or None when it isn't that."""
    n, role, reveal = None, None, False
    for w in words:
        if w.isdigit() and n is None:
            n = int(w)
        elif w.lower() in mfa.ROLES and role is None:
            role = w.lower()
        elif w.lower() == "reveal":
            reveal = True
        else:
            return None
    if n is None:
        n = {"jester": 10, "vigilante": 13}.get(role, 7)
    return n, role, reveal


async def maf_test(channel, guild_id: int, uid: int, name: str, words: list[str]) -> Optional[discord.Embed]:
    """The bot owner alone against fake players. Starts right away."""
    bad = discord.Color.red()
    if uid != OWNER_ID:
        return maf_embed("🔪 Mafia", "hahahahaha loser", bad)
    parsed = maf_test_args(words)
    if parsed is None:
        return maf_embed("🔪 Mafia", f"❌ Use `{PREFIX}mafia test [players] [role] [reveal]`, like `{PREFIX}mafia test 10 jester`.", bad)
    n, role, reveal = parsed
    error = maf_wrong_room(guild_id, channel.id) or channel_block(channel.id, "mafia")
    other = maf_in_use(uid)
    if error is None and other is not None:
        error = f"❌ You're already in a Mafia game in <#{other.channel_id}>. Leave it first."
    if error is None and not mfa.MIN_PLAYERS <= n <= mfa.MAX_PLAYERS:
        error = f"❌ Pick {mfa.MIN_PLAYERS} to {mfa.MAX_PLAYERS} players."
    if error is None and role is not None and role not in mfa.role_list(n):
        error = f"❌ There's no {mfa.ROLES[role][0].lower()} with {n} players."
    if error:
        return maf_embed("🔪 Mafia", error, bad)
    t = MafiaTable(channel, guild_id, uid, name)
    t.test, t.reveal = True, reveal
    for i in range(1, n):
        t.players.append(i)
        t.names[i] = f"Bot {i}"
    mafia_tables[channel.id] = t
    game = mfa.MafiaGame(t.players)
    if role is not None:      # swap roles with whoever got it
        holder = next(u for u in t.players if game.roles[u] == role)
        game.roles[holder], game.roles[uid] = game.roles[uid], role
    t.game = game
    t.task = asyncio.create_task(maf_run(t))
    return maf_embed("🧪 Mafia test game", f"You and {n - 1} fake players. They act and vote at random, days are {MAFIA_TEST_DAY} seconds, "
                     f"and nothing counts in stats. `{PREFIX}mafia end` stops it.")


MAFIA_CHAT_TEST_SECONDS = 600


async def maf_test_chat(channel, guild_id: int, uid: int, name: str, words: list[str]) -> Optional[discord.Embed]:
    """`P mafia testchat @user`: the bot owner and one real person as the two mafia, with only the secret chat. No nights, votes or stats."""
    bad = discord.Color.red()
    if uid != OWNER_ID:
        return maf_embed("🔪 Mafia", "hahahahaha loser", bad)
    other = parse_user(words[0]) if len(words) == 1 else None
    if other is None:
        return maf_embed("🔪 Mafia", f"❌ Say who to test with: `{PREFIX}mafia testchat @user`.", bad)
    error = channel_block(channel.id, "mafia")
    if other == uid or (bot_client is not None and other == getattr(getattr(bot_client, "user", None), "id", 0)):
        error = "❌ Pick another person, not yourself or me."
    elif block_message(other):
        error = "❌ That person is banned from the bot, so their buttons won't work."
    for person in (uid, other):
        busy = maf_in_use(person)
        if error is None and busy is not None:
            error = f"❌ <@{person}> is already in a Mafia game in <#{busy.channel_id}>."
    if error:
        return maf_embed("🔪 Mafia", error, bad)
    t = MafiaTable(channel, guild_id, uid, name)
    t.test, t.room = True, False        # nobody gets muted for this
    mafia_tables[channel.id] = t        # taken before the first await
    try:
        t.names[other] = await maf_member_name(getattr(channel, "guild", None), other)
        t.players += [other, 1, 2, 3, 4, 5]
        t.names.update({i: f"Bot {i}" for i in range(1, 6)})
        t.game = mfa.MafiaGame(t.players)
        t.game.roles = {u: "mafia" if u in (uid, other) else "villager" for u in t.players}
        t.game.phase = "day"            # so the role window only has the chat button
        t.team_chat = True
        t.ends = int(time.time() + MAFIA_CHAT_TEST_SECONDS)
        await maf_post(t, [maf_embed("🧪 Mafia chat test", f"<@{uid}> and <@{other}> are the two mafia. This only tests the secret chat.\n\n"
                                     "1. Both press **My role**, then **Message team**.\n"
                                     "2. Whatever you write shows up for the other one, right here, and nobody else can see it.\n"
                                     "3. To use DMs, press **Get messages** in your role window until it says what you want. You can also just write to me in DMs at any time.\n\n"
                                     f"Ends <t:{t.ends}:R>, or with `{PREFIX}mafia end`.")], MafiaRoleView(t, night=False), ping=True)
    except discord.HTTPException:
        maf_close(t)
        raise
    t.task = asyncio.create_task(maf_run_chat_test(t))
    return None


async def maf_run_chat_test(t: MafiaTable) -> None:
    try:
        await maf_wait(t, MAFIA_CHAT_TEST_SECONDS, lambda: len(t.game.mafia()) < 2)
        maf_close(t)
        await maf_post(t, [maf_embed("🧪 Mafia chat test", "The test is over.")])
    except discord.HTTPException:
        pass
    finally:
        maf_close(t)
        t.team_chat, t.chat, t.live = False, [], {}


async def maf_member_name(guild, uid: int) -> str:
    """Someone's name when the message doesn't carry it (`P as @user mafia join`)."""
    try:
        return (await guild.fetch_member(uid)).display_name
    except (discord.HTTPException, AttributeError):
        return await profile_name(guild, uid)


async def mafia_prefix(message, uid: int, rest: str) -> None:
    name = getattr(message.author, "display_name", None)
    if not isinstance(name, str):
        name = await maf_member_name(message.guild, uid)
    is_mod = getattr(message, "owner_proxy", False) is True
    if not is_mod and rest.strip().lower() == "end":
        is_mod = getattr(message.channel.permissions_for(message.author), "manage_messages", False) is True
    words = rest.split(None, 1)
    if words and words[0].lower() == "channel":
        can = can_switch_games(uid, getattr(message.author, "guild_permissions", None), is_mod)
        e = maf_room_command(message.guild, uid, can, words[1] if len(words) > 1 else "")
    else:
        e = await maf_command(message.channel, getattr(message.guild, "id", 0) or 0, uid, name, rest, is_mod)
    if e is not None:
        e.set_footer(text=footer_for(message.author))
        await message.channel.send(embed=e, allowed_mentions=NO_PINGS)
