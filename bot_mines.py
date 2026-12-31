# Minesweeper for the bot: boards, races, fill button and the P ms commands.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

# ---------------------------------------------------------------- Minesweeper
MINE_IDLE_SECONDS = 30 * 60


class MineMatch:
    """A race: two players, each on their own board; the first to clear theirs wins."""

    def __init__(self, a: int, b: int, level: str, channel_id: int):
        self.players = (a, b)
        self.level = level
        self.channel_id = channel_id
        self.winner: Optional[int] = None

    def other(self, uid: int) -> int:
        return self.players[1] if uid == self.players[0] else self.players[0]


class MineGame:
    def __init__(self, uid: int, channel_id: int, board: "ms.Board", match: Optional[MineMatch] = None):
        self.uid = uid
        self.channel_id = channel_id
        self.board = board
        self.match = match
        self.msg_id: Optional[int] = None
        self.msg_channel: Optional[int] = None
        self.last = time.time()
        self.fill: dict = {}          # a race winner's emoji on blank tiles: (row, col) -> emoji
        self.final: Optional[str] = None
        self.final_note = ""


mine_games: dict[int, MineGame] = {}


def drop_mine_game(game: MineGame) -> None:
    """Remove a game; a race ends for both players (nobody is left racing a ghost)."""
    for uid in (game.match.players if game.match else (game.uid,)):
        mine_games.pop(uid, None)


def mine_game_of(uid: int) -> Optional[MineGame]:
    game = mine_games.get(uid)
    if game and time.time() - game.last > MINE_IDLE_SECONDS:
        drop_mine_game(game)
        return None
    return game


def sweep_mines() -> None:
    now = time.time()
    for g in [g for g in mine_games.values() if now - g.last > MINE_IDLE_SECONDS]:
        drop_mine_game(g)


def mines_view(game: MineGame, note: str = "", final: Optional[str] = None) -> tuple[discord.Embed, discord.File]:
    """The board picture and its caption. `final` is 'won', 'lost' or 'quit' for a finished game."""
    b = game.board
    colors = {"won": discord.Color.green(), "lost": discord.Color.red(), "quit": discord.Color.dark_grey(),
              "raced": discord.Color.red(), "raced_win": discord.Color.green()}
    title = {"won": "🎉 You cleared the board!", "lost": "💥 Boom! You hit a mine.", "quit": "Game over.",
             "raced": "🏁 Too slow! Your opponent finished first.", "raced_win": "🏆 You win the race!"}.get(
        final, f"⚔️ Minesweeper race ({b.level})" if game.match else f"💣 Minesweeper ({b.level})"
    )
    e = discord.Embed(title=title, description=note or None, color=colors.get(final, discord.Color.blurple()))
    if game.match and final is None:
        rival = game.match.other(game.uid)
        rg = mine_games.get(rival)
        e.add_field(name="Your opponent", value=f"<@{rival}>: {race_progress(rg)}% cleared" if rg else f"<@{rival}>", inline=True)
    e.add_field(name="Mines left", value=str(b.flags_left), inline=True)
    e.add_field(name="Time", value=ms.format_time(b.seconds()), inline=True)
    e.add_field(name="Level", value=f"{b.level.title()} ({b.cols}×{b.rows}, {b.mine_count} mines)", inline=True)
    if final is None:
        e.set_footer(text=f"Type a tile like b4 to open it, or f b4 to flag it. {PREFIX}ms quit to stop.")
    e.set_image(url="attachment://minesweeper.png")
    pics = {cell: mc.tile_image(emoji, 34) for cell, emoji in game.fill.items()} if game.fill else None
    return e, _file(board_png(b, pics), "minesweeper.png")


def race_progress(game: Optional[MineGame]) -> int:
    """How much of the safe part of a board is open, in percent."""
    if game is None or game.board.mines is None:
        return 0
    b = game.board
    safe = b.rows * b.cols - b.mine_count
    return min(100, int(100 * len(b.revealed) / safe)) if safe else 100


