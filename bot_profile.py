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
PROFILE_WORDS = {"edit", "background", "bg", "icon", "title", "color", "colour", "colors", "colours", "opacity", "box", "reset", "help", "clear", "block", "unblock"}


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
        {"game": "Pocho", "accent": PROFILE_ACCENTS["pocho"], "value": _plural(st["wins"], "win"),
         "detail": f"{_plural(st['games'], 'game')}, {st['rate']}% won" if st["games"] else "No games yet"},
        _duel_row("Chess", "chess", chess_), _duel_row("4 in a Row", "4row", four), _duel_row("Tic-Tac-Toe", "ttt", ttt),
        _duel_row("Battleship", "bs", bs),
        {"game": "Minesweeper", "accent": PROFILE_ACCENTS["ms"], "value": _plural(mines_wins, "win"),
         "detail": (best or _plural(mines_games, "game")) if mines_games else "No games yet"},
        {"game": "Mafia", "accent": PROFILE_ACCENTS["mafia"], "value": _plural(maf["wins"], "win"),
         "detail": (", ".join(sides) or _plural(maf["games"], "game")) if maf["games"] else "No games yet"},
        {"game": "Puzzles", "accent": PROFILE_ACCENTS["puzzle"], "value": f"{solved} solved",
         "detail": f"{streak}-day streak" if streak else "No streak" if solved else "None solved yet"},
    ]
    wins = st["wins"] + chess_["wins"] + four["wins"] + ttt["wins"] + bs["wins"] + mines_wins + maf["wins"]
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
    return done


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
            f"`{P}profile reset`: back to normal")


class ProfileColorModal(discord.ui.Modal, title="Pick a colour"):
    text = discord.ui.TextInput(label="Colour", placeholder="#ff8800, red, pink... or default", max_length=20)

    def __init__(self, view: "ProfileEditView", part: str):
        super().__init__(timeout=600)
        self.view_, self.part = view, part

    async def on_submit(self, interaction: discord.Interaction):
        error = profile_set_color(self.view_.uid, self.part, str(self.text.value))
        if error:
            return await interaction.response.send_message(embed=profile_embed(f"❌ {error}", "bad"), ephemeral=True)
        await self.view_.redraw(interaction)


class ProfileEditView(GuardedView):
    """The menu under `P profile edit`. Only its owner can use it, and the picture updates after every change."""

    def __init__(self, uid: int, guild_id: int, name: str, user=None):
        super().__init__(timeout=600)
        self.uid, self.guild_id, self.name, self.user, self.message = uid, guild_id, name, user, None
        self.build()

    def build(self) -> None:
        self.clear_items()
        look = profile_store.look(self.uid)
        now = look.get("background") or "midnight"
        options = [discord.SelectOption(label=label, value=key, default=key == now) for key, (label, _c, _o) in profilecard.BACKGROUNDS.items()]
        options += [discord.SelectOption(label=shop_name("background", k), value=k, default=k == now) for k in shop_owned(self.uid, "background")]
        if look.get("bg_file"):
            options.append(discord.SelectOption(label="My picture", value="upload", default=now == "upload"))
        self._select("Background", options, self.pick_background)
        self._select("Change a colour...", [discord.SelectOption(label=label, value=key) for key, label in PROFILE_PART_NAMES.items()], self.pick_color)
        if shop_owned(self.uid, "title"):
            self._select("Title", [discord.SelectOption(label="Title: the one you earned", value="default", default=not look.get("title"))] + [
                discord.SelectOption(label=f"Title: {shop_name('title', k)}", value=k, default=k == look.get("title")) for k in shop_owned(self.uid, "title")], self.pick_title, 3)
        icons = shop_owned(self.uid, "icon")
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
            await callback(interaction, s.values[0])
        s.callback = picked
        self.add_item(s)

    def _button(self, label, callback, style=discord.ButtonStyle.secondary) -> None:
        b = discord.ui.Button(label=label, style=style, row=2)
        b.callback = callback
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
        profile_store.put_picture(uid, kind, small)
        if kind == "icon":
            profile_store.set(uid, shop_icon=None)
        return None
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
    if word in ("edit", "reset", "help"):
        return n == 1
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
    gone = [label for kind, label in (("bg", "background"), ("icon", "icon")) if profile_store.remove_picture(target, kind)]
    text = f"🧹 Removed <@{target}>'s uploaded {' and '.join(gone)}." if gone else f"<@{target}> has no uploaded pictures."
    if word == "block":
        text += "\n🚫 They can't upload any more." if profile_store.block(target, True) else "\nThey were already blocked."
    await say(text)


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
    if word in PROFILE_WORDS and word != "edit":
        error = await profile_change(message, uid, words)
        if error:
            return await message.channel.send(embed=profile_embed(f"❌ {error}", "bad"), allowed_mentions=NO_PINGS) and None
    user = await profile_user(guild, target, message.author if target == uid else None)
    name = getattr(user, "display_name", None)
    if not isinstance(name, str):
        name = await profile_name(guild, target)
    if word == "edit":
        view = ProfileEditView(uid, gid, name, user)
        view.message = await message.channel.send(
            f"Change your profile below. To use your own pictures, send `{PREFIX}profile background` or `{PREFIX}profile icon` with a picture or GIF attached. This menu shows a still picture; `{PREFIX}profile` shows GIFs moving.",
            file=profile_file(await profile_png(gid, uid, name, user, still=True)), view=view, allowed_mentions=NO_PINGS)
        return
    await profile_send(message.channel.send, gid, target, name, user, allowed_mentions=NO_PINGS)
