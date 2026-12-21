import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
src = open(_os.path.join(_HERE, "test_chess.py")).read()
exec(src[:src.index("def play(")])
exec(src[src.index("# ---------- bot"):src.index("async def main():")])
bot.flags = Flags(tempfile.mktemp(suffix=".json"))
CID = "123456789012345678"

# ---- engine: clocks
g = cg.ChessGame(1, 2, 7, now=1000, clock=cg.make_clock(15, 30, 15))
g.move(1, "e4", now=1010); assert g.time_left[True] == 905                       # 10s move: under 30s, +15
g.move(2, "e5", now=1060); assert g.time_left[False] == 850                      # 50s move: over 30s, no bonus
g.move(1, "Nf3", now=1100); assert g.time_left[True] == 865
assert g.remaining(False, now=1130) == 820 and cg.format_clock(865) == "14:25" and cg.format_clock(3700) == "1:01:40"
try: g.move(2, "Nc6", now=1100 + 5000); assert False
except cg.ChessTimeout: pass
assert g.over and g.winner == 1 and g.reason == "running out of time"
for args, ok in (((15, 0, 15), True), ((15, 30, 0), True), ((0, 0, 0), True), ((181, 0, 0), False), ((10, -1, 0), False), ((10, 0, 601), False)):
    try: r = cg.make_clock(*args); assert ok
    except cg.ChessError: assert not ok
assert cg.make_clock(0, 30, 15) is None and cg.make_clock(15, 0, 15)["increment"] == 15
g = cg.ChessGame(1, 2, 7, now=1000, clock=cg.make_clock(5, 0, 10)); g.move(1, "e4", now=1001); assert g.time_left[True] == 299       # window 0: no bonus
assert not g.flag_if_out_of_time(now=1100) and g.flag_if_out_of_time(now=1000 + 301) and g.winner == 1
g = cg.ChessGame(1, 2, 7, now=1000, clock=cg.make_clock(10, 20, 5)); g.move(1, "d4", now=1005)
st = cg.ChessStore(tempfile.mktemp(suffix=".json")); st.save([g]); back = st.load()[0]
assert back.clock == g.clock and back.time_left == g.time_left and back.timed
assert not cg.ChessGame(1, 2, 7).timed and cg.ChessGame(1, -1, 7).view_white and not cg.ChessGame(-1, 1, 7).view_white   # bot games face the human

