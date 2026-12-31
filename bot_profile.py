# `P profile`: a picture with a player's results, which they can style with their own pictures and colours.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
# The drawing is in profilecard.py, the settings and uploaded pictures in profilestore.py.

import hashlib
import json

import customroles as crl
import profilecard
import profilestore

profile_store = profilestore.ProfileStore(PROFILES_PATH, os.environ.get("PROFILE_DIR", "profile_pictures"))
profile_lock = asyncio.Semaphore(1)     # one picture at a time, so a small host doesn't run out of memory
PROFILE_ACCENTS = {"pocho": (168, 120, 255), "chess": (255, 206, 84), "4row": (255, 102, 112), "ttt": (96, 220, 140),
                   "bs": (94, 178, 255), "ms": (255, 160, 80), "mafia": (235, 80, 120), "puzzle": (120, 230, 230)}
PROFILE_UPLOAD_BYTES = 10 * 1024 * 1024
PROFILE_UPLOAD_SECONDS = 15
profile_uploaded: dict[int, float] = {}
PROFILE_PART_NAMES = {"outline": "Outlines", "name": "Name", "title": "Title", "text": "Game names and details", "numbers": "Win counts", "panels": "Panels"}
PROFILE_PART_ALIASES = {"outlines": "outline", "border": "outline", "borders": "outline", "number": "numbers", "wins": "numbers", "panel": "panels", "stats": "text"}
PROFILE_DRAWING = 2         # raise this when the drawing changes, so old finished cards aren't reused
PROFILE_WORDS = {"edit", "background", "bg", "icon", "title", "color", "colour", "colors", "colours", "opacity", "box", "reset", "help", "clear", "block", "unblock",
                 "new", "list", "use", "switch", "rename", "delete", "prices"}


PROFILE_PRICES = {"new": 3000, "edit": 1000, "gif": 5000}      # P coins, only while `P profile prices on`. `P shop price` changes them; "gif" is on top of the others
PROFILE_FREE = 2 * 3600         # seconds of free changes after making a custom profile
PROFILE_EDIT = 30 * 60          # seconds that one payment opens


