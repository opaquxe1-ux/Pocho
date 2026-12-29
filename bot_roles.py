# Custom roles for the support server only: `P role @user x` gives or removes a role, `P roles` lists the ones you manage.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
# (Not to be confused with `roles`, bot.py's moderation badges.)

import customroles as crl

SUPPORT_GUILD_ID = int(os.environ.get("SUPPORT_GUILD_ID", "0") or 0)
CUSTOMROLES_PATH = os.environ.get("CUSTOMROLES_FILE", "custom_roles.json")
custom_roles = crl.CustomRoles(CUSTOMROLES_PATH)
ROLE_SUBCOMMANDS = {"create", "coown", "uncoown", "transfer", "purge", "delete", "name", "rename", "color", "colour"}
ROLE_STYLE_SECONDS = 15   # one name or colour change per role this often
role_styled: dict[int, float] = {}
ROLE_LIMIT = 240          # Discord allows 250 roles in a server; stop a little early
HEX_COLOR = re.compile(r"#([0-9a-fA-F]{6})")


def crole_embed(text: str, kind: str = "ok", title: str = "🎭 Roles") -> discord.Embed:
    color = {"ok": discord.Color.green(), "bad": discord.Color.red(), "info": discord.Color.blurple(),
             "warn": discord.Color.orange()}[kind]
    return discord.Embed(title=title, description=text[:4000], color=color)


async def crole_send(message, text: str, kind: str = "ok", title: str = "🎭 Roles", ping: Optional[int] = None):
    mentions = discord.AllowedMentions(users=[discord.Object(ping)]) if ping else NO_PINGS
    try:
        return await message.channel.send(content=f"<@{ping}>" if ping else None,
                                          embed=crole_embed(text, kind, title), allowed_mentions=mentions)
    except discord.HTTPException:
        return None


def crole_guild() -> Optional[discord.Guild]:
    if bot_client is None or not SUPPORT_GUILD_ID:
        return None
    return bot_client.get_guild(SUPPORT_GUILD_ID)


def crole_sync(guild: discord.Guild) -> None:
    """Forget roles that someone deleted by hand in Discord."""
    if guild.roles:
        custom_roles.forget_missing({r.id for r in guild.roles})


def crole_resolve(uid: int, shortcut: str) -> tuple[int, dict, str]:
    """(role id, entry, 'owner'|'co'|'bot') for a shortcut the person may act on. Raises RoleError."""
    word = (shortcut or "").strip().lower()
    mine = custom_roles.find(uid, word)
    if mine:
        return mine
    if uid == OWNER_ID:
        found = custom_roles.find_any(word)
        if len(found) == 1:
            return found[0][0], found[0][1], "bot"
        if len(found) > 1:
            raise crl.RoleError(f"More than one role uses `{word}`. Use it from the account that manages the one you mean.")
    raise crl.RoleError(f"You don't manage a role with the shortcut `{word}`. `{PREFIX}roles` lists yours.")


async def crole_member(guild: discord.Guild, uid: int) -> Optional[discord.Member]:
    member = guild.get_member(uid)
    if member:
        return member
    try:
        return await guild.fetch_member(uid)
    except discord.NotFound:
        return None


def crole_forbidden_text() -> str:
    return ("I'm not allowed to do that. I need the **Manage Roles** permission, and my own role has to sit "
            "above the custom roles in Server Settings → Roles.")


