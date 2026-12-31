# `P shop`: backgrounds, icons and titles for the profile, bought with P coins.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
# What's for sale, the prices and the drawings are in shopart.py. What people own is kept with their coins.
import prices as pr
import shopart as sa

SHOP_KIND_WORDS = {"background": "background", "backgrounds": "background", "bg": "background", "bgs": "background",
                   "icon": "icon", "icons": "icon", "title": "title", "titles": "title", **dict.fromkeys(("profile", "profiles", "custom", "custom profile", "custom profiles"), "profile")}
SHOP_PAGES = {"profile": "Custom profiles", **sa.KINDS}
SHOP_LOOK_KEYS = {"background": "background", "icon": "shop_icon", "title": "title"}


# ---------------- prices the owner can change
shop_prices = pr.Prices(PRICES_PATH)
SHOP_PRICE_WORDS = {"profile": "new", "new profile": "new", "custom profile": "new", "new": "new", "edit": "edit", "changes": "edit", "gif": "gif", "gifs": "gif"}
SHOP_PRICE_NAMES = {"new": "New custom profile", "edit": "Changing a custom profile", "gif": "GIFs on a custom profile"}
SHOP_NORMAL_PRICES = {**{f"{kind}:{key}": price for kind, items in sa.ITEMS.items() for key, (_n, price) in items.items()},
                      **{f"profile:{key}": price for key, price in PROFILE_PRICES.items()}}


def shop_apply_prices() -> None:
    """Put the owner's prices over the normal ones, everywhere they're read from."""
    for item, normal in SHOP_NORMAL_PRICES.items():
        kind, key = item.split(":")
        price = shop_prices.data.get(item, normal)
        if kind == "profile":
            PROFILE_PRICES[key] = price
        else:
            sa.ITEMS[kind][key] = (sa.ITEMS[kind][key][0], price)
    sa.sheet.cache_clear()              # the pictures have prices on them


shop_apply_prices()


def shop_set_price(rest: str) -> tuple[str, bool]:
    """`P shop price ghost 900`, or `default` instead of a number. (what to say, did it work)."""
    name, _, amount = rest.strip().rpartition(" ")
    name, amount = name.strip().lower(), amount.lower().replace(",", "")
    found = ("profile", SHOP_PRICE_WORDS[name]) if name in SHOP_PRICE_WORDS else sa.find(name)
    if found is None or not (amount == "default" or amount.isdigit() and int(amount) <= cn.MAX_COINS):
        return (f"❌ Use `{PREFIX}shop price ghost 900`, with the name of something in the shop. For custom profiles use `profile` (a new one), "
                f"`edit` (changing it later) or `gif`. `default` instead of a number goes back to the normal price."), False
    item = ":".join(found)
    shop_prices.set(item, None if amount == "default" else int(amount))
    shop_apply_prices()
    label = SHOP_PRICE_NAMES[found[1]] if found[0] == "profile" else shop_name(*found)
    now = PROFILE_PRICES[found[1]] if found[0] == "profile" else sa.ITEMS[found[0]][found[1]][1]
    return f"✅ **{label}** costs {coin_text(now)} now.", True


def shop_prices_text() -> str:
    p = PROFILE_PRICES
    parts = [f"**Custom profiles**{'' if profile_charging() else ' (free right now)'}\nNew custom profile: **{p['new']:,}**\nChanging it later: **{p['edit']:,}** for {profile_span(PROFILE_EDIT)}\nGIFs: **{p['gif']:,}** extra, once for each profile"]
    parts += [f"**{sa.KINDS[kind]}**\n" + "\n".join(f"{name}: **{price:,}**" for name, price in sa.on_sale(kind).values()) for kind in sa.ITEMS]
    return "All prices in P coins.\n\n" + "\n\n".join(parts)


def shop_name(kind: str, key: str) -> str:
    return sa.ITEMS[kind][key][0]


