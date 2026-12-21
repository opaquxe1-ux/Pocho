import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, random, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot
from moderation import Blocklist
from game import Card, Game
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True; bot.TURN_SECONDS = 0
OWNER = bot.OWNER_ID

def table():
    t = MagicMock(); t.id = 7; t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw): t.new = table(); t.new.channel.send = t.channel.send; return t.new
    t.channel.send = AsyncMock(side_effect=send); return t
def msg(text, uid, cid=99):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = 1; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def game(call_rule=True, players=(1, 2, 3)):
    bot.sessions.clear(); s = bot.Session(1, 99); s.guild_id = 1; s.players = list(players); s.call_rule = call_rule
    s.game = Game(list(players), random.Random(4)); s.start_players = list(players); s.message = table(); s.view = bot.TableView(s); bot.sessions[99] = s
    g = s.game; g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"
    g.hands[1] = [Card("R", "9"), Card("B", "3")]; g.hands[2] = [Card("R", "1"), Card("G", "4"), Card("Y", "2")]; g.hands[3] = [Card("R", "7"), Card("R", "8"), Card("G", "6")]
    return s
async def say(uid, text, cid=99):
    m = msg(text, uid, cid); await bot.handle_prefix(m); return m
def sent(s): return [c.args[0] if c.args else "" for c in s.message.channel.send.call_args_list]

