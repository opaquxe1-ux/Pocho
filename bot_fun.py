# Winemoji (the victory emoji picker and community emoji approval) and P nuke.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.


def winemoji_text(uid: int) -> str:
    def show(game):
        return win_emoji.get(uid, game) or "random"
    return (f"🎉 Your victory emoji: Minesweeper {show('ms')}, chess {show('chess')}, 4 in a Row {show('4row')}\n"
            f"Change it: `{PREFIX}winemoji 🦊` (all games), `{PREFIX}winemoji ms 🦊`, `{PREFIX}winemoji chess 🦊`, `{PREFIX}winemoji 4row 🦊`. "
            f"`{PREFIX}winemoji random` goes back to a random one.\n"
            f"🤔 Chess bot reaction (added to your typed move while it thinks): {win_emoji.get(uid, 'think') or CHESS_THINKING_EMOJI}\n"
            f"Change it: `{PREFIX}winemoji think 🧠`. `{PREFIX}winemoji think default` resets it.\n"
            f"✨ Community emojis: `{PREFIX}winemoji list`, then `{PREFIX}winemoji <name>`. Submit your own: `{PREFIX}winemoji submit <custom emoji> name` (the owner approves it; up to {wl.MAX_PER_USER} each).")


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
        error, rid = wm_lib.submit(uid, name, src_id, animated, unlimited=(uid == OWNER_ID))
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
