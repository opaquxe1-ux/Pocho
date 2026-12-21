import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot
from game import MAX_PLAYERS
import tempfile
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json"))
bot.prefix_enabled = True; bot.TURN_SECONDS = 0
def table():
    t = MagicMock(); t.id = 7; t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw): t.new = table(); t.new.channel.send = t.channel.send; t.sent = kw; return t.new
    t.channel.send = AsyncMock(side_effect=send); return t
def chan(cid=50):
    c = MagicMock(); c.id = cid; c.name = "games"; c.guild.name = "S"; c.guild.id = 9
    first = table(); c.send = AsyncMock(return_value=first); c.first = first; return c
def msg(text, uid, c):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = c.guild; m.channel = c; m.delete = AsyncMock(); return m
def said(c): return c.send.call_args.args[0]
async def main():
    bot.sessions.clear()
    c = chan()
    # nothing to join yet
    await bot.handle_prefix(msg("p join", 2, c)); assert "no lobby here" in said(c)
    # host opens a lobby
    await bot.handle_prefix(msg("p start", 1, c)); s = bot.sessions[50]
    assert "Lobby opened" in said(c) and "P join" in said(c) and s.players == [1]
    # start with one player: refused
    await bot.handle_prefix(msg("p start", 1, c)); assert "at least 2" in said(c) and s.game is None
    # others join
    await bot.handle_prefix(msg("p join", 2, c)); assert "(2/8)" in said(c) and s.players == [1, 2]
    s.message.edit.assert_awaited(); assert f"<@2>" in s.message.edit.call_args.kwargs["embed"].description
    await bot.handle_prefix(msg("p join", 2, c)); assert "already in" in said(c)
    # a non-host cannot start, a stranger is pointed to join
    await bot.handle_prefix(msg("p start", 2, c)); assert "Only the host" in said(c) and s.game is None
    await bot.handle_prefix(msg("p start", 9, c)); assert "P join" in said(c) and s.game is None
    await bot.handle_prefix(msg("p join", 3, c)); assert s.players == [1, 2, 3]
    # host types start again: the game begins
    lobby_msg = s.message
    await bot.handle_prefix(msg("p start", 1, c))
    assert s.game is not None and sorted(s.game.players) == [1, 2, 3] and s.start_players == s.game.players
    kw = lobby_msg.channel.send.call_args.kwargs
    assert kw["content"] == f"<@{s.game.current}> you go first." and isinstance(kw["view"], bot.TableView)
    assert kw["embed"].image.url == "attachment://table.png"
    lobby_msg.delete.assert_awaited(); assert s.message is not lobby_msg and isinstance(s.view, bot.TableView)
    assert bot.active.data.get(50) == 7
    # during the game
    await bot.handle_prefix(msg("p join", 4, c)); assert "already running" in said(c)
    await bot.handle_prefix(msg("p start", 1, c)); assert "already running" in said(c)
    # the game works with typed commands from here
    cur = s.game.current; await bot.handle_prefix(msg("p draw", cur, c)); assert s.game.current != cur
    print("join + start again OK")

    # lobby full
    bot.sessions.clear(); c = chan(51)
    await bot.handle_prefix(msg("p start", 1, c))
    for u in range(2, MAX_PLAYERS + 1): await bot.handle_prefix(msg("p join", u, c))
    assert len(bot.sessions[51].players) == MAX_PLAYERS
    await bot.handle_prefix(msg("p join", 99, c)); assert "full" in said(c)
    await bot.handle_prefix(msg("p start", 1, c)); assert bot.sessions[51].game is not None and len(bot.sessions[51].game.players) == MAX_PLAYERS
    # owner can start someone else's lobby
    bot.sessions.clear(); c = chan(52)
    await bot.handle_prefix(msg("p start", 1, c)); await bot.handle_prefix(msg("p join", 2, c))
    await bot.handle_prefix(msg("p start", bot.OWNER_ID, c)); assert bot.sessions[52].game is not None
    # banned players can't join
    bot.sessions.clear(); c = chan(53); await bot.handle_prefix(msg("p start", 1, c)); bot.blocklist.ban(6, 600)
    await bot.handle_prefix(msg("p join", 6, c)); assert "banned" in said(c) and bot.sessions[53].players == [1]; bot.blocklist.unban(6)
    # table can't be posted: lobby stays usable
    bot.sessions.clear(); c = chan(54); await bot.handle_prefix(msg("p start", 1, c)); await bot.handle_prefix(msg("p join", 2, c))
    s = bot.sessions[54]; s.message.channel.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403, reason="x"), "no"))
    r = await bot.start_game_from_command(s, 1); assert "Attach Files" in r and s.game is None and s.players == [1, 2] and s.timer is None
    s.message.channel.send = c.send
    assert await bot.start_game_from_command(s, 1) is None and s.game is not None
    print("limits OK")

    # slash
    bot.sessions.clear(); c = chan(55)
    def inter(uid):
        i = MagicMock(); i.channel = c; i.channel_id = 55; i.user.id = uid
        i.response.defer = AsyncMock(); i.response.send_message = AsyncMock(); i.followup.send = AsyncMock(); return i
    i = inter(1); await bot.start_cmd.callback(i); assert "Lobby created" in i.followup.send.call_args.args[0] and "/pocho join" in i.followup.send.call_args.args[0]
    i = inter(2); await bot.join_cmd.callback(i); assert i.response.send_message.call_args.args[0] == "You joined the lobby!"
    i = inter(2); await bot.join_cmd.callback(i); assert "already" in i.response.send_message.call_args.args[0]
    i = inter(2); await bot.start_cmd.callback(i); assert "Only the host" in i.followup.send.call_args.args[0]
    i = inter(1); await bot.start_cmd.callback(i); assert i.followup.send.call_args.args[0] == "Game started!" and bot.sessions[55].game
    assert "join" in [x.name for x in bot.pocho.commands]
    # the lobby footer and command lists mention it
    s = bot.Session(1, 1); assert "join" in bot.lobby_embed(s).footer.text.lower()
    assert "P join" in bot.commands_text(5) and "/pocho join" in bot.commands_text(5) and "P join" in " ".join(f.value for f in bot.rules_embed().fields)
    print("ALL JOIN TESTS PASSED")
asyncio.run(main())
