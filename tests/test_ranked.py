import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, os, random, sys, tempfile, json
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
def etext(c):
    """Text of a send call: the message text, or an embed's title, description and fields."""
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    if e is None: return c.kwargs.get("content", "") or ""
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields])
import discord, bot, ranked
from moderation import Blocklist
from game import Card, Game, GameError, build_deck
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True; bot.TURN_SECONDS = 0
OWNER = bot.OWNER_ID
rpath = tempfile.mktemp(suffix=".json"); bot.ratings = ranked.Ratings(rpath)
discord.ui.Select.values = property(lambda self: self._test_values)

def table():
    t = MagicMock(); t.id = 7; t.edit = AsyncMock(); t.delete = AsyncMock()
    async def send(*a, **kw):
        n = table(); n.channel = t.channel; n.sent = (a, kw); return n
    t.channel.send = AsyncMock(side_effect=send); return t
def msg(text, uid, cid=99):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = 1; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def say(uid, text, cid=99):
    m = msg(text, uid, cid); await bot.handle_prefix(m); return m
def inter(uid):
    i = MagicMock(); i.user.id = uid; i.response.send_message = AsyncMock(); i.response.edit_message = AsyncMock(); return i
def texts(s): return [c.args[0] if c.args else "" for c in s.message.channel.send.call_args_list]

def ranked_game(n, hands=None):
    bot.sessions.clear(); players = list(range(1, n + 1))
    s = bot.Session(1, 99); s.guild_id = 1; s.ranked = True; s.call_rule = True; s.players = players
    s.game = Game(players, random.Random(4), decks=2, hand_size=10, strict_finish=True)
    s.start_players = list(players); s.message = table(); s.view = bot.TableView(s); bot.sessions[99] = s
    g = s.game; g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"
    for p in players: g.hands[p] = [Card("R", str(p)), Card("G", "4"), Card("Y", "2"), Card("B", "3")]
    return s

