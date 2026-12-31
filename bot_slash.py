# More slash commands: /cosmetics, /winemoji, /nuke, /commands and /whatsnew.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
# (The /pocho group is full: Discord allows only 25 subcommands in one group, so these are their own commands.)


class SlashChannel:
    """Looks like a text channel to the typed-command code, but answers the slash command."""

    def __init__(self, interaction: discord.Interaction):
        self.interaction = interaction
        self.id = interaction.channel_id

    async def send(self, *args, **kwargs):
        if kwargs.get("view") is None:
            kwargs.pop("view", None)
        if kwargs.get("file") is None:
            kwargs.pop("file", None)
        return await self.interaction.followup.send(*args, wait=True, **kwargs)


class SlashMessage:
    """Looks like the message of a typed command, so the typed-command code can answer a slash command too."""

    def __init__(self, interaction: discord.Interaction):
        self.author = interaction.user
        self.guild = interaction.guild
        self.channel = SlashChannel(interaction)
        self.owner_proxy = False


cosmetics_slash = app_commands.Group(name="cosmetics", description="Your cosmetics (chess boards and more)")
winemoji_slash = app_commands.Group(name="winemoji", description="Your victory emoji and the community emojis")

COSMETIC_CHOICES = [app_commands.Choice(name=info["name"], value=item) for item, info in cos.ITEMS.items()]


@cosmetics_slash.command(name="inventory", description="See your cosmetics and what you're wearing")
@app_commands.describe(page="Which page to open")
@app_commands.choices(page=[app_commands.Choice(name=label, value=key) for key, label in INVENTORY_PAGES.items()])
async def cosmetics_inventory_cmd(interaction: discord.Interaction, page: Optional[str] = None):
    await interaction.response.defer(ephemeral=True)

    async def send(**kwargs):
        return await interaction.followup.send(ephemeral=True, wait=True, **kwargs)
    await inventory_open(interaction.guild, interaction.user.id, interaction.user, send, page or "boards")


@cosmetics_slash.command(name="equip", description="Wear a cosmetic")
@app_commands.describe(item="Which one")
@app_commands.choices(item=COSMETIC_CHOICES)
async def cosmetics_equip_cmd(interaction: discord.Interaction, item: str):
    reply = equip_command(interaction.user.id, item)
    await interaction.response.send_message(embed=cos_reply_embed("equip", reply), ephemeral=True)


@cosmetics_slash.command(name="unequip", description="Go back to the normal look")
@app_commands.describe(game="Which game (leave empty for all)")
@app_commands.choices(game=[app_commands.Choice(name="Chess", value="chess")])
async def cosmetics_unequip_cmd(interaction: discord.Interaction, game: Optional[str] = None):
    reply = unequip_command(interaction.user.id, game or "all")
    await interaction.response.send_message(embed=cos_reply_embed("unequip", reply), ephemeral=True)


@cosmetics_slash.command(name="owned", description="List the cosmetics you own")
async def cosmetics_owned_cmd(interaction: discord.Interaction):
    reply = owned_command(interaction.user.id, "")
    await interaction.response.send_message(embed=cos_reply_embed("owned", reply), ephemeral=True)


@winemoji_slash.command(name="set", description="Pick the emoji your boards fill with after a win")
@app_commands.describe(emoji="An emoji, a community emoji name, or 'random'", game="Only for one game (leave empty for all)")
@app_commands.choices(game=[app_commands.Choice(name=n, value=v) for n, v in (
    ("Minesweeper", "ms"), ("Chess", "chess"), ("4 in a Row", "4row"), ("Chess bot reaction", "think"))])
async def winemoji_set_cmd(interaction: discord.Interaction, emoji: str, game: Optional[str] = None):
    reply = winemoji_command(interaction.user.id, f"{game} {emoji}" if game else emoji)
    await interaction.response.send_message(embed=wm_reply_embed(reply), ephemeral=True)


@winemoji_slash.command(name="show", description="See your victory emojis")
async def winemoji_show_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=wm_reply_embed(winemoji_text(interaction.user.id)), ephemeral=True)


