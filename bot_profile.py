# `P profile [@user]` and `/profile`: one picture with a player's results in every game.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

import profilecard

PROFILE_ACCENTS = {"pocho": (168, 120, 255), "chess": (255, 196, 64), "4row": (255, 92, 104), "ttt": (96, 220, 140),
                   "bs": (84, 168, 255), "ms": (255, 150, 70)}


def _record_lines(e: dict) -> list[str]:
    total = e["wins"] + e["losses"] + e["draws"]
    if not total:
        return []
    return [f"{e['wins']} won · {e['losses']} lost · {e['draws']} drawn", f"Win rate {round(100 * e['wins'] / total)}%"]


def profile_card_data(guild_id: int, uid: int, name: str) -> dict:
    """Everything the card shows, as plain data. Cheap to gather; only the drawing is slow."""
    rk = ratings.stats(uid)
    subtitle = (f"Pocho rank: {ratings.rank_name(uid)}, {rk['elo']} {RATING_NAME} (best {rk['peak']})" if rk["games"]
                else "Not ranked in Pocho yet")
    place = period_stats.rank_of("all", "weekly", uid)
    badge = f"This week #{place[0]} of {place[1]} · {place[2]} win{'s' if place[2] != 1 else ''}" if place else "No games this week"

    pocho_lines = []
    st = history.stats(guild_id, uid)
    if st["games"]:
        pocho_lines.append(f"{st['wins']} wins in {st['games']} games ({st['rate']}%)")
    if rk["games"]:
        pocho_lines.append(f"Ranked: {round(100 * rk['wins'] / rk['games'])}% of {rk['games']} games")
    mines_lines = []
    data = mine_stats.get(uid)
    for level in ms.LEVELS:
        e = data.get(level)
        if e and e["games"]:
            best = f" · best {ms.format_time(e['best'])}" if e.get("best") is not None else ""
            mines_lines.append(f"{level.title()} {e['wins']}/{e['games']}{best}")
    tiles = [
        {"title": "Pocho", "accent": PROFILE_ACCENTS["pocho"], "lines": pocho_lines},
        {"title": "Chess", "accent": PROFILE_ACCENTS["chess"], "lines": _record_lines(chess_stats.get(uid))},
        {"title": "4 in a Row", "accent": PROFILE_ACCENTS["4row"], "lines": _record_lines(fr_stats.get(uid))},
        {"title": "Tic-Tac-Toe", "accent": PROFILE_ACCENTS["ttt"], "lines": _record_lines(ttt_kit.stats.get(uid))},
        {"title": "Battleship", "accent": PROFILE_ACCENTS["bs"], "lines": _record_lines(bs_kit.stats.get(uid))},
        {"title": "Minesweeper", "accent": PROFILE_ACCENTS["ms"], "lines": mines_lines},
    ]
    worn = []
    for game, (_emoji, label) in cos.GAMES.items():
        item = cosmetic_store.equipped(uid, game)
        if item and not cos.ITEMS[item]["default"]:
            worn.append(f"{label} {cos.ITEMS[item]['name']}")
    footer = ("Wearing: " + " · ".join(worn)) if worn else "Wearing the default skins"
    return {"name": name, "subtitle": subtitle, "badge": badge, "tiles": tiles, "footer": footer}


async def profile_send(send, guild_id: int, uid: int, name: str, **kwargs) -> None:
    """Draw the card (in a thread) and send it with `send(embed=..., file=...)`."""
    png = await asyncio.to_thread(profilecard.render, profile_card_data(guild_id, uid, name))
    embed = discord.Embed(color=discord.Color.gold())
    embed.set_image(url="attachment://profile.png")
    await send(embed=embed, file=_file(png, "profile.png"), allowed_mentions=NO_PINGS, **kwargs)


async def profile_name(guild, uid: int, fallback: str = "") -> str:
    member = guild.get_member(uid) if guild is not None else None
    if member is not None:
        return member.display_name
    name = client_name(uid)
    if name:
        return name
    if bot_client is not None:
        try:
            return (await bot_client.fetch_user(uid)).display_name
        except (discord.HTTPException, AttributeError):
            pass
    return fallback or f"Player {uid}"


async def profile_prefix(message, uid: int, rest: str) -> None:
    """`P profile [@user]`"""
    words = rest.split()
    target = uid
    if words:
        target = parse_user(words[0])
        if target is None or len(words) > 1:
            return await reply_temp(message, f"❌ Try `{PREFIX}profile` or `{PREFIX}profile @user`.") or None
    name = message.author.display_name if target == uid else await profile_name(message.guild, target)
    await profile_send(message.channel.send, getattr(message.guild, "id", 0), target, name)