# ---------------- what custom profiles cost
class ProfileCost(Exception):
    """This needs P coins first. kind: "new", "edit" or "gif"."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def profile_charging() -> bool:
    return flags.get("profile_prices")


def profile_need(uid: int, upload: bool = False) -> Optional[str]:
    """What has to be paid before the profile in use can be changed, or None."""
    now = profile_store.active(uid)
    if not profile_charging():
        return None
    if not now["custom"]:
        return "new" if upload else None        # uploads only go on custom profiles
    return None if now["until"] > time.time() else "edit"


def profile_span(seconds: int) -> str:
    """"2 hours", "90 minutes", "1 hour"."""
    n, unit = (seconds // 3600, "hour") if seconds >= 3600 and seconds % 3600 == 0 else (seconds // 60, "minute")
    return _plural(n, unit)


def profile_full_text() -> str:
    return f"You already have {profilestore.MAX_CUSTOM} custom profiles, which is the most. Delete one with `{PREFIX}profile delete <name>`."


def profile_pay(uid: int, kind: str, name: str = "", copy: bool = False, shown: Optional[int] = None) -> Optional[str]:
    """Take the P coins and hand over what they pay for. Returns an error text, or None."""
    if kind == "new" and profile_store.full(uid):
        return profile_full_text()
    if kind != "new" and (not profile_store.active(uid)["custom"] or (profile_need(uid) is None if kind == "edit" else profile_store.active(uid)["gif"])):
        return None                     # already paid, or they switched to the normal profile meanwhile
    if shown is not None and profile_charging() and PROFILE_PRICES[kind] != shown:
        return "The price changed just now, so nothing was paid. Try again."
    if profile_charging() and not coins.spend(uid, PROFILE_PRICES[kind]):
        return f"That costs {coin_text(PROFILE_PRICES[kind])} and you have {coin_text(coins.balance(uid))}. `{PREFIX}coins help` tells you how to earn more."
    if kind == "new":
        profile_store.create(uid, name, PROFILE_FREE, copy)
    elif kind == "edit":
        profile_store.change_active(uid, until=time.time() + PROFILE_EDIT)
    else:
        profile_store.change_active(uid, gif=True)
    return None


def profile_time_text(uid: int) -> str:
    """How long changes are free, for the profile in use."""
    now = profile_store.active(uid)
    if not now["custom"] or not profile_charging():
        return ""
    return f"Changes are free until <t:{int(now['until'])}:t>." if now["until"] > time.time() else f"Changes cost {coin_text(PROFILE_PRICES['edit'])}."


class ProfilePayView(GuardedView):
    """Asks before taking P coins, then carries on with what they wanted."""

    def __init__(self, uid: int, kind: str, name: str, copy: bool, then):
        super().__init__(timeout=120)
        self.uid, self.kind, self.name, self.copy, self.then, self.message = uid, kind, name, copy, then, None
        self.profile = profile_store.active(uid)["id"]
        self.price = PROFILE_PRICES[kind]
        self.pay.label = f"Pay {self.price:,}"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.uid:
            await interaction.response.send_message(embed=profile_embed("This isn't your payment.", "bad"), ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Pay", style=discord.ButtonStyle.success)
    async def pay(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.is_finished():
            return
        self.stop()             # before anything else, so a double tap can't pay twice
        if profile_store.active(self.uid)["id"] != self.profile:
            error = "You switched to another profile, so nothing was paid. Try again."
        else:
            error = profile_pay(self.uid, self.kind, self.name, self.copy, self.price)
        text = f"❌ {error}" if error else {
            "new": f"✅ **{discord.utils.escape_markdown(profile_store.active(self.uid)['name'])}** is yours. {profile_time_text(self.uid)}",
            "edit": f"✅ Unlocked. {profile_time_text(self.uid)}", "gif": "✅ This profile can have GIFs now."}[self.kind]
        await interaction.response.edit_message(embed=profile_embed(text, "bad" if error else "ok"), view=None)
        if not error:
            await self.then()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(embed=profile_embed("Cancelled. Nothing was paid."), view=None)

    async def on_timeout(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(embed=profile_embed("Nobody pressed Pay in time, so nothing was paid."), view=None)
            except discord.HTTPException:
                pass


async def profile_ask(send, uid: int, kind: str, then, name: str = "", copy: bool = False) -> None:
    """Show the price with a Pay button. `then` runs after paying. While prices are off it all just happens."""
    async def say(text: str, bad: bool = False, **kwargs):
        return await send(embed=profile_embed(text, "bad" if bad else "info"), allowed_mentions=NO_PINGS, **kwargs)
    if not profile_charging():
        error = profile_pay(uid, kind, name, copy)
        if error:
            return await say(f"❌ {error}", True) and None
        return await then()
    if kind == "new" and profile_store.full(uid):
        return await say(f"❌ {profile_full_text()}", True) and None
    price, have = PROFILE_PRICES[kind], coins.balance(uid)
    now = discord.utils.escape_markdown(profile_store.active(uid)["name"])
    text = {"new": f"A new custom profile costs {coin_text(price)}. You can change it for free for the first {profile_span(PROFILE_FREE)}. "
                   f"After that, {profile_span(PROFILE_EDIT)} of changes cost {coin_text(PROFILE_PRICES['edit'])}.",
            "edit": f"The free time for **{now}** is over. {coin_text(price)} lets you change everything on it for {profile_span(PROFILE_EDIT)}.",
            "gif": f"Using GIFs costs {coin_text(price)} extra. You pay it once, and then **{now}** can have as many as you like."}[kind] + f"\n\nYou have {coin_text(have)}."
    if have < price:
        return await say(f"{text} You need {price - have:,} more.", True) and None
    view = ProfilePayView(uid, kind, name, copy, then)
    view.message = await say(text, view=view)


# ---------------- what the card says
def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _duel_row(game: str, accent: str, e: dict) -> dict:
    parts = [f"{e['losses']} lost"] + ([f"{e['draws']} drawn"] if e["draws"] else [])
    return {"game": game, "accent": PROFILE_ACCENTS[accent], "value": _plural(e["wins"], "win"),
            "detail": ", ".join(parts) if any(e.values()) else "No games yet"}


def profile_card_data(guild_id: int, uid: int, name: str, fallback: str = "") -> dict:
    """Everything the card shows, as plain data. Cheap to gather; only the drawing is slow."""
    st, rk = history.stats(guild_id, uid), ratings.stats(uid)
    pocho_games, pocho_wins = st["games"] + rk["games"], st["wins"] + rk["wins"]        # casual here, and ranked everywhere
    chess_, four, ttt, bs = chess_stats.get(uid), fr_stats.get(uid), ttt_kit.stats.get(uid), bs_kit.stats.get(uid)
    mines, best = mine_stats.get(uid), None
    mines_games = sum(e["games"] for e in mines.values())
    mines_wins = sum(e["wins"] for e in mines.values())
    for level in ms.LEVELS:             # easy to hard, so the hardest one with a time stays
        if (mines.get(level) or {}).get("best") is not None:
            best = f"best {level} {ms.format_time(mines[level]['best'])}"
    maf, puz = mafia_stats.get(uid), puzzle_stats.data["players"].get(str(int(uid)), {})
    solved, streak = puz.get("solved", 0), puzzle_stats.streak(uid)
    sides = [f"{maf[k][1]} as {k}" for k in ("town", "mafia", "jester") if maf[k][1]]
    stats = [
        {"game": "Pocho", "accent": PROFILE_ACCENTS["pocho"], "value": _plural(pocho_wins, "win"),
         "detail": f"{_plural(pocho_games, 'game')}, {round(100 * pocho_wins / pocho_games)}% won" if pocho_games else "No games yet"},
        _duel_row("Chess", "chess", chess_), _duel_row("4 in a Row", "4row", four), _duel_row("Tic-Tac-Toe", "ttt", ttt),
        _duel_row("Battleship", "bs", bs),
        {"game": "Minesweeper", "accent": PROFILE_ACCENTS["ms"], "value": _plural(mines_wins, "win"),
         "detail": (best or _plural(mines_games, "game")) if mines_games else "No games yet"},
        {"game": "Mafia", "accent": PROFILE_ACCENTS["mafia"], "value": _plural(maf["wins"], "win"),
         "detail": (", ".join(sides) or _plural(maf["games"], "game")) if maf["games"] else "No games yet"},
        {"game": "Puzzles", "accent": PROFILE_ACCENTS["puzzle"], "value": f"{solved} solved",
         "detail": f"{streak}-day streak" if streak else "No streak" if solved else "None solved yet"},
    ]
    wins = pocho_wins + chess_["wins"] + four["wins"] + ttt["wins"] + bs["wins"] + mines_wins + maf["wins"]
    title = ratings.rank_name(uid) if rk["games"] else next(t for n, t in ((200, "Legend"), (75, "Veteran"), (15, "Regular"), (0, "Newcomer")) if wins >= n)
    badges = [kind for kind, earned in (
        ("legend", wins >= 200), ("winner", wins >= 25), ("grandmaster", chess_["wins"] >= 25), ("godfather", maf["wins"] >= 10),
        ("minesweeper", mines_wins >= 25), ("solver", solved >= 25), ("streak", streak >= 7), ("tester", roles.has("tester", uid))) if earned]
    if "tester" in badges[5:]:          # only five fit, and testers were given theirs by hand
        badges = badges[:4] + ["tester"]
    return {"name": name, "fallback": fallback, "title": title, "badges": badges[:5], "stats": stats, "coins": coins.balance(uid)}


# ---------------- pictures
def profile_picture(name: Optional[str]) -> Optional[bytes]:
    """An uploaded picture; fetched from the backup if the host lost it. Runs in a thread."""
    data = profile_store.read(name)
    if data is None and name and backup.enabled:
        try:
            os.makedirs(profile_store.folder, exist_ok=True)
            if backup.restore_file(profile_store.file_path(name)):
                data = profile_store.read(name)
        except (BackupError, OSError) as err:
            note_error("profile picture", err)
    return data


def backup_profile_pictures() -> list[str]:
    """Upload pictures that aren't in the backup yet. Each one is sent once. Runs in a thread."""
    done = []
    for name in profile_store.unsaved()[:40]:
        path = profile_store.file_path(name)
        if os.path.exists(path):
            backup.put_file(path)
            done.append(name)
    if done:
        profile_store.mark_saved(done)
    return done + panel_backup_pictures()


