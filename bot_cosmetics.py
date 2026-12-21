# Cosmetics commands: P inv, equip, unequip, share, unshare, coown, uncoown, access, purge, owned.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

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
