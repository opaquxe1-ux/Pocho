import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio
import random
import sys
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, _ROOT)
import discord
import bot
from game import Card, Game, build_deck


def fake(uid, kind):
    i = MagicMock()
    i.user.id = uid
    i.channel_id = 99
    i.channel.send = AsyncMock()
    i.type = kind
    i.response.send_message = AsyncMock()
    i.response.edit_message = AsyncMock()
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    return i


CMD = discord.InteractionType.application_command
COMP = discord.InteractionType.component


def make_message():
    """A fake table message whose channel.send returns a fresh fake message."""
    m = MagicMock()
    m.edit = AsyncMock()
    m.delete = AsyncMock()

    async def send(**kwargs):
        m.new = make_message()
        return m.new

    m.channel.send = AsyncMock(side_effect=send)
    return m


def new_session():
    s = bot.Session(1, 99)
    s.players = [1, 2, 3]
    s.game = Game(s.players, random.Random(5))
    s.message = make_message()
    s.view = bot.TableView(s)
    bot.sessions[99] = s
    g = s.game
    g.discard = [Card("R", "5")]
    g.color = "R"
    g.hands[1] = [Card("R", "9"), Card("B", "3"), Card(None, "wild"), Card("R", "+2")]
    g.hands[2] = [Card("R", "1"), Card("G", "4"), Card("G", "6")]
    g.hands[3] = [Card("Y", "1"), Card("G", "2")]
    return s


def labels(view):
    return [c.label for c in view.children]


