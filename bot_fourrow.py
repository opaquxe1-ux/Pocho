# 4 in a Row for the bot: games, boards, buttons, challenges, bot moves and the idle loop.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

# ---------------------------------------------------------------- 4 in a Row
fr_games: dict[int, "fr.FourRowGame"] = {}   # user id -> game (both players point at the same game)
for _g in fr_store.load():
    for _u in _g.players:
        if not ca.is_bot(_u):
            fr_games[_u] = _g


def fr_unique() -> list:
    return list({id(g): g for g in fr_games.values()}.values())


def fr_save() -> None:
    fr_store.save(fr_unique())


def fr_humans(game: "fr.FourRowGame") -> list[int]:
    return [u for u in game.players if not ca.is_bot(u)]


def fr_side(game: "fr.FourRowGame", uid: int) -> str:
    return f"{fr.COLOR_EMOJI[game.color_of(uid)]} {fr.COLOR_NAMES[game.color_of(uid)]}"


def fr_result_text(game: "fr.FourRowGame") -> str:
    if game.result == "draw":
        return "It's a draw: the board is full."
    winner = game.winner
    loser = game.opponent(winner)
    side = fr_side(game, winner)
    if game.reason == "resignation":
        return f"{who(loser)} resigned. **{side}** ({who(winner)}) wins."
    if game.reason == "running out of time":
        return f"{who(loser)} took too long. **{side}** ({who(winner)}) wins."
    return f"Four in a row! **{side}** ({who(winner)}) wins."


def fr_finish(game: "fr.FourRowGame") -> None:
    record_game("4row", game)
    for uid in game.players:
        if fr_games.get(uid) is game:
            fr_games.pop(uid, None)
    if not any(ca.is_bot(u) for u in game.players):   # games against the bot never count in stats
        fr_stats.record(game.red, game.yellow, {"red": "white", "yellow": "black"}.get(game.result, "draw"))
    fr_save()


def fr_new(a: int, b: int, channel_id: int, level: str = "", swap_from=None) -> tuple[Optional[str], Optional["fr.FourRowGame"]]:
    if a == b:
        return "❌ You can't play yourself.", None
    for uid in (a, b):
        if uid in fr_games:
            return f"❌ {'You are' if uid == a else f'<@{uid}> is'} already in a 4 in a Row game.", None
    blocked = channel_block(channel_id, "4row")
    if blocked:
        return blocked, None
    red, yellow = (a, b) if random.random() < 0.5 else (b, a)
    if swap_from is not None:   # a rematch: the old second player goes first
        red, yellow = swap_from.yellow, swap_from.red
    game = fr.FourRowGame(red, yellow, channel_id)
    game.level = level
    for uid in fr_humans(game):
        fr_games[uid] = game
    fr_save()
    return None, game


def fr_embed(game: "fr.FourRowGame", note: str = "") -> tuple[discord.Embed, discord.File]:
    if game.over:
        color = discord.Color.gold() if game.result != "draw" else discord.Color.dark_grey()
        title = "🔴🟡 Game over"
    else:
        color = discord.Color.red() if game.to_move == game.red else discord.Color.gold()
        title = "🔴🟡 4 in a Row"
    lines = [f"🔴 {who(game.red)} vs 🟡 {who(game.yellow)}"]
    if note:
        lines.append(note)
    e = discord.Embed(title=title, description="\n".join(lines), color=color)
    if not game.over:
        e.add_field(name="To move", value=f"{fr_side(game, game.to_move)} ({who(game.to_move)})", inline=True)
        e.add_field(name="Move", value=str(len(game.moves) + 1), inline=True)
    if game.moves:
        e.add_field(name="Columns played", value=game.move_list(), inline=False)
    e.set_footer(text="Good game!" if game.over else "Type a column number (1-7) or press a button. Red moves first.")
    data = fr_render.render(game, game.fill or None)
    e.set_image(url="attachment://fourrow.png")
    return e, _file(data, "fourrow.png")