def mines_start(uid: int, channel_id: int, level_text: str = "") -> tuple[Optional[str], Optional[MineGame], str]:
    """Returns (error, game, note). An existing game is just shown again."""
    sweep_mines()
    level = level_text.strip().lower()
    game = mine_game_of(uid)
    if game is not None:
        if game.channel_id != channel_id:
            return f"Your Minesweeper game is in <#{game.channel_id}>. Play it there, or `{PREFIX}mines quit` first.", None, ""
        if game.match is not None and level:
            return f"You're in a race right now. Finish it or `{PREFIX}mines quit` (that counts as giving up).", None, ""
        if level and level != game.board.level:
            return (f"You're already in a {game.board.level} game. Finish it or `{PREFIX}mines quit` first.", None, "")
        return None, game, "Here's your board again."
    if level and level not in ms.LEVELS:
        return "Pick a level: `easy`, `medium` or `hard`.", None, ""
    blocked = channel_block(channel_id, "mines")
    if blocked:
        return blocked, None, ""
    game = MineGame(uid, channel_id, ms.Board(level or "easy"))
    mine_games[uid] = game
    return None, game, "Tiles are named like **b4** (letter, number). Your first tile is always safe."


def mines_move(uid: int, action: str, text: str) -> tuple[Optional[str], Optional[MineGame], str, Optional[str]]:
    """Open or flag tiles. Returns (error, game, note, final) where final is won/lost when it ended.

    Tiles that can't be played (already open, flagged) are skipped with a note; the rest still go through.
    When nothing at all changed, the notes come back as the `error` so no new board is posted.
    """
    game = mine_game_of(uid)
    if game is None:
        return f"You have no game running. Start one with `{PREFIX}mines`.", None, "", None
    b = game.board
    settings = mine_settings.get(uid)
    notes: list[str] = []
    try:
        cells = ms.parse_cells(text, b)
        before = (len(b.revealed), len(b.flags), b.status)
        for r, c in cells:
            if action == "flag":
                note = b.toggle_flag(r, c, chordflag=settings["chordflag"])
            else:
                note = b.reveal(r, c, chord=settings["chording"])
            if note:
                notes.append(note)
            if b.status != "playing":
                break
    except ms.MineError as err:
        return f"❌ {err}", None, "", None
    game.last = time.time()
    extra = "\n".join(f"ℹ️ {n}" for n in notes)
    if (len(b.revealed), len(b.flags), b.status) == before:
        return (extra or "ℹ️ Nothing changed."), None, "", None
    if b.status == "playing":
        return None, game, extra, None
    if game.match is not None:   # a race: race_finish decides who won and posts both boards
        return None, game, extra, b.status
    mine_games.pop(uid, None)
    seconds = b.seconds()
    won = b.status == "won"
    new_best = mine_stats.record(uid, b.level, won, seconds)
    coins_safely("mines", coin_mines, game, won)
    note = f"Cleared in **{ms.format_time(seconds)}**." + (" 🏅 New personal best!" if new_best else "") if won else (
        f"You hit a mine at **{ms.name(b.hit)}** after {ms.format_time(seconds)}."
    )
    return None, game, (note + ("\n" + extra if extra else "")), b.status


async def post_mines(channel, game: MineGame, note: str = "", final: Optional[str] = None, interaction=None,
                     view=None, content: Optional[str] = None) -> None:
    """Show the board at the bottom of the channel and remove the previous picture."""
    embed, file = mines_view(game, note, final)
    old_channel, old_id = game.msg_channel, game.msg_id
    kwargs: dict = dict(embed=embed, file=file)
    if view is not None:
        kwargs["view"] = view
    if content:
        kwargs["content"] = content
        kwargs["allowed_mentions"] = discord.AllowedMentions(users=[discord.Object(game.uid)])
    if interaction is not None:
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


def race_new(a: int, b: int, level: str, channel_id: int) -> tuple[Optional[str], Optional[MineMatch]]:
    sweep_mines()
    if a == b:
        return "❌ You can't race yourself.", None
    for uid in (a, b):
        if mine_game_of(uid) is not None:
            return (f"❌ {'You are' if uid == a else f'<@{uid}> is'} already in a Minesweeper game."), None
    blocked = channel_block(channel_id, "mines")
    if blocked:
        return blocked, None
    match = MineMatch(a, b, level, channel_id)
    for uid in (a, b):
        mine_games[uid] = MineGame(uid, channel_id, ms.Board(level), match)   # each player's own random board
    return None, match


async def race_start(channel, match: MineMatch, interaction=None) -> None:
    b = ms.LEVELS[match.level]
    for uid in match.players:
        game = mine_games[uid]
        await post_mines(
            channel, game,
            f"Race on **{match.level}** ({b[1]}×{b[0]}, {b[2]} mines): your own board, first to clear it wins. "
            f"Hit a mine and you lose. Tiles are named like **b4**; your first tile is always safe. Go!",
            None, None, content=f"<@{uid}>",
        )


