# Chess for the bot: games, boards, buttons, challenges, bot moves and the idle loop.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

# ---------------------------------------------------------------- Chess
chess_games: dict[int, "cg.ChessGame"] = {}   # user id -> game (both players point at the same game)
for _g in chess_store.load():
    for _u in _g.players:
        if not ca.is_bot(_u):
            chess_games[_u] = _g


def chess_unique() -> list:
    return list({id(g): g for g in chess_games.values()}.values())


def chess_save() -> None:
    chess_store.save(chess_unique())


def who(uid: int) -> str:
    """A player as shown in chess messages: a mention, or the bot's name."""
    return ca.bot_name(uid) if ca.is_bot(uid) else f"<@{uid}>"


def chess_humans(game: "cg.ChessGame") -> list[int]:
    return [u for u in game.players if not ca.is_bot(u)]


def chess_name(game: "cg.ChessGame", uid: int) -> str:
    return "White" if uid == game.white else "Black"


def chess_result_text(game: "cg.ChessGame") -> str:
    if game.result == "draw":
        return f"It's a draw by {game.reason}."
    winner = game.winner
    loser = game.opponent(winner)
    side = chess_name(game, winner)
    if game.reason == "checkmate":
        return f"Checkmate! **{side}** ({who(winner)}) wins."
    if game.reason == "resignation":
        return f"{who(loser)} resigned. **{side}** ({who(winner)}) wins."
    return f"{who(loser)} lost by {game.reason}. **{side}** ({who(winner)}) wins."


def chess_finish(game: "cg.ChessGame") -> None:
    record_game("chess", game)
    for uid in game.players:
        if chess_games.get(uid) is game:
            chess_games.pop(uid, None)
    if not any(ca.is_bot(u) for u in game.players):   # games against the bot never count in stats
        chess_stats.record(game.white, game.black, game.result)
    chess_save()


def chess_new(a: int, b: int, channel_id: int, clock: Optional[dict] = None) -> tuple[Optional[str], Optional["cg.ChessGame"]]:
    if not cg.AVAILABLE:
        return "❌ Chess needs a library the host doesn't have yet. Redeploy the bot once on the host.", None
    if a == b:
        return "❌ You can't play yourself.", None
    for uid in (a, b):
        if uid in chess_games:
            name = "You're" if uid == a else f"<@{uid}> is"
            return f"❌ {name} already in a chess game.", None
    blocked = channel_block(channel_id, "chess")
    if blocked:
        return blocked, None
    white, black = (a, b) if random.random() < 0.5 else (b, a)
    game = cg.ChessGame(white, black, channel_id, clock=clock)
    for uid in chess_humans(game):
        chess_games[uid] = game
    chess_save()
    return None, game


def chess_skin(game: "cg.ChessGame") -> str:
    """The board skin shown: whoever's turn it is gets their own skin. On the bot's turn it matches the human
    playing it; when the game is over it is the winner's (or the last mover's if nobody won)."""
    humans = chess_humans(game)
    if not humans:
        return cos.default_for("chess")
    if game.over:
        who_ = game.winner if game.winner in humans else (game.to_move if game.to_move in humans else humans[0])
    else:
        who_ = game.to_move if game.to_move in humans else humans[0]
    return cosmetic_store.equipped(who_, "chess")


def chess_fill_pics(game: "cg.ChessGame"):
    fill = getattr(game, "fill", None)
    return {sq: mc.tile_image(emoji, 46) for sq, emoji in fill.items()} if fill else None


async def chess_embed_async(game: "cg.ChessGame", note: str = "") -> tuple[discord.Embed, discord.File]:
    """chess_embed, with the board drawn in a thread (an animated skin takes a moment)."""
    snapshot = types.SimpleNamespace(board=game.board.copy(), moves=list(game.moves))
    board = await asyncio.to_thread(skins.render, chess_skin(game), snapshot, not game.view_white, chess_fill_pics(game))
    return chess_embed(game, note, board)