def _profile_draw(uid: int, card: dict, look: dict, avatar: Optional[bytes], still: bool) -> bytes:
    """The finished picture: a GIF when the background or icon moves (unless `still`), else a PNG. Runs in a thread."""
    key = hashlib.sha256(json.dumps([PROFILE_DRAWING, card, look], sort_keys=True, default=str).encode() + (avatar or b"")).hexdigest()[:16]
    look["background"] = ((profile_picture(look.get("bg_file")) if look.get("background") == "upload" else look.get("background")) or "midnight")
    look["icon"] = sa.icon(look["shop_icon"]) if look.get("shop_icon") in sa.ITEMS["icon"] else (profile_picture(look.get("icon_file")) if look.get("own_icon") else None) or avatar
    if still or not profilecard.moves(look):
        return profilecard.render(card, look)
    gif = profile_store.cached(uid, key)
    if gif is None:
        gif = profilecard.render_animated(card, look)
        profile_store.cache(uid, key, gif)
    return gif


def profile_file(data: bytes) -> discord.File:
    return _file(data, "profile.gif" if data[:4] == b"GIF8" else "profile.png")


async def profile_user(guild, uid: int, user=None):
    """The person as a Discord object (for the avatar and names), or None."""
    if user is not None and getattr(user, "display_avatar", None) is not None:
        return user
    member = guild.get_member(uid) if guild is not None else None
    if member is not None:
        return member
    if bot_client is None:
        return None
    try:
        return await guild.fetch_member(uid) if guild is not None else await bot_client.fetch_user(uid)
    except (discord.HTTPException, AttributeError):
        try:
            return await bot_client.fetch_user(uid)
        except (discord.HTTPException, AttributeError):
            return None


async def profile_png(guild_id: int, uid: int, name: str, user=None, still: bool = False, extra: Optional[dict] = None) -> bytes:
    """`extra` is laid over their settings, to show something they haven't picked yet."""
    look, avatar = {**profile_store.look(uid), **(extra or {})}, None
    if not look.get("own_icon") and not look.get("shop_icon") and user is not None:
        try:
            avatar = await asyncio.wait_for(user.display_avatar.replace(size=512, format="png").read(), 6)
        except Exception:           # no avatar just means the first letter of the name
            avatar = None
    username = getattr(user, "name", "")
    card = profile_card_data(guild_id, uid, name, username if isinstance(username, str) else "")
    if look.get("title") in sa.ITEMS["title"]:
        card["title"] = shop_name("title", look["title"])
    async with profile_lock:
        return await asyncio.to_thread(_profile_draw, uid, card, look, avatar if isinstance(avatar, bytes) else None, still)


async def profile_send(send, guild_id: int, uid: int, name: str, user=None, **kwargs) -> None:
    """Draw the card and send it with `send(file=...)`: just the picture, no embed."""
    look, channel = profile_store.look(uid), getattr(send, "__self__", None)
    if (look.get("background") == "upload" or look.get("own_icon")) and hasattr(channel, "typing"):
        try:
            await channel.typing()      # a moving card can take a few seconds the first time
        except Exception:
            pass
    png = await profile_png(guild_id, uid, name, user)
    await send(file=profile_file(png), **kwargs)