def shop_owns(uid: int, kind: str, key: str) -> bool:
    return key in sa.ITEMS[kind] and f"{kind}:{key}" in coins.owned(uid)


def shop_owned(uid: int, kind: str) -> list[str]:
    return [key for key in sa.ITEMS[kind] if shop_owns(uid, kind, key)]


def shop_using(uid: int, kind: str, key: str) -> bool:
    return profile_store.look(uid).get(SHOP_LOOK_KEYS[kind]) == key


def shop_use(uid: int, kind: str, key: str) -> None:
    """Put something they own on their profile."""
    profile_store.set(uid, **{SHOP_LOOK_KEYS[kind]: key}, **({"own_icon": None} if kind == "icon" else {}))


def shop_find(uid: int, kind: str, text: str) -> tuple[Optional[str], Optional[str]]:
    """(key, None) for something from the shop they own, (None, why not) if they don't, or (None, None) if it isn't from the shop."""
    found = sa.find(text)
    if found is None or found[0] != kind:
        return None, None
    key = found[1]
    if shop_owns(uid, kind, key):
        return key, None
    return None, f"You don't own **{shop_name(kind, key)}** yet. Get it with `{PREFIX}shop {shop_name(kind, key).lower()}`."


def shop_embed(text: str, color=None, title: str = "🛍️ P shop") -> discord.Embed:
    return discord.Embed(title=title, description=text, color=color or discord.Color.gold())