def chess_embed(game: "cg.ChessGame", note: str = "", board=None) -> tuple[discord.Embed, discord.File]:
    if game.over:
        color = discord.Color.gold() if game.result != "draw" else discord.Color.dark_grey()
        title = "♚ Game over"
    else:
        color = discord.Color.blurple()
        title = ("⏱ Timed chess" if game.timed else "♟️ Chess") + (" (check!)" if game.in_check else "")
    lines = [f"⬜ {who(game.white)} vs ⬛ {who(game.black)}"]
    if note:
        lines.append(note)
    if game.draw_offer is not None and not game.over:
        lines.append(f"🤝 {who(game.draw_offer)} offered a draw. {PREFIX}chess draw accepts, or just keep playing to decline.")
    e = discord.Embed(title=title, description="\n".join(lines), color=color)
    if not game.over:
        e.add_field(name="To move", value=f"{chess_name(game, game.to_move)} ({who(game.to_move)})", inline=True)
        e.add_field(name="Move", value=str(game.board.fullmove_number), inline=True)
    if game.timed:
        e.add_field(
            name="Clocks",
            value=f"⬜ {cg.format_clock(game.remaining(True))}   ⬛ {cg.format_clock(game.remaining(False))}\n"
                  + (f"⏳ {who(game.to_move)} runs out <t:{int(time.time() + game.remaining(game.board.turn))}:R>"
                     if not game.over else ""),
            inline=False,
        )
        e.add_field(name="Time rules", value=cg.clock_text(game.clock), inline=False)
    if game.moves:
        e.add_field(name="Moves", value=game.move_list() or "-", inline=False)
        e.set_footer(text="Type a move like e4, Nf3 or O-O. Buttons below to resign or offer a draw." if not game.over else "Good game!")
    else:
        e.set_footer(text="White moves first. Type a move like e4 or Nf3.")
    if board is None:
        board = skins.render(chess_skin(game), game, not game.view_white, chess_fill_pics(game))
    data, ext = board
    e.set_image(url=f"attachment://chess.{ext}")
    return e, _file(data, f"chess.{ext}")


class ChessFillView(GuardedView):
    """The winner's emoji button: each click fills one more empty square with it."""

    def __init__(self, game: "cg.ChessGame", emoji: str):
        super().__init__(timeout=1800)
        self.game, self.emoji = game, emoji
        game.fill = getattr(game, "fill", {})
        self.squares = [sq for sq in mc.empty_squares(game.board) if sq not in game.fill]
        random.shuffle(self.squares)
        self.total = len(self.squares) + len(game.fill)
        self.button = discord.ui.Button(emoji=emoji, label=f"{len(game.fill)}/{self.total}", style=discord.ButtonStyle.success,
                                        disabled=not self.squares)
        self.button.callback = self.click
        self.add_item(self.button)

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.game.winner:
            return await interaction.response.send_message("Only the winner can use this button.", ephemeral=True)
        if self.squares:
            self.game.fill[self.squares.pop()] = self.emoji
        self.button.label = f"{len(self.game.fill)}/{self.total}"
        if not self.squares:
            self.button.disabled = True
            self.button.label = "All filled 🎉"
        await interaction.response.defer()
        embed, file = await chess_embed_async(self.game, self.game.fill_note)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)


