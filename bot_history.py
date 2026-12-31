# Game history and replays for chess, 4 in a Row, Tic-Tac-Toe and Battleship:
# `P <game> history [@user]` lists finished games, `P <game> replay [number]` plays one back as a GIF.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

import gamelog
import periodstats
import replay as rp

GAMELOG_PATH = os.environ.get("GAMELOG_FILE", "game_log.json")
game_log = gamelog.GameLog(GAMELOG_PATH)
PERIODSTATS_PATH = os.environ.get("PERIODSTATS_FILE", "period_stats.json")
period_stats = periodstats.PeriodStats(PERIODSTATS_PATH)
HISTORY_KINDS = {"chess": ("Chess", "♟️"), "4row": ("4 in a Row", "🔴"), "ttt": ("Tic-Tac-Toe", "❌"), "bs": ("Battleship", "🚢")}
REPLAY_COOLDOWN = 30.0
replay_last: dict[int, float] = {}
replay_lock = asyncio.Semaphore(1)   # one replay is drawn at a time, so a flood can't slow the bot


def record_game(kind: str, game) -> None:
    """Save a finished game for `history` and `replay`. Never allowed to break the game that is ending."""
    try:
        if kind == "chess":
            result = {"white": "p0", "black": "p1"}.get(game.result, "draw")
            players, extra = [game.white, game.black], {"timed": game.timed}
        elif kind == "4row":
            result = {"red": "p0", "yellow": "p1"}.get(game.result, "draw")
            players, extra = [game.red, game.yellow], {}
        else:
            result = game.result if game.result in ("p0", "p1") else "draw"
            players = list(game.players)
            extra = {"fleets": game.fleets} if kind == "bs" else {}
        game_log.add(kind, players, result, game.reason, game.moves, extra, game.channel_id)
        coins_safely(kind, coin_board_game, kind, game, players, result)
        if not any(ca.is_bot(p) for p in players):   # games against the bot don't count for the boards
            period_stats.record(kind, players, result)
    except Exception as err:
        note_error("game history", err)


def record_pocho_win(players, winner) -> None:
    """Count a finished Pocho game for the daily and weekly boards. Never allowed to break the game that is ending."""
    try:
        period_stats.record_winner("pocho", players, winner)
    except Exception as err:
        note_error("period stats", err)


# ---- daily and weekly leaderboards
PERIOD_WORDS = {"daily": "daily", "day": "daily", "today": "daily", "weekly": "weekly", "week": "weekly"}
BOARD_WORDS = {"chess": "chess", "4row": "4row", "fourrow": "4row", "ttt": "ttt", "tictactoe": "ttt", "bs": "bs", "battleship": "bs",
               "pocho": "pocho", "mafia": "mafia", "all": "all", "overall": "all"}
BOARD_LABELS = {"chess": "Chess", "4row": "4 in a Row", "ttt": "Tic-Tac-Toe", "bs": "Battleship", "pocho": "Pocho", "mafia": "Mafia", "all": "overall"}


def period_word(text: str) -> Optional[str]:
    """'weekly' or 'daily' when the text is just that word (as in `P chess top weekly`), else None."""
    words = text.lower().split()
    return PERIOD_WORDS.get(words[0]) if len(words) == 1 else None


def parse_period_board(rest: str) -> Optional[tuple[str, str]]:
    """`lb weekly`, `lb chess weekly`, `lb daily 4row`... -> (game, period), or None when it isn't one of those."""
    words = rest.lower().split()
    if not words or len(words) > 2:
        return None
    periods = [PERIOD_WORDS[w] for w in words if w in PERIOD_WORDS]
    games = [BOARD_WORDS[w] for w in words if w in BOARD_WORDS]
    if len(periods) != 1 or len(games) > 1 or len(periods) + len(games) != len(words):
        return None
    return (games[0] if games else "all"), periods[0]


def period_board_text(kind: str, period: str) -> str:
    now = time.time()
    rows = period_stats.board(kind, period, now)
    name = "Weekly" if period == "weekly" else "Daily"
    title = f"**{name} {BOARD_LABELS[kind]} leaderboard**"
    reset = f"Resets <t:{periodstats.next_reset(period, now)}:R> (UTC)."
    if not rows:
        return f"{title}\nNo finished games yet. Play one against a friend! {reset}\nGames against the bot don't count."
    lines = [f"{n}. <@{uid}>: {w} win{'s' if w != 1 else ''} ({l} lost, {d} drawn)" for n, (uid, w, l, d) in enumerate(rows, 1)]
    return f"{title}\n" + "\n".join(lines) + f"\n\n{reset} Games against the bot don't count."


