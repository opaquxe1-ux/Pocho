import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
src = open(_os.path.join(_HERE, "test_chess.py")).read()
exec(src[:src.index("def play(")])
exec(src[src.index("# ---------- bot"):src.index("async def main():")])
bot.chess_settings = cg.ChessSettings(tempfile.mktemp(suffix=".json"))

# ---- storage
s = cg.ChessSettings(tempfile.mktemp(suffix=".json"))
assert s.get(1) == {"minutes": 15, "window": 30, "increment": 15}
assert s.set(1, 10, 20, 5) == {"minutes": 10, "window": 20, "increment": 5} and s.get(1)["minutes"] == 10 and s.get(2)["minutes"] == 15
assert cg.ChessSettings(s.path).get(1) == {"minutes": 10, "window": 20, "increment": 5}                # saved to disk
for bad in ((0, 30, 15), (181, 0, 0), (10, -1, 0), (10, 0, 601)):
    try: s.set(1, *bad); assert False, bad
    except cg.ChessError: pass
assert s.get(1)["minutes"] == 10
s.set(1, 5, 0, 0); assert s.get(1) == {"minutes": 5, "window": 0, "increment": 0}
assert s.reset(1)["minutes"] == 15 and s.get(1)["minutes"] == 15
open(s.path, "w").write('{"7": ["x", 1]}'); assert cg.ChessSettings(s.path).get(7)["minutes"] == 15           # damaged data falls back

def fill(modal, a, b, c):
    for f, v in ((modal.minutes, a), (modal.window, b), (modal.increment, c)): f._value = v
    return modal

async def main():
    ch = make_channel(7); bot.chess_games.clear(); bot.mine_games.clear(); bot.sessions.clear()
    # the menu
    m = msg("p chess timed settings", 1, ch); await bot.handle_prefix(m); kw = ch.sent[-1][1]; e = kw["embed"]; v = kw["view"]
    assert e.title == "⏱ Your timed chess settings" and [f.name for f in e.fields] == ["Minutes", "Seconds", "Increment"] and e.fields[0].value.startswith("15")
    assert "P timed chess @user" in e.description
    m = msg("p timed chess settings", 1, ch); await bot.handle_prefix(m); assert ch.sent[-1][1]["embed"].title.startswith("⏱ Your timed")
    # only the owner of the menu can use it
    i = inter(9, ch); i.response.send_modal = AsyncMock(); await v.change.callback(i); assert "someone else's" in i.response.send_message.call_args.args[0]
    i = inter(9, ch); await v.reset.callback(i); assert "someone else's" in i.response.send_message.call_args.args[0]
    # change through the modal
    i = inter(1, ch); i.response.send_modal = AsyncMock(); await v.change.callback(i); modal = i.response.send_modal.call_args.args[0]
    assert (modal.minutes.default, modal.window.default, modal.increment.default) == ("15", "30", "15")
    for bad, word in (("x", "whole numbers"), ("0", "at least 1 minute"), ("500", "Minutes must be")):
        i = inter(1, ch); await fill(bot.ChessSettingsModal(1), bad, "10", "5").on_submit(i); assert word in i.response.send_message.call_args.args[0], bad
    assert bot.chess_settings.get(1)["minutes"] == 15
    i = inter(1, ch); await fill(bot.ChessSettingsModal(1), "10", "20", "5").on_submit(i)
    assert bot.chess_settings.get(1) == {"minutes": 10, "window": 20, "increment": 5}
    ne = i.response.edit_message.call_args.kwargs["embed"]; assert "Saved" in ne.description and ne.fields[0].value.startswith("10") and ne.fields[1].value.startswith("20") and ne.fields[2].value.startswith("5")
    # timed games now use the saved settings, every way of asking
    for text, tgt in (("p timed chess <@2>", 2), ("p chess <@2> timed", 2), ("p chess timed", None), ("p timed chess", None)):
        m = msg(text, 1, ch); await bot.handle_prefix(m); a, kw = ch.sent[-1]
        assert kw["view"].clock == {"minutes": 10, "window": 20, "increment": 5}, text
        assert ("challenges <@2>" in a[0]) == (tgt == 2), text
    # someone else still has the defaults; explicit numbers still override
    m = msg("p timed chess <@1>", 3, ch); await bot.handle_prefix(m); assert ch.sent[-1][1]["view"].clock == {"minutes": 15, "window": 30, "increment": 15}
    m = msg("p chess <@2> timed 7 0 0", 1, ch); await bot.handle_prefix(m); assert ch.sent[-1][1]["view"].clock == {"minutes": 7, "window": 0, "increment": 0}
    # the game really uses them
    m = msg("p timed chess <@2>", 1, ch); await bot.handle_prefix(m); i = inter(2, ch); await ch.sent[-1][1]["view"].accept.callback(i)
    G = bot.chess_games[1]; assert G.clock == {"minutes": 10, "window": 20, "increment": 5}
    # not while playing: menu, button, modal and reset are all refused, saved values stay
    m = msg("p chess timed settings", 1, ch); await bot.handle_prefix(m); assert "Finish your chess game" in etext(m.channel.send.call_args)
    i = inter(1, ch); i.response.send_modal = AsyncMock(); await v.change.callback(i); assert "Finish your chess game" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); await v.reset.callback(i); assert "Finish your chess game" in i.response.send_message.call_args.args[0]
    i = inter(1, ch); await fill(bot.ChessSettingsModal(1), "99", "0", "0").on_submit(i); assert "Finish your chess game" in i.response.send_message.call_args.args[0]
    assert bot.chess_settings.get(1)["minutes"] == 10
    G.resign(1); bot.chess_finish(G)
    # after the game, reset works
    i = inter(1, ch); await v.reset.callback(i); assert bot.chess_settings.get(1)["minutes"] == 15 and "defaults" in i.response.edit_message.call_args.kwargs["embed"].description
    # bad forms of the command
    for text in ("p timed", "p timed poker", "p timed chess nobody"):
        m = msg(text, 1, ch); await bot.handle_prefix(m); assert "Try `P timed chess @user`" in etext(m.channel.send.call_args), text
    # slash
    i = inter(1, ch); await bot.chess_cmd.callback(i, "settings", None, None, None, None, None, None)
    assert i.response.send_message.call_args.kwargs["ephemeral"] is True and i.response.send_message.call_args.kwargs["embed"].title.startswith("⏱")
    bot.chess_settings.set(1, 12, 25, 6)
    i = inter(1, ch); await bot.chess_cmd.callback(i, "timed", MagicMock(id=2), None, None, None, None, None)
    assert i.response.send_message.call_args.kwargs["view"].clock == {"minutes": 12, "window": 25, "increment": 6}
    # no-prefix mode and help
    bot.flags.set("noprefix", True)
    for t, ok in (("timed chess", True), ("timed chess <@2>", True), ("timed chess settings", True), ("timed out", False), ("timed", False), ("chess timed settings", True)):
        assert (bot.match_noprefix(msg(t, OWNER)) is not None) == ok, t
    bot.flags.set("noprefix", False)
    ct = bot.commands_text(1); assert "`P timed chess @user`" in ct and "`P chess timed settings`" in ct
    e15 = next(e for e in bot.whatsnew.ENTRIES if e["version"] == "1.5"); assert any("timed settings" in l for _, ls in e15["sections"] for l in ls)
    print("ALL TIMED SETTINGS TESTS PASSED")
asyncio.run(main())