async def main():
    s = new_session()
    g = s.game

    # table has no Pass button, and there is no /pocho pass command
    assert labels(s.view) == ["My hand", "Draw"], labels(s.view)
    assert sorted(c.name for c in bot.pocho.commands) == ["call", "chess", "disable", "draw", "enable", "end", "fourrow", "hand", "history", "join", "leaderboard", "leave", "mines", "play", "pocho", "prefix", "queue", "rank", "ranked", "rankedlb", "rematch", "rules", "start", "stats", "unqueue"]
    _rt = (lambda e: e.description + " ".join(f.name + f.value for f in e.fields))(bot.rules_embed())
    assert "**Pass**" not in _rt and "/pocho pass" not in _rt

    # autocomplete: playable cards first, filtering works
    i = fake(1, CMD)
    ch = await bot.play_card_autocomplete(i, "")
    assert ch[0].name.startswith("✅") and ch[-1].name.startswith("▫️")
    assert [c.name for c in await bot.play_card_autocomplete(i, "wild")][0].endswith("(Wild)")
    assert await bot.play_card_autocomplete(fake(7, CMD), "") == []

    # slash /pocho play: error paths
    i = fake(2, CMD)
    await bot.play_cmd.callback(i, "R1", None)
    assert "not your turn" in i.response.send_message.call_args.args[0]
    await bot.play_cmd.callback(i := fake(1, CMD), "garbage", None)
    assert "Pick a card" in i.response.send_message.call_args.args[0]
    await bot.play_cmd.callback(i := fake(1, CMD), "", None)
    assert "Pick a card" in i.response.send_message.call_args.args[0]
    await bot.play_cmd.callback(i := fake(1, CMD), "Wwild", None)
    assert "need a color" in i.response.send_message.call_args.args[0]
    await bot.play_cmd.callback(i := fake(1, CMD), "B3", None)
    assert "can't play" in i.response.send_message.call_args.args[0]

    # a good play reposts the table at the bottom and removes the old one
    old_msg, old_view = s.message, s.view
    i = fake(1, CMD)
    await bot.play_cmd.callback(i, "R9", None)
    new_msg = old_msg.new
    kw = i.response.send_message.call_args.kwargs
    assert kw["ephemeral"] and "file" not in kw and "played" in kw["content"]
    assert g.current == 2 and g.top == Card("R", "9")
    sent = old_msg.channel.send.call_args.kwargs
    assert sent["embed"].image.url == "attachment://table.png"
    assert isinstance(sent["file"], discord.File) and isinstance(sent["view"], bot.TableView)
    old_msg.delete.assert_awaited()
    old_msg.edit.assert_not_awaited()
    assert s.message is new_msg and s.view is sent["view"] and s.view is not old_view
    assert old_view.is_finished()
    print("play reposts table, deletes old, stops old view OK")

    # draw: one card, turn passes automatically (even if the card is playable)
    g.deck.append(Card("R", "7"))
    before = len(g.hands[2])
    i = fake(2, CMD)
    await bot.draw_cmd.callback(i)
    assert len(g.hands[2]) == before + 1 and g.current == 3
    assert "Turn passes" in g.log
    assert new_msg.channel.send.await_count == 1 and new_msg.delete.await_count == 1
    print("draw auto-pass + repost OK")

    # button Draw on the public table: deferred, private follow-up, reposted
    before_msg = s.message
    g.deck.append(Card("B", "8"))
    i = fake(3, COMP)
    await next(c for c in s.view.children if c.label == "Draw").callback(i)
    i.response.defer.assert_awaited()
    kw = i.followup.send.call_args.kwargs
    assert kw["ephemeral"] and "file" not in kw and "Your hand" in kw["content"]
    assert g.current == 1
    before_msg.channel.send.assert_awaited()
    assert s.message is before_msg.new
    print("button draw OK")

    # /pocho hand: menus only on your turn
    i = fake(g.current, CMD)
    await bot.hand_cmd.callback(i)
    kw = i.response.send_message.call_args.kwargs
    assert isinstance(kw["view"], bot.HandView) and "file" not in kw and "Your hand" in kw["content"]
    other = [p for p in s.players if p != g.current][0]
    await bot.hand_cmd.callback(i := fake(other, CMD))
    assert "view" not in i.response.send_message.call_args.kwargs
    await bot.hand_cmd.callback(i := fake(55, CMD))
    assert "not in this game" in i.response.send_message.call_args.args[0]
    print("hand OK")

    # HandView select (edits the private message) and wild -> ColorView
    s = new_session(); g = s.game
    before_msg = s.message
    hv = bot.HandView(s, 1)
    i = fake(1, COMP)
    await hv.picked(i, "Wwild")
    cv = i.response.edit_message.call_args.kwargs["view"]
    assert isinstance(cv, bot.ColorView)
    i = fake(1, COMP)
    await cv.children[2].callback(i)  # Green
    kw = i.response.edit_message.call_args.kwargs
    assert kw["view"] is None and "attachments" not in kw
    assert g.color == "G" and g.current == 2
    before_msg.channel.send.assert_awaited()
    print("select + color OK")

    # win: final message has no buttons, old one removed, session closed
    s = new_session(); g = s.game
    g.hands[1] = [Card("R", "9")]
    old_msg = s.message
    await bot.play_cmd.callback(fake(1, CMD), "R9", None)
    assert g.winner == 1 and 99 not in bot.sessions
    assert isinstance(old_msg.channel.send.call_args.kwargs["view"], bot.RematchView)
    assert "content" not in old_msg.channel.send.call_args.kwargs      # no turn ping on the final table
    old_msg.delete.assert_awaited()
    assert isinstance(s.view, bot.RematchView)
    await bot.draw_cmd.callback(i := fake(2, CMD))
    assert "No game" in i.response.send_message.call_args.args[0]
    print("win/cleanup OK")

    # if posting a new message fails, fall back to editing the old one
    s = new_session(); g = s.game
    old_msg = s.message
    old_msg.channel.send = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(status=403, reason="x"), "nope")
    )
    await bot.play_cmd.callback(fake(1, CMD), "R9", None)
    old_msg.edit.assert_awaited()
    old_msg.delete.assert_not_awaited()
    assert s.message is old_msg
    print("fallback edit OK")

    # lobby Start: works, and recovers cleanly if the table can't be posted
    def lobby(players):
        ls = bot.Session(1, 98)
        ls.players = players
        ls.message = make_message()
        ls.view = bot.LobbyView(ls)
        bot.sessions[98] = ls
        return ls

    ls = lobby([1, 2])
    start = next(c for c in ls.view.children if c.label == "Start")
    i = fake(2, COMP)
    i.message = ls.message
    await start.callback(i)  # not the host
    assert "Only the host" in i.response.send_message.call_args.args[0] and ls.game is None
    i = fake(1, COMP)
    i.message = ls.message
    lobby_view = ls.view
    await start.callback(i)
    assert ls.game is not None and isinstance(ls.view, bot.TableView) and lobby_view.is_finished()
    i = fake(1, COMP)
    i.message = ls.message
    await start.callback(i)  # pressed again after starting
    assert "already started" in i.response.send_message.call_args.args[0]

    ls = lobby([1, 2])
    start = next(c for c in ls.view.children if c.label == "Start")
    i = fake(1, COMP)
    i.message = ls.message
    i.response.is_done = MagicMock(return_value=False)
    i.response.edit_message = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(status=403, reason="x"), "Missing Permissions")
    )
    lobby_view = ls.view
    await start.callback(i)
    assert ls.game is None and ls.view is lobby_view and not lobby_view.is_finished()
    assert "Attach Files" in i.response.send_message.call_args.args[0]
    assert 98 in bot.sessions
    print("lobby start + failure recovery OK")

    # biggest hand still builds
    s = new_session(); g = s.game
    g.hands[1] = sorted(set(build_deck()), key=lambda c: (c.color or "Z", c.kind))
    bot.HandView(s, 1)
    assert len(bot.hand_text(g, 1)) < 2000
    print("54-card hand OK")
    print("ALL BOT TESTS PASSED")


asyncio.run(main())