def history_result(rec: dict, uid: int) -> str:
    me = rec["players"].index(uid)
    if rec["result"] == "draw":
        return "🤝 Draw"
    return "✅ Won" if rec["result"] == f"p{me}" else "❌ Lost"


def game_history_text(kind: str, uid: int, viewer: int) -> str:
    label, emoji = HISTORY_KINDS[kind]
    rows = game_log.for_user(uid, kind, 10)
    whose = "Your" if uid == viewer else f"<@{uid}>'s"
    if not rows:
        return f"**{label} history**\n{'You have' if uid == viewer else f'<@{uid}> has'} no finished {label} games yet."
    lines = []
    for rec in rows:
        opp = rec["players"][1 - rec["players"].index(uid)]
        lines.append(f"`#{rec['id']}` <t:{int(rec['t'])}:R> vs {who(opp)}: {history_result(rec, uid)}, {len(rec['moves'])} moves ({rec['reason'] or 'finished'})")
    word = {"chess": "chess", "4row": "4row", "ttt": "ttt", "bs": "bs"}[kind]
    return (f"**{label} history**\n{whose} last {len(rows)} games:\n" + "\n".join(lines) +
            f"\n\nWatch one with `{PREFIX}{word} replay <number>` (or `{PREFIX}{word} replay` for the latest). Only the players can replay a game.")


async def _send_history_reply(channel, interaction, embed: discord.Embed, file=None) -> None:
    kwargs: dict = dict(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    if file is not None:
        kwargs["file"] = file
    if interaction is not None:
        if interaction.response.is_done():
            await interaction.followup.send(**kwargs)
        else:
            await interaction.response.send_message(**kwargs)
    else:
        await channel.send(**kwargs)


async def history_command(channel, uid: int, kind: str, word: str, extra: str, interaction=None) -> Optional[str]:
    """`P <game> history [@user]` and `P <game> replay [number]`. Returns an error text, or None when handled."""
    label, emoji = HISTORY_KINDS[kind]
    if word != "replay":
        target = uid
        if extra.strip():
            target = parse_user(extra.split()[0])
            if target is None:
                return f"❌ Say whose: `{PREFIX}{kind} history @user`, or leave it empty for yours."
        embeds = info_embeds(game_history_text(kind, target, uid))
        await _send_history_reply(channel, interaction, embeds[0])
        return None
    # ---- replay
    arg = extra.strip().lstrip("#")
    if arg:
        if not arg.isdigit():
            return f"❌ Use `{PREFIX}{kind} replay <number>` (numbers are in `{PREFIX}{kind} history`), or just `{PREFIX}{kind} replay` for your latest game."
        rec = game_log.get(int(arg))
        if rec is None or rec["kind"] != kind:
            return f"❌ I don't have a {label} game with that number."
    else:
        rows = game_log.for_user(uid, kind, 1)
        if not rows:
            return f"❌ You have no finished {label} games to replay yet."
        rec = rows[0]
    if uid not in rec["players"] and uid != OWNER_ID:
        return "❌ You can only replay games you played in."
    left = REPLAY_COOLDOWN - (time.time() - replay_last.get(uid, 0.0))
    if left > 0:
        return f"⏳ Replays take a moment to draw. Try again in {int(left) + 1}s."
    replay_last[uid] = time.time()
    if interaction is not None and not interaction.response.is_done():
        await interaction.response.defer()
    names = tuple(("Bot" if ca.is_bot(p) else (client_name(p) or f"Player {i + 1}"))[:14] for i, p in enumerate(rec["players"]))
    try:
        async with replay_lock:
            data = await asyncio.to_thread(rp.build, rec, names)
    except Exception as err:
        note_error("replay", err)
        replay_last.pop(uid, None)
        return "❌ I couldn't draw that replay. Sorry!"
    a, b = rec["players"]
    first_won = {"p0": a, "p1": b}.get(rec["result"])
    outcome = "a draw" if first_won is None else f"{who(first_won)} won"
    e = discord.Embed(title=f"🎬 {label} replay #{rec['id']}", color=discord.Color.blurple(),
                      description=f"{who(a)} vs {who(b)}: {outcome} ({rec['reason'] or 'finished'}, {len(rec['moves'])} moves)")
    e.set_image(url="attachment://replay.gif")
    e.set_footer(text="Replay of a finished game")
    await _send_history_reply(channel, interaction, e, _file(data, "replay.gif"))
    return None
