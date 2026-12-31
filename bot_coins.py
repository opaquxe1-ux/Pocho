# Coins: earned by finishing games and by chatting in the official (support) server. Nothing costs coins yet.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.
# The amounts and limits are in coins.py.

import coins as cn

coins = cn.Coins(COINS_PATH)
coin_tasks: set = set()         # keeps the little "you got coins" messages alive until they're sent
COIN_DELAY = 2.5
COIN_WORDS = {"top", "lb", "leaderboard", "add", "take", "help", "how"}


def coin_text(amount: int) -> str:
    return f"{emo('pocho_coin', '🪙')} **{amount:,}**"


def coin_announce(channel_ids, paid: dict[int, int]) -> None:
    """Say who got what, under the finished game. Safe to call from normal (not async) code."""
    names = [f"<@{u}> +{n}" for u, n in paid.items() if n]
    if not names or bot_client is None:
        return

    async def send() -> None:
        await asyncio.sleep(COIN_DELAY)         # after the final board, which is still being drawn
        for cid in dict.fromkeys(channel_ids):
            try:
                await bot_client.get_partial_messageable(cid).send(
                    embed=discord.Embed(description=f"{emo('pocho_coin', '🪙')} " + " · ".join(names), color=discord.Color.gold()), allowed_mentions=NO_PINGS)
            except (discord.HTTPException, AttributeError, TypeError):
                pass
    try:
        task = asyncio.get_running_loop().create_task(send())
    except RuntimeError:        # no loop (only in tests)
        return
    coin_tasks.add(task)
    task.add_done_callback(coin_tasks.discard)


def coin_board_game(kind: str, game, players: list[int], result: str) -> None:
    """Chess, 4 in a Row, Tic-Tac-Toe and Battleship. result: "p0", "p1" or "draw"."""
    if len(game.moves) < cn.MIN_MOVES[kind]:
        return
    outcome = {u: "draw" if result == "draw" else "win" if result == f"p{n}" else "loss" for n, u in enumerate(players)}
    loser = next((u for u, o in outcome.items() if o == "loss"), None)
    left = game.reason == "running out of time" and not getattr(game, "timed", False)      # went quiet and forfeited
    humans = [u for u in players if not ca.is_bot(u)]
    if len(humans) == 1:
        me = humans[0]
        if me == loser and (left or game.reason == "resignation"):
            return
        level = ca.BOT_IDS[next(u for u in players if u != me)]
        paid = {me: coins.pay_bot_game(me, kind, level, outcome[me])}
    else:
        paid = coins.pay_players(kind, {u: o for u, o in outcome.items() if not (left and u == loser)}, players)
    coin_announce([game.channel_id], paid)


def coin_pocho(s: Session) -> None:
    """A finished Pocho game. People who left or were removed get nothing."""
    g = s.game
    if s.turn_no < cn.MIN_MOVES["pocho"] and s.solo_bot is None:
        return
    if s.solo_bot is not None:
        me = next((u for u in s.start_players if u != s.solo_bot), None)
        if me is None or me not in g.players or s.solo_bot not in g.players:
            return
        paid = {me: coins.pay_bot_game(me, "pocho", "medium", "win" if g.winner == me else "loss")}
    else:
        everyone = s.start_players or list(g.players)
        paid = coins.pay_players("pocho", {u: "win" if u == g.winner else "loss" for u in everyone if u in g.players or u == g.winner}, everyone)
    coin_announce([message.channel.id for message, _view in all_slots(s) if message is not None], paid)


def coin_mines(game, won: bool) -> None:
    """Minesweeper alone: the board's level is the difficulty. A loss only pays after clearing a good part of it."""
    b = game.board
    if not won and len(b.revealed) < 0.4 * (b.rows * b.cols - b.mine_count):
        return
    coin_announce([game.channel_id], {game.uid: coins.pay_bot_game(game.uid, "ms", b.level, "win" if won else "loss")})


def coin_race(winner: int, loser: int, channel_id: int, quit_: bool, cleared: int) -> None:
    """A Minesweeper race. Nothing when it ended before anyone got going."""
    if cleared < 20:
        return
    coin_announce([channel_id], coins.pay_players("ms", {winner: "win", **({} if quit_ else {loser: "loss"})}, [winner, loser]))


def coin_mafia(t, side: str) -> None:
    g = t.game
    won = set(g.winners(side))
    coin_announce([t.channel_id], coins.pay_players("mafia", {u: "win" if u in won else "loss" for u in g.players if u not in g.left}, g.players))


