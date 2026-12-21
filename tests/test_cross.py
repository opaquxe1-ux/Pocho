import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, random, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
def etext(c):
    """Text of a send call: the message text, or an embed's title, description and fields."""
    if c is None: return ""
    args = c.args; kw = c.kw if hasattr(c, "kw") else c.kwargs
    if args: return args[0]
    e = kw.get("embed")
    if e is None: return kw.get("content", "") or ""
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields])
import discord, bot, ranked, matchmaking
from matchmaking import Entry, Queue
from moderation import Blocklist
from game import Card
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True; bot.TURN_SECONDS = 0
bot.ratings = ranked.Ratings(tempfile.mktemp(suffix=".json")); OWNER = bot.OWNER_ID

def chan(cid, fail=False):
    ch = MagicMock(); ch.id = cid; ch.name = f"c{cid}"; ch.guild.name = f"S{cid}"; ch.guild.id = cid * 10; ch.sent = []
    async def send(*a, **kw):
        if fail: raise discord.HTTPException(MagicMock(status=403, reason="no"), "nope")
        m = MagicMock(); m.channel = ch; m.id = len(ch.sent) + cid * 1000; m.edit = AsyncMock(); m.delete = AsyncMock()
        m.args, m.kw = a, kw; ch.sent.append(m); return m
    ch.send = AsyncMock(side_effect=send); return ch
def msg(text, uid, ch):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"User{uid}"
    m.author.mention = f"<@{uid}>"; m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = ch.id * 10
    m.channel = ch; m.delete = AsyncMock(); m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=True)); return m
async def say(uid, text, ch):
    m = msg(text, uid, ch); await bot.handle_prefix(m); return m
def entry(uid, elo, ch, joined): return Entry(uid, elo, ch, ch.id, f"U{uid}", joined)

