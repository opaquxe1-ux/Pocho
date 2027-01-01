# `P panel`: the owner changes numbers, switches games off and adds shop items from Discord, without new code.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
# Settings live where they always did (constants in coins.py, mafia.py and so on). The panel puts its own values over them
# when the bot starts and whenever one changes, and remembers only what's different (see panelstore.py).
from PIL import Image as PanelImage

import panelstore

panel_store = panelstore.PanelStore(PANEL_PATH)


# ---------------- the numbers
class PanelSetting:
    def __init__(self, label: str, unit: str, lo: int, hi: int, get, put):
        self.label, self.unit, self.lo, self.hi, self.get, self.put = label, unit, lo, hi, get, put
        self.normal = get()

    def show(self, value: int) -> str:
        return f"{value:,}{'%' if self.unit == '%' else ' ' + self.unit if self.unit else ''}"


def _panel_here(name: str, times: int = 1) -> tuple:
    """A number in the bot's own namespace. times=60: kept in seconds, shown in minutes."""
    space = globals()
    return (lambda: space[name] // times), (lambda v: space.__setitem__(name, v * times))


def _panel_in(module, name: str, percent: bool = False) -> tuple:
    if percent:
        return (lambda: round(getattr(module, name) * 100)), (lambda v: setattr(module, name, v / 100))
    return (lambda: getattr(module, name)), (lambda v: setattr(module, name, v))


def _panel_dict(d: dict, key: str) -> tuple:
    return (lambda: d[key]), (lambda v: d.__setitem__(key, v))


def _panel_heal(n: int) -> tuple:
    def put(v: int) -> None:
        mfa.HEAL_RISK = tuple(v / 100 if k == n else r for k, r in enumerate(mfa.HEAL_RISK))
    return (lambda: round(mfa.HEAL_RISK[n] * 100)), put


def _panel_chat(n: int) -> tuple:
    def put(v: int) -> None:            # the smallest reward can't be bigger than the biggest
        low, high = cn.CHAT_COINS
        cn.CHAT_COINS = (v, max(v, high)) if n == 0 else (min(low, v), v)
    return (lambda: cn.CHAT_COINS[n]), put


def _panel_price(key: str) -> tuple:
    return _panel_dict(PROFILE_PRICES, key)


PANEL_SETTINGS = {
    "coins": {
        "bot_easy": PanelSetting("Beating the easy bot", "coins", 0, 100000, *_panel_dict(cn.BOT_WIN, "easy")),
        "bot_medium": PanelSetting("Beating the medium bot", "coins", 0, 100000, *_panel_dict(cn.BOT_WIN, "medium")),
        "bot_hard": PanelSetting("Beating the hard bot", "coins", 0, 100000, *_panel_dict(cn.BOT_WIN, "hard")),
        "bot_expert": PanelSetting("Beating the expert bot", "coins", 0, 100000, *_panel_dict(cn.BOT_WIN, "expert")),
        "player_win": PanelSetting("Beating a person", "coins", 0, 100000, *_panel_in(cn, "PLAYER_WIN")),
        "loss_share": PanelSetting("What a loss pays (part of a win)", "%", 0, 100, *_panel_in(cn, "LOSS_SHARE", True)),
        "daily_games": PanelSetting("Most from games in a day", "coins", 0, 1000000, *_panel_in(cn, "DAILY_GAMES")),
        "daily_chat": PanelSetting("Most from chatting in a day", "coins", 0, 1000000, *_panel_in(cn, "DAILY_CHAT")),
        "chat_low": PanelSetting("Smallest chat reward", "coins", 1, 10000, *_panel_chat(0)),
        "chat_high": PanelSetting("Biggest chat reward", "coins", 1, 10000, *_panel_chat(1)),
        "chat_chance": PanelSetting("Chance for each chat message", "%", 0, 100, *_panel_in(cn, "CHAT_CHANCE", True)),
        "chat_wait": PanelSetting("Wait between chat rewards", "minutes", 1, 1440, (lambda: cn.CHAT_WAIT // 60), (lambda v: setattr(cn, "CHAT_WAIT", v * 60))),
        "daily_pay": PanelSetting("Most someone can send in a day", "coins", 0, 10000000, *_panel_in(cn, "DAILY_PAY")),
    },
    "mafia": {
        "maf_night": PanelSetting("Night", "seconds", 20, 600, *_panel_here("MAFIA_NIGHT")),
        "maf_day": PanelSetting("Day (talking)", "seconds", 20, 1800, *_panel_here("MAFIA_DAY")),
        "maf_vote": PanelSetting("Vote", "seconds", 15, 600, *_panel_here("MAFIA_VOTE")),
        "maf_min": PanelSetting("Fewest players", "players", 5, 15, *_panel_in(mfa, "MIN_PLAYERS")),
        "heal_2": PanelSetting("Heal risk, 2nd night in a row", "%", 0, 100, *_panel_heal(1)),
        "heal_3": PanelSetting("Heal risk, 3rd night in a row", "%", 0, 100, *_panel_heal(2)),
        "heal_4": PanelSetting("Heal risk, 4th night and later", "%", 0, 100, *_panel_heal(3)),
        "heal_self": PanelSetting("Doctor healing themselves, lowest risk", "%", 0, 100, *_panel_in(mfa, "SELF_HEAL_RISK", True)),
    },
    "pocho": {
        "turn": PanelSetting("Time for a turn (not ranked)", "seconds", 15, 900, *_panel_here("TURN_SECONDS")),
        "say_pocho": PanelSetting("Time to say Pocho (not ranked)", "seconds", 5, 300, *_panel_here("POCHO_SECONDS")),
    },
    "profiles": {
        "price_new": PanelSetting("New custom profile", "coins", 0, 1000000, *_panel_price("new")),
        "price_edit": PanelSetting("Changing one later", "coins", 0, 1000000, *_panel_price("edit")),
        "price_gif": PanelSetting("GIFs on one (extra)", "coins", 0, 1000000, *_panel_price("gif")),
        "free_time": PanelSetting("Free changes after making one", "minutes", 0, 10080, *_panel_here("PROFILE_FREE", 60)),
        "edit_time": PanelSetting("Time one payment opens", "minutes", 5, 1440, *_panel_here("PROFILE_EDIT", 60)),
        "max_custom": PanelSetting("Custom profiles each", "profiles", 1, 15, *_panel_in(profilestore, "MAX_CUSTOM")),
    },
}
PANEL_PAGES = {"games": ("Games on and off", "🎮"), "coins": ("Coins", "🪙"), "mafia": ("Mafia", "🔪"), "pocho": ("Pocho timers", "🃏"),
               "profiles": ("Custom profiles", "🖼️"), "shop": ("Shop", "🛍️"), "bot": ("Update and restart", "⚙️")}
PANEL_PRICE_KEYS = {"price_new": "new", "price_edit": "edit", "price_gif": "gif"}      # these are kept with the shop's prices


def panel_set(page: str, key: str, text: str) -> Optional[str]:
    """Change a number ("default" goes back to normal). Returns an error text, or None."""
    s, text = PANEL_SETTINGS[page][key], text.strip().lower().replace(",", "").rstrip("%")
    if text != "default" and not (text.isdigit() and s.lo <= int(text) <= s.hi):
        return f"**{s.label}** has to be a number from {s.show(s.lo)} to {s.show(s.hi)}, or `default`."
    if key in PANEL_PRICE_KEYS:
        shop_prices.set(f"profile:{PANEL_PRICE_KEYS[key]}", None if text == "default" else int(text))
        shop_apply_prices()
        return None
    value = panel_normal(s, key) if text == "default" else int(text)
    s.put(value)
    if value == panel_normal(s, key):
        panel_store.values.pop(key, None)
    else:
        panel_store.values[key] = value
    if key in ("chat_low", "chat_high"):        # changing one can move the other
        for k in ("chat_low", "chat_high"):
            panel_store.values[k] = PANEL_SETTINGS["coins"][k].get()
    panel_store.save()
    return None


def panel_normal(s: PanelSetting, key: str) -> int:
    return SHOP_NORMAL_PRICES[f"profile:{PANEL_PRICE_KEYS[key]}"] if key in PANEL_PRICE_KEYS else s.normal


def panel_apply() -> None:
    """Put the saved numbers in place when the bot starts."""
    for page in PANEL_SETTINGS.values():
        for key, s in page.items():
            if key in panel_store.values and s.lo <= panel_store.values[key] <= s.hi:
                s.put(panel_store.values[key])


# ---------------- games on and off, everywhere
def panel_off_text(game: str) -> Optional[str]:
    """What players see when a game is switched off for the whole bot, or None when it's on."""
    if game not in panel_store.off:
        return None
    return f"🚫 {panel_store.off[game] or GAME_LABELS[game] + ' is switched off for now. It will be back soon.'}"


def panel_switch(game: str, on: bool, message: str = "") -> None:
    if on:
        panel_store.off.pop(game, None)
    else:
        panel_store.off[game] = " ".join(message.split())[:200]
    panel_store.save()


# ---------------- the owner's own shop items
PANEL_MAX_ITEMS = 24            # of one kind on sale; Discord's menus hold 25
PANEL_TAKEN_NAMES = {*SHOP_KIND_WORDS, *SHOP_PRICE_WORDS, "avatar", "mine", "my", "upload", "default", "off", "none", "earned", "prices", "price",
                     "give", "take", "add", "remove", "restore", *profilecard.BACKGROUNDS}


def panel_register(item: str) -> None:
    """Make one of the owner's items work like the built-in ones."""
    info, (kind, key) = panel_store.items[item], item.split(":")
    sa.ITEMS[kind][key] = (info["name"], info["price"])
    SHOP_NORMAL_PRICES[item] = info["price"]
    if kind == "title":
        return

    def picture() -> bytes:
        data = profile_picture(info["file"])
        if data is None:
            raise profilecard.PictureError("That picture is missing.")
        return data
    if kind == "icon":
        sa.CUSTOM_ICONS[key] = picture
    else:
        profilecard.EXTRA_BACKGROUNDS[key] = (info["name"], profilecard.CUSTOM_COLORS, profilecard.CUSTOM_OPACITY)
        profilecard.EXTRA_DRAWINGS[key] = lambda: PanelImage.open(io.BytesIO(picture())).convert("RGB")


def panel_refresh_shop() -> None:
    sa.HIDDEN.clear()
    sa.HIDDEN.update(panel_store.hidden)
    shop_apply_prices()


def panel_add_item(kind: str, name: str, price: str, picture: Optional[bytes] = None) -> tuple[str, bool]:
    """Put something new in the shop. (what to say, did it work)."""
    name, price = profile_clean_name(name), price.replace(",", "")
    key = "".join(c for c in name.lower() if c.isalnum())
    if len(key) < 2 or not price.isdigit() or int(price) > cn.MAX_COINS:
        return f"❌ It needs a name with at least 2 letters, and a price. Like `{PREFIX}shop add {kind} 500 Big Boss`" + (" with a picture attached." if kind != "title" else "."), False
    if name.lower() in PANEL_TAKEN_NAMES or key in PANEL_TAKEN_NAMES or sa.find(name) is not None:
        return f"❌ The name **{name}** is already used. Pick another one.", False
    if len(sa.on_sale(kind)) >= PANEL_MAX_ITEMS:
        return f"❌ The shop can hold {PANEL_MAX_ITEMS} {sa.KINDS[kind].lower()}. Remove one first.", False
    file = None
    if kind != "title":
        if picture is None:
            return f"❌ Attach a picture to that message.", False
        file = f"shop_{kind}_{hashlib.sha256(picture).hexdigest()[:12]}.img"
        try:
            os.makedirs(profile_store.folder, exist_ok=True)
            with open(profile_store.file_path(file), "wb") as f:
                f.write(picture)
        except OSError as err:
            note_error("shop picture", err)
            return "❌ I couldn't save that picture. Try again later.", False
    item = f"{kind}:{key}"
    panel_store.items[item] = {"name": name, "price": int(price), "file": file, "saved": False}
    panel_store.save()
    panel_register(item)
    profilecard._builtin.cache_clear()
    panel_refresh_shop()
    return f"✅ **{name}** is in the shop for {coin_text(int(price))}. `{PREFIX}shop {name.lower()}` shows it.", True


def panel_remove_item(name: str, back: bool = False) -> tuple[str, bool]:
    """Take something off sale (people who own it keep it), or put it back."""
    found = sa.find(name)
    if found is None:
        return f"❌ There's nothing called that in the shop.", False
    item, label = ":".join(found), shop_name(*found)
    if back:
        if item not in panel_store.hidden:
            return f"**{label}** is already on sale.", False
        if len(sa.on_sale(found[0])) >= PANEL_MAX_ITEMS:
            return f"❌ The shop can hold {PANEL_MAX_ITEMS} {sa.KINDS[found[0]].lower()}. Remove one first.", False
        panel_store.hidden.remove(item)
    elif item in panel_store.hidden:
        return f"**{label}** is already off sale.", False
    else:
        panel_store.hidden.append(item)
    panel_store.save()
    panel_refresh_shop()
    return (f"✅ **{label}** is back on sale." if back else
            f"✅ **{label}** is off sale. People who own it keep it. `{PREFIX}shop restore {label.lower()}` puts it back."), True


async def panel_shop_command(message, words: list[str]) -> tuple[str, bool]:
    """`P shop add|remove|restore ...`"""
    word = words[0].lower()
    if word in ("remove", "restore"):
        return panel_remove_item(" ".join(words[1:]), word == "restore")
    kind = SHOP_KIND_WORDS.get(words[1].lower()) if len(words) > 3 else None
    if kind not in sa.KINDS:
        return (f"❌ Use `{PREFIX}shop add title 500 Big Boss`. For `background` and `icon`, attach a picture to the same message.", False)
    picture, files = None, list(getattr(message, "attachments", None) or [])
    if kind != "title" and files:
        if files[0].size > PROFILE_UPLOAD_BYTES:
            return "❌ That file is too big. The limit is 10 MB.", False
        try:
            data = await files[0].read()
            async with profile_lock:
                picture = profilecard.first_frame(await asyncio.to_thread(profilecard.prepare_background if kind == "background" else profilecard.prepare_icon, data))
        except profilecard.PictureError as err:
            return f"❌ {err}", False
        except discord.HTTPException:
            return "❌ I couldn't download that picture. Try sending it again.", False
    return panel_add_item(kind, " ".join(words[3:]), words[2], picture)


def panel_backup_pictures() -> list[str]:
    """Upload shop pictures that aren't in the backup yet. Runs in a thread, with the profile pictures."""
    done = []
    for info in list(panel_store.items.values()):
        if info.get("file") and not info.get("saved") and os.path.exists(profile_store.file_path(info["file"])):
            backup.put_file(profile_store.file_path(info["file"]))
            info["saved"] = True
            done.append(info["file"])
    if done:
        panel_store.save()
    return done


panel_apply()
for _item in panel_store.items:
    if _item.split(":")[0] in sa.ITEMS:
        panel_register(_item)
panel_refresh_shop()


# ---------------- the menu
def panel_embed(text: str, page: str = "", color=None) -> discord.Embed:
    label, emoji = PANEL_PAGES.get(page, ("", "🎛️"))
    return discord.Embed(title=f"🎛️ Panel" + (f": {label}" if label else ""), description=text, color=color or discord.Color.blurple())


def panel_page_text(page: str) -> str:
    if page == "games":
        lines = [f"{'🚫' if g in panel_store.off else '✅'} **{label}**" + (f": \"{panel_store.off[g]}\"" if panel_store.off.get(g) else "") for g, label in GAME_LABELS.items()]
        return "Switch a game off in **every** server, for example while it's broken. Games that are already running can finish.\n\n" + "\n".join(lines)
    if page == "shop":
        mine = [f"**{i['name']}** ({k.split(':')[0]})" for k, i in panel_store.items.items() if k not in panel_store.hidden]
        gone = [shop_name(*k.split(":")) for k in panel_store.hidden if k.split(":")[1] in sa.ITEMS.get(k.split(":")[0], {})]
        return (f"**Add a title** with the button.\n**Add a background or icon** by sending one of these with a picture attached:\n"
                f"`{PREFIX}shop add background 2000 City Lights`\n`{PREFIX}shop add icon 1000 Foxy`\n\n"
                f"`{PREFIX}shop price ghost 900`: change a price\n`{PREFIX}shop remove ghost`: stop selling something. People who own it keep it\n`{PREFIX}shop restore ghost`: sell it again\n\n"
                f"Added by you: {', '.join(mine) or 'nothing yet'}\nOff sale: {', '.join(gone) or 'nothing'}")
    if page == "bot":
        return ("**Update**: get the newest code from GitHub\n**Undo last update**: go back to the code from before the last update, if it broke something\n**Restart**: turn the bot off and on\n\n"
                "If games are running, it tells you first instead of ending them.")
    lines = []
    for key, s in PANEL_SETTINGS[page].items():
        normal = panel_normal(s, key)
        lines.append(f"{s.label}: **{s.show(s.get())}**" + (f" (normal: {s.show(normal)})" if s.get() != normal else ""))
    if page == "profiles":
        lines.append(f"\nPrices are **{'on' if profile_charging() else 'off'}**.")
    return "\n".join(lines) + "\n\nPick one in the menu to change it. It works right away."


class PanelNumberModal(discord.ui.Modal, title="Change it"):
    text = discord.ui.TextInput(label="Number", max_length=12)

    def __init__(self, view: "PanelView", key: str):
        super().__init__(timeout=600)
        s = PANEL_SETTINGS[view.page][key]
        self.view_, self.page, self.key = view, view.page, key
        self.text.label = s.label[:45]
        self.text.placeholder = f"{s.show(s.lo)} to {s.show(s.hi)}, or default"
        self.text.default = str(s.get())

    async def on_submit(self, interaction: discord.Interaction):
        s = PANEL_SETTINGS[self.page][self.key]
        error = panel_set(self.page, self.key, str(self.text.value))
        await self.view_.show(interaction, f"❌ {error}" if error else f"✅ **{s.label}** is {s.show(s.get())} now.")


class PanelOffModal(discord.ui.Modal, title="Switch it off"):
    text = discord.ui.TextInput(label="Message for players (optional)", required=False, max_length=200, placeholder="Chess is being fixed. Back in an hour!")

    def __init__(self, view: "PanelView", game: str):
        super().__init__(timeout=600)
        self.view_, self.game = view, game

    async def on_submit(self, interaction: discord.Interaction):
        panel_switch(self.game, False, str(self.text.value or ""))
        await self.view_.show(interaction, f"✅ **{GAME_LABELS[self.game]}** is off everywhere. Pick it again to switch it back on.")


class PanelTitleModal(discord.ui.Modal, title="A new title"):
    name = discord.ui.TextInput(label="Title", max_length=20, placeholder="Big Boss")
    price = discord.ui.TextInput(label="Price in coins", max_length=12, placeholder="500")

    def __init__(self, view: "PanelView"):
        super().__init__(timeout=600)
        self.view_ = view

    async def on_submit(self, interaction: discord.Interaction):
        await self.view_.show(interaction, panel_add_item("title", str(self.name.value), str(self.price.value).strip())[0])


class PanelView(GuardedView):
    """`P panel`. Only the bot owner can press anything."""

    def __init__(self, page: str = "games"):
        super().__init__(timeout=900)
        self.page, self.message = page, None
        self.build()

    def build(self) -> None:
        self.clear_items()
        self._select("Page", [discord.SelectOption(label=label, value=k, emoji=e, default=k == self.page) for k, (label, e) in PANEL_PAGES.items()], self.pick_page)
        if self.page == "games":
            self._select("Switch a game on or off...", [discord.SelectOption(label=label, value=g, description="Off everywhere. Pick to switch it on" if g in panel_store.off else "On. Pick to switch it off")
                                                       for g, label in GAME_LABELS.items()], self.pick_game)
        elif self.page in PANEL_SETTINGS:
            self._select("Change...", [discord.SelectOption(label=s.label, value=k, description=f"Now: {s.show(s.get())}") for k, s in PANEL_SETTINGS[self.page].items()], self.pick_number)
            if self.page == "profiles":
                self._button("Switch prices off" if profile_charging() else "Switch prices on", self.toggle_prices)
        elif self.page == "shop":
            self._button("Add a title", self.add_title, discord.ButtonStyle.success)
        else:
            self._button("Update", self._run("update"), discord.ButtonStyle.success)
            self._button("Undo last update", self._run("rollback"), discord.ButtonStyle.danger)
            self._button("Restart", self._run("restart"))

    def _select(self, placeholder, options, callback) -> None:
        s = discord.ui.Select(placeholder=placeholder, options=options)

        async def picked(interaction: discord.Interaction):
            await callback(interaction, s.values[0])
        s.callback = picked
        self.add_item(s)

    def _button(self, label, callback, style=discord.ButtonStyle.secondary) -> None:
        b = discord.ui.Button(label=label, style=style, row=2)
        b.callback = callback
        self.add_item(b)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != OWNER_ID:
            await interaction.response.send_message(embed=panel_embed("hahahahaha loser", color=discord.Color.red()), ephemeral=True)
            return False
        return await super().interaction_check(interaction)

    async def show(self, interaction: discord.Interaction, note: str = "") -> None:
        self.build()
        await interaction.response.edit_message(embed=panel_embed((note + "\n\n" if note else "") + panel_page_text(self.page), self.page), view=self)

    async def pick_page(self, interaction: discord.Interaction, page: str) -> None:
        self.page = page
        await self.show(interaction)

    async def pick_game(self, interaction: discord.Interaction, game: str) -> None:
        if game not in panel_store.off:
            return await interaction.response.send_modal(PanelOffModal(self, game))
        panel_switch(game, True)
        await self.show(interaction, f"✅ **{GAME_LABELS[game]}** is on again.")

    async def pick_number(self, interaction: discord.Interaction, key: str) -> None:
        await interaction.response.send_modal(PanelNumberModal(self, key))

    async def toggle_prices(self, interaction: discord.Interaction) -> None:
        flags.set("profile_prices", not profile_charging())
        await self.show(interaction, f"✅ Custom profiles {'cost coins' if profile_charging() else 'are free'} now.")

    async def add_title(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(PanelTitleModal(self))

    def _run(self, command: str):
        async def pressed(interaction: discord.Interaction):
            await interaction.response.defer()

            async def say(text: str):
                await interaction.followup.send(embed=panel_embed(text, "bot"), allowed_mentions=NO_PINGS)
            await handle_restart(interaction, command, [], say)
        return pressed

    async def on_timeout(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


async def panel_prefix(message, rest: str) -> None:
    word = rest.strip().lower()
    view = PanelView(word if word in PANEL_PAGES else "games")
    view.message = await message.channel.send(embed=panel_embed(panel_page_text(view.page), view.page), view=view, allowed_mentions=NO_PINGS)