def race_challenge_text(challenger: int, target: Optional[int], level: str) -> str:
    rows, cols, mines = ms.LEVELS[level]
    who_ = f"challenges <@{target}> to" if target is not None else "wants"
    tail = "" if target is not None else " Anyone can accept!"
    return (f"💣 <@{challenger}> {who_} a Minesweeper race on **{level}** ({cols}×{rows}, {mines} mines). "
            f"Each of you gets your own board; the first to clear theirs wins. Hit a mine and you lose.{tail}")


class MineRaceView(GuardedView):
    def __init__(self, challenger: int, target: Optional[int], level: str):
        super().__init__(timeout=300)
        self.challenger, self.target, self.level = challenger, target, level
        self.pick.options = [discord.SelectOption(label=lv.title(), value=lv, default=lv == level) for lv in ms.LEVELS]

    @discord.ui.select(placeholder="Board size", options=[discord.SelectOption(label="Easy", value="easy")])
    async def pick(self, interaction: discord.Interaction, select: discord.ui.Select):
        if interaction.user.id not in (self.challenger, self.target) and self.target is not None:
            return await interaction.response.send_message("Only the two players can change this.", ephemeral=True)
        if interaction.user.id == self.challenger or self.target is not None:
            self.level = select.values[0]
            for opt in select.options:
                opt.default = opt.value == self.level
            return await interaction.response.edit_message(content=race_challenge_text(self.challenger, self.target, self.level), view=self)
        await interaction.response.send_message("Only the challenger can change an open challenge.", ephemeral=True)

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, match = race_new(self.challenger, uid, self.level, interaction.channel_id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted! Race on **{self.level}**.", view=None)
        await race_start(interaction.channel, match)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content="Challenge " + ("cancelled." if uid == self.challenger else "declined."), view=None)


async def mines_race_command(channel, uid: int, text: str, interaction=None) -> Optional[str]:
    """`P ms comp [@user] [easy|medium|hard]`: post a race challenge."""
    level, target = "easy", None
    for token in text.split():
        if token.lower() in ms.LEVELS:
            level = token.lower()
        elif target is None and USER_TOKEN.fullmatch(token):
            target = parse_user(token)
        else:
            return f"❌ Try `{PREFIX}ms comp @user hard` (levels: easy, medium, hard). Leave out the user for an open race."
    sweep_mines()
    if mine_game_of(uid) is not None:
        return "❌ You're already in a Minesweeper game."
    blocked = channel_block(channel.id, "mines")
    if blocked:
        return blocked
    if target is not None:
        if target == uid:
            return "❌ You can't race yourself."
        if block_message(target):
            return "❌ They can't play right now."
        if mine_game_of(target) is not None:
            return f"❌ <@{target}> is already in a Minesweeper game."
    view = MineRaceView(uid, target, level)
    mentions = discord.AllowedMentions(users=[discord.Object(target)]) if target is not None else discord.AllowedMentions.none()
    text_ = race_challenge_text(uid, target, level)
    if interaction is not None:
        await interaction.response.send_message(text_, view=view, allowed_mentions=mentions)
    else:
        await channel.send(text_, view=view, allowed_mentions=mentions)
    return None


class MineFillView(GuardedView):
    """The winner's emoji button: each click fills one more blank tile on their board and on the opponent's."""

    def __init__(self, game: MineGame, emoji: str, rival: Optional[MineGame] = None):
        super().__init__(timeout=1800)
        self.game, self.rival, self.emoji = game, rival, emoji
        self.cells = [c for c in mc.blank_cells(game.board) if c not in game.fill]
        random.shuffle(self.cells)
        self.rcells = [c for c in mc.blank_cells(rival.board) if c not in rival.fill] if rival else []
        random.shuffle(self.rcells)
        self.total = len(self.cells) + len(game.fill)
        self.button = discord.ui.Button(emoji=emoji, label=f"{len(game.fill)}/{self.total}", style=discord.ButtonStyle.success,
                                        disabled=not (self.cells or self.rcells))
        self.button.callback = self.click
        self.add_item(self.button)

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.game.uid:
            return await interaction.response.send_message("Only the winner can use this button.", ephemeral=True)
        if self.cells:
            self.game.fill[self.cells.pop()] = self.emoji
        rival_changed = False
        if self.rival is not None and self.rcells:
            self.rival.fill[self.rcells.pop()] = self.emoji
            rival_changed = True
        self.button.label = f"{len(self.game.fill)}/{self.total}"
        if not self.cells and not self.rcells:
            self.button.disabled = True
            self.button.label = f"All filled 🎉"
        embed, file = mines_view(self.game, self.game.final_note, self.game.final)
        await interaction.response.edit_message(embed=embed, attachments=[file], view=self)
        if rival_changed and self.rival.msg_id and bot_client is not None:
            try:
                e2, f2 = mines_view(self.rival, self.rival.final_note, self.rival.final)
                await bot_client.get_partial_messageable(self.rival.msg_channel).get_partial_message(self.rival.msg_id).edit(
                    embed=e2, attachments=[f2])
            except (discord.HTTPException, AttributeError):
                pass