@winemoji_slash.command(name="list", description="The community victory emojis everyone can use")
async def winemoji_list_cmd(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    await send_info(SlashMessage(interaction), wm_list_text(), "Community victory emojis")


@winemoji_slash.command(name="submit", description="Suggest a custom emoji for everyone (the owner approves it)")
@app_commands.describe(emoji="Paste a custom Discord emoji", name="A short name for it, like fox")
async def winemoji_submit_cmd(interaction: discord.Interaction, emoji: str, name: Optional[str] = None):
    await interaction.response.defer(ephemeral=True)
    await winemoji_async(SlashMessage(interaction), interaction.user.id, f"submit {emoji} {name or ''}".strip())


@app_commands.command(name="nuke", description="Send a joke cartoon blast GIF at a country")
@app_commands.describe(country="Which country")
async def nuke_slash_cmd(interaction: discord.Interaction, country: str):
    await interaction.response.defer()
    await nuke_command(SlashMessage(interaction), interaction.user.id, country)


COMMAND_PAGE_CHOICES = [app_commands.Choice(name=label, value=k) for k, label, _n in COMMAND_PAGES]


@app_commands.command(name="commands", description="The list of commands, one page per game")
@app_commands.describe(page="Which page")
@app_commands.choices(page=COMMAND_PAGE_CHOICES)
async def commands_slash_cmd(interaction: discord.Interaction, page: Optional[str] = None):
    await interaction.response.defer()
    await send_commands(SlashMessage(interaction), interaction.user.id, page or "")


@app_commands.command(name="whatsnew", description="What changed in the latest update")
async def whatsnew_slash_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embeds=whatsnew_embeds(whatsnew.ENTRIES[:1]))


def _mini_slash(kit, name: str, description: str, move_label: str, move_hint: str):
    """/tictactoe and /battleship: challenge someone or the bot, move, resign, show the game, leaderboard."""
    @app_commands.command(name=name, description=description)
    @app_commands.describe(action="What to do", opponent="Who to challenge (leave empty for an open game)", level="Bot strength",
                           move=f"{move_label} ({move_hint})")
    @app_commands.choices(action=[
        app_commands.Choice(name="challenge", value="challenge"), app_commands.Choice(name="play the bot", value="bot"),
        app_commands.Choice(name="move", value="move"), app_commands.Choice(name="resign", value="resign"),
        app_commands.Choice(name="show the game", value="board"), app_commands.Choice(name="leaderboard", value="top"),
        app_commands.Choice(name="my game history", value="history"), app_commands.Choice(name="replay my last game", value="replay")],
        level=[app_commands.Choice(name=n.title(), value=n) for n in ("easy", "medium", "hard", "expert")])
    async def command(interaction: discord.Interaction, action: str, opponent: Optional[discord.User] = None,
                      level: Optional[str] = None, move: Optional[str] = None):
        uid = interaction.user.id
        if action == "challenge":
            error = await kit.challenge(interaction.channel, uid, opponent.id if opponent else None, interaction)
        elif action == "bot":
            error = await kit.start_bot(interaction.channel, uid, level or "", interaction)
        elif action == "move":
            parsed = kit.parse_move(move or "")
            error = await kit.play(interaction.channel, uid, parsed, interaction) if parsed is not None else f"❌ {kit.move_help()}"
        else:
            error = await kit.command(interaction.channel, uid, action, interaction)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
    return command


tictactoe_slash = _mini_slash(ttt_kit, "tictactoe", "Tic-Tac-Toe: challenge someone or the bot, play, resign", "Cell", "1 to 9")
battleship_slash = _mini_slash(bs_kit, "battleship", "Battleship: challenge someone or the bot, fire, resign", "Spot", "like B4")

@app_commands.command(name="top", description="The top winners today or this week")
@app_commands.describe(period="Today or this week (resets at midnight UTC; weeks start on Monday)", game="Which game (default: all games)")
@app_commands.choices(period=[app_commands.Choice(name="daily", value="daily"), app_commands.Choice(name="weekly", value="weekly")],
                      game=[app_commands.Choice(name=n, value=v) for n, v in (("all games", "all"), ("chess", "chess"), ("4 in a Row", "4row"),
                                                                              ("Tic-Tac-Toe", "ttt"), ("Battleship", "bs"), ("Pocho", "pocho"), ("Mafia", "mafia"))])
async def top_slash(interaction: discord.Interaction, period: str, game: Optional[str] = None):
    await interaction.response.send_message(embed=info_embeds(period_board_text(game or "all", period))[0], allowed_mentions=NO_PINGS)


@app_commands.command(name="profile", description="A picture card with someone's results in every game")
@app_commands.describe(user="Whose card (default: you)")
async def profile_slash(interaction: discord.Interaction, user: Optional[discord.User] = None):
    target = user or interaction.user
    await interaction.response.defer()
    await profile_send(interaction.followup.send, interaction.guild_id or 0, target.id, target.display_name, target)


