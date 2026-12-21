# Solo Pocho: `P start bot` (or `/pocho start` with bot: yes) plays you against the computer.
# This file is run by bot.py (see _include) inside bot.py's own namespace, so it shares every name with it.

import pochobot

BOT_THINK_SECONDS = (1.5, 3.0)   # how long the bot "thinks" before it moves


def solo_bot_id() -> int:
    """The bot's own Discord user id is its seat at the table (so it shows up as a mention)."""
    user = getattr(bot_client, "user", None)
    return int(getattr(user, "id", 0) or 1)


def schedule_bot_turn(s: Session) -> None:
    """Start the bot's move if it is its turn. Safe to call any time; only one runs at once."""
    g = s.game
    if s.solo_bot is None or g is None or g.winner is not None or g.current != s.solo_bot:
        return
    if s.bot_task is not None and not s.bot_task.done() and s.bot_task is not asyncio.current_task():
        return
    s.bot_task = asyncio.create_task(bot_turn(s))


async def bot_turn(s: Session) -> None:
    try:
        await asyncio.sleep(random.uniform(*BOT_THINK_SECONDS))
        async with s.lock:
            g = s.game
            me = s.solo_bot
            if (sessions.get(s.channel_id) is not s or g is None or g.winner is not None
                    or g.current != me or s.donation is not None):
                return
            try:
                act, card, colour = pochobot.choose(g, me)
                if act == "play":
                    g.play(me, card, colour)
                else:
                    g.draw(me)
            except GameError as err:       # should never happen; don't leave the game stuck
                note_error("solo bot move", err, f"channel {s.channel_id}")
                g.draw(me)
            sync_calls(s)
            await refresh(s)
    except asyncio.CancelledError:
        raise
    except Exception as err:
        note_error("solo bot turn", err, f"channel {s.channel_id}")


async def start_solo(channel, uid: int) -> Optional[str]:
    """`P start bot`: a two-player game against the computer, started straight away. Returns an error or None."""
    error = await open_lobby(channel, uid, players=[uid, solo_bot_id()], call_rule=True)
    if error:
        return error
    s = sessions[channel.id]
    s.solo_bot = solo_bot_id()
    s.call_rule = POCHO_SECONDS > 0
    error = await start_game_from_command(s, uid)
    if error:
        unregister(s)
        return error
    s.bot_task = None
    schedule_bot_turn(s)
    return None