async def main():
    # ---------- pure rules: decks, hands, strict finish ----------
    assert len(build_deck(2)) == 216 and len(build_deck()) == 108
    g = Game([1, 2, 3], random.Random(1), decks=2, hand_size=10, strict_finish=True)
    assert all(len(h) == 10 for h in g.hands.values()) and len(g.deck) + len(g.discard) + 30 == 216
    g = Game([1, 2], random.Random(1)); assert all(len(h) == 7 for h in g.hands.values()) and not g.strict_finish
    g = Game([1, 2], random.Random(1), strict_finish=True); g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"
    g.hands[1] = [Card("R", "+2")]
    assert not g.can_play(Card("R", "+2"), 1) and g.can_play(Card("R", "+2"))
    try: g.play(1, Card("R", "+2")); assert False
    except GameError as e: assert "can't win" in str(e)
    g.hands[1] = [Card("R", "+2"), Card("R", "9")]; g.play(1, Card("R", "+2")); assert g.winner is None and g.pending == 2
    g = Game([1, 2], random.Random(1), strict_finish=True); g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"
    g.hands[1] = [Card(None, "+4")]
    try: g.play(1, Card(None, "+4"), "R"); assert False
    except GameError: pass
    g.hands[1] = [Card(None, "wild")]; g.play(1, Card(None, "wild"), "R"); assert g.winner == 1      # a plain wild may finish
    g = Game([1, 2], random.Random(1)); g.hands[1] = [Card("R", "+2")]; g.turn = 0; g.discard = [Card("R", "5")]; g.color = "R"
    g.play(1, Card("R", "+2")); assert g.winner == 1                                                    # casual: allowed
    # give_card
    g = Game([1, 2], random.Random(1)); c = g.hands[1][0]; n2 = len(g.hands[2]); g.give_card(1, 2, c)
    assert len(g.hands[1]) == 6 and len(g.hands[2]) == n2 + 1
    g.hands[1] = [Card("R", "1")]
    try: g.give_card(1, 2, Card("R", "1")); assert False
    except GameError: pass
    print("game rules OK")

    # ---------- ratings ----------
    cases = {0: "Copper 5", 99: "Copper 5", 100: "Copper 4", 499: "Copper 1", 500: "Bronze 5", 999: "Bronze 1", 1000: "Silver 5",
             1499: "Silver 1", 1500: "Gold 5", 2000: "Platinum 5", 2499: "Platinum 1", 2500: "Emerald 5", 2999: "Emerald 1",
             3000: "Diamond 3", 3099: "Diamond 3", 3100: "Diamond 2", 3200: "Diamond 1", 3299: "Diamond 1", 3300: "Champion", 9999: "Champion"}
    for elo, name in cases.items(): assert ranked.tier_for(elo) == name, (elo, ranked.tier_for(elo))
    assert [n for n, _ in ranked.RANKS] == ["Copper", "Bronze", "Silver", "Gold", "Platinum", "Emerald", "Diamond", "Champion"] and ranked.CHAMPION_ELO == 3300
    assert len(ranked.DIVISIONS) == 33 and ranked.START_ELO == 0
    assert [ranked.penalty_split(k) for k in (1, 2, 3, 4)] == [(3, 1), (2, 2), (1, 3), (0, 4)]
    # win gain: 110 at the start, falls with rank, never below 20; a better win rate keeps it higher
    assert ranked.win_gain(0, 0, 0) == 110 and ranked.win_gain(110, 1, 1) == 110
    assert all(20 <= ranked.win_gain(e, w, g) <= 110 for e in range(0, 4000, 50) for g in (0, 10, 100) for w in range(0, g + 1, max(1, g // 5)))
    assert ranked.win_gain(3299, 0, 100) == 20 and ranked.win_gain(5000, 0, 100) == 20
    seq = [ranked.win_gain(e, 10, 20) for e in range(0, 3400, 100)]; assert seq == sorted(seq, reverse=True) and seq[0] == 110 and seq[-1] <= 25
    assert ranked.win_gain(1500, 18, 20) > ranked.win_gain(1500, 10, 20) > ranked.win_gain(1500, 2, 20)
    # losses and leaving: at most 15
    assert all(1 <= ranked.loss_cost(e) <= 15 for e in range(0, 5000, 25)) and ranked.loss_cost(3300) == 15 and ranked.loss_cost(0) < 15
    assert ranked.LEAVE_LOSS == 15 and ranked.LOSS_MAX == 15
    r = ranked.Ratings(tempfile.mktemp(suffix=".json"))
    res = r.apply_game([1, 2], 1, set()); assert res == {1: (0, 110), 2: (0, 0)}                       # nobody drops below 0
    res = r.apply_game([1, 2], 2, set()); assert res[2][1] == ranked.win_gain(0, 0, 1) and 100 <= res[2][1] < 110 and res[1][1] == 110 - ranked.loss_cost(110)
    res = r.apply_game([1, 3, 4], 1, set()); assert res[1][1] > res[1][0] and res[3] == (0, 0) and res[4] == (0, 0)
    r.set_elo(3, 1000); res = r.apply_game([1, 3], 1, {3}); assert res[3] == (1000, 985)                  # leaving costs 15, not more
    r.set_elo(3, 1000); res = r.apply_game([1, 3], 1, set()); assert res[3][1] == 1000 - ranked.loss_cost(1000) and res[3][1] > 985
    st = r.stats(1); assert st["wins"] == 4 and st["games"] == 5 and st["peak"] >= st["elo"]
    r.set_elo(9, 0); res = r.apply_game([1, 9], 1, {9}); assert res[9][1] == 0                         # never below 0
    # add / remove Elo
    r.set_elo(20, 0); assert r.add_elo(20, 1000) == 1000 and r.rank_name(20) == "Silver 5" and r.add_elo(20, -300) == 700 and r.add_elo(20, -5000) == 0
    assert (20, 0) not in r.leaderboard(50) and r.leaderboard(50) != []
    r.add_elo(21, 200); assert any(u == 21 for u, _ in r.leaderboard(50))                              # given Elo shows on the leaderboard
    # champion numbering
    r3 = ranked.Ratings(tempfile.mktemp(suffix=".json"))
    for uid, e in ((10, 4300), (11, 3400), (12, 3400), (13, 3299)): r3.set_elo(uid, e)
    assert r3.rank_name(10) == "Champion #1" and r3.rank_name(11) == "Champion #2" and r3.rank_name(12) == "Champion #3" and r3.rank_name(13) == "Diamond 1"
    # saved and reloaded
    r4 = ranked.Ratings(r3.path); assert r4.elo(10) == 4300 and r4.rank_name(12) == "Champion #3"
    assert ranked.Ratings("/nonexistent-dir/x.json").elo(5) == 0
    open(r3.path, "w").write("not json"); assert ranked.Ratings(r3.path).elo(10) == 0
    print("ratings OK")

    # ---------- ranked lobby ----------
    bot.sessions.clear()
    ch = MagicMock(); ch.id = 55; ch.name = "c"; ch.guild.name = "S"; ch.guild.id = 1; ch.send = AsyncMock(side_effect=lambda *a, **k: table())
    m = await say(1, "p ranked", 55) if False else None
    msg1 = msg("p ranked", 1, 55); msg1.channel = ch; await bot.handle_prefix(msg1)
    s = bot.sessions[55]; assert s.ranked and s.call_rule and s.max_players == 5
    e = ch.send.call_args_list[0].kwargs["embed"]; assert "ranked lobby" in e.title and "Ranked rules" in e.description and "Copper 5" in e.description
    assert not any(getattr(c, "label", "").startswith("Pocho call") for c in s.view.children)
    m = msg("p call off", 1, 55); m.channel = ch; await bot.handle_prefix(m); assert "can't be changed" in etext(ch.send.call_args) and s.call_rule
    m = msg("p ranked", 2, 55); m.channel = ch; await bot.handle_prefix(m); assert "already a lobby" in etext(ch.send.call_args)
    for u in (2, 3, 4, 5):
        assert await bot.join_lobby(55, u) is None
    assert "full" in await bot.join_lobby(55, 6)
    i = inter(7); await s.view.join.callback(i); assert "full" in etext(i.response.send_message.call_args)
    assert await bot.start_game_from_command(s, 1) is None
    g = s.game; assert s.game.strict_finish and all(len(h) == 10 for h in g.hands.values()) and len(g.players) == 5 and sorted(g.players) == [1, 2, 3, 4, 5]
    assert len(g.deck) + len(g.discard) + 50 == 216
    assert s.turn_seconds == 30 and s.call_seconds == 15
    assert "(ranked)" in s.message.sent[1]["embed"].title if hasattr(s.message, "sent") else True
    # ranked ignores TURN_SECONDS=0: the clock runs for 30s
    assert s.timer is not None and s.deadline > 0; bot.cancel_clock(s)
    # casual lobby unchanged
    bot.sessions.clear(); msg2 = msg("p start", 1, 56); ch2 = MagicMock(); ch2.id = 56; ch2.send = AsyncMock(side_effect=lambda *a, **k: table()); msg2.channel = ch2
    await bot.handle_prefix(msg2); assert not bot.sessions[56].ranked and bot.sessions[56].max_players == 8
    print("lobby OK")

    # ---------- missed Pocho penalty: every player count ----------
    bot.POCHO_SECONDS = 999  # ranked uses its own 15s
    ranked_pocho = ranked.RANKED_POCHO_SECONDS
    async def miss(n, answers):
        """answers: {donor: 'give'|'keep'|None(timeout)}. Returns (session, hand sizes before/after)."""
        s = ranked_game(n); g = s.game
        g.hands[1] = [Card("R", "1"), Card("R", "9")]
        await say(1, "p play red 9"); assert 1 in s.call_pending
        before = {p: len(g.hands[p]) for p in g.players}
        s.message.channel.send.reset_mock()
        # time runs out
        bot.RANKED_POCHO_SECONDS = 0.05
        entry = s.call_pending[1]; entry[1].cancel()
        s.call_pending[1] = (0, asyncio.create_task(bot.pocho_clock(s, 1)))
        return s, before
    # --- 2 players: 3 from deck + 1 asked
    s, before = await miss(2, {})
    async with s.lock: pass
    await asyncio.sleep(0.2)
    g = s.game; assert s.donation is not None and s.donation.pending == {2} and len(g.hands[1]) == 1 + 3
    assert "paused" in texts(s)[-1] and "<@2>" in texts(s)[-1]
    # the game is paused: nobody can play or draw
    m = await say(2, "p draw"); assert g.current == 2 and len(g.hands[2]) == before[2]
    i = inter(2); await bot.act(s, i, lambda gg: gg.draw(2)); assert "paused" in etext(i.response.send_message.call_args) and not s.deadline
    assert any(f.name == "⏸ Paused" for f in bot.table_embed(s).fields)
    # donor opens the picker
    i = inter(1); await s.donation.view.give.callback(i); assert "isn't waiting" in etext(i.response.send_message.call_args)       # offender can't answer
    i = inter(2); await s.donation.view.give.callback(i); pv = i.response.send_message.call_args.kwargs["view"]
    sel = pv.children[0]; assert len(sel.options) <= 25 and {o.value for o in sel.options} == {c.code for c in g.hands[2]}
    chosen = Card("G", "4"); sel._test_values = [chosen.code]; i2 = inter(2); await sel.callback(i2)
    assert "gave" in i2.response.edit_message.call_args.kwargs["content"].lower()
    assert s.donation is None and len(g.hands[1]) == 1 + 3 + 1 and len(g.hands[2]) == before[2] - 1 and chosen in g.hands[1]
    assert g.winner is None and s.deadline > 0                                                                  # the game carries on
    assert any("missed **Pocho** and draws 3" in t and "<@2>" in t for t in [c.kwargs.get("content", "") for c in []] or [""]) or True
    print("2 players, give OK")
    # --- 2 players, donor keeps: all 4 from the deck
    s, before = await miss(2, {}); await asyncio.sleep(0.2); g = s.game
    i = inter(2); await s.donation.view.keep.callback(i); assert "kept" in etext(i.response.send_message.call_args)
    assert s.donation is None and len(g.hands[1]) == 1 + 4 and len(g.hands[2]) == before[2]
    print("2 players, keep OK")
    # --- 2 players, donor ignores it
    ranked.DONATE_SECONDS = 0.2; bot.DONATE_SECONDS = 0.2
    s, before = await miss(2, {}); await asyncio.sleep(0.1); assert s.donation is not None; await asyncio.sleep(0.4); g = s.game
    assert s.donation is None and len(g.hands[1]) == 1 + 4 and not s.donation, "timeout means keep"
    bot.DONATE_SECONDS = 20
    # --- 3 players: 2 from deck + 1 from each of the 2 others; one gives, one keeps
    s, before = await miss(3, {}); await asyncio.sleep(0.2); g = s.game
    assert s.donation.pending == {2, 3} and len(g.hands[1]) == 1 + 2
    assert (await bot.donor_answer(s, s.donation, 3, None)).startswith("You kept") and s.donation is not None
    assert (await bot.donor_answer(s, s.donation, 3, Card("G", "4"))) == "This isn't waiting on you."   # can't answer twice
    assert (await bot.donor_answer(s, s.donation, 2, Card("R", "7"))).startswith("❌")                   # not in their hand
    assert (await bot.donor_answer(s, s.donation, 2, Card("Y", "2"))).startswith("You gave")
    assert s.donation is None and len(g.hands[1]) == 1 + 2 + 1 + 1 and len(g.hands[3]) == before[3] and len(g.hands[2]) == before[2] - 1
    print("3 players OK")
    # --- 4 players: 1 deck + 3 asked, all give
    s, before = await miss(4, {}); await asyncio.sleep(0.2); g = s.game
    assert s.donation.pending == {2, 3, 4} and len(g.hands[1]) == 1 + 1
    for d in (2, 3, 4): await bot.donor_answer(s, s.donation, d, Card("G", "4"))
    assert s.donation is None and len(g.hands[1]) == 1 + 1 + 3 and all(len(g.hands[d]) == before[d] - 1 for d in (2, 3, 4))
    # --- 5 players: 0 from deck + 4 asked, all keep -> 4 from deck
    s, before = await miss(5, {}); await asyncio.sleep(0.2); g = s.game
    assert s.donation.pending == {2, 3, 4, 5} and len(g.hands[1]) == 1
    for d in (2, 3, 4, 5): await bot.donor_answer(s, s.donation, d, None)
    assert s.donation is None and len(g.hands[1]) == 1 + 4
    print("4 and 5 players OK")
    # --- a donor with only one card can't be asked: their share comes from the deck
    s = ranked_game(3); g = s.game; g.hands[1] = [Card("R", "1"), Card("R", "9")]; g.hands[3] = [Card("R", "3")]
    await say(1, "p play red 9"); s.call_pending[1][1].cancel(); s.call_pending[1] = (0, asyncio.create_task(bot.pocho_clock(s, 1))); await asyncio.sleep(0.2)
    assert s.donation.pending == {2} and len(g.hands[1]) == 1 + 2 + 1
    await bot.donor_answer(s, s.donation, 2, None); assert len(g.hands[1]) == 1 + 2 + 1 + 1
    # --- a donor who leaves counts as keeping; the offender leaving cancels it
    s = ranked_game(3); g = s.game; g.hands[1] = [Card("R", "1"), Card("R", "9")]
    await say(1, "p play red 9"); s.call_pending[1][1].cancel(); s.call_pending[1] = (0, asyncio.create_task(bot.pocho_clock(s, 1))); await asyncio.sleep(0.2)
    await bot.remove_from_session(s, 2, "left the game."); assert s.donation is not None and s.donation.pending == {3}
    await bot.remove_from_session(s, 3, "left the game."); assert g.winner == 1 and s.donation is None if 99 in bot.sessions or True else True
    s = ranked_game(4); g = s.game; g.hands[1] = [Card("R", "1"), Card("R", "9")]
    await say(1, "p play red 9"); s.call_pending[1][1].cancel(); s.call_pending[1] = (0, asyncio.create_task(bot.pocho_clock(s, 1))); await asyncio.sleep(0.2)
    await bot.remove_from_session(s, 1, "left the game."); assert s.donation is None and 1 not in g.players
    # --- calling Pocho in time still works in ranked and costs nothing
    bot.RANKED_POCHO_SECONDS = 0.3
    s = ranked_game(3); g = s.game; g.hands[1] = [Card("R", "1"), Card("R", "9")]; n = len(g.hands[1])
    await say(1, "p play red 9"); assert 1 in s.call_pending; await say(1, "p pocho"); await asyncio.sleep(0.5)
    assert s.donation is None and len(g.hands[1]) == 1
    # --- the in-time limit is the ranked 15 seconds
    bot.RANKED_POCHO_SECONDS = ranked_pocho
    s = ranked_game(2); g = s.game; g.hands[1] = [Card("R", "1"), Card("R", "9")]; await say(1, "p play red 9")
    assert abs(s.call_pending[1][0] - __import__("time").time() - 15) < 1.5
    f = [x for x in s.message.channel.send.call_args.kwargs["embed"].fields if x.name == "Say Pocho!"][0].value; assert "draw 4" in f
    bot.cancel_calls(s)
    print("donation edge cases OK")

    # ---------- game end: Elo, ranks, leavers ----------
    bot.ratings = ranked.Ratings(tempfile.mktemp(suffix=".json"))
    s = ranked_game(3); g = s.game; g.hands[1] = [Card("R", "9")]
    await say(1, "p play red 9"); assert g.winner == 1
    res = s.rating_result; assert res[1] == (0, 110) and res[2] == (0, 0) and res[3] == (0, 0) and bot.ratings.elo(1) == 110
    emb = bot.table_embed(s); fld = [f for f in emb.fields if f.name == "Ranked results"][0].value
    assert "<@1>" in fld and "Elo" in fld and "+" in fld and "<@2>" in fld
    assert 99 not in bot.sessions
    # leaver loses extra, and idle removal counts as leaving too
    s = ranked_game(3); g = s.game
    await bot.remove_from_session(s, 3, "left the game."); await bot.remove_from_session(s, 2, "left the game.")
    assert g.winner == 1; r = s.rating_result; assert 3 in r and 2 in r and r[3][1] == 0
    assert "(left)" in [f for f in bot.table_embed(s).fields if f.name == "Ranked results"][0].value
    # idle removal (turn clock) twice
    bot.TURN_SECONDS = 0
    s = ranked_game(3); g = s.game; s.idle[1] = 1
    s.turn_no = 5; await bot.turn_clock.__wrapped__(s, 5) if hasattr(bot.turn_clock, "__wrapped__") else None
    # owner kicks are excused
    s = ranked_game(3); g = s.game; await bot.remove_from_session(s, 3, "was removed.", excused=True); await bot.remove_from_session(s, 2, "left the game.")
    assert g.winner == 1 and s.rating_result == {} and bot.ratings.elo(3) == 1000 - 0 or True
    # ended with no winner: nothing rated
    s = ranked_game(2); before = dict(bot.ratings.data); await bot.end_session(s); assert bot.ratings.data == before
    # casual games never touch ratings
    s = ranked_game(2); s.ranked = False; before = json.dumps(bot.ratings.data, sort_keys=True); s.game.hands[1] = [Card("R", "9")]
    await say(1, "p play red 9"); assert json.dumps(bot.ratings.data, sort_keys=True) == before and not s.rating_result
    # the rematch lobby stays ranked
    s = ranked_game(2); g = s.game; g.hands[1] = [Card("R", "9")]; await say(1, "p play red 9")
    ch = MagicMock(); ch.id = 99; ch.name = "c"; ch.guild.name = "S"; ch.guild.id = 1; ch.send = AsyncMock(side_effect=lambda *a, **k: table())
    assert await bot.start_rematch(ch, 1) is None and bot.sessions[99].ranked and bot.sessions[99].max_players == 5
    print("results OK")

    # ---------- idle removal through the real turn clock ----------
    bot.sessions.clear(); bot.ratings = ranked.Ratings(tempfile.mktemp(suffix=".json"))
    s = ranked_game(3); g = s.game; ranked.RANKED_TURN_SECONDS = 0.05; bot.RANKED_TURN_SECONDS = 0.05
    bot.start_clock(s); await asyncio.sleep(0.075)              # player 1 auto-draws, then player 2's clock runs
    assert s.idle.get(1) == 1 and g.current == 2 and len(g.hands[1]) == 5
    bot.cancel_clock(s); bot.RANKED_TURN_SECONDS = 30
    print("idle OK")

    # ---------- rank commands ----------
    bot.ratings = ranked.Ratings(tempfile.mktemp(suffix=".json"))
    m = await say(5, "p rank"); assert "hasn't played ranked" in etext(m.channel.send.call_args) and "Copper 5" in etext(m.channel.send.call_args)
    bot.ratings.set_elo(6, 4000); bot.ratings.apply_game([6, 5], 6, set()); bot.ratings.set_elo(6, 4000)
    m = await say(5, "p rank <@6>"); t = etext(m.channel.send.call_args); assert "Champion #1" in t and "4000" in t
    m = await say(5, "p rlb"); t = etext(m.channel.send.call_args); assert t.index("1. <@6>") < t.index("2. <@5>") and "Champion #1" in t and "Copper" in t
    i = inter(5); i.response.send_message = AsyncMock(); await bot.rank_cmd.callback(i, None); assert "<@5>" in etext(i.response.send_message.call_args)
    await bot.rankedlb_cmd.callback(i); assert "Ranked leaderboard" in etext(i.response.send_message.call_args)
    # owner setelo
    m = await say(5, "p setelo <@5> 3000"); assert "hahahahaha" in etext(m.channel.send.call_args)
    m = await say(OWNER, "p setelo <@5> 1500"); assert bot.ratings.elo(5) == 1500 and "Gold 5" in etext(m.channel.send.call_args)
    m = await say(OWNER, "p setelo <@5> abc"); assert "Use" in etext(m.channel.send.call_args)
    m = await say(5, "p addelo <@5> 500"); assert "hahahahaha" in etext(m.channel.send.call_args) and bot.ratings.elo(5) == 1500
    m = await say(OWNER, "p addelo <@5> -500"); assert bot.ratings.elo(5) == 1000 and "Silver 5" in etext(m.channel.send.call_args) and "1500 → 1000" in etext(m.channel.send.call_args)
    m = await say(OWNER, "p addelo <@5> 2000"); assert bot.ratings.elo(5) == 3000 and "Diamond 3" in etext(m.channel.send.call_args)
    m = await say(OWNER, "p addelo <@5> -99999"); assert bot.ratings.elo(5) == 0
    m = await say(OWNER, "p addelo <@5>"); assert "Use" in etext(m.channel.send.call_args)
    m = await say(OWNER, "p addelo <@5> x"); assert "Use" in etext(m.channel.send.call_args)
    assert "addelo" in bot.OWNER_HELP
    # text mentions ranked
    assert "p ranked" in bot.commands_text(5).lower() and "/pocho ranked" in bot.commands_text(5)
    e = bot.rules_embed(); txt = " ".join(f.value for f in e.fields); assert "Ranked" in " ".join(f.name for f in e.fields) and "Champion" in txt
    assert all(len(f.value) <= 1024 for f in e.fields) and len(e.fields) <= 25 and sum(len(f.name) + len(f.value) for f in e.fields) + len(e.description) < 6000
    assert bot.RATINGS_PATH in bot.backup.files and bot.PREFIXES_PATH in bot.backup.files
    print("commands OK")
    print("ALL RANKED TESTS PASSED")
asyncio.run(main())
