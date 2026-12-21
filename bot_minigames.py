# Tic-Tac-Toe and Battleship for the bot: one shared "kit" for the Discord side of two-player games
# (games in progress, challenges, the bot as opponent, rematches, stats, the idle timer) plus each game's own board.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

import battleship as bsl
import battleship_render as bsr
import tictactoe_render as ttr
import tictactoe as tt
import twoplayer as tp


class MiniKit:
    """The Discord side of one two-player game. A subclass says how its board looks and what a move is."""
    key = "game"            # the name used for turning it off, `P lb <key>` and so on
    label = "Game"
    emoji = "🎲"
    cls = None              # the rules class (a twoplayer.TwoPlayerGame)
    typed_hint = ""

    def __init__(self, games_path: str, stats_path: str, idle_seconds: float):
        self.store = tp.GameStore(games_path, self.cls)
        self.stats = cg.ChessStats(stats_path)
        self.idle_seconds = idle_seconds
        self.games: dict = {}
        for g in self.store.load():
            for u in g.players:
                if not ca.is_bot(u):
                    self.games[u] = g

    # ---- the list of games ----
    def unique(self) -> list:
        return list({id(g): g for g in self.games.values()}.values())

    def save(self) -> None:
        self.store.save(self.unique())

    def humans(self, game) -> list[int]:
        return [u for u in game.players if not ca.is_bot(u)]

    def drop(self, game) -> None:
        for uid in game.players:
            if self.games.get(uid) is game:
                self.games.pop(uid, None)

    def finish(self, game) -> None:
        record_game(self.key, game)
        self.drop(game)
        if not any(ca.is_bot(u) for u in game.players):   # games against the bot never count in stats
            self.stats.record(game.first, game.second, {"p0": "white", "p1": "black"}.get(game.result, "draw"))
        self.save()

    def new(self, a: int, b: int, channel_id: int, level: str = "", swap_from=None):
        if a == b:
            return "❌ You can't play yourself.", None
        for uid in (a, b):
            if uid in self.games:
                return f"❌ {'You are' if uid == a else f'<@{uid}> is'} already in a {self.label} game.", None
        blocked = channel_block(channel_id, self.key)
        if blocked:
            return blocked, None
        first, second = (a, b) if random.random() < 0.5 else (b, a)
        if swap_from is not None:   # a rematch: the old second player goes first
            first, second = swap_from.second, swap_from.first
        game = self.cls(first, second, channel_id)
        game.level = level
        for uid in self.humans(game):
            self.games[uid] = game
        self.save()
        return None, game

    # ---- what a game looks like (subclasses) ----
    def render(self, game, note: str = ""):
        """(embed, [files]) for the game message. May be slow, so it runs in a thread (no discord views here)."""
        raise NotImplementedError

    def view_for(self, game):
        """The buttons under the game message."""
        raise NotImplementedError

    def result_text(self, game) -> str:
        raise NotImplementedError

    def apply_move(self, game, uid: int, move) -> str:
        """Make a move; returns a short note about it. Raises twoplayer.GameError when it isn't allowed."""
        raise NotImplementedError

    def pick_move(self, game, level: str):
        """The bot's move (slow: runs in a thread)."""
        raise NotImplementedError

    def parse_move(self, text: str):
        """A typed move, or None when the text isn't one."""
        raise NotImplementedError

    def move_help(self) -> str:
        return ""

    def start_note(self, game, uid: int, level: str) -> str:
        return f"Game on! You play against {ca.bot_name(ca.LEVEL_ID[level])}. Games against the bot don't count in stats."

    # ---- showing the game ----
    async def post(self, channel, game, note: str = "", interaction=None) -> None:
        """Show the game at the bottom of the channel (pinging whoever is to move) and drop the old message."""
        embed, files = await asyncio.to_thread(self.render, game, note)
        kwargs: dict = dict(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        view = self.view_for(game)
        if view is not None:
            kwargs["view"] = view
        if files:
            kwargs["files"] = files
        if not game.over and not ca.is_bot(game.to_move):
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

    # ---- moves ----
    def move_action(self, uid: int, move):
        game = self.games.get(uid)
        if game is None:
            return f"You have no {self.label} game running. Start one with `{PREFIX}{self.command_word} @user`.", None, ""
        try:
            note = self.apply_move(game, uid, move)
        except tp.GameError as err:
            return f"❌ {err}", None, ""
        if game.over:
            note += "\n" + self.result_text(game)
            self.finish(game)
        else:
            self.save()
        return None, game, note

    def resign_action(self, uid: int):
        game = self.games.get(uid)
        if game is None:
            return f"You have no {self.label} game running.", None, ""
        try:
            game.resign(uid)
        except tp.GameError as err:
            return f"❌ {err}", None, ""
        note = self.result_text(game)
        self.finish(game)
        return None, game, note

    async def bot_move(self, game, claimed: bool = False) -> str:
        """Let the bot play (searching in a thread so the bot stays responsive). Returns a note.
        `claimed` means the caller already set game.thinking so the background loop keeps out."""
        if game.over or not ca.is_bot(game.to_move) or (game.thinking and not claimed):
            return ""   # nothing to do: the game ended, it's a human's turn, or another call is already on it
        bot_id = game.to_move
        level = ca.BOT_IDS[bot_id]
        game.thinking = True   # the background loop must not start a second turn for the bot
        try:
            move = await asyncio.to_thread(self.pick_move, game, level)
        finally:
            game.thinking = False
        if game.over or game.to_move != bot_id:
            return ""   # the game changed while the bot was thinking (a resignation, say)
        note = self.apply_move(game, bot_id, move)
        if game.over:
            note += "\n" + self.result_text(game)
            self.finish(game)
        else:
            self.save()
        return note

    async def after_start(self, channel, game, note: str, interaction=None) -> None:
        """Post a new game; if the bot goes first, let it play."""
        if ca.is_bot(game.to_move):
            bot_id = game.to_move
            game.thinking = True
            try:
                await self.post(channel, game, note + f"\n{ca.bot_name(bot_id)} is thinking...", interaction)
                note += "\n" + await self.bot_move(game, claimed=True)
            except Exception as err:
                note_error(f"{self.key} bot", err)
            finally:
                game.thinking = False
            return await self.post(channel, game, note)
        await self.post(channel, game, note, interaction)

    async def play(self, channel, uid: int, move, interaction=None, ack=None) -> Optional[str]:
        mine = self.games.get(uid)
        if mine is not None and mine.channel_id != channel.id:
            return f"Your {self.label} game is in <#{mine.channel_id}>. Play your moves there."
        error, game, note = self.move_action(uid, move)
        if error:
            return error
        if not game.over and ca.is_bot(game.to_move):
            bot_id = game.to_move
            game.thinking = True   # claimed now, so the background loop can't start the same bot turn while we post
            try:
                if ack is not None:
                    await ack()
                await self.post(channel, game, note + f"\n{ca.bot_name(bot_id)} is thinking...", interaction)
                note += "\n" + await self.bot_move(game, claimed=True)
            except Exception as err:
                note_error(f"{self.key} bot", err)
                note += "\n⚠️ The bot hit a problem; it will try again shortly."
            finally:
                game.thinking = False
            await self.post(channel, game, note)
            return None
        await self.post(channel, game, note, interaction)
        return None

    async def start_bot(self, channel, uid: int, level: str, interaction=None) -> Optional[str]:
        level = level.lower() or "medium"
        if level not in ca.LEVEL_ID:
            return f"❌ Pick a level: easy, medium, hard or expert. Example: `{PREFIX}{self.command_word} bot hard`."
        error, game = self.new(uid, ca.LEVEL_ID[level], channel.id, level)
        if error:
            return error
        await self.after_start(channel, game, self.start_note(game, uid, level), interaction)
        return None

    async def challenge(self, channel, uid: int, target: Optional[int], interaction=None) -> Optional[str]:
        if uid in self.games:
            return f"❌ You're already in a {self.label} game."
        blocked = channel_block(channel.id, self.key)
        if blocked:
            return blocked
        if target is not None:
            if target == uid:
                return "❌ You can't play yourself."
            if target in self.games:
                return f"❌ <@{target}> is already in a {self.label} game."
            if block_message(target):
                return "❌ They can't play right now."
            mentions = discord.AllowedMentions(users=[discord.Object(target)])
            text = f"{self.emoji} <@{uid}> challenges <@{target}> to {self.label}! Who goes first is picked at random."
        else:
            mentions = discord.AllowedMentions.none()
            text = f"{self.emoji} <@{uid}> wants a game of {self.label}. Anyone can accept!"
        view = MiniChallengeView(self, uid, target)
        if interaction is not None:
            await interaction.response.send_message(text, view=view, allowed_mentions=mentions)
        else:
            await channel.send(text, view=view, allowed_mentions=mentions)
        return None

    # ---- stats ----
    def stats_lines(self, uid: int) -> list[str]:
        e = self.stats.get(uid)
        if not (e["wins"] or e["losses"] or e["draws"]):
            return []
        return [f"{e['wins']} won, {e['losses']} lost, {e['draws']} drawn"]

    def board_text(self) -> str:
        rows = self.stats.leaderboard()
        if not rows:
            return f"**{self.label} leaderboard**\nNobody has finished a {self.label} game yet."
        lines = [f"{n}. <@{u}>: {w} win{'s' if w != 1 else ''} ({l} lost, {d} drawn)" for n, (u, w, l, d) in enumerate(rows, 1)]
        return f"**{self.label} leaderboard**\n" + "\n".join(lines)

    # ---- commands ----
    command_word = "game"

    async def command(self, channel, uid: int, arg: str, interaction=None) -> Optional[str]:
        """`P <game> [@user | bot [level] | resign | board | top | <move>]`. Returns an error text, or None when handled."""
        word, _, extra = arg.strip().partition(" ")
        word = word.lower()
        if word in ("history", "hist", "replay"):
            return await history_command(channel, uid, self.key, "replay" if word == "replay" else "history", extra, interaction)
        move = self.parse_move(arg.strip()) if arg.strip() else None
        if word in ("resign", "quit", "forfeit", "board", "show") or move is not None:
            game = self.games.get(uid)
            if game is not None and game.channel_id != channel.id:
                return f"Your {self.label} game is in <#{game.channel_id}>. Play it there."
        if word in ("resign", "quit", "forfeit"):
            error, game, note = self.resign_action(uid)
            if error:
                return error
            return await self.post(channel, game, note, interaction)
        if word in ("board", "show"):
            game = self.games.get(uid)
            if game is None:
                return f"You have no {self.label} game running."
            return await self.post(channel, game, "Here's your game again.", interaction)
        if word in ("top", "lb", "leaderboard"):
            embeds = info_embeds(period_board_text(self.key, period_word(extra)) if period_word(extra) else self.board_text())
            if interaction is not None:
                await interaction.response.send_message(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
            else:
                await channel.send(embed=embeds[0], allowed_mentions=discord.AllowedMentions.none())
            return None
        if word in ("bot", "ai", "computer", "cpu"):
            return await self.start_bot(channel, uid, extra.strip().split(" ")[0] if extra.strip() else "", interaction)
        if move is not None:
            return await self.play(channel, uid, move, interaction)
        target = None
        if arg.strip():
            target = parse_user(arg.split()[0])
            if target is None:
                return f"❌ Say who to challenge: `{PREFIX}{self.command_word} @user`, or `{PREFIX}{self.command_word}` for an open game.\n{self.move_help()}"
        return await self.challenge(channel, uid, target, interaction)

    async def bare(self, message: discord.Message) -> bool:
        """While it's your turn in a game in this channel, typing just a move (like 5, or B4) plays it."""
        game = self.games.get(message.author.id)
        if game is None or game.over or game.channel_id != message.channel.id or game.to_move != message.author.id:
            return False
        move = self.parse_move(message.content.strip())
        if move is None or block_message(message.author.id):
            return False
        async def ack():
            try:
                await message.add_reaction(win_emoji.get(message.author.id, "think") or "⏳")
            except Exception:
                pass
        error = await self.play(message.channel, message.author.id, move, ack=ack)
        if error:
            await reply_temp(message, error)
        else:
            try:
                await message.delete()
            except (discord.HTTPException, AttributeError):
                pass
        return True

    async def loop(self) -> None:
        """Restarts a bot turn that was interrupted, and forfeits players who went quiet."""
        while True:
            await asyncio.sleep(30)
            try:
                for game in self.unique():
                    channel = bot_client.get_channel(game.channel_id) if bot_client is not None else None
                    if not game.over and ca.is_bot(game.to_move):
                        if game.thinking:
                            continue
                        if channel is not None:
                            await self.post(channel, game, await self.bot_move(game))
                        continue
                    if game.forfeit_idle(self.idle_seconds):
                        note = self.result_text(game)
                        self.finish(game)
                        if channel is not None:
                            await self.post(channel, game, note)
            except Exception as err:
                note_error(self.key, err)
                print(f"{self.label} loop error:", type(err).__name__)

    def debug_line(self) -> str:
        games = self.unique()
        vs_bot = sum(1 for g in games if any(ca.is_bot(u) for u in g.players))
        return f"{self.label}: {len(games)} running ({vs_bot} vs bot)   idle forfeit {int(self.idle_seconds // 60)} min"

    def end_in_channel(self, cid: int) -> bool:
        """Owner tool: quietly end the game(s) in a channel (no stats). True if there was one."""
        found = [g for g in self.unique() if g.channel_id == cid and not g.over]
        for g in found:
            self.drop(g)
        if found:
            self.save()
        return bool(found)

    def running_in(self, cid: int) -> bool:
        return any(not g.over and g.channel_id == cid for g in self.unique())


class MiniChallengeView(GuardedView):
    def __init__(self, kit: MiniKit, challenger: int, target: Optional[int]):
        super().__init__(timeout=300)
        self.kit, self.challenger, self.target = kit, challenger, target

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid == self.challenger:
            return await interaction.response.send_message("You can't accept your own challenge.", ephemeral=True)
        if self.target is not None and uid != self.target:
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        error, game = self.kit.new(self.challenger, uid, interaction.channel_id)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        self.stop()
        await interaction.response.edit_message(content=f"✅ <@{uid}> accepted the challenge!", embed=None, view=None)
        await self.kit.after_start(interaction.channel, game, "Game on! The first player was picked at random.")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = interaction.user.id
        if uid not in (self.challenger, self.target):
            return await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
        self.stop()
        word = "cancelled" if uid == self.challenger else "declined"
        await interaction.response.edit_message(content=f"Challenge {word}.", embed=None, view=None)


class MiniResignConfirm(GuardedView):
    def __init__(self, kit: MiniKit, game):
        super().__init__(timeout=60)
        self.kit, self.game = kit, game

    @discord.ui.button(label="Yes, resign", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        error, game, note = self.kit.resign_action(interaction.user.id)
        if error:
            return await interaction.response.edit_message(content=error, view=None)
        await interaction.response.edit_message(content="You resigned.", view=None)
        await self.kit.post(interaction.channel, game, note)


async def mini_resign_click(kit: MiniKit, game, interaction: discord.Interaction) -> None:
    uid = interaction.user.id
    if uid not in game.players or kit.games.get(uid) is not game or game.over:
        return await interaction.response.send_message("This isn't your game.", ephemeral=True)
    await interaction.response.send_message("Really resign? This counts as a loss.", view=MiniResignConfirm(kit, game), ephemeral=True)


def add_rematch_button(view: discord.ui.View, kit: MiniKit, game, row: Optional[int] = None) -> None:
    if not kit.humans(game):
        return
    button = discord.ui.Button(label="Rematch", style=discord.ButtonStyle.primary, row=row)

    async def callback(interaction: discord.Interaction):
        humans = kit.humans(game)
        if interaction.user.id not in humans:
            return await interaction.response.send_message("Only the players can start a rematch.", ephemeral=True)
        me = interaction.user.id
        error, new = kit.new(me, game.opponent(me), game.channel_id, game.level, swap_from=game)
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        for item in view.children:
            item.disabled = True
        view.stop()
        await interaction.response.edit_message(view=view)
        await kit.after_start(interaction.channel, new, "Rematch! The players swapped sides.")
    button.callback = callback
    view.add_item(button)


# ---------------------------------------------------------------- Tic-Tac-Toe
class TttBoardView(GuardedView):
    """The board IS the buttons: nine cells, then Resign (or Rematch when the game is over)."""

    def __init__(self, kit: "TttKit", game: "tt.TicTacToeGame"):
        super().__init__(timeout=None)
        self.kit, self.game = kit, game
        for i in range(9):
            mark = game.cells[i]
            if mark:   # taken cells: one calm grey look; the winning three turn green
                b = discord.ui.Button(emoji=tt.MARK[mark], row=i // 3, disabled=True,
                                      style=discord.ButtonStyle.success if i in game.win_cells else discord.ButtonStyle.secondary)
            else:
                b = discord.ui.Button(label=str(i + 1), style=discord.ButtonStyle.primary, row=i // 3, disabled=game.over)
                b.callback = self._press(i)
            self.add_item(b)
        if game.over:
            add_rematch_button(self, kit, game, row=3)
        else:
            r = discord.ui.Button(label="Resign", style=discord.ButtonStyle.danger, row=3)
            r.callback = self.resign
            self.add_item(r)

    def _press(self, cell: int):
        async def callback(interaction: discord.Interaction):
            uid = interaction.user.id
            if uid not in self.game.players or self.kit.games.get(uid) is not self.game or self.game.over:
                return await interaction.response.send_message("This isn't your game.", ephemeral=True)
            if self.game.to_move != uid:
                return await interaction.response.send_message("It's not your turn.", ephemeral=True)
            error = await self.kit.play(interaction.channel, uid, cell, interaction=interaction)
            if error:
                await interaction.response.send_message(error, ephemeral=True)
        return callback

    async def resign(self, interaction: discord.Interaction):
        await mini_resign_click(self.kit, self.game, interaction)


class TttKit(MiniKit):
    key = "ttt"
    label = "Tic-Tac-Toe"
    emoji = "❌"
    cls = tt.TicTacToeGame
    command_word = "ttt"

    def side(self, game, uid: int) -> str:
        return f"{tt.MARK[game.mark_of(uid)]} {tt.NAME[game.mark_of(uid)]}"

    def result_text(self, game) -> str:
        if game.result == "draw":
            return "It's a draw: the board is full."
        winner = game.winner
        loser = game.opponent(winner)
        if game.reason == "resignation":
            return f"{who(loser)} resigned. **{self.side(game, winner)}** ({who(winner)}) wins."
        if game.reason == "running out of time":
            return f"{who(loser)} took too long. **{self.side(game, winner)}** ({who(winner)}) wins."
        return f"Three in a row! **{self.side(game, winner)}** ({who(winner)}) wins."

    def apply_move(self, game, uid: int, move) -> str:
        game.place(uid, move)
        return f"{who(uid)} played cell **{move + 1}**."

    def pick_move(self, game, level: str):
        return tt.choose_cell(game, level)

    def parse_move(self, text: str):
        text = text.strip()
        return int(text) - 1 if text in ("1", "2", "3", "4", "5", "6", "7", "8", "9") else None

    def move_help(self) -> str:
        return "On your turn press a cell or type 1 to 9."

    def render(self, game, note: str = ""):
        if game.over:
            color = discord.Color.gold() if game.result != "draw" else discord.Color.dark_grey()
            title = "❌⭕ Game over"
        else:
            color = discord.Color.red() if game.to_move == game.first else discord.Color.blue()
            title = "❌⭕ Tic-Tac-Toe"
        lines = [f"❌ {who(game.first)} vs ⭕ {who(game.second)}"]
        if note:
            lines.append(note)
        e = discord.Embed(title=title, description="\n".join(lines), color=color)
        if not game.over:
            e.add_field(name="To move", value=f"{self.side(game, game.to_move)} ({who(game.to_move)})", inline=True)
        e.set_footer(text="Good game!" if game.over else "Press a number or type it (1-9). ❌ moves first.")
        data = ttr.render_cells(game.cells, game.win_cells or None, game.last_cell, numbers=not game.over)
        e.set_image(url="attachment://tictactoe.png")
        return e, [_file(data, "tictactoe.png")]

    def view_for(self, game):
        return TttBoardView(self, game)

    def start_note(self, game, uid: int, level: str) -> str:
        return (f"Game on! You play {self.side(game, uid)} against {ca.bot_name(ca.LEVEL_ID[level])}. "
                "Games against the bot don't count in stats.")


# ---------------------------------------------------------------- Battleship
class BsFireModal(discord.ui.Modal, title="Fire!"):
    target = discord.ui.TextInput(label="Where? (like B4, from A1 to J10)", max_length=4, min_length=2)

    def __init__(self, kit: "BsKit", game):
        super().__init__()
        self.kit, self.game = kit, game

    async def on_submit(self, interaction: discord.Interaction):
        cell = bsl.parse_cell(str(self.target.value))
        if cell is None:
            return await interaction.response.send_message("❌ Type a spot from A1 to J10, like `B4`.", ephemeral=True)
        error = await self.kit.play(interaction.channel, interaction.user.id, cell, interaction=interaction)
        if error:
            await interaction.response.send_message(error, ephemeral=True)


class BsFleetView(GuardedView):
    """Your private view of your own fleet, with a button to reshuffle it until the first shot."""

    def __init__(self, kit: "BsKit", game, uid: int):
        super().__init__(timeout=600)
        self.kit, self.game, self.uid = kit, game, uid
        if game.can_reshuffle():
            b = discord.ui.Button(label="Reshuffle my ships", style=discord.ButtonStyle.secondary, emoji="🔀")
            b.callback = self.reshuffle
            self.add_item(b)

    async def reshuffle(self, interaction: discord.Interaction):
        try:
            self.game.reshuffle(self.uid)
        except tp.GameError as err:
            return await interaction.response.edit_message(content=f"❌ {err}", view=None)
        self.kit.save()
        data = bsr.render_fleet(self.game, self.game.index_of(self.uid), "you")
        await interaction.response.edit_message(content="🔀 New positions. Reshuffle again, or just play.", attachments=[_file(data, "fleet.png")], view=self)


class BsBoardView(GuardedView):
    def __init__(self, kit: "BsKit", game):
        super().__init__(timeout=None)
        self.kit, self.game = kit, game
        fleet = discord.ui.Button(label="My fleet", emoji="🚢", style=discord.ButtonStyle.secondary)
        fleet.callback = self.show_fleet
        if game.over:
            self.add_item(fleet)
            add_rematch_button(self, kit, game)
            return
        fire = discord.ui.Button(label="Fire", emoji="🎯", style=discord.ButtonStyle.success)
        fire.callback = self.fire
        resign = discord.ui.Button(label="Resign", style=discord.ButtonStyle.danger)
        resign.callback = self.resign
        for b in (fire, fleet, resign):
            self.add_item(b)

    async def fire(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if uid not in self.game.players or self.kit.games.get(uid) is not self.game or self.game.over:
            return await interaction.response.send_message("This isn't your game.", ephemeral=True)
        if self.game.to_move != uid:
            return await interaction.response.send_message("It's not your turn.", ephemeral=True)
        await interaction.response.send_modal(BsFireModal(self.kit, self.game))

    async def show_fleet(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if uid not in self.game.players:
            return await interaction.response.send_message("Only the players can see a fleet.", ephemeral=True)
        data = bsr.render_fleet(self.game, self.game.index_of(uid), "you")
        view = BsFleetView(self.kit, self.game, uid)
        await interaction.response.send_message("🚢 Your fleet (only you can see this)." + (
            " Not happy with it? Reshuffle until the first shot." if self.game.can_reshuffle() else ""),
            file=_file(data, "fleet.png"), view=view, ephemeral=True)

    async def resign(self, interaction: discord.Interaction):
        await mini_resign_click(self.kit, self.game, interaction)


class BsKit(MiniKit):
    key = "bs"
    label = "Battleship"
    emoji = "🚢"
    cls = bsl.BattleshipGame
    command_word = "bs"

    def result_text(self, game) -> str:
        if game.result == "draw":
            return "It's a draw."
        winner = game.winner
        loser = game.opponent(winner)
        if game.reason == "resignation":
            return f"{who(loser)} resigned. {who(winner)} wins."
        if game.reason == "running out of time":
            return f"{who(loser)} took too long. {who(winner)} wins."
        return f"All of {who(loser)}'s ships are sunk! {who(winner)} wins."

    def apply_move(self, game, uid: int, move) -> str:
        outcome, name = game.fire(uid, move)
        where = bsl.cell_name(move)
        if outcome == "sunk":
            return f"{who(uid)} fired at **{where}**: 💥 **{who(game.opponent(uid))}'s {name} is sunk!**"
        return f"{who(uid)} fired at **{where}**: " + ("🔥 hit!" if outcome == "hit" else "💦 miss.")

    def pick_move(self, game, level: str):
        return bsl.choose_target(game, level)

    def parse_move(self, text: str):
        return bsl.parse_cell(text)

    def move_help(self) -> str:
        return "On your turn type a spot like `B4` (A1 to J10)."

    def start_note(self, game, uid: int, level: str) -> str:
        return (f"Game on! You play against {ca.bot_name(ca.LEVEL_ID[level])}. Your ships are placed at random: press **My fleet** to look "
                "(and reshuffle until the first shot). Games against the bot don't count in stats.")

    def render(self, game, note: str = ""):
        if game.over:
            color = discord.Color.gold() if game.result != "draw" else discord.Color.dark_grey()
            title = "🚢 Game over"
        else:
            color = discord.Color.blue()
            title = "🚢 Battleship"
        lines = [f"{who(game.first)} vs {who(game.second)}"]
        if note:
            lines.append(note)
        e = discord.Embed(title=title, description="\n".join(lines), color=color)
        for idx in (0, 1):
            e.add_field(name=("Ships left: " + self._name(game, idx)), value=f"{len(game.afloat_on(idx))} of {len(bsl.FLEET)}", inline=True)
        if not game.over:
            e.add_field(name="To move", value=who(game.to_move), inline=False)
        e.set_footer(text="Good game!" if game.over else "Type a spot like B4, or press Fire. My fleet shows your ships privately.")
        names = (self._plain(game, 0), self._plain(game, 1))
        data = bsr.render_public(game, names)
        e.set_image(url="attachment://battleship.png")
        return e, [_file(data, "battleship.png")]

    def _name(self, game, idx: int) -> str:
        uid = game.players[idx]
        return ca.bot_name(uid) if ca.is_bot(uid) else ((client_name(uid)) or f"player {idx + 1}")

    def _plain(self, game, idx: int) -> str:
        uid = game.players[idx]
        return ("Bot" if ca.is_bot(uid) else (client_name(uid) or f"Player {idx + 1}"))[:14]

    def view_for(self, game):
        return BsBoardView(self, game)


def client_name(uid: int) -> str:
    """A short display name for a picture, when the bot can see the user."""
    user = bot_client.get_user(uid) if bot_client is not None else None
    return getattr(user, "display_name", "") or ""


TTT_IDLE_SECONDS = float(os.environ.get("TICTACTOE_IDLE_MINUTES", "30")) * 60
BS_IDLE_SECONDS = float(os.environ.get("BATTLESHIP_IDLE_MINUTES", "60")) * 60
ttt_kit = TttKit(os.environ.get("TICTACTOE_FILE", "tictactoe_games.json"), os.environ.get("TICTACTOE_STATS_FILE", "tictactoe_stats.json"), TTT_IDLE_SECONDS)
bs_kit = BsKit(os.environ.get("BATTLESHIP_FILE", "battleship_games.json"), os.environ.get("BATTLESHIP_STATS_FILE", "battleship_stats.json"), BS_IDLE_SECONDS)
MINI_KITS = {"ttt": ttt_kit, "bs": bs_kit}
MINI_COMMANDS = {"ttt": ttt_kit, "tictactoe": ttt_kit, "bs": bs_kit, "battleship": bs_kit}