async def race_finish(channel, game: MineGame, final: str, extra: str, interaction=None) -> None:
    """A racer cleared their board, hit a mine or gave up: pick the winner and show both final boards."""
    match = game.match
    me = game.uid
    rival = match.other(me)
    winner = me if final == "won" else rival
    match.winner = winner
    rg = mine_games.get(rival)
    drop_mine_game(game)
    coins_safely("race", coin_race, winner, rival if winner == me else me, game.channel_id, final == "quit",
                 max(len(g.board.revealed) for g in (game, rg) if g is not None))
    seconds = game.board.seconds()
    if final == "won":
        mine_note = f"🏁 Cleared in **{ms.format_time(seconds)}**. You win the race against <@{rival}>!"
        rival_note = f"<@{me}> cleared their board first. Here's where your mines were."
        mine_final, rival_final = "won", "raced"
    elif final == "lost":
        mine_note = f"You hit a mine at **{ms.name(game.board.hit)}**. <@{rival}> wins the race."
        rival_note = f"<@{me}> hit a mine, so you win the race!"
        mine_final, rival_final = "lost", "raced_win"
    else:
        mine_note = f"You gave up. <@{rival}> wins the race."
        rival_note = f"<@{me}> gave up, so you win the race!"
        mine_final, rival_final = "quit", "raced_win"
    if extra:
        mine_note += "\n" + extra
    if rg is not None and rg.board.status == "playing":
        rg.board.status, rg.board.ended, rg.board.hit = "lost", time.time(), None   # shows where the mines were
    boards = [(game, mine_note, mine_final, interaction), (rg, rival_note, rival_final, None)]
    for g, note, fin, inter_ in boards:
        if g is None:
            continue
        g.final, g.final_note = fin, note
        view = None
        if g.uid == winner:
            emoji = win_emoji.get(g.uid, "ms") or mc.pick_emoji()
            other = rg if g is game else game
            if mc.blank_cells(g.board) or (other is not None and mc.blank_cells(other.board)):
                await asyncio.to_thread(mc.load_emoji, emoji)   # may fetch the picture once; never blocks the bot
                view = MineFillView(g, emoji, other)
                g.final_note = note + f"\nTap {emoji} to fill both boards with it!"
                note = g.final_note
        await post_mines(channel, g, note, fin, inter_, view=view, content=f"<@{g.uid}>")


def mines_best_text(level: str) -> str:
    rows = mine_stats.best_times(level)
    head = f"**Fastest {level} times**"
    if not rows:
        return head + f"\nNobody has cleared a {level} board yet."
    lines = [f"{n}. <@{uid}>: {ms.format_time(best)} ({wins} win{'s' if wins != 1 else ''})" for n, (uid, best, wins) in enumerate(rows, 1)]
    return head + "\n" + "\n".join(lines) + (
        f"\n\nOther levels: `{PREFIX}lb mines easy|medium|hard`. Most wins: `{PREFIX}lb mines wins`"
    )


def mines_wins_text() -> str:
    rows = mine_stats.most_wins()
    head = "**Most Minesweeper wins**"
    if not rows:
        return head + "\nNobody has won a board yet."
    lines = []
    for n, (uid, wins, games, per) in enumerate(rows, 1):
        detail = ", ".join(f"{lv} {per[lv]}" for lv in ms.LEVELS if lv in per)
        lines.append(f"{n}. <@{uid}>: {wins} win{'s' if wins != 1 else ''} in {games} game{'s' if games != 1 else ''} ({detail})")
    return head + "\n" + "\n".join(lines) + f"\n\nFastest times: `{PREFIX}lb mines easy|medium|hard`"


def mines_stats_lines(uid: int) -> list[str]:
    data = mine_stats.get(uid)
    lines = []
    for level in ms.LEVELS:
        e = data.get(level)
        if e and e["games"]:
            best = f", best {ms.format_time(e['best'])}" if e.get("best") is not None else ""
            lines.append(f"{level.title()}: {e['wins']} won of {e['games']}{best}")
    return lines


