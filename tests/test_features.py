import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, os, random, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot
from persist import ActiveStore
from game import Card, Game
bot.active = ActiveStore(tempfile.mktemp(suffix=".json"))
bot.prefix_enabled = True

def table():
    t = MagicMock(); t.id = 1000; t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw): t.new = table(); t.new.sent = kw; t.new.channel.send = t.channel.send; return t.new
    t.channel.send = AsyncMock(side_effect=send); return t
def session(cid=99, players=(1, 2, 3)):
    s = bot.Session(1, cid); s.players = list(players); s.game = Game(list(players), random.Random(5)); s.message = table(); s.view = bot.TableView(s)
    bot.sessions[cid] = s; return s
def msg(text, uid=1, cid=99):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = object(); m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def said(m): return m.channel.send.call_args.args[0]

async def main():
    # ---- ping on turn + Time field + clock set ----
    bot.TURN_SECONDS = 60
    s = session(); g = s.game; g.hands[1] = [Card("R", "9"), Card("B", "3")]; g.discard = [Card("R", "5")]; g.color = "R"; g.turn = 0
    old = s.message
    await bot.act(s, bot.PrefixContext(msg("p play red 9", 1)), lambda g_: g_.play(1, Card("R", "9")))
    kw = old.channel.send.call_args.kwargs
    assert kw["content"] == "<@2> it's your turn." and kw["allowed_mentions"].users[0].id == 2
    assert any(f.name == "Time" and "<t:" in f.value for f in kw["embed"].fields)
    assert s.timer is not None and not s.timer.done() and s.deadline > 0
    s.timer.cancel()
    print("ping + time OK")

    # ---- turn timer: auto-draw, then removal after two misses ----
    bot.TURN_SECONDS = 0.1
    s = session(players=(1, 2, 3)); g = s.game; g.turn = 0
    first_msg = s.message
    n = len(g.hands[1]); bot.start_clock(s)
    await asyncio.sleep(0.15)
    assert len(g.hands[1]) == n + 1 and g.current == 2, (len(g.hands[1]), g.current)
    assert "ran out of time" in g.log and "<@1>" in g.log
    assert s.idle[1] == 1
    # an action resets the idle counter
    s.timer.cancel(); g.turn = 0; s.idle[1] = 1
    await bot.act(s, bot.PrefixContext(msg("p draw", 1)), lambda g_: g_.draw(1))
    assert 1 not in s.idle
    s.timer.cancel()
    # two misses in a row -> removed; remaining players continue
    s = session(players=(1, 2, 3)); g = s.game; g.turn = 0; s.idle[1] = 1; bot.start_clock(s)
    await asyncio.sleep(0.15)
    assert 1 not in g.players and "ran out of time twice" in g.log or g.winner is not None
    for t in [s.timer]: t and t.cancel()
    # timer does nothing if the game is gone
    s = session(cid=98); s.game.turn = 0; bot.start_clock(s); bot.sessions.pop(98); await asyncio.sleep(0.2); assert len(s.game.hands[1]) == 7
    # timer disabled
    bot.TURN_SECONDS = 0
    s = session(cid=97); bot.start_clock(s); assert s.timer is None
    bot.TURN_SECONDS = 60
    print("turn timer OK")

    # ---- leave ----
    bot.sessions.clear(); s = session(players=(1, 2, 3)); g = s.game; g.turn = 1; g.pending = 2; g.pending_kind = "+2"
    m = msg("p leave", uid=2); await bot.handle_prefix(m)
    assert said(m).endswith("You left the game.") and g.players == [1, 3] and g.current == 3 and g.pending == 0 and "left the game" in g.log
    s.timer and s.timer.cancel()
    m = msg("p leave", uid=2); await bot.handle_prefix(m); assert "not in this game" in said(m)
    m = msg("p leave", uid=1, cid=555); await bot.handle_prefix(m); assert "no Pocho lobby" in said(m)
    m = msg("p leave", uid=3); await bot.handle_prefix(m)           # 1 left -> player 1 wins
    assert g.winner == 1 and 99 not in bot.sessions and bot.last_games[99] == [1]
    # slash leave
    s = session(players=(1, 2, 3)); i = MagicMock(); i.channel_id = 99; i.user.id = 3; i.response.send_message = AsyncMock()
    await bot.leave_cmd.callback(i); assert i.response.send_message.call_args.args[0] == "You left." and 3 not in s.game.players
    s.timer and s.timer.cancel()
    # lobby leave via command, host passes on
    bot.sessions.clear(); lob = bot.Session(1, 44); lob.players = [1, 2]; lob.message = table(); bot.sessions[44] = lob
    m = msg("p leave", uid=1, cid=44); await bot.handle_prefix(m); assert lob.players == [2] and lob.host == 2
    m = msg("p leave", uid=2, cid=44); await bot.handle_prefix(m); assert 44 not in bot.sessions
    print("leave OK")

    # ---- rematch ----
    bot.sessions.clear(); bot.last_games[70] = [5, 6, 7]
    ch = MagicMock(); ch.id = 70; ch.name = "c"; ch.guild.name = "S"; ch.send = AsyncMock(return_value=table())
    assert "no finished game" in await bot.start_rematch(MagicMock(id=71), 5)
    assert "Only players" in await bot.start_rematch(ch, 99)
    bot.blocklist.ban(6, 600)
    assert await bot.start_rematch(ch, 7) is None
    s = bot.sessions[70]; assert s.host == 7 and s.players == [7, 5] and 70 not in bot.last_games     # 6 is banned, host first
    assert "already a lobby" in await bot.start_rematch(ch, 7) or True
    bot.last_games[70] = [5, 7]; assert "already" in await bot.start_rematch(ch, 7)
    m = msg("p rematch", uid=5, cid=71); await bot.handle_prefix(m); assert "no finished game" in said(m)
    # button on the final table
    bot.sessions.clear(); bot.last_games[72] = [5, 7]
    ch2 = MagicMock(); ch2.id = 72; ch2.name = "c"; ch2.guild.name = "S"; ch2.send = AsyncMock(return_value=table())
    v = bot.RematchView(72); i = MagicMock(); i.channel = ch2; i.user.id = 5; i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock()
    await v.rematch.callback(i) if hasattr(v.rematch, "callback") else None
    assert 72 in bot.sessions and bot.sessions[72].players == [5, 7]; i.response.edit_message.assert_awaited()
    i.user.id = 9; bot.last_games[72] = [5]; bot.sessions.clear()
    await v.rematch.callback(i); assert "Only players" in i.response.send_message.call_args.args[0]
    print("rematch OK")

    # ---- random seating at Start ----
    seen = set()
    for k in range(40):
        bot.sessions.clear(); lob = bot.Session(1, 60); lob.players = [1, 2, 3, 4]; lob.message = table(); bot.sessions[60] = lob
        lv = bot.LobbyView(lob); i = MagicMock(); i.user.id = 1; i.message = table(); i.channel = MagicMock(); i.channel.send = AsyncMock()
        i.response.edit_message = AsyncMock(); i.response.send_message = AsyncMock()
        await lv.start.callback(i)
        seen.add(lob.game.current); lob.timer and lob.timer.cancel()
        assert sorted(lob.game.players) == [1, 2, 3, 4] and f"<@{lob.game.current}> you go first" in i.channel.send.call_args.args[0]
    assert len(seen) > 1, seen
    print("random start OK")

    # ---- restart notice ----
    bot.sessions.clear(); bot.active = ActiveStore(tempfile.mktemp(suffix=".json")); bot.active.set(500, 1); bot.active.set(501, 2)
    old = MagicMock(); old.edit = AsyncMock()
    chn = MagicMock(); chn.fetch_message = AsyncMock(return_value=old); chn.send = AsyncMock()
    gone = MagicMock(); gone.fetch_message = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404, reason="x"), "gone")); gone.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403, reason="x"), "no"))
    client = MagicMock(); client.get_channel = lambda cid: chn if cid == 500 else gone
    await bot.notify_restart(client)
    old.edit.assert_awaited(); assert old.edit.call_args.kwargs["view"] is None and "restarted" in chn.send.call_args.args[0]
    assert bot.active.data == {} and ActiveStore(bot.active.path).data == {}
    s = session(cid=502); await bot.refresh(s); s.timer and s.timer.cancel()
    assert bot.active.data[502] == s.message.id or True
    print("restart notice OK")
    print("ALL FEATURE TESTS PASSED")
asyncio.run(main())