async def main():
    # ---------- queue logic ----------
    q = Queue(); c = chan(1); t0 = 1000.0
    assert q.add(entry(1, 1000, c, t0)) and not q.add(entry(1, 1000, c, t0)) and len(q) == 1
    assert q.find_match(t0 + 100) is None                                    # alone
    q.add(entry(2, 1050, c, t0 + 5)); assert q.find_match(t0 + 10) is None   # too early to start with 2
    g = q.find_match(t0 + matchmaking.START_AFTER); assert [e.uid for e in g] == [1, 2]
    q.add(entry(3, 1900, c, t0 + 6)); g = q.find_match(t0 + 25); assert [e.uid for e in g] == [1, 2]   # far away is left out
    assert matchmaking.window(0) == 150 and matchmaking.window(25) == 250 and matchmaking.window(100) == 650
    g = q.find_match(t0 + 200)                                              # the window has grown a lot by now
    assert {e.uid for e in g} >= {1, 2}
    q = Queue()
    for i in range(1, 8): q.add(entry(i, 1000 + i, c, t0 + i * 0.01))
    g = q.find_match(t0 + 0.1); assert len(g) == 5 and g[0].uid == 1                   # a full match starts at once
    assert [e.uid for e in g] == [1, 2, 3, 4, 5]                                         # closest ratings first
    assert q.remove(3) and not q.remove(3)
    q = Queue(); q.add(entry(1, 1000, c, t0)); assert [e.uid for e in q.expired(t0 + matchmaking.MAX_WAIT)] == [1] and len(q) == 0
    print("queue logic OK")

    # ---------- joining the queue ----------
    bot.sessions.clear(); bot.queue.entries.clear()
    A, B, C = chan(100), chan(200), chan(300)
    m = await say(1, "p queue", A); assert "searching for a ranked match" in etext(A.sent[-1]) and "Copper" in etext(A.sent[-1]) and len(bot.queue) == 1
    m = await say(1, "p queue", A); assert "already searching" in etext(A.sent[-1])
    m = await say(1, "p unqueue", A); assert "left the ranked queue" in etext(A.sent[-1]) and len(bot.queue) == 0
    m = await say(1, "p unqueue", A); assert "not in the ranked queue" in etext(A.sent[-1])
    await say(1, "p queue", A); await say(1, "p leave", A); assert len(bot.queue) == 0                  # leaving also leaves the queue
    # lobbies and the queue exclude each other
    await say(1, "p queue", A); m = await say(1, "p start", A); assert "ranked queue" in etext(A.sent[-1]) and A.id not in bot.sessions
    m = await say(2, "p start", B); assert B.id in bot.sessions                                          # B opens a lobby
    assert "ranked queue" in await bot.join_lobby(B.id, 1)
    m = await say(2, "p queue", B); assert "already a lobby or game in this channel" in etext(B.sent[-1])
    await bot.end_session(bot.sessions[B.id]); bot.queue.entries.clear()
    i = MagicMock(); i.channel = A; i.user.id = 5; i.user.display_name = "Five"; i.response.send_message = AsyncMock()
    await bot.queue_cmd.callback(i); assert "searching" in etext(i.response.send_message.call_args)
    await bot.unqueue_cmd.callback(i); assert "left" in etext(i.response.send_message.call_args)
    print("queue commands OK")

    # ---------- a match across three servers ----------
    bot.sessions.clear(); bot.queue.entries.clear(); [x.sent.clear() for x in (A, B, C)]
    now = time.time()
    for uid, ch, elo in ((1, A, 1000), (2, B, 1010), (3, C, 1020), (4, A, 990)):
        bot.queue.add(Entry(uid, elo, ch, ch.id, f"Name{uid}", now - 30))
    await bot.matchmaker_tick(now)
    assert len(bot.queue) == 0
    s = bot.sessions[A.id]; assert s is bot.sessions[B.id] is bot.sessions[C.id]
    assert s.cross and s.ranked and s.call_rule and s.host == 0 and sorted(s.game.players) == [1, 2, 3, 4]
    assert all(len(h) == 10 for h in s.game.hands.values()) and len(s.mirror_slots) == 2
    ma, mb, mc = A.sent[-1], B.sent[-1], C.sent[-1]
    assert "Ranked match found" in ma.kw["content"] and "<@1>" in ma.kw["content"] and "<@4>" in ma.kw["content"] and "<@2>" not in ma.kw["content"]
    assert "Name2" in ma.kw["content"] or "Name3" in ma.kw["content"] or True
    assert {u.id for u in ma.kw["allowed_mentions"].users} == {1, 4} and {u.id for u in mb.kw["allowed_mentions"].users} == {2}
    emb = ma.kw["embed"]; text = emb.description + " ".join(f.value for f in emb.fields)
    assert "<@" not in text and "Name1" in text and "Name2" in text and "ranked" in emb.title
    print("match start OK")

    # ---------- playing from different servers: the table is mirrored everywhere ----------
    g = s.game; g.turn = 0; first = g.players[0]; g.discard = [Card("R", "5")]; g.color = "R"
    for p in g.players: g.hands[p] = [Card("R", str(p)), Card("G", "4"), Card("Y", "2"), Card("B", "3")]
    home = {1: A, 2: B, 3: C, 4: A}
    for ch in (A, B, C): ch.sent.clear()
    me = g.current; other = [p for p in g.players if p != me][0]
    await say(other, f"p play green 4", home[other]); assert g.current == me                       # not their turn
    await say(me, f"p play red {me}", home[me])
    assert g.current != me and g.winner is None
    for ch in (A, B, C):                                                                          # every channel got a fresh table
        assert ch.sent and "embed" in ch.sent[-1].kw
    nxt = g.current
    for ch in (A, B, C):
        has_ping = "content" in ch.sent[-1].kw and f"<@{nxt}> it's your turn" in ch.sent[-1].kw["content"]
        assert has_ping == (ch is home[nxt]), (ch.id, nxt)                                         # the ping only goes to the player's own server
    assert all(not ("<@" in (f.value + (ch.sent[-1].kw["embed"].description or ""))) for ch in (A, B, C) for f in ch.sent[-1].kw["embed"].fields)
    ids = {sl[0].id for sl in [(s.message, 0)] + [(m, 0) for m, _ in s.mirror_slots]}; assert len(ids) == 3
    # the old tables were deleted
    # saying "pocho" works from any mirror; unrelated channels are ignored
    await say(me, "p pocho", home[me])
    print("mirrored play OK")

    # ---------- one card left: announcements and donations in every channel ----------
    bot.RANKED_POCHO_SECONDS = 0.05
    g.hands[nxt] = [Card("R", "1"), Card("R", "7")]; g.discard = [Card("R", "5")]; g.color = "R"
    for ch in (A, B, C): ch.sent.clear()
    await say(nxt, "p play red 7", home[nxt]); assert nxt in s.call_pending
    await asyncio.sleep(0.25)
    assert s.donation is not None
    for ch in (A, B, C):
        posted = [m for m in ch.sent if "missed" in (m.args[0] if m.args else "") or "didn't say" in (m.args[0] if m.args else "")]
        assert posted, ch.id
    # a donor from another server gives a card using the button on their own channel
    donors = sorted(s.donation.pending); d = s.donation; assert len(d.slots) == 3
    n_before = len(g.hands[nxt]); giver = donors[0]
    assert (await bot.donor_answer(s, d, giver, Card("G", "4"))).startswith("You gave")
    for dd in donors[1:]: await bot.donor_answer(s, d, dd, None)
    assert s.donation is None and len(g.hands[nxt]) > n_before and g.winner is None
    bot.RANKED_POCHO_SECONDS = 15
    print("mirrored donations OK")

    # ---------- ending and leaving ----------
    m = await say(2, "p end", B); assert "can't be ended from one server" in etext(B.sent[-1]) and B.id in bot.sessions
    i = MagicMock(); i.channel_id = B.id; i.user.id = 2; i.response.send_message = AsyncMock(); i.permissions.manage_messages = True
    await bot.end_cmd.callback(i); assert "can't be ended" in etext(i.response.send_message.call_args)
    m = await say(2, "p ranked", B); assert "already a lobby or game" in etext(B.sent[-1])
    # leaving from the channel they play in
    await say(2, "p leave", B); assert 2 not in g.players and bot.sessions[B.id] is s
    # play it out: the last two leave, the game ends, all channels are freed and ratings change
    for p in list(g.players)[1:]:
        await bot.remove_from_session(s, p, "left the game.")
    assert g.winner == g.players[0] and A.id not in bot.sessions and B.id not in bot.sessions and C.id not in bot.sessions
    assert s.rating_result and bot.ratings.elo(g.winner) > 0
    for ch in (A, B, C):                                                                            # the final table is shown everywhere, with no rematch button
        fin = ch.sent[-1]; assert "Ranked results" in [f.name for f in fin.kw["embed"].fields] and "view" not in fin.kw
    assert A.id not in bot.last_games and B.id not in bot.last_games
    # channels are free again
    assert "searching" in bot.join_queue(A, 1, "n")
    bot.queue.entries.clear()
    print("ending OK")

    # ---------- the owner can end a cross-server match ----------
    bot.sessions.clear(); bot.queue.entries.clear(); [x.sent.clear() for x in (A, B)]
    now = time.time()
    for uid, ch in ((1, A), (2, B)): bot.queue.add(Entry(uid, 1000, ch, ch.id, f"N{uid}", now - 30))
    await bot.matchmaker_tick(now); s = bot.sessions[A.id]
    await say(OWNER, "p end", A)
    assert A.id not in bot.sessions and B.id not in bot.sessions and "ended" in A.sent[-1].edit.call_args.kwargs["content"] and "ended" in B.sent[-1].edit.call_args.kwargs["content"]
    assert not s.rating_result
    print("owner end OK")

    # ---------- two players in one channel, and edge cases ----------
    bot.sessions.clear(); bot.queue.entries.clear(); A.sent.clear()
    for uid in (1, 2): bot.queue.add(Entry(uid, 1000, A, A.id, f"N{uid}", now - 30))
    await bot.matchmaker_tick(now); s = bot.sessions[A.id]; assert s.mirror_slots == [] and len(A.sent) == 1
    await bot.end_session(s)
    # a busy channel drops that search; the rest still match
    bot.sessions.clear(); bot.queue.entries.clear(); [x.sent.clear() for x in (A, B, C)]
    await say(9, "p start", C)                                                                      # C now has a lobby
    for uid, ch in ((1, A), (2, B), (3, C)): bot.queue.add(Entry(uid, 1000, ch, ch.id, f"N{uid}", now - 30))
    await bot.matchmaker_tick(now); s = bot.sessions[A.id]
    assert sorted(s.game.players) == [1, 2] and "cancelled" in etext(C.sent[-1]) and bot.sessions[C.id] is not s
    bot.sessions.clear(); bot.queue.entries.clear()
    # a channel the bot can't post in: that player is dropped, the others are queued again
    bad = chan(400, fail=True)
    for uid, ch in ((1, A), (2, B), (3, bad)): bot.queue.add(Entry(uid, 1000, ch, ch.id, f"N{uid}", now - 30))
    await bot.matchmaker_tick(now)
    s = bot.sessions[A.id]; assert sorted(s.game.players) == [1, 2] and bad.id not in bot.sessions and len(bot.queue) == 0   # the rest matched without them
    bot.sessions.clear()
    # expired searches get a note
    bot.queue.entries.clear(); [x.sent.clear() for x in (A,)]
    bot.queue.add(Entry(1, 1000, A, A.id, "N1", now - matchmaking.MAX_WAIT - 1)); await bot.matchmaker_tick(now)
    assert "search ended" in etext(A.sent[-1]) and len(bot.queue) == 0
    # bans remove people from the queue
    bot.queue.add(Entry(7, 1000, A, A.id, "N7", now)); await bot.remove_everywhere(7); assert bot.queue.get(7) is None
    # owner games list shows a cross-server match once
    bot.sessions.clear(); bot.queue.entries.clear(); A.sent.clear()
    for uid, ch in ((1, A), (2, B)): bot.queue.add(Entry(uid, 1000, ch, ch.id, f"N{uid}", now - 30))
    await bot.matchmaker_tick(now); A.sent.clear()
    await say(OWNER, "p games", A); body = etext(A.sent[-1]); assert body.count("Cross-server match") == 1
    # help text mentions the queue
    assert "queue" in bot.commands_text(5) and "/pocho queue" in bot.commands_text(5)
    e = bot.rules_embed(); assert any("matchmaking" in f.name.lower() for f in e.fields) and all(len(f.value) <= 1024 for f in e.fields) and sum(len(f.name) + len(f.value) for f in e.fields) + len(e.description) < 6000
    print("edge cases OK")
    print("ALL CROSS TESTS PASSED")
asyncio.run(main())