async def mines_command(channel, uid: int, arg: str, interaction=None) -> Optional[str]:
    """`P mines [easy|medium|hard|quit|top [level]]`. Returns an error text, or None when it posted."""
    word, _, extra = arg.strip().partition(" ")
    word = word.lower()
    if word in ("settings", "setting", "options"):
        return await mines_settings(channel, uid, extra, interaction)
    if word in ("quit", "stop", "end", "giveup"):
        game = mine_game_of(uid)
        if game is None:
            return "You have no game running."
        if game.match is not None:
            game.board.status, game.board.ended, game.board.hit = "lost", time.time(), None
            await race_finish(channel, game, "quit", "", interaction)
            return None
        mine_games.pop(uid, None)
        mine_stats.record(uid, game.board.level, False, game.board.seconds())
        game.board.status, game.board.ended = "lost", time.time()
        game.board.hit = None
        await post_mines(channel, game, "You gave up. Here's where the mines were.", "quit", interaction)
        return None
    if word in ("top", "best", "lb"):
        level = (extra.strip().lower() or "easy")
        if level not in ms.LEVELS and level != "wins":
            return "Pick a level (`easy`, `medium`, `hard`) or `wins`."
        text = mines_wins_text() if level == "wins" else mines_best_text(level)
        embeds = info_embeds(text)
        if interaction is not None:
            await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        else:
            await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
        return None
    if word in ("comp", "vs", "race", "versus", "compete"):
        return await mines_race_command(channel, uid, extra, interaction)
    error, game, note = mines_start(uid, channel.id, arg)
    if error:
        return error
    await post_mines(channel, game, note, None, interaction)
    return None


def mines_settings_text(uid: int) -> str:
    cur = mine_settings.get(uid)
    on = lambda v: "**ON**" if v else "**off**"
    return (
        "**Minesweeper settings**\n"
        f"Chording: {on(cur['chording'])}\n"
        "Typing an opened number whose flags match it opens the other tiles around it.\n\n"
        f"Chord flagging: {on(cur['chordflag'])}\n"
        "`f` on an opened number flags all the tiles around it, when they must all be mines "
        "(as many hidden tiles as the number).\n\n"
        f"Change them with `{PREFIX}ms settings chording off` or `{PREFIX}ms settings chordflag on`. "
        "Leave out on/off to switch it the other way."
    )


async def mines_settings(channel, uid: int, text: str, interaction=None) -> Optional[str]:
    parts = text.lower().split()
    if parts:
        key = ms.SETTING_NAMES.get(parts[0])
        if key is None:
            return "Settings are `chording` and `chordflag`, like `ms settings chording off`."
        if len(parts) > 1:
            word = parts[1]
            if word in ("on", "true", "yes", "enable", "1"):
                value = True
            elif word in ("off", "false", "no", "disable", "0"):
                value = False
            else:
                return "Say `on` or `off`."
        else:
            value = not mine_settings.get(uid)[key]
        mine_settings.set(uid, key, value)
    embeds = info_embeds(mines_settings_text(uid))
    if interaction is not None:
        await interaction.response.send_message(embed=embeds[0], ephemeral=True)
    else:
        await channel.send(embed=embeds[0])
    return None


async def mines_play(channel, uid: int, action: str, text: str, interaction=None) -> Optional[str]:
    mine = mine_game_of(uid)
    if mine is not None and mine.channel_id != channel.id:
        return f"Your Minesweeper game is in <#{mine.channel_id}>. Play it there."
    error, game, note, final = mines_move(uid, action, text)
    if error:
        return error
    if game.match is not None and final is not None:
        await race_finish(channel, game, final, note, interaction)
        return None
    await post_mines(channel, game, note, final, interaction)
    return None


async def mines_bare(message: discord.Message) -> bool:
    """While you have a game in this channel, typing just `b4` (or `f b4`) plays it."""
    game = mine_game_of(message.author.id)
    if game is None or game.channel_id != message.channel.id:
        return False
    text = message.content.strip()
    action, _, rest = text.partition(" ")
    if action.lower() in ("f", "flag") and rest and ms.looks_like_cells(rest):
        action, cells = "flag", rest
    elif action.lower() in ("r", "reveal", "open") and rest and ms.looks_like_cells(rest):
        action, cells = "reveal", rest
    elif ms.looks_like_cells(text):
        action, cells = "reveal", text
    else:
        return False
    if block_message(message.author.id):
        return False
    error = await mines_play(message.channel, message.author.id, action, cells)
    if error:
        await reply_temp(message, error)
    else:
        try:
            await message.delete()
        except (discord.HTTPException, AttributeError):
            pass
    return True