async def profile_name(guild, uid: int, fallback: str = "") -> str:
    member = guild.get_member(uid) if guild is not None else None
    if member is not None:
        return member.display_name
    name = client_name(uid)
    if name:
        return name
    if bot_client is not None:
        try:
            return (await bot_client.fetch_user(uid)).display_name
        except (discord.HTTPException, AttributeError):
            pass
    return fallback or f"Player {uid}"


# ---------------- the edit menu
def profile_embed(text: str, kind: str = "info") -> discord.Embed:
    return crole_embed(text, kind, "🖼️ Profile")


def profile_help_text() -> str:
    P = PREFIX
    return (f"`{P}profile edit`: a menu for everything below\n"
            f"`{P}profile background` with a picture or GIF attached: your own background (`{P}profile background meadow` for a built-in one: {', '.join(f'`{k}`' for k in profilecard.BACKGROUNDS)})\n"
            f"`{P}profile icon` with a picture or GIF attached: your own icon in the middle (`{P}profile icon avatar` goes back to your Discord picture)\n"
            f"`{P}profile background ocean`, `{P}profile icon ghost`, `{P}profile title night owl`: use something you bought in `{P}shop` (`{P}profile title default` goes back to your earned title)\n"
            f"`{P}profile color outline #ff8800`: parts are {', '.join(f'`{k}`' for k in profilecard.PARTS)}. Names like `red` work, and `default` undoes it\n"
            f"`{P}profile opacity 40`: how solid the panels are, 0 to 100\n"
            f"`{P}profile box on` or `off`: your name and title in a box or not\n"
            f"`{P}profile reset`: back to normal\n"
            f"`{P}profile new My name`, `{P}profile list`, `{P}profile use My name`: have several profiles and switch between them")


class ProfileColorModal(discord.ui.Modal, title="Pick a colour"):
    text = discord.ui.TextInput(label="Colour", placeholder="#ff8800, red, pink... or default", max_length=20)

    def __init__(self, view: "ProfileEditView", part: str):
        super().__init__(timeout=600)
        self.view_, self.part = view, part

    async def on_submit(self, interaction: discord.Interaction):
        if await self.view_.locked(interaction):
            return
        error = profile_set_color(self.view_.uid, self.part, str(self.text.value))
        if error:
            return await interaction.response.send_message(embed=profile_embed(f"❌ {error}", "bad"), ephemeral=True)
        await self.view_.redraw(interaction)