async def fr_embed_async(game: "fr.FourRowGame", note: str = "") -> tuple[discord.Embed, discord.File]:
    return await asyncio.to_thread(fr_embed, game, note)


class FrFillView(GuardedView):
    """After a win: the winner's emoji button (each click fills one more empty hole) and a Rematch button."""

    def __init__(self, game: "fr.FourRowGame", emoji: Optional[str]):
        super().__init__(timeout=1800)
        self.game, self.emoji = game, emoji
        self.cells = [c for c in game.empty_cells() if c not in game.fill]
        random.shuffle(self.cells)
        self.total = len(self.cells) + len(game.fill)
        self.button = None
        if emoji and self.total:
            self.button = discord.ui.Button(emoji=emoji, label=f"{len(game.fill)}/{self.total}", style=discord.ButtonStyle.success,
                                            disabled=not self.cells)
            self.button.callback = self.click
            self.add_item(self.button)
        if fr_humans(game):
            rematch = discord.ui.Button(label="Rematch", style=discord.ButtonStyle.primary)
            rematch.callback = self.rematch
            self.add_item(rematch)

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.game.winner:
            return await interaction.response.send_message("Only the winner can use this button.", ephemeral=True)
        if self.cells:
            self.game.fill[self.cells.pop()] = self.emoji
        self.button.label = f"{len(self.game.fill)}/{self.total}"
        if not self.cells:
            self.button.disabled = True
            self.button.label = "All filled 🎉"
        await interaction.response.defer()
        embed, file = await fr_embed_async(self.game, self.game.fill_note)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def rematch(self, interaction: discord.Interaction):
        game = self.game
        humans = fr_humans(game)
        if interaction.user.id not in humans:
            return await interaction.response.send_message("Only the players can start a rematch.", ephemeral=True)
        me = interaction.user.id
        other = game.opponent(me)
        error, new = fr_new(me, other, game.channel_id, game.level, swap_from=game)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        await fr_after_start(interaction.channel, new, "Rematch! The colors swapped.")


