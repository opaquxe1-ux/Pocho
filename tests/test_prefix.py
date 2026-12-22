import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio
import random
import sys
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, _ROOT)
import discord
import bot
from game import Card, Game, GameError, parse_card

# ---- parser ----
ok = {
    "red 5": (Card("R", "5"), None), "R5": (Card("R", "5"), None), "5 red": (Card("R", "5"), None),
    "blue skip": (Card("B", "skip"), None), "bskip": (Card("B", "skip"), None),
    "yellow reverse": (Card("Y", "rev"), None), "g rev": (Card("G", "rev"), None),
    "red +2": (Card("R", "+2"), None), "r draw2": (Card("R", "+2"), None),
    "wild green": (Card(None, "wild"), "G"), "green wild": (Card(None, "wild"), "G"),
    "+4 y": (Card(None, "+4"), "Y"), "wild4 blue": (Card(None, "+4"), "B"),
    "wild": (Card(None, "wild"), None), "0 g": (Card("G", "0"), None),
}
for text, want in ok.items():
    assert parse_card(text) == want, (text, parse_card(text))
for bad in ["", "red", "5", "banana 5", "red red 5", "skip skip", "purple 3", "red 10"]:
    try:
        parse_card(bad)
        raise SystemExit(f"should have failed: {bad!r}")
    except GameError as e:
        assert "play" in str(e) and ".play" in str(e)
print("parser OK")

# ---- handler ----
def msg(text, uid=1, cid=99):
    m = MagicMock()
    m.content = text
    m.author.id = uid
    m.author.bot = False
    m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock()
    m.guild = object()
    m.channel.id = cid
    m.channel.send = AsyncMock()
    m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False))
    return m


def make_table_message():
    t = MagicMock()
    t.edit = AsyncMock()
    t.delete = AsyncMock()

    async def send(**kw):
        t.new = make_table_message()
        return t.new

    t.channel.send = AsyncMock(side_effect=send)
    return t


def new_session():
    s = bot.Session(1, 99)
    s.players = [1, 2, 3]
    s.game = Game(s.players, random.Random(5))
    s.message = make_table_message()
    s.view = bot.TableView(s)
    bot.sessions[99] = s
    g = s.game
    g.discard = [Card("R", "5")]
    g.color = "R"
    g.hands[1] = [Card("R", "9"), Card("B", "3"), Card(None, "wild"), Card("R", "+2"), Card("G", "skip")]
    g.hands[2] = [Card("R", "1"), Card("G", "4")]
    g.hands[3] = [Card("Y", "1"), Card("G", "2")]
    return s


def last_text(m):
    return m.channel.send.call_args.args[0] if m.channel.send.call_args else ""


async def main():
    # not a command -> ignored and untouched
    for text in ["hello", "p", "p banana", "pizza time", "play red 5", "p  ", "pp draw"]:
        m = msg(text)
        assert await bot.handle_prefix(m) is False
        m.delete.assert_not_awaited()
    assert await bot.handle_prefix(msg("P DRAW")) is True  # case-insensitive

    # no game yet
    bot.sessions.clear()
    m = msg("p draw")
    await bot.handle_prefix(m)
    assert "No game is running" in last_text(m) and "delete_after" not in m.channel.send.call_args.kwargs
    m.delete.assert_not_awaited()

    # p start opens a lobby (and refuses a second one)
    m = msg("p start", uid=1, cid=97)
    m.channel.send = AsyncMock(return_value=MagicMock())
    await bot.handle_prefix(m)
    assert 97 in bot.sessions and bot.sessions[97].host == 1
    m2 = msg("p start", uid=2, cid=97)
    await bot.handle_prefix(m2)
    assert "already a lobby" in last_text(m2)
    # p end: stranger refused, host allowed
    stranger = msg("p end", uid=5, cid=97)
    await bot.handle_prefix(stranger)
    assert "Only the host" in last_text(stranger) and 97 in bot.sessions
    host = msg("p end", uid=1, cid=97)
    bot.sessions[97].message = make_table_message()
    await bot.handle_prefix(host)
    assert 97 not in bot.sessions
    print("start/end OK")

    # p play: errors are posted briefly in the channel, good plays repost the table
    s = new_session(); g = s.game
    for text, expect in [
        ("p play", "Which card"),
        ("p play red", "Which card"),
        ("p play 5", "Which color"),
        ("p play wild", "need a color"),
        ("p play banana", "don't understand"),
    ]:
        m = msg(text)
        await bot.handle_prefix(m)
        assert expect in last_text(m), (text, last_text(m))
    m = msg("p play blue 3", uid=1)
    await bot.handle_prefix(m)
    assert "can't play" in last_text(m)
    m = msg("p play red 1", uid=1)
    await bot.handle_prefix(m)
    assert "don't have" in last_text(m)
    m = msg("p play red 9", uid=2)
    await bot.handle_prefix(m)
    assert "not your turn" in last_text(m)
    old = s.message
    m = msg("p play red 9", uid=1)
    await bot.handle_prefix(m)
    assert g.top == Card("R", "9") and g.current == 2
    m.channel.send.assert_not_awaited()          # no clutter after a good move
    old.channel.send.assert_awaited()            # table reposted
    old.delete.assert_awaited()
    print("play OK")

    # wild via text, draw via text
    s.game.turn = 0
    old = s.message
    m = msg("p play wild green", uid=1)
    await bot.handle_prefix(m)
    assert g.color == "G" and g.current == 2
    g.deck.append(Card("B", "8"))
    n = len(g.hands[2])
    await bot.handle_prefix(msg("p draw", uid=2))
    assert len(g.hands[2]) == n + 1 and g.current == 3
    print("wild + draw OK")

    # p hand goes to DMs; DMs closed -> friendly error
    m = msg("p hand", uid=3)
    await bot.handle_prefix(m)
    m.author.send.assert_awaited()
    assert "Your hand" in m.author.send.call_args.args[0] and not m.author.send.call_args.kwargs
    assert "DMs" in last_text(m)
    m = msg("p hand", uid=3)
    m.author.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403, reason="x"), "closed"))
    await bot.handle_prefix(m)
    assert "couldn't DM" in last_text(m)
    m = msg("p hand", uid=44)
    await bot.handle_prefix(m)
    assert "not in this game" in last_text(m)
    print("hand OK")

    # rules text mentions prefix only when enabled
    bot.prefix_enabled = False
    assert "Typed commands" not in (lambda e: e.description + " ".join(f.name + f.value for f in e.fields))(bot.rules_embed())
    bot.prefix_enabled = True
    assert "P play red 5" in (lambda e: e.description + " ".join(f.name + f.value for f in e.fields))(bot.rules_embed())

    # either client can be built (fallback path builds a second one)
    c1 = bot.make_client(True)
    c2 = bot.make_client(False)
    assert c1.intents.message_content and not c2.intents.message_content
    assert c1.tree.get_command("pocho") is not None and c2.tree.get_command("pocho") is not None
    print("clients OK")
    print("ALL PREFIX TESTS PASSED")


asyncio.run(main())