class RoleTransferView(GuardedView):
    """The new owner presses Accept. Only ownership transfers need this."""

    def __init__(self, role_id: int, from_uid: int, to_uid: int):
        super().__init__(timeout=600)
        self.role_id, self.from_uid, self.to_uid = role_id, from_uid, to_uid
        self.done = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.to_uid:
            await interaction.response.send_message("Only the person who was offered the role can answer.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Accept ownership", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.done:
            return await interaction.response.send_message("This offer is finished.", ephemeral=True)
        self.done = True
        entry = custom_roles.get(self.role_id)
        if entry is None or entry["owner"] != self.from_uid:
            self.stop()
            return await interaction.response.edit_message(
                embed=crole_embed("❌ This role changed hands or was deleted, so the offer no longer applies.", "bad"), view=None)
        try:
            custom_roles.transfer(self.role_id, self.to_uid)
        except crl.RoleError as err:
            self.stop()
            return await interaction.response.edit_message(embed=crole_embed(f"❌ {err}", "bad"), view=None)
        self.stop()
        await interaction.response.edit_message(embed=crole_embed(
            f"🤝 <@{self.to_uid}> is now the owner of **{entry['name']}** (`{entry['shortcut']}`).\n"
            "Who wears the role didn't change.", "ok"), view=None)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.done = True
        self.stop()
        await interaction.response.edit_message(embed=crole_embed(
            f"<@{self.to_uid}> declined. <@{self.from_uid}> still owns the role.", "warn"), view=None)


class RoleConfirmView(GuardedView):
    """Purge and delete ask first."""

    def __init__(self, role_id: int, uid: int, action: str):
        super().__init__(timeout=120)
        self.role_id, self.uid, self.action = role_id, uid, action
        self.confirm.label = "Yes, purge" if action == "purge" else "Yes, delete"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.user.id != self.uid:
            await interaction.response.send_message("Only the person who asked can answer.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(embed=crole_embed("⏳ Working on it...", "info"), view=None)
        guild = crole_guild()
        entry = custom_roles.get(self.role_id)
        role = guild.get_role(self.role_id) if guild else None
        if guild is None or entry is None or role is None:
            return await interaction.edit_original_response(embed=crole_embed("❌ That role is gone already.", "bad"))
        try:
            if self.action == "purge":
                n = await crole_purge(guild, role, entry)
                text = f"🧹 **{entry['name']}** was taken off **{n}** member(s). The role, its owner and its shortcut are untouched."
            else:
                await role.delete(reason=f"Custom role deleted by {interaction.user}")
                custom_roles.delete(self.role_id)
                text = f"🗑️ **{entry['name']}** (`{entry['shortcut']}`) was deleted."
        except discord.Forbidden:
            return await interaction.edit_original_response(embed=crole_embed("❌ " + crole_forbidden_text(), "bad"))
        except discord.HTTPException as err:
            return await interaction.edit_original_response(embed=crole_embed(f"❌ Discord refused: {err}", "bad"))
        await interaction.edit_original_response(embed=crole_embed(text, "ok"))

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(embed=crole_embed("Cancelled. Nothing was changed.", "info"), view=None)


async def crole_purge(guild: discord.Guild, role: discord.Role, entry: dict) -> int:
    """Take the role off everyone wearing it. Returns how many were changed."""
    ids = set(entry.get("wearers", [])) | {m.id for m in role.members}
    done = 0
    for uid in ids:
        member = await crole_member(guild, uid)
        if member is not None and role in member.roles:
            await member.remove_roles(role, reason="Custom role purge")
            done += 1
            await asyncio.sleep(0.3)
    custom_roles.clear_wearers(role.id)
    return done


def role_usage() -> str:
    P = PREFIX
    return (
        f"`{P}role @user x`: give the role with shortcut `x`, or take it off if they already wear it\n"
        f"`{P}role coown @user x` / `{P}role uncoown @user x`: let them give, remove, rename and recolour the role too (owner only)\n"
        f"`{P}role name x New Name` / `{P}role color x #ff8800`: change its name or colour (owner and co-owners). Colour names like `red` and `none` work too\n"
        f"`{P}role transfer @user x`: hand over ownership. They must press Accept\n"
        f"`{P}role purge x`: take the role off everyone. `{P}role delete x`: delete it (owner only, asks first)\n"
        f"`{P}roles`: the roles you own or co-own\n"
        f"Write `myid` instead of @user for yourself, like `{P}role myid x`.\n"
        "Owning a role is not the same as wearing it: ownership only lets you manage it.")


async def role_prefix(message, uid: int, rest: str) -> None:
    guild = crole_guild()
    if getattr(message.guild, "id", None) != SUPPORT_GUILD_ID or guild is None:
        return await crole_send(message, "Custom roles only work in the support server.", "bad")
    crole_sync(guild)
    tokens = rest.split()
    if not tokens:
        return await crole_send(message, role_usage(), "info")
    sub = tokens[0].lower()
    try:
        if sub == "create":
            return await role_create(message, uid, guild, rest)
        if sub in ("coown", "uncoown", "transfer"):
            return await role_manage(message, uid, guild, sub, tokens[1:])
        if sub in ("name", "rename", "color", "colour"):
            return await role_style(message, uid, guild, "name" if sub in ("name", "rename") else "color", rest)
        if sub in ("purge", "delete"):
            return await role_purge_delete(message, uid, guild, sub, tokens[1:])
        return await role_wear(message, uid, guild, tokens)
    except crl.RoleError as err:
        await crole_send(message, f"❌ {err}", "bad")
    except discord.Forbidden:
        await crole_send(message, "❌ " + crole_forbidden_text(), "bad")
    except discord.HTTPException as err:
        await crole_send(message, f"❌ Discord refused: {err}", "bad")


async def role_create(message, uid: int, guild: discord.Guild, rest: str) -> None:
    if uid != OWNER_ID:
        raise crl.RoleError("Only the bot owner can make new custom roles.")
    parts = rest.split(None, 3)   # create @user shortcut Name...
    if len(parts) < 4 or parse_user(parts[1]) is None:
        raise crl.RoleError(f"Use `{PREFIX}role create @owner shortcut Role name` (add `#ff8800` at the end for a colour).")
    owner = parse_user(parts[1])
    shortcut = crl.clean_shortcut(parts[2])
    name_text = parts[3]
    color = discord.Color.default()
    m = HEX_COLOR.search(name_text.split()[-1])
    if m and len(name_text.split()) > 1:
        color = discord.Color(int(m.group(1), 16))
        name_text = name_text.rsplit(None, 1)[0]
    name = crl.clean_name(name_text)
    if await crole_member(guild, owner) is None:
        raise crl.RoleError("That person isn't in the support server.")
    if len(guild.roles) >= ROLE_LIMIT:
        raise crl.RoleError("The server is close to Discord's 250 role limit.")
    custom_roles._check_free(owner, shortcut)
    role = await guild.create_role(name=name, permissions=discord.Permissions.none(), colour=color,
                                   mentionable=False, hoist=False, reason=f"Custom role made by {message.author}")
    try:
        custom_roles.create(role.id, name, shortcut, owner)
    except crl.RoleError:
        await role.delete(reason="Couldn't register the custom role")
        raise
    await crole_send(message, f"✅ Made {role.mention} for <@{owner}> with the shortcut `{shortcut}`.\n"
                              f"They own it but don't wear it yet. They can use `{PREFIX}role @user {shortcut}`.")


async def role_wear(message, uid: int, guild: discord.Guild, tokens: list[str]) -> None:
    if len(tokens) < 2 or parse_user(tokens[0]) is None:
        raise crl.RoleError(f"Use `{PREFIX}role @user shortcut`. `{PREFIX}role` shows every option.")
    target = parse_user(tokens[0])
    role_id, entry, _lvl = crole_resolve(uid, tokens[1])
    role = guild.get_role(role_id)
    if role is None:
        raise crl.RoleError("That role no longer exists in the server.")
    member = await crole_member(guild, target)
    if member is None:
        raise crl.RoleError("That person isn't in the support server.")
    if member.bot:
        raise crl.RoleError("Bots can't wear custom roles.")
    if role in member.roles:
        await member.remove_roles(role, reason=f"Custom role removed by {message.author}")
        custom_roles.remove_wearer(role_id, target)
        await crole_send(message, f"➖ Took {role.mention} off <@{target}>.")
    else:
        await member.add_roles(role, reason=f"Custom role given by {message.author}")
        custom_roles.add_wearer(role_id, target)
        await crole_send(message, f"➕ Gave {role.mention} to <@{target}>.")


async def role_style(message, uid: int, guild: discord.Guild, what: str, rest: str) -> None:
    """`P role name x New Name` and `P role color x #ff8800`, for owners and co-owners. The shortcut never changes."""
    parts = rest.split(None, 2)
    if len(parts) < 3:
        example = "New Name" if what == "name" else "#ff8800"
        raise crl.RoleError(f"Use `{PREFIX}role {what} shortcut {example}`.")
    role_id, entry, _lvl = crole_resolve(uid, parts[1])
    role = guild.get_role(role_id)
    if role is None:
        raise crl.RoleError("That role no longer exists in the server.")
    if what == "name":
        name = crl.clean_name(parts[2]) if uid == OWNER_ID else crl.check_member_name(parts[2], [r.name for r in guild.roles if r.id != role_id])
        change = {"name": name}
    else:
        value = crl.parse_color(parts[2])
        change = {"colour": discord.Color(value)}
    wait = ROLE_STYLE_SECONDS - (time.monotonic() - role_styled.get(role_id, -1000.0))
    if wait > 0:
        raise crl.RoleError(f"That role was just changed. Try again in {int(wait) + 1} seconds.")
    role_styled[role_id] = time.monotonic()
    try:
        await role.edit(**change, reason=f"Custom role {what} changed by {message.author}")
    except discord.HTTPException:
        role_styled.pop(role_id, None)
        raise
    if what == "name":
        old = entry["name"]
        custom_roles.set_name(role_id, name)
        return await crole_send(message, f"✏️ Renamed **{old}** to {role.mention}. The shortcut is still `{entry['shortcut']}`.")
    await crole_send(message, f"🎨 {role.mention} " + (f"is now `#{value:06x}`." if value else "has no colour now."))


async def role_manage(message, uid: int, guild: discord.Guild, sub: str, tokens: list[str]) -> None:
    if len(tokens) < 2 or parse_user(tokens[0]) is None:
        raise crl.RoleError(f"Use `{PREFIX}role {sub} @user shortcut`.")
    target = parse_user(tokens[0])
    role_id, entry, lvl = crole_resolve(uid, tokens[1])
    if lvl == "co":
        raise crl.RoleError("Only the owner of a role can do that. Co-owners can give and remove it, and change its name and colour.")
    role = guild.get_role(role_id)
    label = role.mention if role else f"**{entry['name']}**"
    if await crole_member(guild, target) is None:
        raise crl.RoleError("That person isn't in the support server.")
    if sub == "coown":
        added = custom_roles.add_coowner(role_id, target)
        text = (f"🤝 <@{target}> is now a co-owner of {label}. They can give and remove it, and change its name and colour."
                if added else f"<@{target}> is already a co-owner of {label}.")
        return await crole_send(message, text)
    if sub == "uncoown":
        removed = custom_roles.remove_coowner(role_id, target)
        text = (f"✅ <@{target}> is no longer a co-owner of {label}." if removed
                else f"<@{target}> isn't a co-owner of {label}.")
        return await crole_send(message, text)
    # transfer
    if target == entry["owner"]:
        raise crl.RoleError(f"<@{target}> already owns this role.")
    view = RoleTransferView(role_id, entry["owner"], target)
    await message.channel.send(
        content=f"<@{target}>", allowed_mentions=discord.AllowedMentions(users=[discord.Object(target)]), view=view,
        embed=crole_embed(f"🎁 <@{entry['owner']}> wants to give you ownership of {label} (`{entry['shortcut']}`).\n"
                          "Press **Accept ownership** to take it. This only moves ownership. Who wears the role stays the same.", "info"))


async def role_purge_delete(message, uid: int, guild: discord.Guild, sub: str, tokens: list[str]) -> None:
    if not tokens:
        raise crl.RoleError(f"Use `{PREFIX}role {sub} shortcut`.")
    role_id, entry, lvl = crole_resolve(uid, tokens[0])
    if lvl == "co":
        raise crl.RoleError("Only the owner of a role can do that.")
    role = guild.get_role(role_id)
    label = role.mention if role else f"**{entry['name']}**"
    if sub == "purge":
        text = f"🧹 Take {label} off **everyone** who wears it? The role stays, and so do its owner and shortcut."
    else:
        text = f"🗑️ Delete {label} completely? Everyone loses it and the shortcut `{entry['shortcut']}` is freed. This can't be undone."
    await message.channel.send(embed=crole_embed(text, "warn"), view=RoleConfirmView(role_id, uid, sub), allowed_mentions=NO_PINGS)


def roles_list_text(uid: int) -> str:
    rows = custom_roles.managed_by(uid)
    if not rows:
        return "You don't own or co-own any custom roles."
    lines = []
    for role_id, entry, lvl in rows:
        tag = "owner" if lvl == "owner" else f"co-owner · owner <@{entry['owner']}>"
        lines.append(f"<@&{role_id}> `{entry['shortcut']}` · {tag} · worn by {len(entry['wearers'])}")
    return "\n".join(lines)


async def roles_prefix(message, uid: int, rest: str) -> None:
    guild = crole_guild()
    if getattr(message.guild, "id", None) != SUPPORT_GUILD_ID or guild is None:
        return await crole_send(message, "Custom roles only work in the support server.", "bad")
    crole_sync(guild)
    who = uid
    if rest.strip():
        other = parse_user(rest.split()[0])
        if other is None:
            return await crole_send(message, f"❌ Use `{PREFIX}roles`" + (" or `roles @user`." if uid == OWNER_ID else "."), "bad")
        if uid != OWNER_ID and other != uid:
            return await crole_send(message, "❌ You can only see your own roles.", "bad")
        who = other
    title = "🎭 Your roles" if who == uid else "🎭 Roles"
    text = roles_list_text(who)
    if who != uid:
        text = f"<@{who}>\n" + text
    await crole_send(message, text, "info", title)


async def server_roles_prefix(message) -> None:
    """`P server roles`: every role in the support server, top role first, numbered 1, 2, 3... (H) marks hoisted roles."""
    guild = crole_guild()
    if getattr(message.guild, "id", None) != SUPPORT_GUILD_ID or guild is None:
        return await crole_send(message, "This only works in the support server.", "bad", "📋 Server roles")
    rows = [r for r in sorted(guild.roles, key=lambda r: r.position, reverse=True) if not r.is_default()]
    if not rows:
        return await crole_send(message, "There are no roles in this server.", "info", "📋 Server roles")
    lines = [f"`{n:>2}.` {r.mention}" + (" **(H)**" if r.hoist else "") for n, r in enumerate(rows, 1)]
    pages, cur = [], ""
    for line in lines:
        if len(cur) + len(line) + 1 > 3800:
            pages.append(cur)
            cur = ""
        cur += line + "\n"
    pages.append(cur)
    for i, page in enumerate(pages):
        e = discord.Embed(title=f"📋 Server roles ({len(rows)})" + (f" · page {i + 1}/{len(pages)}" if len(pages) > 1 else ""),
                          description=page, color=discord.Color.blurple())
        if i == len(pages) - 1:
            e.set_footer(text="1 is the top role. (H) = shown separately in the member list.")
        try:
            await message.channel.send(embed=e, allowed_mentions=NO_PINGS)
        except discord.HTTPException:
            return


# ---------------------------------------------------------------------------------------------
# Tags from roles: a member who holds a mapped role in the support server gets that tag on the bot's replies.
import roletags as rtg

ROLETAGS_PATH = os.environ.get("ROLETAGS_FILE", "role_tags.json")
role_tags = rtg.RoleTags(ROLETAGS_PATH)
member_roles: dict[int, tuple[float, frozenset]] = {}      # user id -> (when checked, their role ids in the support server)
ROLE_CACHE_SECONDS = 300
ctx_guild: contextvars.ContextVar = contextvars.ContextVar("ctx_guild", default=0)
ROLE_ID = re.compile(r"<@&(\d+)>|(\d{15,25})")


async def note_member_roles(user, guild_id) -> None:
    """Remember which server this task is in, and what support-server roles the person holds right now.
    In the support server the message already carries their roles; elsewhere it looks them up (at most every 5 minutes)."""
    ctx_guild.set(guild_id or 0)
    if not role_tags.tags or not SUPPORT_GUILD_ID:
        return
    uid = getattr(user, "id", 0)
    now = time.time()
    if guild_id == SUPPORT_GUILD_ID and hasattr(user, "roles"):
        member_roles[uid] = (now, frozenset(r.id for r in user.roles))
        return
    hit = member_roles.get(uid)
    if hit and now - hit[0] < ROLE_CACHE_SECONDS:
        return
    guild = crole_guild()
    if guild is None:
        return
    try:
        member = await guild.fetch_member(uid)
        member_roles[uid] = (now, frozenset(r.id for r in member.roles))
    except discord.NotFound:
        member_roles[uid] = (now, frozenset())
    except discord.HTTPException:
        pass


def available_role_tags(uid: int) -> list[str]:
    """Keys of the tags this person holds the roles for (and that may show here), highest role first."""
    hit = member_roles.get(uid)
    if not hit:
        return []
    here = ctx_guild.get()
    guild = crole_guild()
    out = []
    for key, tag in role_tags.tags.items():
        if tag["role"] in hit[1] and (not tag["support"] or here == SUPPORT_GUILD_ID):
            role = guild.get_role(tag["role"]) if guild else None
            out.append((role.position if role else 0, key))
    return [k for _p, k in sorted(out, reverse=True)]


def shown_role_tag(uid: int) -> Optional[str]:
    """The tag key to show, or None. A person's choice wins when they still qualify; otherwise the highest role's tag."""
    choice = role_tags.choice(uid)
    if choice == "none":
        return None
    keys = available_role_tags(uid)
    if choice in keys:
        return choice
    return keys[0] if keys else None


def tag_suppressed(uid: int) -> bool:
    return role_tags.choice(uid) == "none"


def tag_embed(text: str, kind: str = "info") -> discord.Embed:
    return crole_embed(text, kind, "🏷️ Tags")


async def tag_prefix(message, uid: int, rest: str) -> None:
    """Everyone except the owner: `P tag` lists your tags, `P tag manager` picks one, `P tag none` hides, `P tag auto` resets."""
    word = rest.strip().lower()
    keys = available_role_tags(uid)
    if word:
        if word in ("none", "off", "hide"):
            role_tags.choose(uid, "none")
        elif word in ("auto", "default", "reset"):
            role_tags.choose(uid, None)
        elif word in keys:
            role_tags.choose(uid, word)
        else:
            names = ", ".join(f"`{k}`" for k in keys) or "none"
            return await message.channel.send(embed=tag_embed(
                f"❌ You can't use `{word}`. Your tags: {names}. Others: `none` (hide), `auto` (highest role).", "bad"), allowed_mentions=NO_PINGS)
    shown = shown_role_tag(uid)
    if shown:
        t = role_tags.tags[shown]
        now = f"{emo(rtg.slot_for(shown), '🏷️')} **[{t['label']}]**"
    else:
        now = "no tag"
    lines = [f"Showing: {now}"]
    if keys:
        lines.append("Your tags: " + ", ".join(f"{emo(rtg.slot_for(k), '🏷️')} `{k}`" for k in keys))
        lines.append(f"Switch with `{PREFIX}tag <name>`, hide with `{PREFIX}tag none`, go back to the highest role's tag with `{PREFIX}tag auto`.")
    else:
        lines.append("You don't hold a role that gives a tag.")
    await message.channel.send(embed=tag_embed("\n".join(lines)), allowed_mentions=NO_PINGS)


async def tagrole_command(message, tokens: list[str]) -> None:
    """Owner: `P tagrole add @role key [support] Label words`, `remove key`, `list`."""
    sub = tokens[0].lower() if tokens else "list"
    guild = crole_guild()
    if sub == "add":
        m = ROLE_ID.fullmatch(tokens[1]) if len(tokens) > 1 else None
        if not m or len(tokens) < 3:
            return await message.channel.send(embed=tag_embed(
                f"Use `{PREFIX}tagrole add @role key Label` (put `support` before the label to show it only in the support server).", "bad"))
        role_id = int(m.group(1) or m.group(2))
        if guild is None or guild.get_role(role_id) is None:
            return await message.channel.send(embed=tag_embed("❌ I can't find that role in the support server (is `SUPPORT_GUILD_ID` set?).", "bad"))
        words = tokens[3:]
        support = bool(words) and words[0].lower() == "support"
        label = " ".join(words[1:] if support else words)
        try:
            role_tags.add(tokens[2], role_id, label, support)
        except rtg.TagError as err:
            return await message.channel.send(embed=tag_embed(f"❌ {err}", "bad"))
        key = tokens[2].lower()
        t = role_tags.tags[key]
        return await message.channel.send(embed=tag_embed(
            f"✅ <@&{role_id}> now gives the tag **[{t['label']}]** (`{key}`)" + (", support server only" if support else ", everywhere") + ".\n"
            f"Custom emoji: add one named `{rtg.slot_for(key)}` with `{PREFIX}addemoji`.", "ok"), allowed_mentions=NO_PINGS)
    if sub == "remove":
        if len(tokens) < 2 or not role_tags.remove(tokens[1]):
            return await message.channel.send(embed=tag_embed("❌ No tag with that key. `" + PREFIX + "tagrole list` shows them.", "bad"))
        return await message.channel.send(embed=tag_embed(f"🗑️ Removed the `{tokens[1].lower()}` tag.", "ok"))
    if sub == "list":
        if not role_tags.tags:
            return await message.channel.send(embed=tag_embed(f"No role tags yet. `{PREFIX}tagrole add @role key Label` makes one.", "info"))
        lines = [f"{emo(rtg.slot_for(k), '🏷️')} `{k}` · <@&{t['role']}> · **[{t['label']}]** · " + ("support server only" if t["support"] else "everywhere")
                 for k, t in role_tags.tags.items()]
        return await message.channel.send(embed=tag_embed("\n".join(lines)), allowed_mentions=NO_PINGS)
    await message.channel.send(embed=tag_embed(f"Use `{PREFIX}tagrole add|remove|list`.", "bad"))