@app_commands.command(name="puzzle", description="Today's chess puzzle (mate in 2), answered privately")
@app_commands.describe(action="Play today's puzzle or see the boards")
@app_commands.choices(action=[app_commands.Choice(name="today's puzzle", value="play"), app_commands.Choice(name="boards", value="top")])
async def puzzle_slash(interaction: discord.Interaction, action: Optional[str] = None):
    if action == "top":
        return await interaction.response.send_message(embed=info_embeds(puzzle_board_text())[0], allowed_mentions=NO_PINGS)
    await interaction.response.defer()
    await puzzle_send(interaction.followup.send)


@app_commands.command(name="mafia", description="Mafia: find the killers among you (5 to 15 players)")
@app_commands.describe(action="What to do (leave empty to open a lobby)", user="Whose stats or history (default: you)", channel="For the mafia channel action: which channel")
@app_commands.choices(action=[app_commands.Choice(name=n, value=v) for n, v in (
    ("join", "join"), ("leave", "leave"), ("start the game", "start"), ("end the game", "end"),
    ("rules", "rules"), ("leaderboard", "top"), ("stats", "stats"), ("history", "history"), ("mafia channel (admins)", "channel"))])
@app_commands.guild_only()
async def mafia_slash(interaction: discord.Interaction, action: Optional[str] = None, user: Optional[discord.User] = None,
                      channel: Optional[discord.TextChannel] = None):
    rest = action or ""
    if action == "channel":
        can = can_switch_games(interaction.user.id, interaction.permissions)
        return await interaction.response.send_message(
            embed=maf_room_command(interaction.guild, interaction.user.id, can, f"<#{channel.id}>" if channel else ""), ephemeral=True)
    if user is not None and action in ("stats", "history"):
        rest += f" {user.id}"
    await interaction.response.defer(ephemeral=True)
    try:
        e = await maf_command(interaction.channel, interaction.guild_id or 0, interaction.user.id, interaction.user.display_name, rest,
                              interaction.permissions.manage_messages)
    except discord.HTTPException:
        e = maf_embed("🔪 Mafia", "❌ I couldn't post here. I need View Channel, Send Messages and Embed Links in this channel.", discord.Color.red())
    await interaction.followup.send(embed=e or maf_embed("🔪 Mafia", "Done.", discord.Color.green()), ephemeral=True)


@app_commands.command(name="coins", description="Your P coins, the richest players, or how to earn them")
@app_commands.describe(show="What to show (default: a balance)", user="Whose balance (default: you)")
@app_commands.choices(show=[app_commands.Choice(name="richest players", value="top"), app_commands.Choice(name="how to earn P coins", value="help")])
async def coins_slash(interaction: discord.Interaction, show: Optional[str] = None, user: Optional[discord.User] = None):
    await interaction.response.send_message(embed=coins_embed(show or (str(user.id) if user else ""), interaction.user.id), allowed_mentions=NO_PINGS)


@app_commands.command(name="pay", description="Send some of your P coins to someone")
@app_commands.describe(user="Who gets them", amount="How many P coins")
@app_commands.guild_only()
async def pay_slash(interaction: discord.Interaction, user: discord.User, amount: app_commands.Range[int, 1, 1_000_000_000]):
    await interaction.response.defer()
    kwargs = await coins_pay(interaction.guild, interaction.user.id, [str(user.id), str(amount)])
    sent = await interaction.followup.send(wait=True, **kwargs)
    if "view" in kwargs:
        kwargs["view"].message = sent


@app_commands.command(name="shop", description="Buy backgrounds, icons and titles for your profile with P coins")
@app_commands.describe(show="Which part to open")
@app_commands.choices(show=[app_commands.Choice(name=label, value=key) for key, label in SHOP_PAGES.items()])
@app_commands.guild_only()
async def shop_slash(interaction: discord.Interaction, show: Optional[str] = None):
    await interaction.response.defer()
    kwargs, view = await shop_open(interaction.guild, interaction.user.id, interaction.user, show or "", interaction.followup.send)
    sent = await interaction.followup.send(wait=True, **kwargs)
    if view is not None:
        view.message = sent


EXTRA_SLASH = [shop_slash, pay_slash, coins_slash, mafia_slash, puzzle_slash, profile_slash, top_slash, tictactoe_slash, battleship_slash, cosmetics_slash, winemoji_slash, nuke_slash_cmd, commands_slash_cmd, whatsnew_slash_cmd]