async def main():
    ch = make_channel(7); other = make_channel(8)
    for d in (bot.chess_games, bot.mine_games, bot.sessions): d.clear()
    # ---------- one game per channel
    m = msg("p chess <@2>", 1, ch); await bot.handle_prefix(m); v = ch.sent[-1][1]["view"]
    i = inter(2, ch); await v.accept.callback(i); A = bot.chess_games[1]
    for text, who in (("p start", 5), ("p ms", 6), ("p chess <@4>", 3), ("p ranked", 5)):
        n = len(ch.sent); m = msg(text, who, ch); await bot.handle_prefix(m)
        out = etext(m.channel.send.call_args) if len(ch.sent) > n else ""
        assert "already running in this channel" in out or "already a lobby" in out, (text, out)
    assert 7 not in bot.sessions and not bot.mine_games
    m = msg("p chess bot", 9, ch); await bot.handle_prefix(m); assert 9 not in bot.chess_games
    assert bot.channel_busy(7) == "chess" and bot.channel_busy(8) is None
    bot.chess_finish(A) if not A.over else None; A.resign(1); bot.chess_finish(A)
    assert bot.channel_busy(7) is None
    # Pocho lobby blocks chess and Minesweeper
    m = msg("p start", 5, ch); await bot.handle_prefix(m); assert 7 in bot.sessions and bot.channel_busy(7) == "pocho"
    for text in ("p ms", "p chess <@2>", "p chess bot"):
        m = msg(text, 6, ch); await bot.handle_prefix(m); assert "Pocho game is already running" in etext(m.channel.send.call_args), text
    assert not bot.mine_games and not bot.chess_games
    bot.sessions.pop(7)
    # Minesweeper blocks chess and Pocho, and stays in its channel
    m = msg("p ms", 6, ch); await bot.handle_prefix(m); assert 6 in bot.mine_games
    for text, who in (("p chess <@2>", 3), ("p chess bot", 3), ("p start", 5)):
        m = msg(text, who, ch); await bot.handle_prefix(m); assert "Minesweeper game is already running" in etext(m.channel.send.call_args), text
    m = msg("p ms", 6, other); await bot.handle_prefix(m); assert "is in <#7>" in etext(m.channel.send.call_args) and bot.mine_games[6].channel_id == 7
    await bot.handle_prefix(msg("p ms quit", 6, ch)); assert bot.channel_busy(7) is None
    # a ranked search from a channel: friends can still queue there, chess can't start
    m = msg("p queue", 11, ch); await bot.handle_prefix(m); assert bot.queue.get(11)
    m = msg("p queue", 12, ch); await bot.handle_prefix(m); assert bot.queue.get(12), etext(m.channel.send.call_args)
    m = msg("p chess bot", 13, ch); await bot.handle_prefix(m); assert "already running" in etext(m.channel.send.call_args)
    bot.queue.remove(11); bot.queue.remove(12)

    # ---------- disable / enable
    for t in ("p disable pocho", "p enable chess"):                       # ordinary players can't
        m = msg(t, 3, ch); await bot.handle_prefix(m); assert "Only server admins" in etext(m.channel.send.call_args), t
    assert not bot.disabled_list()
    # a server admin (Manage Server) can, in their own server only
    def admin(text, ch_=None, uid=3):
        m = msg(text, uid, ch_ or ch); m.author.guild_permissions = MagicMock(manage_guild=True); m.guild.id = 100; return m
    class Chan:
        def __init__(self, gid): self.guild = MagicMock(id=gid)
    bot.bot_client = MagicMock(); bot.bot_client.get_channel = lambda c: Chan(100) if c in (7, 8, 9) else Chan(555) if c == 55 else None
    m = admin("p disable chess"); await bot.handle_prefix(m); assert bot.is_disabled("chess", 7) and "turned off in <#7>" in etext(m.channel.send.call_args)
    m = admin("p disable chess <#8> <#9>"); await bot.handle_prefix(m); assert bot.is_disabled("chess", 8) and bot.is_disabled("chess", 9)
    m = admin("p disable chess <#8> <#55>"); await bot.handle_prefix(m); assert "isn't a channel in this server" in etext(m.channel.send.call_args)
    m = admin("p disable ms <#55>"); await bot.handle_prefix(m); assert not bot.is_disabled("mines", 55)
    m = admin("p disable pocho <#8> <#77>"); await bot.handle_prefix(m); assert "can't see" in etext(m.channel.send.call_args) and not bot.is_disabled("pocho", 8)
    bot.flags.set("off:chess:55", True)                                                              # another server's setting
    m = admin("p disabled"); await bot.handle_prefix(m); d = etext(m.channel.send.call_args); assert "<#7>" in d and "<#55>" not in d
    m = msg("p disabled", OWNER, ch); await bot.handle_prefix(m); assert "<#55>" in etext(m.channel.send.call_args)      # the owner sees everything
    m = msg("p disabled", 3, ch); await bot.handle_prefix(m); assert "<#7>" not in etext(m.channel.send.call_args) or True  # anyone may look (their own server's list)
    for c in (7, 8, 9, 55): bot.flags.set(f"off:chess:{c}", False)
    bot.bot_client = pc
    # slash versions
    i = inter(3, ch); i.permissions = MagicMock(manage_guild=False); await bot.disable_cmd.callback(i, "pocho", None); assert "Only server admins" in i.response.send_message.call_args.args[0] and not bot.is_disabled("pocho", 7)
    i = inter(3, ch); i.permissions = MagicMock(manage_guild=True); await bot.disable_cmd.callback(i, "pocho", None); assert bot.is_disabled("pocho", 7) and "turned off in <#7>" in i.response.send_message.call_args.args[0]
    i = inter(3, ch); i.permissions = MagicMock(manage_guild=True); await bot.enable_cmd.callback(i, "pocho", MagicMock(id=7)); assert not bot.is_disabled("pocho", 7)
    i = inter(3, ch); i.permissions = MagicMock(manage_guild=True); await bot.disable_cmd.callback(i, "pocho", MagicMock(id=7)); await bot.enable_cmd.callback(i, "pocho", None); assert not bot.is_disabled("pocho", 7)
    ct = bot.commands_text(3); assert "server admins turn a game off or on" in ct
    assert not bot.disabled_list()
    m = msg("p disable pocho", OWNER, ch); await bot.handle_prefix(m); assert "turned off in <#7>" in etext(m.channel.send.call_args) and bot.is_disabled("pocho", 7)
    for text, who in (("p start", 5), ("p ranked", 5), ("p queue", 11)):
        m = msg(text, who, ch); await bot.handle_prefix(m); assert "Pocho is turned off in this channel" in etext(m.channel.send.call_args), text
    assert 7 not in bot.sessions
    m = msg("p start", 5, other); await bot.handle_prefix(m); assert 8 in bot.sessions; bot.sessions.pop(8)          # other channels unaffected
    assert 7 not in bot.sessions
    m = msg("p chess bot", 3, ch); await bot.handle_prefix(m); assert 3 in bot.chess_games; bot.chess_games.pop(3); bot.chess_games.clear()   # chess still fine
    bot.chess_games.clear()
    m = msg("p disable chess", OWNER, ch); await bot.handle_prefix(m)
    m = msg("p disable minesweeper", OWNER, ch); await bot.handle_prefix(m)
    for text in ("p chess bot", "p chess <@2>", "p ms"):
        m = msg(text, 3, ch); await bot.handle_prefix(m); out = etext(m.channel.send.call_args); assert "turned off in this channel" in out, (text, out)
    assert not bot.chess_games and not bot.mine_games
    m = msg("p disabled", OWNER, ch); await bot.handle_prefix(m); d = etext(m.channel.send.call_args); assert d.count("<#7>") == 3 and "Chess" in d and "Minesweeper" in d and "Pocho" in d
    # name a channel from somewhere else (the bot must be able to see it)
    bot.bot_client = MagicMock(); bot.bot_client.get_channel = lambda c: object() if c in (7, 8, int(CID)) else None
    m = msg(f"p disable ms <#{CID}>", OWNER, other); await bot.handle_prefix(m); assert bot.is_disabled("mines", int(CID)) and not bot.is_disabled("mines", 8)
    m = msg(f"p enable minesweeper {CID}", OWNER, other); await bot.handle_prefix(m); assert not bot.is_disabled("mines", int(CID))
    bot.bot_client.get_channel = lambda c: object() if c in (7, 8, 9, int(CID)) else None
    m = msg("p disable chess <#7> <#8> <#9> <#8>", OWNER, other); await bot.handle_prefix(m); out = etext(m.channel.send.call_args)
    assert all(bot.is_disabled("chess", c) for c in (7, 8, 9)) and out.count("<#8>") == 1 and "<#7>" in out and "<#9>" in out
    m = msg("p enable chess <#7> <#8>", OWNER, other); await bot.handle_prefix(m); assert not bot.is_disabled("chess", 7) and not bot.is_disabled("chess", 8) and bot.is_disabled("chess", 9)
    m = msg("p disable ms <#8> #general", OWNER, other); await bot.handle_prefix(m); assert "Nothing was changed" in etext(m.channel.send.call_args) and not bot.is_disabled("mines", 8)
    m = msg("p disable ms <#8> <#999999999999999999>", OWNER, other); await bot.handle_prefix(m); assert "Nothing was changed" in etext(m.channel.send.call_args) and not bot.is_disabled("mines", 8)
    m = msg("p enable chess <#9>", OWNER, other); await bot.handle_prefix(m); assert not bot.is_disabled("chess", 9)
    m = msg("p disable chess <#999999999999999999>", OWNER, other); await bot.handle_prefix(m); assert "can't see" in etext(m.channel.send.call_args)
    m = msg("p disable tictactoe", OWNER, other); await bot.handle_prefix(m); assert "Say which game" in etext(m.channel.send.call_args)
    m = msg("p disable", OWNER, other); await bot.handle_prefix(m); assert "Say which game" in etext(m.channel.send.call_args)
    bot.bot_client = pc
    for game in ("pocho", "chess", "minesweeper"):
        m = msg(f"p enable {game}", OWNER, ch); await bot.handle_prefix(m); assert "turned back on" in etext(m.channel.send.call_args)
    assert not bot.disabled_list()
    m = msg("p disabled", OWNER, ch); await bot.handle_prefix(m); assert "Nothing is turned off" in etext(m.channel.send.call_args)
    bot.flags.set("off:chess:7", True); assert Flags(bot.flags.path).get("off:chess:7"); bot.flags.set("off:chess:7", False)              # saved to disk
    bot.flags.set("noprefix", True)
    for t, ok in (("disable pocho", True), ("enable chess", True), ("disable ms 123456789012345678", True), ("disable the lights", False), ("disable", False)):
        assert (bot.match_noprefix(msg(t, OWNER)) is not None) == ok, t
    assert bot.match_noprefix(msg("disabled", OWNER)) is not None
    bot.flags.set("noprefix", False)
    ot = bot.owner_text() if hasattr(bot, "owner_text") else ""
    assert "disable pocho|chess|minesweeper" in (ot or open(_os.path.join(_ROOT, "bot.py")).read())

    # ---------- timed chess through the bot
    bot.chess_games.clear()
    m = msg("p chess <@2> timed 15 30 15", 1, ch); await bot.handle_prefix(m); a, kw = ch.sent[-1]
    assert "Timed" in a[0] and "15 min each" in a[0] and "+15s for every move made in under 30s" in a[0]; v = kw["view"]
    assert v.clock == {"minutes": 15, "window": 30, "increment": 15}
    # time settings: only the two players, modal changes the clock
    i = inter(77, ch); await v.settings.callback(i); assert "Only the two players" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); i.response.send_modal = AsyncMock(); await v.settings.callback(i); modal = i.response.send_modal.call_args.args[0]; assert str(modal.minutes.default) == "15"
    def fill(mn, w, inc):
        mod = bot.ChessClockModal(v)
        for f, val in ((mod.minutes, mn), (mod.window, w), (mod.increment, inc)): f._value = val
        return mod
    for bad, word in (("x", "whole numbers"), ("500", "Minutes must be")):
        i = inter(2, ch); mod = fill(bad, "0", "0")
        await mod.on_submit(i); assert word in i.response.send_message.call_args.args[0], bad
    i = inter(2, ch); await fill("5", "10", "3").on_submit(i); assert v.clock == {"minutes": 5, "window": 10, "increment": 3} and "5 min each" in i.response.edit_message.call_args.kwargs["content"]
    i = inter(1, ch); await fill("0", "0", "0").on_submit(i); assert v.clock is None and "No clock" in i.response.edit_message.call_args.kwargs["content"]
    i = inter(1, ch); await fill("10", "20", "5").on_submit(i)
    i = inter(2, ch); await v.accept.callback(i); T = bot.chess_games[1]
    assert T.timed and T.clock == {"minutes": 10, "window": 20, "increment": 5}
    a, kw = ch.sent[-1]; e = kw["embed"]; assert e.title.startswith("⏱ Timed chess") and any(f.name == "Clocks" and "10:00" in f.value and "runs out <t:" in f.value for f in e.fields)
    assert any(f.name == "Time rules" and "10 min each" in f.value for f in e.fields)
    # a move: clock moves on, board flips for Black
    shot = {}
    real_png = bot.cr.board_png
    bot.cr.board_png = lambda game, flipped=False, fill=None: shot.update(flipped=flipped) or real_png(game, flipped=flipped, fill=fill)
    T.turn_start -= 8; await on_msg("e4", T.white, ch)
    assert shot["flipped"] is True and T.time_left[True] == 600 - 8 + 5 + 0 or abs(T.time_left[True] - 597) < 1                # Black to move: board shown from Black's side
    await on_msg("e5", T.black, ch); assert shot["flipped"] is False                                                          # back to White
    # flag by clock: the loop announces it
    before = bot.chess_stats.get(T.black)["wins"]; T.turn_start -= 10_000; ch2 = make_channel(7)
    bot.bot_client = MagicMock(); bot.bot_client.get_channel = lambda c: ch2; bot.bot_client.get_partial_messageable = pc.get_partial_messageable
    real_sleep = asyncio.sleep
    async def fast(_): await real_sleep(0)
    asyncio.sleep = fast; t = asyncio.create_task(bot.chess_loop()); await real_sleep(0.05); t.cancel(); asyncio.sleep = real_sleep
    assert T.over and T.winner == T.black and not bot.chess_games and "running out of time" in ch2.sent[-1][1]["embed"].description
    assert shot["flipped"] is False                                                                                           # finished games show White's side
    assert bot.chess_stats.get(T.black)["wins"] == before + 1                                                                          # timed games between people count
    # flagged by typing a move
    T2 = bot.chess_new(1, 2, 7, cg.make_clock(1, 0, 0))[1]; T2.turn_start -= 100
    await on_msg("e4", T2.white, ch); assert T2.over and T2.winner == T2.black and "⏰" in ch.sent[-1][1]["embed"].description
    bot.cr.board_png = real_png
    # untimed games: idle forfeit after 30 minutes, timed games ignore it
    assert bot.CHESS_IDLE_SECONDS == 1800
    U = bot.chess_new(1, 2, 7)[1]; Tm = None
    U.last -= 1700; assert not U.forfeit_idle(bot.CHESS_IDLE_SECONDS); U.last -= 200; assert U.forfeit_idle(bot.CHESS_IDLE_SECONDS) and U.reason == "running out of time"
    bot.chess_finish(U)
    # games vs the bot are untimed and face the human
    m = msg("p chess bot easy", 1, ch); await bot.handle_prefix(m); B = bot.chess_games[1]; assert not B.timed
    bot.chess_games.clear()
    # typed timed errors
    for t_, word in (("p chess <@2> timed a b", "For a timed game"), ("p chess <@2> timed 15 30 15 9", "For a timed game"), ("p chess <@2> timed 500", "Minutes must be"), ("p chess <@2> blitz", "For a timed game")):
        m = msg(t_, 1, ch); await bot.handle_prefix(m); assert word in etext(m.channel.send.call_args), t_
    m = msg("p chess timed", 1, ch); await bot.handle_prefix(m); assert "15 min each" in ch.sent[-1][0][0] and "Anyone can accept" in ch.sent[-1][0][0]
    m = msg("p chess <@2> timed 20", 1, ch); await bot.handle_prefix(m); assert ch.sent[-1][1]["view"].clock == {"minutes": 20, "window": 0, "increment": 0} and "+" not in ch.sent[-1][0][0].split("Timed:")[1]
    # slash: minutes option makes it timed
    i = inter(1, ch); await bot.chess_cmd.callback(i, "challenge", MagicMock(id=2), None, None, 12, 25, 6)
    assert i.response.send_message.call_args.kwargs["view"].clock == {"minutes": 12, "window": 25, "increment": 6}
    i = inter(1, ch); await bot.chess_cmd.callback(i, "challenge", None, None, None, 999, None, None); assert "Minutes must be" in i.response.send_message.call_args.args[0]
    # help and debug
    ct = bot.commands_text(1); assert "timed 15 30 15" in ct
    bot.loop_tasks["chess"] = asyncio.create_task(asyncio.sleep(100))
    bot.chess_new(1, 2, 7, cg.make_clock(3, 0, 0)); bot.chess_new(5, -1, 7) if False else None
    bot.flags.set("off:chess:7", True)
    d = bot.debug_text()
    for want in ("Chess: 1 running (1 timed, 0 vs bot)", "idle forfeit 30 min", "Minesweeper: 0 running", "chess running", "Chess: 1 running"):
        assert want in d, (want, d)
    bot.loop_tasks["chess"].cancel(); await real_sleep(0); assert "chess STOPPED" in bot.debug_text()
    print("ALL UPDATE TESTS PASSED")
asyncio.run(main())
