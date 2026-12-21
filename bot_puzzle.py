# The daily chess puzzle: `P puzzle` posts today's puzzle, you answer privately with a button. `P puzzle top` shows the boards.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

import types

import puzzles as pz

PUZZLE_PATH = os.environ.get("PUZZLE_FILE", "puzzle_stats.json")
puzzle_stats = pz.PuzzleStats(PUZZLE_PATH)
PUZZLE_WRONG_COOLDOWN = 5.0           # seconds between wrong answers from one person, so nobody can just try every move
puzzle_wrong_at: dict[int, float] = {}


def puzzle_png(puzzle: dict) -> bytes:
    board = pz.chess.Board(puzzle["fen"])
    return cr.board_png(types.SimpleNamespace(board=board, moves=[]), flipped=board.turn == pz.chess.BLACK)


def puzzle_embed(puzzle: dict) -> discord.Embed:
    day = puzzle["day"]
    solved = len(puzzle_stats.day_board(day, limit=0))
    e = discord.Embed(title=f"🧩 Daily puzzle #{puzzle['number']}", color=discord.Color.gold(), description=(
        f"**{pz.side_to_move(puzzle)} to move: mate in 2.**\n"
        "Find the one move that forces checkmate next turn, whatever the other side answers.\n\n"
        f"Solved today: **{solved}**. Next puzzle <t:{pz.next_reset()}:R>."))
    e.set_image(url="attachment://puzzle.png")
    e.set_footer(text="Press Answer and type your move, like Qh5 or d1h5. Only you see the reply.")
    return e


def puzzle_answer(uid: int, puzzle: dict, text: str, now: Optional[float] = None) -> tuple[str, Optional[str]]:
    """(private reply, public announcement or None) for one answer."""
    now = time.time() if now is None else now
    day = puzzle["day"]
    if day != pz.today(now):
        return "This puzzle is from an earlier day. Run the puzzle command again for today's.", None
    if puzzle_stats.solved(day, uid):
        return f"You already solved this one in {puzzle_stats.tries(day, uid)} tries. The answer: {pz.solution_lines(puzzle)}.", None
    if now - puzzle_wrong_at.get(uid, 0.0) < PUZZLE_WRONG_COOLDOWN:
        return "⏳ Take a moment to think before the next try.", None
    result = pz.check_answer(puzzle, text)
    if result == "illegal":
        return "❌ That isn't a legal move in this position (try something like `Qh5` or `d1h5`). It doesn't count as a try.", None
    tries = puzzle_stats.add_try(day, uid)
    if result == "wrong":
        puzzle_wrong_at[uid] = now
        return f"❌ That isn't the move (try {tries}). Press Hint if you're stuck.", None
    streak = puzzle_stats.mark_solved(day, uid, now)
    word = "try" if tries == 1 else "tries"
    extra = f" 🔥 {streak} days in a row!" if streak >= 2 else ""
    private = f"✅ **Correct!** {pz.solution_lines(puzzle)}.\nSolved in {tries} {word}.{extra}"
    return private, f"🧩 <@{uid}> solved today's puzzle in {tries} {word}!{extra}"


class PuzzleAnswerModal(discord.ui.Modal, title="Your move"):
    move = discord.ui.TextInput(label="Your move (like Qh5 or d1h5)", max_length=12, min_length=2)

    def __init__(self, puzzle: dict):
        super().__init__()
        self.puzzle = puzzle

    async def on_submit(self, interaction: discord.Interaction):
        private, public = puzzle_answer(interaction.user.id, self.puzzle, str(self.move.value))
        await interaction.response.send_message(private, ephemeral=True)
        if public:
            try:
                await interaction.channel.send(public, allowed_mentions=NO_PINGS)
            except (discord.HTTPException, AttributeError):
                pass


class PuzzleView(GuardedView):
    def __init__(self, puzzle: dict):
        super().__init__(timeout=None)
        self.puzzle = puzzle

    @discord.ui.button(label="Answer", style=discord.ButtonStyle.success, emoji="🧩")
    async def answer(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PuzzleAnswerModal(self.puzzle))

    @discord.ui.button(label="Hint", style=discord.ButtonStyle.secondary, emoji="💡")
    async def hint(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(f"💡 Look at your **{pz.hint(self.puzzle)}**.", ephemeral=True)

    @discord.ui.button(label="Solvers", style=discord.ButtonStyle.secondary, emoji="🏅")
    async def solvers(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(embed=info_embeds(puzzle_board_text(self.puzzle["day"]))[0], ephemeral=True,
                                                allowed_mentions=NO_PINGS)


def puzzle_board_text(day: Optional[str] = None) -> str:
    day = day or pz.today()
    rows = puzzle_stats.day_board(day)
    lines = ["**Puzzle boards**", f"🧩 **Today's solvers** (#{pz.day_number(day)})"]
    if rows:
        lines += [f"{n}. <@{uid}>: {tries} {'try' if tries == 1 else 'tries'}" for n, (uid, tries, _at) in enumerate(rows, 1)]
    else:
        lines.append("Nobody has solved it yet. Be the first!")
    lines.append("\n🏆 **Most puzzles solved**")
    top = puzzle_stats.all_time()
    if top:
        lines += [f"{n}. <@{uid}>: {solved} solved, best streak {best}" for n, (uid, solved, best) in enumerate(top, 1)]
    else:
        lines.append("No puzzles solved yet.")
    return "\n".join(lines)


async def puzzle_send(send, **kwargs) -> None:
    """Post today's puzzle with `send(embed=..., file=..., view=...)`."""
    puzzle = pz.puzzle_for(pz.today())
    png = await asyncio.to_thread(puzzle_png, puzzle)
    await send(embed=puzzle_embed(puzzle), file=_file(png, "puzzle.png"), view=PuzzleView(puzzle), **kwargs)


async def puzzle_prefix(message, uid: int, rest: str) -> None:
    word = rest.strip().lower()
    if word in ("top", "lb", "leaderboard", "board", "boards"):
        return await message.channel.send(embed=info_embeds(puzzle_board_text())[0], allowed_mentions=NO_PINGS) and None
    if word:
        return await reply_temp(message, f"❌ Try `{PREFIX}puzzle` for today's puzzle, or `{PREFIX}puzzle top` for the boards.") or None
    await puzzle_send(message.channel.send)
