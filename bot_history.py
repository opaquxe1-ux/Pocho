# Game history and replays for chess, 4 in a Row, Tic-Tac-Toe and Battleship:
# `P <game> history [@user]` lists finished games, `P <game> replay [number]` plays one back as a GIF.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

import gamelog
import replay as rp

GAMELOG_PATH = os.environ.get("GAMELOG_FILE", "game_log.json")
game_log = gamelog.GameLog(GAMELOG_PATH)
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
    except Exception as err:
        note_error("game history", err)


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