def coins_safely(what: str, fn, *args) -> None:
    """Paying coins must never break the game that is ending."""
    try:
        fn(*args)
    except Exception as err:
        note_error(f"coins {what}", err)


async def coin_chat(message) -> None:
    """Now and then, a few coins for talking in the official server."""
    if not SUPPORT_GUILD_ID or getattr(message.guild, "id", None) != SUPPORT_GUILD_ID:
        return
    uid = message.author.id
    if block_message(uid):
        return
    if match_command(message, message.guild.id) or match_noprefix(message):
        return
    if coins.chat(uid, message.content):
        try:
            await message.add_reaction(BOT_COIN_REACTION)
        except discord.HTTPException:
            pass


BOT_COIN_REACTION = "🪙"


# ---- commands
def coins_help_text() -> str:
    b, P = cn.BOT_WIN, PREFIX
    low, high = cn.CHAT_COINS
    return ("**How to earn coins**\n"
            f"🤖 **Beat the bot:** easy {b['easy']}, medium {b['medium']}, hard {b['hard']}, expert {b['expert']}. Minesweeper pays by level, and Pocho vs the bot counts as medium\n"
            f"👥 **Beat a person:** {cn.PLAYER_WIN}, in every game including Mafia\n"
            f"🥈 **Losing** pays {round(cn.LOSS_SHARE * 100)}% of that, and a **draw** pays {round(cn.DRAW_SHARE * 100)}%\n"
            "⭕ **Tic-Tac-Toe** pays a quarter, because it's so quick\n"
            f"💬 **Chatting** in the official server: {low} to {high} coins now and then. Look for a 🪙 on your message\n\n"
            f"Very short games, walking out and giving up against the bot pay nothing. After {cn.SAME_PERSON_GAMES} games a day with the same person you get {round(cn.SAME_PERSON_SHARE * 100)}%. "
            f"You can earn up to {cn.DAILY_GAMES:,} a day from games and {cn.DAILY_CHAT} from chatting. Days start at midnight UTC.\n\n"
            f"There's nothing to buy yet, so save them up! `{P}coins top` shows who has the most.")


def coins_text(uid: int) -> str:
    c = coins.info(uid)
    return (f"**Coins**\n<@{uid}> has {coin_text(c['coins'])} coins.\n\n"
            f"Earned today: {c['games']:,} of {cn.DAILY_GAMES:,} from games, {c['chat']} of {cn.DAILY_CHAT} from chatting\n"
            f"Earned in total: {c['earned']:,}\n\n`{PREFIX}coins help` tells you how to earn more.")


def coins_top_text() -> str:
    rows = coins.board()
    if not rows:
        return f"**Richest players**\nNobody has any coins yet. `{PREFIX}coins help` tells you how to earn some."
    return "**Richest players**\n" + "\n".join(f"{n}. <@{u}>: {c:,}" for n, (u, c) in enumerate(rows, 1))


def coins_embed(rest: str, uid: int) -> discord.Embed:
    """What `P coins ...` answers."""
    words = rest.lower().split()
    word = words[0] if words else ""
    bad = discord.Color.red()
    if word in ("add", "take"):
        if uid != OWNER_ID:
            return discord.Embed(title="Coins", description="hahahahaha loser", color=bad)
        target = parse_user(words[1]) if len(words) == 3 else None
        amount = words[2].replace(",", "") if target else ""
        if not amount.isdigit() or not 0 < int(amount) <= cn.MAX_COINS:
            return discord.Embed(title="Coins", description=f"❌ Use `{PREFIX}coins {word} @user 500`.", color=bad)
        before = coins.balance(target)
        after = coins.change(target, int(amount) if word == "add" else -int(amount))
        return discord.Embed(title="Coins", description=f"✅ <@{target}>: {before:,} → **{after:,}** coins.", color=discord.Color.green())
    if word in ("top", "lb", "leaderboard"):
        text = coins_top_text()
    elif word in ("help", "how"):
        text = coins_help_text()
    else:
        target = parse_user(words[0]) if len(words) == 1 else uid if not words else None
        if target is None:
            return discord.Embed(title="Coins", description=f"❌ Try `{PREFIX}coins`, `{PREFIX}coins @user`, `{PREFIX}coins top` or `{PREFIX}coins help`.", color=bad)
        text = coins_text(target)
    return info_embeds(text)[0]


async def coins_prefix(message, uid: int, rest: str) -> None:
    e = coins_embed(rest, uid)
    if not e.footer.text:
        e.set_footer(text=footer_for(message.author))
    await message.channel.send(embed=e, allowed_mentions=NO_PINGS)