class FrBoardView(GuardedView):
    """Seven column buttons and Resign."""

    def __init__(self, game: "fr.FourRowGame"):
        super().__init__(timeout=None)
        self.game = game
        full = set(range(fr.COLS)) - set(game.open_columns())
        for c in range(fr.COLS):
            b = discord.ui.Button(label=str(c + 1), style=discord.ButtonStyle.secondary, row=0 if c < 5 else 1,
                                  disabled=c in full)
            b.callback = self._drop(c)
            self.add_item(b)
        r = discord.ui.Button(label="Resign", style=discord.ButtonStyle.danger, row=1)
        r.callback = self.resign
        self.add_item(r)

    def _drop(self, col: int):
        async def callback(interaction: discord.Interaction):
            uid = interaction.user.id
            if uid not in self.game.players or fr_games.get(uid) is not self.game or self.game.over:
                return await interaction.response.send_message("This isn't your game.", ephemeral=True)
            if self.game.to_move != uid:
                return await interaction.response.send_message("It's not your turn.", ephemeral=True)
            await fr_play(interaction.channel, uid, col, interaction=interaction)
        return callback

    async def resign(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if uid not in self.game.players or fr_games.get(uid) is not self.game or self.game.over:
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        await interaction.response.send_message("Really resign? This counts as a loss.", view=FrResignConfirm(self.game), ephemeral=True)


class FrResignConfirm(GuardedView):
    def __init__(self, game: "fr.FourRowGame"):
        super().__init__(timeout=60)
        self.game = game

    @discord.ui.button(label="Yes, resign", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        error, game, note = fr_resign_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="You resigned.", view=None)
        await post_fr(interaction.channel, game, note)


def fr_challenge_text(challenger: int, target: Optional[int]) -> str:
    if target is not None:
        return f"🔴🟡 <@{challenger}> challenges <@{target}> to 4 in a Row! Colors are picked at random."
    return f"🔴🟡 <@{challenger}> wants a game of 4 in a Row. Anyone can accept!"


class FrChallengeView(GuardedView):
    def __init__(self, challenger: int, target: Optional[int]):
        super().__init__(timeout=300)
        self.challenger, self.target = challenger, target

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, game = fr_new(self.challenger, uid, interaction.channel_id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted the challenge!", embed=None, view=None)
        await fr_after_start(interaction.channel, game, "Game on! Colors were picked at random.")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        word = "cancelled" if uid == self.challenger else "declined"
        await interaction.response.edit_message(content=f"Challenge {word}.", embed=None, view=None)


async def fr_after_start(channel, game: "fr.FourRowGame", note: str, interaction=None) -> None:
    """Post a new game's board; if the bot goes first, let it play."""
    if ca.is_bot(game.to_move):
        bot_id = game.to_move
        game.thinking = True
        try:
            await post_fr(channel, game, note + f"\n{ca.bot_name(bot_id)} is thinking...", interaction)
            note += "\n" + await fr_bot_move(game, claimed=True)
        except Exception as err:
            note_error("4row bot", err)
        finally:
            game.thinking = False
        return await post_fr(channel, game, note)
    await post_fr(channel, game, note, interaction)


def fr_move_action(uid: int, col: int) -> tuple[Optional[str], Optional["fr.FourRowGame"], str]:
    game = fr_games.get(uid)
    if game is None:
        return f"You have no 4 in a Row game running. Start one with `{PREFIX}4row @user`.", None, ""
    try:
        game.drop(uid, col)
    except fr.FourRowError as err:
        return f"❌ {err}", None, ""
    note = f"{who(uid)} dropped a disc in column **{col + 1}**."
    if game.over:
        note += "\n" + fr_result_text(game)
        fr_finish(game)
    else:
        fr_save()
    return None, game, note


def fr_resign_action(uid: int) -> tuple[Optional[str], Optional["fr.FourRowGame"], str]:
    game = fr_games.get(uid)
    if game is None:
        return "You have no 4 in a Row game running.", None, ""
    try:
        game.resign(uid)
    except fr.FourRowError as err:
        return f"❌ {err}", None, ""
    note = fr_result_text(game)
    fr_finish(game)
    return None, game, note


async def post_fr(channel, game: "fr.FourRowGame", note: str = "", interaction=None) -> None:
    """Show the board at the bottom of the channel (pinging whoever is to move) and drop the old picture."""
    view = None
    if game.over and game.result != "draw" and game.winner is not None and not ca.is_bot(game.winner):
        emoji = win_emoji.get(game.winner, "4row") or mc.pick_emoji()
        await asyncio.to_thread(mc.load_emoji, emoji)
        game.fill_note = note + f"\nTap {emoji} to fill the empty holes with it!"
        note = game.fill_note
        view = FrFillView(game, emoji)
    elif game.over:
        view = FrFillView(game, None)
    embed, file = await fr_embed_async(game, note)
    kwargs: dict = dict(embed=embed, file=file, allowed_mentions=discord.AllowedMentions.none())
    if view is not None:
        kwargs["view"] = view
    if not game.over:
        kwargs["view"] = FrBoardView(game)
        if not ca.is_bot(game.to_move):
            kwargs["content"] = f"<@{game.to_move}>"
            kwargs["allowed_mentions"] = discord.AllowedMentions(users=[discord.Object(game.to_move)])
    old_channel, old_id = game.msg_channel, game.msg_id
    if interaction is not None and interaction.response.is_done() is True:
        sent = await interaction.followup.send(wait=True, **kwargs)
    elif interaction is not None:
        await interaction.response.send_message(**kwargs)
        sent = await interaction.original_response()
    else:
        sent = await channel.send(**kwargs)
    game.msg_id, game.msg_channel = sent.id, getattr(sent.channel, "id", game.channel_id)
    if old_id and bot_client is not None:
        try:
            await bot_client.get_partial_messageable(old_channel).get_partial_message(old_id).delete()
        except (discord.HTTPException, AttributeError):
            pass


async def fr_bot_move(game: "fr.FourRowGame", claimed: bool = False) -> str:
    """Let the bot play its disc (searching in a thread so the bot stays responsive). Returns a note.
    `claimed` means the caller already set game.thinking so the background loop keeps out."""
    if game.over or not ca.is_bot(game.to_move) or (game.thinking and not claimed):
        return ""   # nothing to do: the game ended, it's a human's turn, or another call is already on it
    bot_id = game.to_move
    level = ca.BOT_IDS[bot_id]
    game.thinking = True   # the background loop must not start a second search for the same turn
    try:
        col = await asyncio.to_thread(fr_ai.choose_column, game, level)
    finally:
        game.thinking = False
    if game.over or game.to_move != bot_id:
        return ""   # the game changed while the bot was thinking (a resignation, say)
    game.drop(bot_id, col)
    note = f"{ca.bot_name(bot_id)} dropped a disc in column **{col + 1}**."
    if game.over:
        note += "\n" + fr_result_text(game)
        fr_finish(game)
    else:
        fr_save()
    return note


async def fr_play(channel, uid: int, col: int, interaction=None, ack=None) -> Optional[str]:
    mine = fr_games.get(uid)
    if mine is not None and mine.channel_id != channel.id:
        return f"Your 4 in a Row game is in <#{mine.channel_id}>. Play your moves there."
    error, game, note = fr_move_action(uid, col)
    if error:
        return error
    if not game.over and ca.is_bot(game.to_move):
        bot_id = game.to_move
        game.thinking = True   # claimed now, so the background loop can't start the same bot turn while we post
        try:
            if ack is not None:
                await ack()
            await post_fr(channel, game, note + f"\n{ca.bot_name(bot_id)} is thinking...", interaction)
            note += "\n" + await fr_bot_move(game, claimed=True)
        except Exception as err:
            note_error("4row bot", err)
            note += "\n⚠️ The bot hit a problem; it will try again shortly."
        finally:
            game.thinking = False
        await post_fr(channel, game, note)
        return None
    await post_fr(channel, game, note, interaction)
    return None


async def fr_start_bot(channel, uid: int, level: str, interaction=None) -> Optional[str]:
    level = level.lower() or "easy"
    if level not in ca.LEVEL_ID:
        return f"❌ Pick a level: easy, medium, hard or expert. Example: `{PREFIX}4row bot hard`."
    error, game = fr_new(uid, ca.LEVEL_ID[level], channel.id, level)
    if error:
        return error
    note = f"Game on! You play {fr_side(game, uid)} against {ca.bot_name(ca.LEVEL_ID[level])}. Games against the bot don't count in stats."
    await fr_after_start(channel, game, note, interaction)
    return None


async def fr_challenge(channel, uid: int, target: Optional[int], interaction=None) -> Optional[str]:
    if uid in fr_games:
        return "❌ You're already in a 4 in a Row game."
    blocked = channel_block(channel.id, "4row")
    if blocked:
        return blocked
    if target is not None:
        if target == uid:
            return "❌ You can't play yourself."
        if target in fr_games:
            return f"❌ <@{target}> is already in a 4 in a Row game."
        if block_message(target):
            return "❌ They can't play right now."
        mentions = discord.AllowedMentions(users=[discord.Object(target)])
    else:
        mentions = discord.AllowedMentions.none()
    text, view = fr_challenge_text(uid, target), FrChallengeView(uid, target)
    if interaction is not None:
        await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
    else:
        await channel.send(text, view=view, allowed_mentions=mentions)
    return None


def fr_stats_lines(uid: int) -> list[str]:
    e = fr_stats.get(uid)
    if not (e["wins"] or e["losses"] or e["draws"]):
        return []
    return [f"{e['wins']} won, {e['losses']} lost, {e['draws']} drawn"]


def fr_board_text() -> str:
    rows = fr_stats.leaderboard()
    if not rows:
        return "**4 in a Row leaderboard**\nNobody has finished a 4 in a Row game yet."
    lines = [f"{n}. <@{uid}>: {w} win{'s' if w != 1 else ''} ({l} lost, {d} drawn)" for n, (uid, w, l, d) in enumerate(rows, 1)]
    return "**4 in a Row leaderboard**\n" + "\n".join(lines)


async def fr_command(channel, uid: int, arg: str, interaction=None) -> Optional[str]:
    """`P 4row [@user | bot [level] | resign | board | top | <column>]`. Returns an error text, or None when handled."""
    word, _, extra = arg.strip().partition(" ")
    word = word.lower()
    if word in ("history", "hist", "replay"):
        return await history_command(channel, uid, "4row", "replay" if word == "replay" else "history", extra, interaction)
    if word in ("resign", "quit", "forfeit", "board", "show") or word.isdigit():
        game = fr_games.get(uid)
        if game is not None and game.channel_id != channel.id:
            return f"Your 4 in a Row game is in <#{game.channel_id}>. Play it there."
    if word in ("resign", "quit", "forfeit"):
        error, game, note = fr_resign_action(uid)
        if error:
            return error
        return await post_fr(channel, game, note, interaction)
    if word in ("board", "show"):
        game = fr_games.get(uid)
        if game is None:
            return "You have no 4 in a Row game running."
        return await post_fr(channel, game, "Here's your board again.", interaction)
    if word in ("top", "lb", "leaderboard"):
        embeds = info_embeds(period_board_text("4row", period_word(extra)) if period_word(extra) else fr_board_text())
        if interaction is not None:
            await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        else:
            await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        return None
    if word in ("bot", "ai", "computer", "cpu"):
        return await fr_start_bot(channel, uid, extra.strip().split(" ")[0] if extra.strip() else "", interaction)
    if word.isdigit():
        if not 1 <= int(word) <= fr.COLS:
            return "❌ Pick a column from 1 to 7."
        return await fr_play(channel, uid, int(word) - 1, interaction)
    target = None
    if arg.strip():
        target = parse_user(arg.split()[0])
        if target is None:
            return f"❌ Say who to challenge: `{PREFIX}4row @user`, or `{PREFIX}4row` for an open game."
    return await fr_challenge(channel, uid, target, interaction)


async def fr_bare(message: discord.Message) -> bool:
    """While it's your turn in a 4 in a Row game in this channel, typing just a number from 1 to 7 plays it."""
    game = fr_games.get(message.author.id)
    if game is None or game.over or game.channel_id != message.channel.id or game.to_move != message.author.id:
        return False
    text = message.content.strip()
    if text not in ("1", "2", "3", "4", "5", "6", "7") or block_message(message.author.id):
        return False
    async def ack():
        try:
            await message.add_reaction(win_emoji.get(message.author.id, "think") or "🔴")
        except Exception:
            pass
    error = await fr_play(message.channel, message.author.id, int(text) - 1, ack=ack)
    if error:
        await reply_temp(message, error)
    else:
        try:
            await message.delete()
        except (discord.HTTPException, AttributeError):
            pass
    return True


async def fr_loop() -> None:
    """Restarts a bot turn that was interrupted, and forfeits players who went quiet."""
    while True:
        await asyncio.sleep(30)
        try:
            for game in fr_unique():
                if not game.over and ca.is_bot(game.to_move):
                    if game.thinking:
                        continue
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_fr(channel, game, await fr_bot_move(game))
                    continue
                if game.forfeit_idle(FR_IDLE_SECONDS):
                    note = fr_result_text(game)
                    fr_finish(game)
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_fr(channel, game, note)
        except Exception as err:
            note_error("4row", err)
            print("4 in a Row loop error:", type(err).__name__)


def fr_debug_line() -> str:
    games = fr_unique()
    vs_bot = sum(1 for g in games if any(ca.is_bot(u) for u in g.players))
    return f"4 in a Row: {len(games)} running ({vs_bot} vs bot)   idle forfeit {int(FR_IDLE_SECONDS // 60)} min"