async def main():
    c = bot.make_client(False)
    bot.POCHO_SECONDS = 60
    # ---- one card left starts the call; the game is not interrupted ----
    s = game(); g = s.game
    await say(1, "p play red 9")
    assert 1 in s.call_pending and len(g.hands[1]) == 1 and g.current == 2
    kw = s.message.channel.send.call_args.kwargs
    field = [f for f in kw["embed"].fields if f.name == "Say Pocho!"]; assert field and "<@1>" in field[0].value and "<t:" in field[0].value
    assert "Say Pocho" in kw["embed"].footer.text
    await say(2, "p play red 1"); assert g.current == 3                       # others keep playing
    await say(3, "p play red 7"); assert g.current == 1 and 1 in s.call_pending
    # someone else saying pocho, or saying it too early, does nothing
    for uid in (2, 3):
        m = msg("pocho", uid); await c.on_message(m); assert 1 in s.call_pending and not m.channel.send.await_count
    # the player says it with no prefix: done
    n = s.message.channel.send.await_count
    m = msg("Pocho!", 1); await c.on_message(m)
    assert 1 not in s.call_pending and "<@1> called **Pocho**!" in sent(s)[-1]
    s.message.edit.assert_awaited()
    s.call_pending.clear(); print("bare call OK")

    # ---- other ways to call ----
    for text in ["p pocho", "p  pocho", "P POCHO", "P pocho"]:
        s = game(); await say(1, "p play red 9"); assert 1 in s.call_pending
        await say(1, text); assert 1 not in s.call_pending and "called **Pocho**" in sent(s)[-1], text
    s = game(); await say(1, "p play red 9")
    m = msg(f"p as <@1> pocho", OWNER); await bot.handle_prefix(m); assert 1 not in s.call_pending
    m = await say(2, "p pocho"); assert "don't need to call" in m.channel.send.call_args.args[0]
    i = MagicMock(); i.channel_id = 99; i.user.id = 2; i.response.send_message = AsyncMock()
    await bot.pocho_cmd.callback(i); assert "don't need" in i.response.send_message.call_args.args[0]
    s = game(); await say(1, "p play red 9"); i.user.id = 1; await bot.pocho_cmd.callback(i); assert i.response.send_message.call_args.args[0] == "Called!" and 1 not in s.call_pending
    for text in ["pocho is fun", "p", "pochos", "i love pocho", "pocho pocho"]:
        s = game(); await say(1, "p play red 9"); m = msg(text, 1); await c.on_message(m); assert 1 in s.call_pending, text
        bot.cancel_calls(s)
    print("other call forms OK")

    # ---- forgetting costs 2 cards after the time is up ----
    bot.POCHO_SECONDS = 0.15
    s = game(); g = s.game
    await say(1, "p play red 9"); await say(2, "p play red 1"); assert g.current == 3
    before = len(g.hands[1]); s.message.edit.reset_mock()
    await asyncio.sleep(0.3)
    assert len(g.hands[1]) == before + 2 == 3 and 1 not in s.call_pending, (len(g.hands[1]), s.call_pending)
    assert "didn't say **Pocho** in time and draws 2 cards" in sent(s)[-1] and "<@1>" in sent(s)[-1]
    assert s.message.channel.send.call_args.kwargs["allowed_mentions"].users[0].id == 1
    s.message.edit.assert_awaited()
    assert g.current == 3 and g.winner is None                       # the game itself carried on
    # no second penalty
    await asyncio.sleep(0.3); assert len(g.hands[1]) == 3
    # saying it just in time prevents the penalty
    s = game(); g = s.game; await say(1, "p play red 9"); await asyncio.sleep(0.05); await c.on_message(msg("pocho", 1)); await asyncio.sleep(0.3)
    assert len(g.hands[1]) == 1
    print("penalty OK")

    # ---- cancelled when no longer at one card ----
    bot.POCHO_SECONDS = 0.15
    s = game(); g = s.game; await say(1, "p play red 9"); await say(2, "p draw"); await say(3, "p draw")   # back to player 1
    await say(1, "p draw"); assert 1 not in s.call_pending and len(g.hands[1]) == 2
    await asyncio.sleep(0.3); assert len(g.hands[1]) == 2                                  # no penalty
    # playing the last card wins; nothing is left running
    s = game(); g = s.game; g.hands[1] = [Card("R", "9")]; await say(1, "p play red 9")
    assert g.winner == 1 and not s.call_pending
    # leaving while due clears it
    s = game(); await say(1, "p play red 9"); assert 1 in s.call_pending; await say(1, "p leave"); assert 1 not in s.call_pending
    # ended game clears it
    s = game(); await say(1, "p play red 9"); await bot.end_session(s); assert not s.call_pending
    # penalised draws that remove the one-card state
    s = game(); g = s.game; await say(1, "p play red 9"); g.pending = 2; g.pending_kind = "+2"; g.turn = 0
    await say(1, "p draw"); assert 1 not in s.call_pending
    # two players due at the same time
    s = game(); g = s.game; g.hands[2] = [Card("R", "1"), Card("G", "4")]
    await say(1, "p play red 9"); await say(2, "p play red 1"); assert set(s.call_pending) == {1, 2}
    await c.on_message(msg("pocho", 2)); assert set(s.call_pending) == {1}
    await asyncio.sleep(0.3); assert len(g.hands[1]) == 3 and len(g.hands[2]) == 1
    print("cancellation OK")

    # ---- the rule can be switched off ----
    bot.POCHO_SECONDS = 60
    s = game(call_rule=False); await say(1, "p play red 9"); assert not s.call_pending
    assert not s.message.channel.send.call_args.kwargs["embed"].footer.text
    s = game(); bot.POCHO_SECONDS = 0; await say(1, "p play red 9"); assert not s.call_pending; bot.POCHO_SECONDS = 60
    print("rule off OK")

    # ---- toggle in the lobby ----
    bot.sessions.clear(); lob = bot.Session(1, 80); lob.players = [1, 2]; lob.message = table(); bot.sessions[80] = lob
    lob.view = bot.LobbyView(lob); lob.message.channel.send = AsyncMock()
    assert lob.call_rule and lob.view.call_toggle.label == "Pocho call: On" and "Pocho call:** on" in bot.lobby_embed(lob).description
    i = MagicMock(); i.user.id = 2; i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock()
    await lob.view.call_toggle.callback(i); assert "Only the host" in i.response.send_message.call_args.args[0] and lob.call_rule
    i.user.id = 1; await lob.view.call_toggle.callback(i)
    assert not lob.call_rule and lob.view.call_toggle.label == "Pocho call: Off" and "Pocho call:** off" in i.response.edit_message.call_args.kwargs["embed"].description
    # typed + slash toggles
    m = await say(2, "p call off", 80); assert "Only the host" in m.channel.send.call_args.args[0]
    m = await say(1, "p call", 80); assert "is off" in m.channel.send.call_args.args[0]
    m = await say(1, "p call on", 80); assert "now on" in m.channel.send.call_args.args[0] and lob.call_rule and lob.view.call_toggle.label.endswith("On")
    lob.message.edit.assert_awaited()
    m = await say(1, "p call maybe", 80); assert "Use" in m.channel.send.call_args.args[0]
    m = await say(OWNER, "p call off", 80); assert not lob.call_rule
    i = MagicMock(); i.channel_id = 80; i.user.id = 1; i.response.send_message = AsyncMock()
    await bot.call_cmd.callback(i, "on"); assert lob.call_rule and "now on" in i.response.send_message.call_args.args[0]
    m = msg("p call on", 1, cid=12345); await bot.handle_prefix(m); assert "no lobby" in m.channel.send.call_args.args[0]
    # not after the game starts
    s = game(); m = await say(1, "p call off"); assert "before the game starts" in m.channel.send.call_args.args[0] and s.call_rule
    # setting carries into the rematch lobby
    s = game(call_rule=False); g = s.game; g.hands[1] = [Card("R", "9")]; await say(1, "p play red 9")
    assert bot.last_call_rule[99] is False
    ch = MagicMock(); ch.id = 99; ch.name = "c"; ch.guild.name = "S"; ch.guild.id = 1; ch.send = AsyncMock(return_value=table())
    assert await bot.start_rematch(ch, 1) is None and bot.sessions[99].call_rule is False
    print("toggle OK")

    # ---- banned users can't use the bare word ----
    bot.POCHO_SECONDS = 60; s = game(); await say(1, "p play red 9"); bot.blocklist.ban(1, 600)
    m = msg("pocho", 1); await c.on_message(m); assert 1 in s.call_pending; bot.blocklist.unban(1); bot.cancel_calls(s)
    # ---- rules are an embed with the call rule explained ----
    m = await say(5, "p rules"); e = m.channel.send.call_args.kwargs["embed"]
    assert isinstance(e, discord.Embed) and e.title.endswith("How to play Pocho") and any(f.name.startswith("Last card call") for f in e.fields)
    assert all(len(f.value) <= 1024 for f in e.fields) and len(e.fields) >= 5
    call_field = [f for f in e.fields if f.name.startswith("Last card")][0].value; assert "60 seconds" in call_field and "2 cards" in call_field and "pocho" in call_field
    i = MagicMock(); i.response.send_message = AsyncMock(); await bot.rules_cmd.callback(i)
    assert isinstance(i.response.send_message.call_args.kwargs["embed"], discord.Embed) and "ephemeral" not in i.response.send_message.call_args.kwargs
    print("rules embed OK")
    print("ALL POCHO CALL TESTS PASSED")
asyncio.run(main())