class ShopView(GuardedView):
    """The shop. Picking something shows it on your own card first; nothing is bought until you press Buy."""

    def __init__(self, uid: int, guild_id: int, name: str, user=None, kind: str = "background", key: Optional[str] = None, send=None):
        super().__init__(timeout=300)
        self.uid, self.guild_id, self.name, self.user = uid, guild_id, name, user
        self.kind, self.key, self.note, self.message, self.send = kind, key, "", None, send
        self.shown = 0              # the price on the Buy button
        self.build()

    def build(self) -> None:
        self.clear_items()
        self._select("What are you looking for?", [discord.SelectOption(label=label, value=k, default=k == self.kind) for k, label in SHOP_PAGES.items()], self.pick_kind)
        if self.kind == "profile":
            return self._profile_button()
        if sa.on_sale(self.kind):
            self._select("Look at one...", [discord.SelectOption(
                label=name, value=key, description="You own this" if shop_owns(self.uid, self.kind, key) else f"{price:,} P coins", default=key == self.key)
                for key, (name, price) in sa.on_sale(self.kind).items()], self.pick_item)
        if self.key is None:
            return
        price = self.shown = sa.ITEMS[self.kind][self.key][1]
        if not shop_owns(self.uid, self.kind, self.key):
            short = price - coins.balance(self.uid)
            self._button(f"Buy for {price:,}" if short <= 0 else f"You need {short:,} more", self.buy, discord.ButtonStyle.success, short > 0)
        else:
            using = shop_using(self.uid, self.kind, self.key)
            self._button("On your profile" if using else "Put it on my profile", self.use, discord.ButtonStyle.primary, using)
        self._button("Back", self.back)

    def _profile_button(self) -> None:
        price = PROFILE_PRICES["new"] if profile_charging() else 0
        short = price - coins.balance(self.uid)
        if profile_store.full(self.uid):
            self._button("You have the most you can have", self.new_profile, disabled=True)
        elif short > 0:
            self._button(f"You need {short:,} more", self.new_profile, discord.ButtonStyle.success, True)
        else:
            self._button(f"New custom profile: {price:,}" if price else "New custom profile: free", self.new_profile, discord.ButtonStyle.success)

    async def new_profile(self, interaction: discord.Interaction) -> None:
        """Asks with a Pay button in a new message, then tells them how to style it."""
        await interaction.response.defer()

        async def then():
            await self.send(embed=profile_embed(profile_made_text(self.uid), "ok"), allowed_mentions=NO_PINGS)
            if self.message is not None and self.kind == "profile":
                self.build()
                e, files = await self.page()
                await self.message.edit(embed=e, attachments=files, view=self)
        await profile_ask(self.send, self.uid, "new", then)

    def _select(self, placeholder, options, callback) -> None:
        s = discord.ui.Select(placeholder=placeholder, options=options)

        async def picked(interaction: discord.Interaction):
            await callback(interaction, s.values[0])
        s.callback = picked
        self.add_item(s)

    def _button(self, label, callback, style=discord.ButtonStyle.secondary, disabled: bool = False) -> None:
        b = discord.ui.Button(label=label, style=style, disabled=disabled, row=2)
        b.callback = callback
        self.add_item(b)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.uid:
            await interaction.response.send_message(embed=shop_embed(f"This is someone else's shop window. Open your own with `{PREFIX}shop`.", discord.Color.red()), ephemeral=True)
            return False
        return True

    async def page(self) -> tuple[discord.Embed, list[discord.File]]:
        """The embed and picture for what's open now."""
        have = f"You have {coin_text(coins.balance(self.uid))}."
        if self.kind == "profile":
            return shop_embed(f"{have}\n\n**Custom profiles**\nA custom profile can have your **own pictures**, and you can keep up to {profilestore.MAX_CUSTOM} and switch between them.\n\n"
                              f"{profile_prices_text()}\n\nYou have {len(profile_store.profiles(self.uid)) - 1} of {profilestore.MAX_CUSTOM}. See them with `{PREFIX}profile list`."), []
        if self.key is None:
            mine = [shop_name(self.kind, k) for k in shop_owned(self.uid, self.kind)]
            text = f"{have}\n\n**{sa.KINDS[self.kind]}**\n"
            if self.kind == "title":
                text += "The line under your name on your profile.\n\n" + "\n".join(
                    f"**{name}**: " + ("you own this" if shop_owns(self.uid, "title", key) else coin_text(price)) for key, (name, price) in sa.on_sale("title").items())
            else:
                text += "Pick one below to see it on your own profile before you buy." + (f"\nYou own: {', '.join(mine)}" if mine else "")
            text += "\n\nWant your own pictures? Pick **Custom profiles** in the menu."
            e = shop_embed(text)
            if self.kind == "title":
                return e, []
            data = await asyncio.to_thread(sa.sheet, self.kind)
        else:
            name, price = sa.ITEMS[self.kind][self.key]
            owned = shop_owns(self.uid, self.kind, self.key)
            e = shop_embed((self.note + "\n\n" if self.note else "") + f"**{name}**\n" + ("You own this." if owned else f"Costs {coin_text(price)}.")
                           + f" {have}\n\n" + ("" if owned and shop_using(self.uid, self.kind, self.key) else "This is how your profile would look:"))
            data = await profile_png(self.guild_id, self.uid, self.name, self.user, still=True,
                                     extra={SHOP_LOOK_KEYS[self.kind]: self.key, **({"own_icon": None} if self.kind == "icon" else {})})
        e.set_image(url="attachment://shop.png")
        return e, [_file(data, "shop.png")]

    async def show(self, interaction: discord.Interaction) -> None:
        if not interaction.response.is_done():
            await interaction.response.defer()
        self.build()
        e, files = await self.page()
        await interaction.edit_original_response(embed=e, attachments=files, view=self)

    async def pick_kind(self, interaction: discord.Interaction, kind: str) -> None:
        self.kind, self.key, self.note = kind, None, ""
        await self.show(interaction)

    async def pick_item(self, interaction: discord.Interaction, key: str) -> None:
        self.key, self.note = key, ""
        await self.show(interaction)

    async def back(self, interaction: discord.Interaction) -> None:
        self.key, self.note = None, ""
        await self.show(interaction)

    async def buy(self, interaction: discord.Interaction) -> None:
        if self.key is None:            # they pressed Back a moment earlier
            return await self.show(interaction)
        price = sa.ITEMS[self.kind][self.key][1]
        if f"{self.kind}:{self.key}" in sa.HIDDEN and not shop_owns(self.uid, self.kind, self.key):
            self.note = "❌ This isn't for sale any more."
        elif price != self.shown and not shop_owns(self.uid, self.kind, self.key):
            self.note = "The price changed just now, so nothing was paid. Press Buy again if you still want it."
        elif coins.buy(self.uid, f"{self.kind}:{self.key}", price):       # refuses if it's already theirs, so a double tap is safe
            self.note = "✅ It's yours!"
        elif not shop_owns(self.uid, self.kind, self.key):
            self.note = "❌ You don't have enough P coins for this any more."
        await self.show(interaction)

    async def use(self, interaction: discord.Interaction) -> None:
        if profile_need(self.uid):
            self.note = f"🔒 Your profile **{profile_store.active(self.uid)['name']}** can't be changed for free any more. Unlock it with `{PREFIX}profile edit`, or pick another one with `{PREFIX}profile list`."
        elif self.key is not None and shop_owns(self.uid, self.kind, self.key):
            shop_use(self.uid, self.kind, self.key)
            self.note = f"✅ It's on your profile now. See it with `{PREFIX}profile`."
        await self.show(interaction)

    async def on_timeout(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


# ---------------- the inventory
INVENTORY_PAGES = {"boards": "Boards and cards", "profiles": "Profiles"}
INVENTORY_WORDS = {"profile": "profiles", "profiles": "profiles", "boards": "boards", "cosmetics": "boards"}


class InventoryView(ProfileListView):
    """`P inv`: a page for board cosmetics, and one for profiles and what they bought for them."""

    def __init__(self, uid: int, guild_id: int, name: str, user, send, tab: str = "boards"):
        self.tab = tab
        super().__init__(uid, guild_id, name, user, send)

    def build(self) -> None:
        if self.tab == "profiles":
            super().build()             # the switch menu and the New button
        else:
            self.clear_items()
        s = discord.ui.Select(placeholder="Page", row=4, options=[discord.SelectOption(label=label, value=k, default=k == self.tab) for k, label in INVENTORY_PAGES.items()])

        async def picked(interaction: discord.Interaction):
            self.tab = s.values[0]
            await interaction.response.defer()
            await self.redraw(interaction.edit_original_response)
        s.callback = picked
        self.add_item(s)

    async def page(self) -> tuple[discord.Embed, Optional[discord.File]]:
        if self.tab == "boards":
            return cos_inventory_embed(self.uid), None
        e, file = await super().page()
        e.title = "🎒 Your inventory: profiles"
        look = profile_store.look(self.uid)
        for kind, label in sa.KINDS.items():
            mine = shop_owned(self.uid, kind)
            e.add_field(name=label, value="\n".join(f"{'✅' if look.get(SHOP_LOOK_KEYS[kind]) == k else '▫️'} {shop_name(kind, k)}" for k in mine) or "None yet", inline=True)
        e.set_footer(text=f"{PREFIX}profile edit: use these on the profile you're using · {PREFIX}shop: get more")
        return e, file

    async def redraw(self, edit) -> None:
        self.build()
        e, file = await self.page()
        await edit(embed=e, attachments=[file] if file else [], view=self)


async def inventory_open(guild, uid: int, user, send, tab: str = "boards") -> InventoryView:
    """Send the inventory with `send`."""
    user = await profile_user(guild, uid, user)
    name = getattr(user, "display_name", None)
    view = InventoryView(uid, getattr(guild, "id", 0), name if isinstance(name, str) else await profile_name(guild, uid), user, send, tab)
    e, file = await view.page()
    view.message = await send(embed=e, view=view, allowed_mentions=NO_PINGS, **({"file": file} if file else {}))
    return view


def shop_words_ok(command: str, rest: str) -> bool:
    """Is this really a shop command? For no-prefix mode, where "buy me a coffee" is just chat."""
    w = rest.lower().split()
    if not w:
        return True
    if command == "shop" and (w == ["prices"] or len(w) > 2 and w[0] == "price" and (w[-1] == "default" or w[-1].replace(",", "").isdigit())):
        return True
    if command == "shop" and (w[0] in ("remove", "restore") and sa.find(" ".join(w[1:])) or w[0] == "add" and len(w) > 3 and w[1] in SHOP_KIND_WORDS and w[2].replace(",", "").isdigit()):
        return True
    return sa.find(rest) is not None or rest.lower().strip() in SHOP_KIND_WORDS or command == "shop" and (
         len(w) > 2 and w[0] in ("give", "take") and USER_TOKEN.fullmatch(w[1]) is not None)


def shop_owner_text(words: list[str]) -> tuple[str, bool]:
    """`P shop give|take @user item`. (what to say, did it work)."""
    word, target = words[0].lower(), parse_user(words[1]) if len(words) > 2 else None
    found = sa.find(" ".join(words[2:])) if target else None
    if found is None:
        return f"❌ Use `{PREFIX}shop {word} @user ghost`, with the name of something in the shop.", False
    kind, key = found
    name = shop_name(kind, key)
    if not coins.set_owned(target, f"{kind}:{key}", word == "give"):
        return f"<@{target}> {'already owns' if word == 'give' else 'does not own'} **{name}**.", False
    if word == "take":
        profile_store.strip(target, SHOP_LOOK_KEYS[kind], key)
    return (f"<@{target}> now owns **{name}**, for free." if word == "give" else f"<@{target}> doesn't own **{name}** any more. They didn't get P coins back."), True


async def shop_open(guild, uid: int, user, rest: str, send) -> tuple[dict, Optional[ShopView]]:
    """What to send for `P shop ...`, and the view (or None for a plain answer)."""
    words = rest.split()
    kind, key = SHOP_KIND_WORDS.get(rest.lower().strip()), None
    if words and kind is None:
        found = sa.find(rest)
        if found is None or ":".join(found) in sa.HIDDEN and not shop_owns(uid, *found):
            return {"embed": shop_embed(f"❌ There's nothing called that. Open `{PREFIX}shop` to see everything.", discord.Color.red()), "allowed_mentions": NO_PINGS}, None
        kind, key = found
    user = await profile_user(guild, uid, user)
    name = getattr(user, "display_name", None)
    if not isinstance(name, str):
        name = await profile_name(guild, uid)
    view = ShopView(uid, getattr(guild, "id", 0), name, user, kind or "background", key, send)
    e, files = await view.page()
    return {"embed": e, "files": files, "view": view, "allowed_mentions": NO_PINGS}, view


async def shop_prefix(message, uid: int, rest: str) -> None:
    words = rest.split()
    if rest.lower().strip() == "prices":
        await message.channel.send(embed=shop_embed(shop_prices_text()), allowed_mentions=NO_PINGS)
        return
    if words and words[0].lower() in ("give", "take", "price", "add", "remove", "restore"):
        if uid != OWNER_ID:
            e = shop_embed("hahahahaha loser", discord.Color.red())
        else:
            text, ok = await panel_shop_command(message, words) if words[0].lower() in ("add", "remove", "restore") else shop_set_price(" ".join(words[1:])) if words[0].lower() == "price" else shop_owner_text(words)
            e = shop_embed(text, discord.Color.green() if ok else discord.Color.red())
        await message.channel.send(embed=e, allowed_mentions=NO_PINGS)
        return
    kwargs, view = await shop_open(message.guild, uid, message.author, rest, message.channel.send)
    sent = await message.channel.send(**kwargs)
    if view is not None:
        view.message = sent