class ChessBoardView(GuardedView):
    def __init__(self, game: "cg.ChessGame"):
        super().__init__(timeout=None)
        self.game = game

    def _mine(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id in self.game.players and not self.game.over and chess_games.get(interaction.user.id) is self.game

    @discord.ui.button(label="Resign", style=discord.ButtonStyle.danger)
    async def resign(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._mine(interaction):
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        await interaction.response.send_message(
            "Really resign? This counts as a loss.", view=ChessResignConfirm(self.game), ephemeral=True
        )

    @discord.ui.button(label="Offer draw", style=discord.ButtonStyle.secondary)
    async def draw(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._mine(interaction):
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        error, game, note = chess_draw_action(interaction.user.id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        if game.over:
            return await post_chess(interaction.channel, game, note, interaction=interaction)
        await interaction.response.send_message(
            f"🤝 <@{interaction.user.id}> offers a draw. <@{game.opponent(interaction.user.id)}>, do you accept?",
            view=ChessDrawView(game, interaction.user.id),
            allowed_mentions=discord.AllowedMentions(users=[discord.Object(game.opponent(interaction.user.id))]),
        )


class ChessResignConfirm(GuardedView):
    def __init__(self, game: "cg.ChessGame"):
        super().__init__(timeout=60)
        self.game = game

    @discord.ui.button(label="Yes, resign", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        error, game, note = chess_resign_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="You resigned.", view=None)
        await post_chess(interaction.channel, game, note)


class ChessDrawView(GuardedView):
    def __init__(self, game: "cg.ChessGame", offered_by: int):
        super().__init__(timeout=300)
        self.game, self.offered_by = game, offered_by

    @discord.ui.button(label="Accept draw", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.game.opponent(self.offered_by) or self.game.over:
            return await interaction.response.send_message("This offer isn't for you.", ephemeral=True)
        error, game, note = chess_draw_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="🤝 Draw accepted.", view=None)
        await post_chess(interaction.channel, game, note)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.game.opponent(self.offered_by) or self.game.over:
            return await interaction.response.send_message("This offer isn't for you.", ephemeral=True)
        self.game.decline_draw(interaction.user.id)
        chess_save()
        await interaction.response.edit_message(content="Draw declined. Play on!", view=None)


def chess_settings_embed(uid: int, note: str = "") -> discord.Embed:
    c = chess_settings.get(uid)
    e = discord.Embed(
        title="⏱ Your timed chess settings",
        description=(note + "\n\n" if note else "")
        + f"Start a timed game with `{PREFIX}timed chess @user` (or `{PREFIX}chess @user timed`). "
          "A move made faster than the **seconds** earns the **increment**. Set either to 0 for no bonus.",
        color=discord.Color.blurple(),
    )
    e.add_field(name="Minutes", value=f"{c['minutes']}\nper player for the whole game", inline=True)
    e.add_field(name="Seconds", value=f"{c['window']}\nmove faster than this earns the bonus", inline=True)
    e.add_field(name="Increment", value=f"{c['increment']}\nbonus seconds", inline=True)
    e.set_footer(text="You can change these any time you're not in a game.")
    return e


class ChessSettingsModal(discord.ui.Modal, title="Timed chess settings"):
    minutes = discord.ui.TextInput(label="Minutes per player (1 or more)", max_length=3, required=True)
    window = discord.ui.TextInput(label="Seconds: a move faster than this earns the bonus", max_length=3, required=True)
    increment = discord.ui.TextInput(label="Increment: bonus seconds (0 = none)", max_length=3, required=True)

    def __init__(self, uid: int):
        super().__init__()
        self.uid = uid
        c = chess_settings.get(uid)
        self.minutes.default, self.window.default, self.increment.default = str(c["minutes"]), str(c["window"]), str(c["increment"])

    async def on_submit(self, interaction: discord.Interaction):
        if self.uid in chess_games:
            return await interaction.response.send_message("❌ Finish your chess game before changing these.", ephemeral=True)
        try:
            chess_settings.set(self.uid, int(str(self.minutes)), int(str(self.window)), int(str(self.increment)))
        except ValueError:
            return await interaction.response.send_message("❌ Use whole numbers only.", ephemeral=True)
        except cg.ChessError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        await interaction.response.edit_message(embed=chess_settings_embed(self.uid, "✅ Saved."), view=ChessSettingsView(self.uid))


class ChessSettingsView(GuardedView):
    def __init__(self, uid: int):
        super().__init__(timeout=300)
        self.uid = uid

    def _ok(self, interaction: discord.Interaction) -> Optional[str]:
        if interaction.user.id != self.uid:
            return "These are someone else's settings. Use the command to see yours."
        if self.uid in chess_games:
            return "❌ Finish your chess game before changing these."
        return None

    @discord.ui.button(label="Change", style=discord.ButtonStyle.primary)
    async def change(self, interaction: discord.Interaction, button: discord.ui.Button):
        problem = self._ok(interaction)
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        await interaction.response.send_modal(ChessSettingsModal(self.uid))

    @discord.ui.button(label="Reset", style=discord.ButtonStyle.secondary)
    async def reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        problem = self._ok(interaction)
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        chess_settings.reset(self.uid)
        await interaction.response.edit_message(embed=chess_settings_embed(self.uid, "✅ Back to the defaults."), view=ChessSettingsView(self.uid))


async def chess_show_settings(channel, uid: int, interaction=None) -> Optional[str]:
    if uid in chess_games:
        return "❌ Finish your chess game before changing your timed settings."
    embed, view = chess_settings_embed(uid), ChessSettingsView(uid)
    if interaction is not None:
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
    else:
        await channel.send(embed=embed, view=view)
    return None


def chess_challenge_text(challenger: int, target: Optional[int], clock: Optional[dict]) -> str:
    if target is not None:
        text = f"♟️ <@{challenger}> challenges <@{target}> to chess! Colors are picked at random."
    else:
        text = f"♟️ <@{challenger}> wants a game of chess. Anyone can accept!"
    return text + (f"\n⏱ **Timed:** {cg.clock_text(clock)}" if clock else "\nNo clock.")


class ChessClockModal(discord.ui.Modal, title="Chess time settings"):
    minutes = discord.ui.TextInput(label="Minutes per player (0 = no clock)", max_length=3, required=True)
    window = discord.ui.TextInput(label="Seconds: a move faster than this earns the bonus", max_length=3, required=True)
    increment = discord.ui.TextInput(label="Increment: bonus seconds (0 = none)", max_length=3, required=True)

    def __init__(self, view: "ChessChallengeView"):
        super().__init__()
        self.owner_view = view
        c = view.clock or {"minutes": 15, "window": 30, "increment": 15}
        self.minutes.default = str(view.clock["minutes"]) if view.clock else "0"
        self.window.default = str(c["window"])
        self.increment.default = str(c["increment"])

    async def on_submit(self, interaction: discord.Interaction):
        try:
            clock = cg.make_clock(int(str(self.minutes)), int(str(self.window)), int(str(self.increment)))
        except ValueError:
            return await interaction.response.send_message("❌ Use whole numbers only.", ephemeral=True)
        except cg.ChessError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        v = self.owner_view
        v.clock = clock
        await interaction.response.edit_message(content=chess_challenge_text(v.challenger, v.target, clock), view=v)


class ChessChallengeView(GuardedView):
    def __init__(self, challenger: int, target: Optional[int], clock: Optional[dict] = None):
        super().__init__(timeout=300)
        self.challenger, self.target, self.clock = challenger, target, clock

    @discord.ui.button(label="Time settings", style=discord.ButtonStyle.secondary)
    async def settings(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.challenger, self.target):
            return await interaction.response.send_message("Only the two players can change this.", ephemeral=True)
        await interaction.response.send_modal(ChessClockModal(self))

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, game = chess_new(self.challenger, uid, interaction.channel_id, self.clock)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted the challenge!", embed=None, view=None)
        await post_chess(interaction.channel, game, "Game on! Colors were picked at random."
                         + (f"\n⏱ {cg.clock_text(game.clock)}. White's clock is running." if game.timed else ""))

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        word = "cancelled" if uid == self.challenger else "declined"
        await interaction.response.edit_message(content=f"Challenge {word}.", embed=None, view=None)


def chess_move_action(uid: int, text: str) -> tuple[Optional[str], Optional["cg.ChessGame"], str]:
    game = chess_games.get(uid)
    if game is None:
        return f"You have no chess game running. Start one with `{PREFIX}chess @user`.", None, ""
    try:
        shown = game.move(uid, text)
    except cg.ChessTimeout:
        note = chess_result_text(game)
        chess_finish(game)
        return None, game, "⏰ " + note
    except cg.ChessError as err:
        return f"❌ {err}", None, ""
    note = f"{who(uid)} played **{shown}**."
    if game.over:
        note += "\n" + chess_result_text(game)
        chess_finish(game)
    else:
        chess_save()
    return None, game, note


def chess_resign_action(uid: int) -> tuple[Optional[str], Optional["cg.ChessGame"], str]:
    game = chess_games.get(uid)
    if game is None:
        return "You have no chess game running.", None, ""
    try:
        game.resign(uid)
    except cg.ChessError as err:
        return f"❌ {err}", None, ""
    note = chess_result_text(game)
    chess_finish(game)
    return None, game, note


def chess_draw_action(uid: int) -> tuple[Optional[str], Optional["cg.ChessGame"], str]:
    game = chess_games.get(uid)
    if game is None:
        return "You have no chess game running.", None, ""
    if ca.is_bot(game.opponent(uid)):
        return "🤖 The bot doesn't accept draws. Keep playing, or resign.", None, ""
    if game.flag_if_out_of_time():
        note = chess_result_text(game)
        chess_finish(game)
        return None, game, "⏰ " + note
    try:
        kind = game.offer_draw(uid)
    except cg.ChessError as err:
        return f"❌ {err}", None, ""
    if kind == "accepted":
        note = chess_result_text(game)
        chess_finish(game)
        return None, game, note
    chess_save()
    return None, game, f"🤝 <@{uid}> offers a draw."


async def post_chess(channel, game: "cg.ChessGame", note: str = "", interaction=None) -> None:
    """Show the board at the bottom of the channel (pinging whoever is to move) and drop the old picture."""
    fill_view = None
    if game.over and game.result != "draw" and game.winner is not None and not ca.is_bot(game.winner):
        emoji = win_emoji.get(game.winner, "chess") or mc.pick_emoji()
        await asyncio.to_thread(mc.load_emoji, emoji)   # may fetch the picture once; never blocks the bot
        game.fill_note = note + f"\nTap {emoji} to fill the empty squares with it!"
        note = game.fill_note
        fill_view = ChessFillView(game, emoji)
    embed, file = await chess_embed_async(game, note)
    kwargs: dict = dict(embed=embed, file=file, allowed_mentions=discord.AllowedMentions.none())
    if fill_view is not None:
        kwargs["view"] = fill_view
    if not game.over:
        kwargs["view"] = ChessBoardView(game)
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


async def chess_challenge(channel, uid: int, target: Optional[int], interaction=None,
                          clock: Optional[dict] = None) -> Optional[str]:
    if not cg.AVAILABLE:
        return "❌ Chess needs a library the host doesn't have yet. Redeploy the bot once on the host."
    if uid in chess_games:
        return "❌ You're already in a chess game."
    blocked = channel_block(channel.id, "chess")
    if blocked:
        return blocked
    if target is not None:
        if target == uid:
            return "❌ You can't play yourself."
        if target in chess_games:
            return f"❌ <@{target}> is already in a chess game."
        if block_message(target):
            return "❌ They can't play right now."
        mentions = discord.AllowedMentions(users=[discord.Object(target)])
    else:
        mentions = discord.AllowedMentions.none()
    text = chess_challenge_text(uid, target, clock)
    view = ChessChallengeView(uid, target, clock)
    if interaction is not None:
        await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
    else:
        await channel.send(text, view=view, allowed_mentions=mentions)
    return None


def chess_stats_lines(uid: int) -> list[str]:
    e = chess_stats.get(uid)
    if not (e["wins"] or e["losses"] or e["draws"]):
        return []
    return [f"{e['wins']} won, {e['losses']} lost, {e['draws']} drawn"]


def chess_board_text() -> str:
    rows = chess_stats.leaderboard()
    if not rows:
        return "**Chess leaderboard**\nNobody has finished a chess game yet."
    lines = [f"{n}. <@{uid}>: {w} win{'s' if w != 1 else ''} ({l} lost, {d} drawn)" for n, (uid, w, l, d) in enumerate(rows, 1)]
    return "**Chess leaderboard**\n" + "\n".join(lines)


async def chess_command(channel, uid: int, arg: str, interaction=None) -> Optional[str]:
    """`P chess [@user | resign | draw | decline | board | top]`. Returns an error text, or None when handled."""
    word, _, extra = arg.strip().partition(" ")
    word = word.lower()
    if word in ("history", "hist", "replay"):
        return await history_command(channel, uid, "chess", "replay" if word == "replay" else "history", extra, interaction)
    if word in ("resign", "quit", "forfeit", "draw", "accept", "decline", "no", "board", "show"):
        game = chess_games.get(uid)
        if game is not None and game.channel_id != channel.id:
            return f"Your chess game is in <#{game.channel_id}>. Play it there."
    if word in ("resign", "quit", "forfeit"):
        error, game, note = chess_resign_action(uid)
        if error:
            return error
        return await post_chess(channel, game, note, interaction)
    if word in ("draw", "accept"):
        error, game, note = chess_draw_action(uid)
        if error:
            return error
        if game.over:
            return await post_chess(channel, game, note, interaction)
        text = f"🤝 <@{uid}> offers a draw. <@{game.opponent(uid)}>, accept with the button or `{PREFIX}chess draw`."
        view = ChessDrawView(game, uid)
        mentions = discord.AllowedMentions(users=[discord.Object(game.opponent(uid))])
        if interaction is not None:
            await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
        else:
            await channel.send(text, view=view, allowed_mentions=mentions)
        return None
    if word in ("decline", "no"):
        game = chess_games.get(uid)
        if game is None or not game.decline_draw(uid):
            return "Nobody has offered you a draw."
        chess_save()
        text = f"<@{uid}> declined the draw. Play on!"
        if interaction is not None:
            await interaction.response.send_message(text)
        else:
            await channel.send(text)
        return None
    if word in ("board", "show"):
        game = chess_games.get(uid)
        if game is None:
            return "You have no chess game running."
        return await post_chess(channel, game, "Here's your board again.", interaction)
    if word in ("top", "lb", "leaderboard"):
        embeds = info_embeds(period_board_text("chess", period_word(extra)) if period_word(extra) else chess_board_text())
        if interaction is not None:
            await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        else:
            await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        return None
    if word in ("bot", "ai", "computer", "cpu"):
        return await chess_start_bot(channel, uid, extra.strip().split(" ")[0] if extra.strip() else "", interaction)
    tokens = arg.split()
    if [t.lower() for t in tokens] in (["timed", "settings"], ["settings"]):
        return await chess_show_settings(channel, uid, interaction)
    target = None
    if tokens and tokens[0].lower() != "timed":
        target = parse_user(tokens[0])
        if target is None:
            return f"❌ Say who to challenge: `{PREFIX}chess @user`, or `{PREFIX}chess` for an open game."
        tokens = tokens[1:]
    clock = None
    if tokens:
        if tokens[0].lower() != "timed" or not all(t.isdigit() for t in tokens[1:4]) or len(tokens) > 4:
            return f"❌ For a timed game: `{PREFIX}chess @user timed 15 30 15` (minutes, seconds, increment)."
        nums = [int(t) for t in tokens[1:4]]
        try:
            clock = cg.make_clock(*(nums + [0] * (3 - len(nums)))) if nums else chess_settings.get(uid)
        except cg.ChessError as err:
            return f"❌ {err}"
    return await chess_challenge(channel, uid, target, interaction, clock)


async def chess_bot_move(game: "cg.ChessGame", claimed: bool = False) -> str:
    """Let the bot play its move (searching in a thread so the bot stays responsive). Returns a note.
    `claimed` means the caller already set game.thinking so the background loop keeps out."""
    if game.over or not ca.is_bot(game.to_move) or (game.thinking and not claimed):
        return ""   # nothing to do: the game ended, it's a human's turn, or another call is already on it
    bot_id = game.to_move
    level = ca.BOT_IDS[bot_id]
    game.thinking = True   # the background loop must not start a second search for the same turn
    try:
        move = await asyncio.to_thread(ca.choose_move, game.board, level)
    finally:
        game.thinking = False
    if game.over or game.to_move != bot_id:
        return ""   # the game changed while the bot was thinking (a resignation, say)
    shown = game.move(bot_id, move.uci())
    note = f"{ca.bot_name(bot_id)} played **{shown}**."
    if game.over:
        note += "\n" + chess_result_text(game)
        chess_finish(game)
    else:
        chess_save()
    return note


async def chess_play(channel, uid: int, text: str, interaction=None, ack=None) -> Optional[str]:
    mine = chess_games.get(uid)
    if mine is not None and mine.channel_id != channel.id:
        return f"Your chess game is in <#{mine.channel_id}>. Play your moves there."
    error, game, note = chess_move_action(uid, text)
    if error:
        return error
    if not game.over and ca.is_bot(game.to_move):
        # show your move right away, then let the bot think and post its reply
        bot_id = game.to_move
        game.thinking = True   # claimed now, so the background loop can't start the same bot turn while we post
        try:
            if ack is not None:
                await ack()   # e.g. react to the typed move so the player knows it was received
            await post_chess(channel, game, note + f"\n{ca.bot_name(bot_id)} is thinking...", interaction)
            note += "\n" + await chess_bot_move(game, claimed=True)
        except Exception as err:
            note_error("chess bot", err)
            note += "\n⚠️ The bot hit a problem; it will try again shortly."
        finally:
            game.thinking = False
        await post_chess(channel, game, note, interaction)
        return None
    await post_chess(channel, game, note, interaction)
    return None


async def chess_start_bot(channel, uid: int, level: str, interaction=None) -> Optional[str]:
    level = level.lower() or "medium"
    if level not in ca.LEVEL_ID:
        return f"❌ Pick a level: easy, medium, hard or expert. Example: `{PREFIX}chess bot expert`."
    error, game = chess_new(uid, ca.LEVEL_ID[level], channel.id)
    if error:
        return error
    note = f"Game on! You play {chess_name(game, uid)} against {ca.bot_name(ca.LEVEL_ID[level])}. Games against the bot don't count in stats."
    if ca.is_bot(game.to_move):
        bot_id = game.to_move
        game.thinking = True
        try:
            await post_chess(channel, game, note + f"\n{ca.bot_name(bot_id)} is thinking...", interaction)
            note += "\n" + await chess_bot_move(game, claimed=True)
        except Exception as err:
            note_error("chess bot", err)
        finally:
            game.thinking = False
        await post_chess(channel, game, note, interaction)
        return None
    await post_chess(channel, game, note, interaction)
    return None


CHESS_THINKING_EMOJI = "♟️"   # added to a typed move while the bot thinks


async def chess_bare(message: discord.Message) -> bool:
    """While it's your turn in a chess game in this channel, typing just `e4` or `Nf3` plays it."""
    game = chess_games.get(message.author.id)
    if game is None or game.over or game.channel_id != message.channel.id or game.to_move != message.author.id:
        return False
    text = message.content.strip()
    if not cg.looks_like_move(text) or block_message(message.author.id):
        return False
    async def ack():
        try:
            await message.add_reaction(win_emoji.get(message.author.id, "think") or CHESS_THINKING_EMOJI)
        except Exception:
            pass   # no Add Reactions permission or the message is gone: the board post still follows
    error = await chess_play(message.channel, message.author.id, text, ack=ack)
    if error:
        await reply_temp(message, error)
    else:
        try:
            await message.delete()
        except (discord.HTTPException, AttributeError):
            pass
    return True


async def chess_loop() -> None:
    """Flags players whose clock ran out, and forfeits players who went quiet in untimed games."""
    while True:
        await asyncio.sleep(5 if any(g.timed for g in chess_unique()) else 30)
        try:
            for game in chess_unique():
                if not game.over and ca.is_bot(game.to_move):   # e.g. the bot restarted while it was the bot's turn
                    if getattr(game, "thinking", False):
                        continue   # a search for this turn is already running
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_chess(channel, game, await chess_bot_move(game))
                    continue
                if game.flag_if_out_of_time() or (not game.timed and game.forfeit_idle(CHESS_IDLE_SECONDS)):
                    note = chess_result_text(game)
                    chess_finish(game)
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if channel is not None:
                        await post_chess(channel, game, note)
        except Exception as err:
            note_error("chess", err)
            print("Chess loop error:", type(err).__name__)