class ProfileEditView(GuardedView):
    """The menu under `P profile edit`. Only its owner can use it, and the picture updates after every change."""

    def __init__(self, uid: int, guild_id: int, name: str, user=None):
        super().__init__(timeout=600)
        self.uid, self.guild_id, self.name, self.user, self.message = uid, guild_id, name, user, None
        self.profile = profile_store.active(uid)["id"]
        self.build()

    def build(self) -> None:
        self.clear_items()
        look = profile_store.look(self.uid)
        now = look.get("background") or "midnight"
        options = [discord.SelectOption(label=label, value=key, default=key == now) for key, (label, _c, _o) in profilecard.BACKGROUNDS.items()]
        options += [discord.SelectOption(label=shop_name("background", k), value=k, default=k == now) for k in shop_owned(self.uid, "background")]
        if look.get("bg_file"):
            options.append(discord.SelectOption(label="My picture", value="upload", default=now == "upload"))
        options = options[:24] + options[-1:] if len(options) > 25 else options         # Discord's limit
        self._select("Background", options, self.pick_background)
        self._select("Change a colour...", [discord.SelectOption(label=label, value=key) for key, label in PROFILE_PART_NAMES.items()], self.pick_color)
        if shop_owned(self.uid, "title"):
            self._select("Title", [discord.SelectOption(label="Title: the one you earned", value="default", default=not look.get("title"))] + [
                discord.SelectOption(label=f"Title: {shop_name('title', k)}", value=k, default=k == look.get("title")) for k in shop_owned(self.uid, "title")[:24]], self.pick_title, 3)
        icons = shop_owned(self.uid, "icon")[:23]
        if icons:
            using = look.get("shop_icon") or ("upload" if look.get("own_icon") else "avatar")
            choices = [("avatar", "Discord avatar")] + ([("upload", "My picture")] if look.get("icon_file") else []) + [(k, shop_name("icon", k)) for k in icons]
            self._select("Icon", [discord.SelectOption(label=f"Icon: {label}", value=k, default=k == using) for k, label in choices], self.pick_icon, 4)
        self._button(f"Name box: {'on' if look.get('box') else 'off'}", self.toggle_box)
        if look.get("icon_file") and not icons:
            self._button(f"Icon: {'my picture' if look.get('own_icon') else 'Discord avatar'}", self.toggle_icon)
        self._button(f"Panels: {profilecard.colors_of(self._plain(look))[1]}% solid", self.step_opacity)
        self._button("Reset", self.reset, discord.ButtonStyle.danger)

    @staticmethod
    def _plain(look: dict) -> dict:
        return {**look, "background": b"" if look.get("background") == "upload" else look.get("background") or "midnight"}

    def _select(self, placeholder, options, callback, row: Optional[int] = None) -> None:
        s = discord.ui.Select(placeholder=placeholder, options=options, row=row)

        async def picked(interaction: discord.Interaction):
            if not await self.locked(interaction):
                await callback(interaction, s.values[0])
        s.callback = picked
        self.add_item(s)

    async def locked(self, interaction: discord.Interaction) -> bool:
        """Says so when the profile this menu was opened for can't be changed any more."""
        if profile_store.active(self.uid)["id"] != self.profile:
            text = "You switched to another profile."
        elif profile_need(self.uid):
            text = "Your time for changes is over."
        else:
            return False
        await interaction.response.send_message(embed=profile_embed(f"{text} Open a new menu with `{PREFIX}profile edit`.", "bad"), ephemeral=True)
        return True

    def _button(self, label, callback, style=discord.ButtonStyle.secondary) -> None:
        b = discord.ui.Button(label=label, style=style, row=2)

        async def pressed(interaction: discord.Interaction):
            if not await self.locked(interaction):
                await callback(interaction)
        b.callback = pressed
        self.add_item(b)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.uid:
            await interaction.response.send_message(embed=profile_embed(f"This menu isn't yours. Open your own with `{PREFIX}profile edit`.", "bad"), ephemeral=True)
            return False
        return True

    async def redraw(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        self.build()
        png = await profile_png(self.guild_id, self.uid, self.name, self.user, still=True)     # quick, so the menu stays snappy
        await interaction.edit_original_response(attachments=[profile_file(png)], view=self)

    async def pick_background(self, interaction: discord.Interaction, key: str) -> None:
        if key == "upload" and not profile_store.look(self.uid).get("bg_file"):
            key = "midnight"        # it was removed while the menu was open
        if key in sa.ITEMS["background"] and not shop_owns(self.uid, "background", key):
            key = "midnight"
        profile_store.set(self.uid, background=key)
        await self.redraw(interaction)

    async def pick_title(self, interaction: discord.Interaction, key: str) -> None:
        profile_store.set(self.uid, title=key if shop_owns(self.uid, "title", key) else None)
        await self.redraw(interaction)

    async def pick_icon(self, interaction: discord.Interaction, key: str) -> None:
        has_file = profile_store.look(self.uid).get("icon_file")
        profile_store.set(self.uid, shop_icon=key if shop_owns(self.uid, "icon", key) else None, own_icon=True if key == "upload" and has_file else None)
        await self.redraw(interaction)

    async def pick_color(self, interaction: discord.Interaction, part: str) -> None:
        await interaction.response.send_modal(ProfileColorModal(self, part))

    async def toggle_box(self, interaction: discord.Interaction) -> None:
        profile_store.set(self.uid, box=None if profile_store.look(self.uid).get("box") else True)
        await self.redraw(interaction)

    async def toggle_icon(self, interaction: discord.Interaction) -> None:
        look = profile_store.look(self.uid)
        profile_store.set(self.uid, own_icon=True if look.get("icon_file") and not look.get("own_icon") else None)
        await self.redraw(interaction)

    async def step_opacity(self, interaction: discord.Interaction) -> None:
        now = profilecard.colors_of(self._plain(profile_store.look(self.uid)))[1]
        profile_store.set(self.uid, opacity=next((n for n in (20, 40, 60, 80, 100) if n > now), 0))
        await self.redraw(interaction)

    async def reset(self, interaction: discord.Interaction) -> None:
        profile_store.reset(self.uid)
        await self.redraw(interaction)

    async def on_timeout(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


# ---------------- commands
def profile_set_color(uid: int, part: str, text: str) -> Optional[str]:
    """Returns an error text, or None."""
    part = PROFILE_PART_ALIASES.get(part.lower(), part.lower())
    if part not in profilecard.PARTS:
        return f"Pick a part: {', '.join(f'`{p}`' for p in profilecard.PARTS)}."
    text = text.strip().lower()
    if text in ("default", "none", "off", "reset"):
        profile_store.set_color(uid, part, None)
        return None
    try:
        profile_store.set_color(uid, part, crl.parse_color(text))
    except crl.RoleError:
        return "I don't know that colour. Use a code like `#ff8800`, a name like `red`, `blue` or `pink`, or `default`."
    return None


async def profile_upload(uid: int, kind: str, attachment) -> Optional[str]:
    """Take an attached picture as the background ("bg") or icon. Returns an error text, or None."""
    if uid in profile_store.blocked:
        return "You can't upload profile pictures any more. Built-in backgrounds and colours still work."
    custom = profile_store.active(uid)["custom"]
    if not custom and profile_store.full(uid):
        return f"Your own pictures go on a custom profile. Switch to one with `{PREFIX}profile list` first."
    if attachment.size > PROFILE_UPLOAD_BYTES:
        return "That file is too big. The limit is 10 MB."
    wait = PROFILE_UPLOAD_SECONDS - (time.monotonic() - profile_uploaded.get(uid, -1000.0))
    if wait > 0:
        return f"Slow down a little. Try again in {int(wait) + 1} seconds."
    profile_uploaded[uid] = time.monotonic()
    try:
        data = await attachment.read()
        async with profile_lock:
            small = await asyncio.to_thread(profilecard.prepare_background if kind == "bg" else profilecard.prepare_icon, data)
        need = profile_need(uid, True)
        if need:                                # something changed while the picture was loading
            raise ProfileCost(need)
        if not profile_store.active(uid)["custom"]:
            profile_store.create(uid, "", PROFILE_FREE, copy=True)
        if profilecard.is_animated(small) and profile_charging() and not profile_store.active(uid)["gif"]:
            raise ProfileCost("gif")
        profile_store.put_picture(uid, kind, small)
        if kind == "icon":
            profile_store.set(uid, shop_icon=None)
        return None
    except ProfileCost:
        profile_uploaded.pop(uid, None)     # it's tried again after paying
        raise
    except profilecard.PictureError as err:
        error = str(err)
    except discord.HTTPException:
        error = "I couldn't download that picture. Try sending it again."
    except OSError as err:
        note_error("profile upload", err)
        error = "I couldn't save that picture. Try again later."
    profile_uploaded.pop(uid, None)     # a failed try doesn't count
    return error


async def profile_change(message, uid: int, words: list[str]) -> Optional[str]:
    """`P profile <something>`: change one thing. Returns an error text, or None when the look changed."""
    P, word, arg = PREFIX, words[0].lower(), words[1].lower() if len(words) > 1 else ""
    files = list(getattr(message, "attachments", None) or [])
    upload = bool(files) and word in ("background", "bg", "icon")
    need = None if upload and uid in profile_store.blocked else profile_need(uid, upload)
    if need:
        raise ProfileCost(need)
    if word in ("background", "bg"):
        if files:
            return await profile_upload(uid, "bg", files[0])
        if arg in ("mine", "upload", "my"):
            if not profile_store.look(uid).get("bg_file"):
                return f"You haven't uploaded one. Send `{P}profile background` with a picture attached."
            arg = "upload"
        elif arg not in profilecard.BACKGROUNDS or len(words) > 2:
            key, error = shop_find(uid, "background", " ".join(words[1:]))
            if key or error:
                if key:
                    shop_use(uid, "background", key)
                return error
            return f"Attach a picture to `{P}profile background`, or pick a built-in one: {', '.join(f'`{k}`' for k in profilecard.BACKGROUNDS)}. `{P}shop backgrounds` has more."
        profile_store.set(uid, background=arg)
    elif word == "icon":
        if files:
            return await profile_upload(uid, "icon", files[0])
        if arg in ("mine", "upload", "my"):
            if not profile_store.look(uid).get("icon_file"):
                return f"You haven't uploaded one. Send `{P}profile icon` with a picture attached."
            profile_store.set(uid, own_icon=True, shop_icon=None)
            return None
        if arg not in ("avatar", "default", "off", "none"):
            key, error = shop_find(uid, "icon", " ".join(words[1:]))
            if key or error:
                if key:
                    shop_use(uid, "icon", key)
                return error
            return f"Attach a picture to `{P}profile icon`, use `{P}profile icon avatar` for your Discord picture, or get one in `{P}shop icons`."
        profile_store.set(uid, own_icon=None, shop_icon=None)
    elif word == "title":
        if arg in ("default", "off", "none", "earned"):
            profile_store.set(uid, title=None)
            return None
        key, error = shop_find(uid, "title", " ".join(words[1:]))
        if key is None:
            return error or f"Titles come from `{P}shop titles`. Use one you own like `{P}profile title night owl`, or `{P}profile title default` for the one you earned."
        shop_use(uid, "title", key)
    elif word in ("color", "colour", "colors", "colours"):
        if len(words) < 3:
            return f"Use `{P}profile color outline #ff8800`. The parts are {', '.join(f'`{p}`' for p in profilecard.PARTS)}."
        return profile_set_color(uid, words[1], words[2])
    elif word == "opacity":
        number = arg.rstrip("%")
        if number == "default":
            profile_store.set(uid, opacity=None)
        elif number.isdigit() and int(number) <= 100:
            profile_store.set(uid, opacity=int(number))
        else:
            return f"Use a number from 0 (see-through) to 100 (solid), like `{P}profile opacity 40`."
    elif word == "box":
        if arg not in ("on", "off"):
            return f"Use `{P}profile box on` or `{P}profile box off`."
        profile_store.set(uid, box=True if arg == "on" else None)
    elif word == "reset":
        profile_store.reset(uid)
    return None


def profile_words_ok(words: list[str], has_file: bool) -> bool:
    """Is this really a profile command? For no-prefix mode, where "profile pics are nice" is just chat."""
    word, n = words[0], len(words)
    if word in ("edit", "reset", "help", "list"):
        return n == 1
    if word in ("new", "use", "switch", "rename", "delete"):
        return n <= 3 and (n > 1 or word == "new")
    if word == "prices":
        return n == 1 or n == 2 and words[1] in ("on", "off")
    if word in ("background", "bg", "icon", "title") and n > 1:
        found = sa.find(" ".join(words[1:]))
        if found and found[0] == {"bg": "background"}.get(word, word) or word == "title" and n == 2 and words[1] == "default":
            return True
    if word in ("background", "bg", "icon"):
        return (n == 1 and has_file) or (n == 2 and words[1] in {*profilecard.BACKGROUNDS, "mine", "upload", "avatar", "default"})
    if word in ("color", "colour", "colors", "colours"):
        return n == 3 and PROFILE_PART_ALIASES.get(words[1], words[1]) in profilecard.PARTS
    if word in ("clear", "block", "unblock"):
        return n == 2 and USER_TOKEN.fullmatch(words[1]) is not None
    return n == 2 and (word == "opacity" and words[1].rstrip("%").isdigit() or word == "box" and words[1] in ("on", "off"))


async def profile_moderate(message, uid: int, words: list[str]) -> None:
    """`P profile clear|block|unblock @user`, for the bot owner and people given `profiles`."""
    async def say(text: str, kind: str = "ok") -> None:
        await message.channel.send(embed=profile_embed(text, kind), allowed_mentions=NO_PINGS)
    if uid != OWNER_ID and not roles.has("profiles", uid):
        return await say("❌ Only the bot owner and profile moderators can do that.", "bad")
    word, target = words[0].lower(), parse_user(words[1]) if len(words) == 2 else None
    if target is None:
        return await say(f"❌ Use `{PREFIX}profile {word} @user`.", "bad")
    if target == OWNER_ID and uid != OWNER_ID:
        return await say("❌ You can't do that to the bot owner.", "bad")
    if word == "unblock":
        return await say(f"✅ <@{target}> can upload profile pictures again." if profile_store.block(target, False) else f"<@{target}> isn't blocked.")
    gone = [label for kind, label in (("bg", "background"), ("icon", "icon")) if profile_store.remove_everywhere(target, kind)]
    text = f"🧹 Removed <@{target}>'s uploaded {' and '.join(gone)}." if gone else f"<@{target}> has no uploaded pictures."
    if word == "block":
        text += "\n🚫 They can't upload any more." if profile_store.block(target, True) else "\nThey were already blocked."
    await say(text)


def profile_clean_name(text: str) -> str:
    """A profile's name from what someone typed: one line, at most 20 letters, no pings or custom emojis."""
    return " ".join(re.sub(r"<[^>]*>|[`@#*_~|<>]", "", text).split())[:20].strip()


def profile_made_text(uid: int) -> str:
    return (f"This is **{profile_store.active(uid)['name']}**, and it's in use now. Style it with `{PREFIX}profile edit`, "
            f"or send `{PREFIX}profile background` with a picture. {profile_time_text(uid)}")


def profile_list_text(uid: int) -> str:
    rows, paying = profile_store.profiles(uid), profile_charging()
    lines = []
    for p in rows:
        state = "" if not p["custom"] or not paying else f", free changes until <t:{int(p['until'])}:t>" if p["until"] > time.time() else ", locked"
        lines.append(f"{'✅' if p['active'] else '▫️'} **{discord.utils.escape_markdown(p['name'])}**{state}")
    price = f" for {coin_text(PROFILE_PRICES['new'])}" if paying else ""
    return ("\n".join(lines) + f"\n\nYou have {len(rows) - 1} of {profilestore.MAX_CUSTOM} custom profiles. They're all kept, and switching is free.\n"
            f"`{PREFIX}profile new My name` makes one{price}. `{PREFIX}profile rename` and `{PREFIX}profile delete` change or remove them.")


class ProfileListView(GuardedView):
    """`P profile list`: switch between your profiles."""

    def __init__(self, uid: int, guild_id: int, name: str, user, send):
        super().__init__(timeout=300)
        self.uid, self.guild_id, self.name, self.user, self.send, self.message = uid, guild_id, name, user, send, None
        self.build()

    def build(self) -> None:
        self.clear_items()
        s = discord.ui.Select(placeholder="Switch profile", options=[discord.SelectOption(label=p["name"], value=p["id"], default=p["active"]) for p in profile_store.profiles(self.uid)])

        async def picked(interaction: discord.Interaction):
            profile_store.switch(self.uid, s.values[0])
            await interaction.response.defer()
            await self.redraw(interaction.edit_original_response)
        s.callback = picked
        self.add_item(s)
        b = discord.ui.Button(label="New profile", style=discord.ButtonStyle.success, disabled=profile_store.full(self.uid))

        async def new(interaction: discord.Interaction):
            await interaction.response.defer()

            async def then():
                if self.message is not None:
                    await self.redraw(self.message.edit)
            await profile_ask(self.send, self.uid, "new", then)
        b.callback = new
        self.add_item(b)

    async def page(self) -> tuple[discord.Embed, discord.File]:
        e = profile_embed(profile_list_text(self.uid))
        file = profile_file(await profile_png(self.guild_id, self.uid, self.name, self.user, still=True))
        e.set_image(url=f"attachment://{file.filename}")
        return e, file

    async def redraw(self, edit) -> None:
        self.build()
        e, file = await self.page()
        await edit(embed=e, attachments=[file], view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.uid:
            await interaction.response.send_message(embed=profile_embed(f"These aren't your profiles. See yours with `{PREFIX}profile list`.", "bad"), ephemeral=True)
            return False
        return True

    async def on_timeout(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


class ProfileDeleteView(GuardedView):
    def __init__(self, uid: int, which: dict):
        super().__init__(timeout=60)
        self.uid, self.which = uid, which

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.uid:
            await interaction.response.send_message(embed=profile_embed("This isn't your profile.", "bad"), ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Delete it", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        gone = profile_store.delete(self.uid, self.which["id"])
        await interaction.response.edit_message(embed=profile_embed(f"🗑️ **{self.which['name']}** is deleted." if gone else "It was already gone."), view=None)

    @discord.ui.button(label="Keep it", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(embed=profile_embed("Nothing was deleted."), view=None)


def profile_prices_text() -> str:
    p = PROFILE_PRICES
    return (("Custom profiles cost P coins." if profile_charging() else "Custom profiles are **free** right now. These prices aren't on yet:") +
            f"\n\n**New custom profile:** {coin_text(p['new'])}, with {profile_span(PROFILE_FREE)} of free changes\n**Changing it later:** {coin_text(p['edit'])} for {profile_span(PROFILE_EDIT)}\n"
            f"**Using GIFs on it:** {coin_text(p['gif'])} **extra**, once for each profile. A new profile with GIFs is {coin_text(p['new'] + p['gif'])} in total\n\n"
            "Free: your normal profile with its colours, built-in backgrounds and things from the shop, and switching between profiles.")


async def profile_manage(message, uid: int, words: list[str]) -> bool:
    """new, list, use, rename, delete and prices. True when the card should be shown afterwards."""
    async def say(text: str, kind: str = "info", **kwargs):
        return await message.channel.send(embed=profile_embed(text, kind), allowed_mentions=NO_PINGS, **kwargs)
    word, text, P = words[0].lower(), profile_clean_name(" ".join(words[1:])), PREFIX
    guild, gid = message.guild, getattr(message.guild, "id", 0)
    if word == "prices":
        on = {"on": True, "off": False}.get(text.lower())
        if on is not None:
            if uid != OWNER_ID:
                await say("hahahahaha loser", "bad")
                return False
            flags.set("profile_prices", on)
        await say(("✅ Prices are on now.\n\n" if on else "✅ Prices are off now.\n\n" if on is False else "") + profile_prices_text())
        return False
    if word == "list":
        user = await profile_user(guild, uid, message.author)
        name = getattr(user, "display_name", None)
        view = ProfileListView(uid, gid, name if isinstance(name, str) else await profile_name(guild, uid), user, message.channel.send)
        e, file = await view.page()
        view.message = await message.channel.send(embed=e, file=file, view=view, allowed_mentions=NO_PINGS)
        return False
    if word == "new":
        if text and profile_store.find(uid, text):
            await say("❌ You already have a profile with that name.", "bad")
            return False

        async def then():
            await say(profile_made_text(uid), "ok")
            await profile_prefix(message, uid, "")
        await profile_ask(message.channel.send, uid, "new", then, text)
        return False
    if word == "rename":
        now, other = profile_store.active(uid), profile_store.find(uid, text) if text else None
        if not now["custom"]:
            await say(f"❌ The normal profile keeps its name. Switch to a custom one with `{P}profile list` first.", "bad")
        elif not text:
            await say(f"❌ Use `{P}profile rename My new name`. It renames the profile you're using now, **{now['name']}**.", "bad")
        elif other and other["id"] != now["id"]:
            await say("❌ You already have a profile with that name.", "bad")
        else:
            profile_store.change_active(uid, name=text)
            await say(f"✅ **{now['name']}** is called **{text}** now.", "ok")
        return False
    which = profile_store.find(uid, text) if text else None
    if which is None:
        await say(f"❌ Say which one: {', '.join('`' + p['name'] + '`' for p in profile_store.profiles(uid))}. Like `{P}profile {word} {profile_store.profiles(uid)[-1]['name']}`.", "bad")
        return False
    if word == "delete":
        if not which["custom"]:
            await say(f"❌ The normal profile can't be deleted. `{P}profile reset` clears it.", "bad")
        else:
            await say(f"Delete **{which['name']}** and its pictures? You can't undo this, and you don't get P coins back.", view=ProfileDeleteView(uid, which))
        return False
    profile_store.switch(uid, which["id"])
    return True


async def profile_prefix(message, uid: int, rest: str) -> None:
    """`P profile`, `P profile @user` and everything that changes your own."""
    words = rest.split()
    word = words[0].lower() if words else ""
    guild, gid = message.guild, getattr(message.guild, "id", 0)
    target = uid if word in PROFILE_WORDS or not words else parse_user(words[0]) if len(words) == 1 else None
    if word == "help" or target is None:
        return await message.channel.send(embed=profile_embed(profile_help_text()), allowed_mentions=NO_PINGS) and None
    if word in ("clear", "block", "unblock"):
        return await profile_moderate(message, uid, words)
    if word in ("new", "list", "use", "switch", "rename", "delete", "prices"):
        if not await profile_manage(message, uid, words):
            return
    elif word in PROFILE_WORDS:
        async def again():
            await profile_prefix(message, uid, rest)
        try:
            error = await profile_change(message, uid, words) if word != "edit" else None
            if word == "edit" and profile_need(uid):
                raise ProfileCost("edit")
        except ProfileCost as cost:
            return await profile_ask(message.channel.send, uid, cost.kind, again, copy=True)
        if error:
            return await message.channel.send(embed=profile_embed(f"❌ {error}", "bad"), allowed_mentions=NO_PINGS) and None
    user = await profile_user(guild, target, message.author if target == uid else None)
    name = getattr(user, "display_name", None)
    if not isinstance(name, str):
        name = await profile_name(guild, target)
    if word == "edit":
        view = ProfileEditView(uid, gid, name, user)
        view.message = await message.channel.send(
            f"Change your profile below (**{profile_store.active(uid)['name']}**). {profile_time_text(uid)}\nTo use your own pictures, send `{PREFIX}profile background` or `{PREFIX}profile icon` with a picture or GIF attached. This menu shows a still picture; `{PREFIX}profile` shows GIFs moving.",
            file=profile_file(await profile_png(gid, uid, name, user, still=True)), view=view, allowed_mentions=NO_PINGS)
        return
    await profile_send(message.channel.send, gid, target, name, user, allowed_mentions=NO_PINGS)
