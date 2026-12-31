import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, collections, random, sys, tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord
import bot, mafia as m
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
fails = 0
def check(c, msg):
    global fails
    if not c: fails += 1; print("FAIL", msg)
def refused(fn, *a):
    try: fn(*a)
    except m.MafiaError: return True
    return False

# ---------------- rules
for n in range(5, 16):
    r = m.role_list(n); c = collections.Counter(r)
    check(len(r) == n and c["mafia"] == (1 if n < 7 else 2 if n < 10 else 3 if n < 13 else 4), f"mafia count {n}")
    check(c["doctor"] == 1 + (n >= 13) and c["detective"] == 1 and c["jester"] == (n >= 10) and c["vigilante"] == (n >= 13), f"specials {n}")
check(refused(m.role_list, 4) and refused(m.role_list, 16), "size limits")

def table(roles):
    g = m.MafiaGame(list(range(1, len(roles) + 1)), random.Random(1)); g.roles = dict(enumerate(roles, 1)); return g
MIX = ["mafia", "mafia", "doctor", "detective", "vigilante", "jester", "villager", "villager", "villager"]   # 1..9
g = table(MIX)
check(refused(g.pick, 1, 1) and 2 in g.targets(1) and refused(g.pick, 7, 1) and refused(g.pick, 5, 5), "mafia can hit teammates but not themselves, villagers can't act, no self-shot")
g.rng = SimpleNamespace(random=lambda: 0.99, choice=lambda x: x[0], shuffle=lambda x: None); g.pick(1, 7); g.pick(2, 7); g.pick(3, 7); check(g.pick(4, 1) is True and refused(g.pick, 4, 2), "detective learns once")
check(not g.night_done(), "waits for the vigilante"); g.pick(5, m.SKIP); check(g.night_done(), "all acted")
res = g.end_night(); check(res["dead"] == [] and res["saved"] and g.bullet and g.phase == "day", "doctor saves, bullet kept")
check(refused(g.vote, 1, 7), "no voting by day")
g.start_vote(); check(refused(g.vote, 1, 1) and refused(g.vote, 99, 1), "no self vote or strangers")
g.vote(1, 7); g.vote(2, 8); check(g.end_vote() is None, "tie: nobody")
check(g.heal_risk(3, 7) == 0.25, "healing again is risky")
g.pick(1, 8); g.pick(2, 8); g.pick(5, 9); g.pick(3, 3); g.pick(4, 6); check(g.checks[-1] == (6, False), "jester checks as not mafia")
res = g.end_night(); check(sorted(res["dead"]) == [8, 9] and not g.bullet and not g.can_act(5), "two deaths, bullet used")
g.start_vote(); check(refused(g.vote, 8, 1) and refused(g.vote, 1, 8), "dead can't vote or be voted")
for u in (1, 2, 3): g.vote(u, m.SKIP)
g.vote(4, 1); g.vote(5, 1); check(g.end_vote() is None, "skip wins")
g.end_night(); g.start_vote()
for u in (1, 2, 3): g.vote(u, 6)
check(g.end_vote() == 6 and g.winner() == "jester" and g.winners("jester") == [6], "jester voted out wins alone")
# --- doctors
class Dice(random.Random):
    roll = 0.99
    def random(self): return self.roll
def ward(roles):
    g = table(roles); g.rng = Dice(1); return g
def night(g, *moves):
    for mv in moves: g.pick(*mv)
    r = g.end_night(); g.start_vote(); g.end_vote(); return r
W = ["mafia", "doctor", "doctor", "detective"] + ["villager"] * 6     # 1..10
g = ward(W); risks = []
for _ in range(5): risks.append(g.heal_risk(2, 5)); check(night(g, (2, 5))["dead"] == [], "lucky heals")
check(risks == [0, .25, .5, .75, .75] and g.heal_risk(3, 5) == 0 and g.heal_risk(2, 6) == 0, f"risk grows per doctor and person {risks}")
night(g, (2, 6)); check(g.heal_risk(2, 5) == 0, "someone else resets it");
g = ward(W); night(g, (2, 5)); g.rng.roll = 0.0; r = night(g, (2, 5), (1, 5)); check(r["dead"] == [5] and r["accidents"] == [(2, 5)] and g.cause[5] == "overdose" and not g.overdosed, "accidental overdose isn't on purpose")
g = ward(W); check(g.heal_risk(2, 2) == 0.05 and g.heal_risk(2, 3) == 0, "healing yourself has a 5% risk"); check(refused(g.pick, 2, 2, "overdose") and not refused(g.pick, 2, 2), "can heal yourself, not overdose yourself")
r = night(g, (2, 5, "overdose")); check(r["dead"] == [5] and g.overdosed == {2: [5]} and g.cause[5] == "overdose", "lethal overdose")
check(g.revive_chance(2, 5) == m.REVIVE_CHANCE_GUILTY and g.revive_chance(3, 5) == 1, "guilty doctor is bad at it, the clean one isn't")
check(refused(g.pick, 3, 6, "revive") and 6 in g.targets(3, "revive") and 3 not in g.targets(3, "revive"), "living people are listed, and refused")
r = night(g, (2, 5, "revive")); check(r["failed"] == [(2, 5)] and 5 not in g.alive and g.targets(2, "revive") == [] and refused(g.pick, 2, 5, "revive"), "a failed try uses up the one revive")
r = night(g, (3, 5, "revive"), (1, 6)); check(r["revived"] == [5] and 5 in g.alive and r["dead"] == [6] and g.overdosed == {2: [5]}, "the other doctor manages; guilt stays")
check(g.targets(3, "revive") == [] and refused(g.pick, 3, 6, "revive"), "one revive per doctor per game")
g2 = ward(W); night(g2, (2, 5, "overdose"), (1, 6)); check(g2.revive_chance(2, 6) == 1 and night(g2, (2, 6, "revive"))["revived"] == [6], "guilty doctor still revives knife victims")
r = night(g, (2, 7, "overdose"), (3, 7)); check(r["dead"] == [] and r["saved"] and g.overdosed == {2: [5]}, "another doctor's heal beats an overdose")
g.leave(8); check(8 not in g.targets(3, "revive"), "people who left can't be revived")
g = ward(W); g.end_night(); g.start_vote()
for u in (2, 3, 4): g.vote(u, 9)
g.end_vote(); check(g.cause[9] == "voted" and night(g, (2, 9, "revive"))["revived"] == [9], "voted-out players can come back")
g = ward(W); g.rng.roll = 0.04; r = night(g, (2, 2)); check(r["dead"] == [2] and r["accidents"] == [(2, 2)] and not g.overdosed, "a self-heal can go wrong")
g = ward(W); g.rng.roll = 0.06; check(night(g, (2, 2))["dead"] == [] and g.heal_risk(2, 2) == 0.25, "usually fine, and the normal risk takes over")
g = ward(["mafia"] * 3 + W[1:]); r = night(g, (1, 7), (2, 8), (3, 9), (4, 8)); check(r["dead"] == [7, 9] and r["saved"], "every mafia member has their own kill, a heal stops one")
g = ward(["mafia"] * 2 + W[1:]); check(night(g, (1, 7), (2, 7))["dead"] == [7], "same pick, one death")
g = ward(["mafia"] * 2 + W[1:]); check(sorted(night(g, (1, 2), (2, 1))["dead"]) == [1, 2] and g.winner() == "town", "mafia who kill each other lose")
g = ward(["mafia", "mafia"] + W[1:]); check(night(g, (1, 2))["dead"] == [2] and {g.alias(1), g.alias(2)} == {"Mafia 1", "Mafia 2"}, "mafia can kill their own")
g = table(["mafia", "doctor", "detective", "villager", "villager"]); g.end_night(); g.start_vote()
for u in (2, 3, 4): g.vote(u, 1)
g.end_vote(); check(g.winner() == "town" and g.winners("town") == [2, 3, 4, 5], "town wins, all of town")
g = table(["mafia", "doctor", "detective", "villager", "villager"])
g.leave(4); check(g.winner() is None, "4 left"); g.leave(5); check(g.winner() is None, "3 left"); g.leave(2)
check(g.winner() == "mafia" and g.winners("town") == [3], "parity; leavers can't win")
g = table(["mafia", "doctor", "detective", "villager", "villager"])
for _ in range(2): g.end_night(); g.start_vote(); g.end_vote()
check(g.quiet_rounds == 2, "quiet rounds counted")

# ---------------- fake Discord
m.SELF_HEAL_RISK = 0     # the full games below must not depend on luck
class Msg:
    def __init__(self, ch, kw): self.ch, self.kw, self.edits = ch, kw, []
    async def edit(self, **kw): self.edits.append(kw)
SEEN = collections.defaultdict(list); DMS = collections.defaultdict(list); CLOSED = set()
class User:
    def __init__(self, uid): self.id = uid
    async def send(self, **kw):
        if self.id in CLOSED: raise discord.Forbidden(MagicMock(status=403), "closed")
        DMS[self.id].append(kw["embed"].description)
def client(**kw): return SimpleNamespace(user=None, get_user=lambda u: User(u), **kw)
bot.bot_client = client()
def dm(uid, text):
    said = []
    async def send(**kw): said.append(kw["embed"].description)
    return SimpleNamespace(author=SimpleNamespace(id=uid, bot=False), guild=None, content=text, channel=SimpleNamespace(id=1, send=send), said=said, add_reaction=AsyncMock())
class Channel:
    def __init__(self, cid): self.id, self.sent, self.fail = cid, [], False
    async def send(self, content=None, **kw):
        if self.fail: raise discord.Forbidden(MagicMock(status=403), "no")
        kw["content"] = content; msg = Msg(self, kw); self.sent.append(msg); return msg
    def permissions_for(self, a): return SimpleNamespace(manage_messages=a.id == 900)
def words(msg):
    es = ([msg.kw["embed"]] if msg.kw.get("embed") else []) + list(msg.kw.get("embeds") or [])
    return " ".join(f"{e.title or ''} {e.description or ''}" for e in es)
def message(ch, uid, content):
    a = SimpleNamespace(id=uid, display_name=f"P{uid}", mention=f"<@{uid}>", bot=False)
    return SimpleNamespace(author=a, channel=ch, guild=SimpleNamespace(id=5), content=content, attachments=[])
class Inter:
    def __init__(self, uid):
        self.user = SimpleNamespace(id=uid, display_name=f"P{uid}"); self.guild_id = 5
        self.response = SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock(), send_modal=AsyncMock(), defer=AsyncMock()); self.edit_original_response = AsyncMock()
        self.dead = False; self.followup = SimpleNamespace(send=self.push)
    async def push(self, **kw):
        if self.dead: raise discord.NotFound(MagicMock(status=404), "expired")
        assert kw["ephemeral"] is True; SEEN[self.user.id].append(kw)
    def shown(self):
        c = (self.response.send_message.call_args or self.response.edit_message.call_args); return c.kwargs
async def press(view, label, uid):
    b = next((x for x in view.children if x.label == label), None)
    assert b is not None, (label, [x.label for x in view.children])
    i = Inter(uid)
    if await view.interaction_check(i): await b.callback(i)
    return i
async def talk(view, uid, text, label="Message team"):
    """Press the talk button and send the text box."""
    i = await press(view, label, uid)
    if not i.response.send_modal.called: return i
    modal = i.response.send_modal.call_args.args[0]; modal.text = SimpleNamespace(value=text); j = Inter(uid); await modal.on_submit(j); return j
def seen(uid): return [k["embed"].description for k in SEEN[uid]]
U = [10 ** 17 + i for i in range(1, 16)]
async def until(fn, what):
    for _ in range(600):
        if fn(): return
        await asyncio.sleep(0.005)
    raise AssertionError("timed out: " + what)

async def lobby_tests():
    ch = Channel(1); other = Channel(2)
    for w in ("rules", "top", "stats", "history", "top weekly"):
        n = len(ch.sent); await bot.handle_prefix(message(ch, U[0], f"P mafia {w}")); check(len(ch.sent) == n + 1 and ch.sent[-1].kw.get("embed"), f"{w} answers with an embed")
    await bot.handle_prefix(message(ch, U[0], "P mafia join")); check("no Mafia lobby" in words(ch.sent[-1]), "join without lobby")
    await bot.handle_prefix(message(ch, U[0], "P mafia")); t = bot.mafia_tables[1]; view = t.view
    check("Mafia lobby" in words(ch.sent[-1]) and bot.channel_busy(1) == "mafia" and bot.channel_block(1, "chess"), "lobby holds the channel")
    await bot.handle_prefix(message(ch, U[1], "P mafia")); check("already a lobby" in words(ch.sent[-1]), "one lobby")
    i = await press(view, "Join", U[1]); check(t.players == U[:2] and "2/15" in i.shown()["embed"].description, "join button")
    i = await press(view, "Join", U[1]); check("already in" in i.shown()["embed"].description, "no double join")
    await bot.handle_prefix(message(other, U[1], "P mafia")); check("already in a Mafia game" in words(other.sent[-1]) and 2 not in bot.mafia_tables, "one game per person")
    i = await press(view, "Start game", U[0]); check("at least 5" in i.shown()["embed"].description, "too few")
    i = await press(view, "Start game", U[1]); check("Only the host" in i.shown()["embed"].description, "only host")
    await press(view, "Leave", U[0]); check(t.host == U[1], "host passes on")
    await bot.handle_prefix(message(ch, U[4], "P mafia end")); check(1 in bot.mafia_tables and "Only the host" in words(ch.sent[-1]), "stranger can't end")
    await bot.handle_prefix(message(ch, 900, "P mafia end")); check(1 not in bot.mafia_tables, "moderator can end")
    await bot.handle_prefix(message(ch, U[0], "P mafia")); view = bot.mafia_tables[1].view
    i = await press(view, "Leave", U[0]); check(1 not in bot.mafia_tables and "closed" in i.shown()["embed"].description, "last one out closes it")
    bot.flags.set("off:mafia:1", True); await bot.handle_prefix(message(ch, U[0], "P mafia")); check("turned off" in words(ch.sent[-1]), "disable works"); bot.flags.set("off:mafia:1", False)
    ch.fail = True
    try: await bot.maf_command(ch, 5, U[0], "A", "")
    except discord.HTTPException: pass
    check(1 not in bot.mafia_tables, "a failed lobby post frees the channel")

async def open_game(ch, n, roles=None):
    await bot.handle_prefix(message(ch, U[0], "P mafia")); t = bot.mafia_tables[ch.id]
    for u in U[1:n]: check(bot.maf_join(t, u, f"P{u}") is None, "join")
    check(bot.maf_begin(t, U[0]) is None, "begin")
    if roles: t.game.roles = dict(zip(U, roles))
    return t

async def full_game():
    bot.MAFIA_NIGHT = bot.MAFIA_DAY = bot.MAFIA_VOTE = 0.6; bot.MAFIA_MIN_NIGHT = 0.02; bot.MAFIA_TICK = 0.01
    ch = Channel(10)
    t = await open_game(ch, 7, ["mafia", "mafia", "doctor", "detective", "villager", "villager", "villager"]); g = t.game
    await until(lambda: isinstance(t.view, bot.MafiaRoleView), "night 1")
    night = t.message; check("Night 1" in words(night) and night.kw["content"].count("<@") == 7 and not any(r in words(night) for r in (f"<@{U[0]}> 🔪",)), "night post pings all")
    check(not DMS and "anonymously" in words(night) and not any(f"P{u}" in words(night) for u in U), "no DMs at the start, public message names nobody")
    rv = t.view; label = "My role & night action"
    i = await press(rv, label, U[4]); k = i.shown(); check(k["ephemeral"] and "Villager" in k["embed"].title and "view" not in k and "team" not in k["embed"].description.lower(), "villager sees no buttons")
    i = await press(rv, label, 12345); check("not in this game" in i.shown()["embed"].description, "outsider")
    i = await press(rv, label, U[0]); k = i.shown(); check(k["ephemeral"] and str(U[1]) not in k["embed"].description and "nobody knows" in k["embed"].description.lower() and f"P{U[1]}" in [b.label for b in k["view"].children], "mafia doesn't know the others, and can hit them")
    A, B = g.alias(U[0]), g.alias(U[1])
    stale = k["view"]; await press(stale, f"P{U[4]}", U[0]); check("picks" in DMS[U[1]][-1] and not DMS[U[0]] and not SEEN[U[1]], "teammate hasn't pressed anything yet: DM")
    j = await talk(stale, U[0], "kill the farmer"); check("You:** kill the farmer" in seen(U[0])[-1] and "✅" in seen(U[0])[-1] and "kill the farmer" in DMS[U[1]][-1], "talk before they opened: DM")
    i = await press(rv, label, U[1]); check(f"P{U[4]}" in i.shown()["embed"].description, "teammate sees the pick"); check("kill the farmer" in i.shown()["embed"].description, "missed messages are in the role window")
    n = len(DMS[U[1]]); # from now on U[1] is reachable in the channel
    t.last_said.clear(); await talk(stale, U[0], "ok?"); check(len(DMS[U[1]]) == n and seen(U[1])[-1] == f"💬 **{A}:** ok?", "shown privately in the channel, no DM")
    reply = SEEN[U[1]][-1]["view"]; await talk(reply, U[1], "yes", "Reply"); check("yes" in seen(U[0])[-1], "reply button")
    j = await talk(reply, U[1], "yes yes", "Reply"); check("Slow down" in seen(U[1])[-1] and "yes yes" not in " ".join(seen(U[0])), "flood limit")
    t.live[U[1]][0].dead = True; t.last_said.clear(); await talk(stale, U[0], "still there?"); check("still there?" in DMS[U[1]][-1], "expired press falls back to DM")
    x = dm(U[1], "yep"); t.last_said.clear(); await bot.maf_dm_message(x); check("yep" in seen(U[0])[-1] and x.add_reaction.called, "answering by DM works")
    x = dm(U[1], ""); await bot.maf_dm_message(x); check("only pass on text" in x.said[-1], "pictures")
    n = len(seen(U[0])); x = dm(U[2], "am I in?"); await bot.maf_dm_message(x); check(len(seen(U[0])) == n and not x.said, "others are ignored")
    check(set(SEEN) | set(DMS) == set(U[:2]), "nobody else ever got a message"); i = await press(rv, label, U[1])
    await press(i.shown()["view"], f"P{U[4]}", U[1])
    i = await press(rv, label, U[3]); i = await press(i.shown()["view"], f"P{U[0]}", U[3]); k = i.shown(); check("is 🔪 **mafia**!" in k["embed"].description and [b.label for b in k["view"].children] == ["Announce (once per game)"], "detective result is private")
    everything = " ".join(seen(U[0]) + seen(U[1]) + DMS[U[0]] + DMS[U[1]]); check(f"P{U[0]}" not in everything and f"P{U[1]}" not in everything and str(U[0]) not in everything, "the chat never names a mafia member")
    i = await press(rv, label, U[2]); check([b.label for b in i.shown()["view"].children] == ["Heal", "Lethal overdose", "Revive"], "doctor's choices")
    i = await press(i.shown()["view"], "Revive", U[2]); i = await press(i.shown()["view"], f"P{U[5]}", U[2]); check("still alive" in i.shown()["embed"].description and U[2] not in g.picks, "reviving the living is free")
    i = await press(i.shown()["view"], "Back", U[2]); i = await press(i.shown()["view"], "Heal", U[2]); await press(i.shown()["view"], f"P{U[6]}", U[2]); check(g.treatments[U[2]] == "heal", "healing")
    await until(lambda: g.phase == "day", "day 1"); await until(lambda: "Day 1" in words(t.message), "day post")
    check(f"<@{U[4]}> was found dead" in words(t.message) and "Villager" not in words(t.message) and night.edits[-1] == {"view": None}, "death announced, night buttons removed")
    i = Inter(U[3]); await bot.maf_show_secret(t, i); av = i.shown()["view"]; b = av.children[0]; j = Inter(U[3]); await b.callback(j); modal = j.response.send_modal.call_args.args[0]
    modal.text = SimpleNamespace(value="P1 is lying"); n = len(ch.sent); await modal.on_submit(Inter(U[3])); check(len(ch.sent) == n + 1 and "P1 is lying" in words(ch.sent[-1]) and str(U[3]) not in words(ch.sent[-1]), "announcement has no name")
    j = Inter(U[3]); await b.callback(j); check(not j.response.send_modal.called and await bot.maf_announce(t, U[3], "again") and await bot.maf_announce(t, U[4], "me too"), "only once, only the detective")
    i = await press(stale, f"P{U[5]}", U[0]); check("Too late" in i.shown()["embed"].title and g.picks == {}, "stale night button")
    await until(lambda: isinstance(t.view, bot.MafiaVoteView), "vote 1"); vv = t.view
    i = await press(vv, f"P{U[0]}", U[4]); check("you're out" in i.shown()["embed"].description.lower(), "dead can't vote")
    i = await press(vv, f"P{U[1]}", U[2]); check(f"P{U[2]}" in i.shown()["embed"].description, "votes show names")
    for u in (U[2], U[3], U[5], U[6], U[1]): i = await press(vv, f"P{U[0]}", u)
    check("**5**" in i.shown()["embed"].description, "vote changed, not doubled"); await press(vv, "Skip", U[0])
    await until(lambda: g.round == 2 and isinstance(t.view, bot.MafiaRoleView), "night 2")
    check(f"<@{U[0]}> was voted out" in words(t.message) and not any(x in words(t.message) for x in ("Mafia", "🔪")) and t.message.kw["content"] is None, "verdict shown, pinged only once")
    i = Inter(U[1]); await bot.maf_show_secret(t, i); check([c.label for c in i.shown()["view"].children][-2] == "Message team", "talk button at night 2")
    j = await talk(stale, U[0], "psst"); check("can't write" in j.shown()["embed"].description, "dead mafia's old button")
    n = len(DMS[U[1]]); x = dm(U[0], "psst"); await bot.maf_dm_message(x); check("You're out" in x.said[-1] and len(DMS[U[1]]) == n, "dead mafia can't talk")
    t.last_said.clear(); x = dm(U[1], "hello?"); await bot.maf_dm_message(x); check(x.add_reaction.called and not x.said, "isn't told that the others are out")
    # the second mafia member walks out -> town wins at once
    await bot.handle_prefix(message(ch, U[1], "P mafia leave")); await t.task
    end = words(ch.sent[-1]); check("The town wins" in end and end.count("🏆") == 5 and "🚪 left" in end, "end screen: all of town wins")
    check(10 not in bot.mafia_tables and t.chat == [] and t.live == {}, "cleaned up, chat wiped")
    s = bot.mafia_stats
    check(s.get(U[4])["wins"] == 1 and s.get(U[0])["mafia"] == [1, 0] and s.get(U[0])["wins"] == 0, "stats, dead townie wins too")
    check(bot.period_stats.board("mafia", "daily", limit=0)[0][1] == 1 and "1 win" in bot.maf_board_text(), "boards")
    check("as 🧑‍🌾 **Villager**" in bot.maf_history_text(U[4]) and "As mafia" in bot.maf_stats_text(U[0]), "history and stats text")
    check(m.MafiaStats(s.path).get(U[4])["wins"] == 1, "saved to disk")

async def other_games():
    # closed DMs and nothing pressed: only the sender is told, and the message waits in the role window
    CLOSED.add(U[1]); ch = Channel(11); t = await open_game(ch, 7, ["mafia", "mafia", "doctor", "detective", "villager", "villager", "villager"])
    await until(lambda: ch.sent and isinstance(t.view, bot.MafiaRoleView), "night")
    i = Inter(U[0]); await bot.maf_show_secret(t, i); await talk(i.shown()["view"], U[0], "hey"); check("DMs closed" in seen(U[0])[-1], "sender knows")
    i = Inter(U[1]); await bot.maf_show_secret(t, i); check("hey" in i.shown()["embed"].description, "waits in the role window")
    t.last_said.clear(); await bot.maf_say(t, U[0], "now?"); check("now?" in seen(U[1])[-1] and not t.missed, "reachable once they press"); CLOSED.clear()
    t.game.end_night(); i = Inter(U[0]); await bot.maf_show_secret(t, i); check([c.label for c in i.shown()["view"].children] == ["Message team", "Get messages: in the channel"], "only the talk buttons by day")
    before = len(bot.mafia_stats.data["games"])
    e = bot.end_other_games(11); await asyncio.sleep(0.05); check(e == "Mafia" and 11 not in bot.mafia_tables and t.task.done(), "owner end")
    # nobody plays: it stops by itself and doesn't count
    bot.MAFIA_NIGHT = bot.MAFIA_DAY = bot.MAFIA_VOTE = 0.03
    ch = Channel(12); t = await open_game(ch, 5); await t.task; check("only one mafia member" in words(ch.sent[1]), "says why there is no chat")
    check("Nobody has done anything" in words(ch.sent[-1]) and 12 not in bot.mafia_tables and "anonymously" not in words(ch.sent[1]), "quiet game ends; no thread for one mafia")
    # the channel disappears mid-game
    ch = Channel(13); t = await open_game(ch, 5); ch.fail = True; await t.task; check(13 not in bot.mafia_tables, "lost channel cleans up")
    # banned player is removed
    bot.MAFIA_NIGHT = 5; ch = Channel(14); t = await open_game(ch, 6, ["mafia", "doctor", "detective", "villager", "villager", "villager"])
    await until(lambda: isinstance(t.view, bot.MafiaRoleView), "night"); check(await bot.remove_everywhere(U[4]) == 1 and U[4] not in t.game.alive, "ban removes from mafia")
    await bot.handle_prefix(message(ch, U[0], "P mafia end")); check(14 not in bot.mafia_tables, "host ends")
    check(len(bot.mafia_stats.data["games"]) == before, "unfinished games don't count")
    # the biggest table: buttons and embeds stay inside Discord's limits
    g15 = bot.MafiaTable(Channel(15), 5, U[0], "x" * 40); g15.players = list(U); g15.names = {u: "W" * 40 for u in U}; g15.game = m.MafiaGame(U)
    g15.game.end_night(); g15.game.start_vote(); v = bot.MafiaVoteView(g15); check(len(v.children) <= 25 and all(len(b.label) <= 80 for b in v.children), "button limits")
    for u in U: g15.game.vote(u, U[0] if u != U[0] else U[1])
    check(len(bot.maf_vote_embed(g15).description) < 4000 and len(bot.maf_rules_text()) < 3900 and len(bot.maf_end_embed(g15, "town").description) < 4000, "text limits")

async def slash():
    i = MagicMock(); i.user = SimpleNamespace(id=U[0], display_name="A"); i.channel = Channel(20); i.guild_id = 5
    i.response.defer = AsyncMock(); i.followup.send = AsyncMock(); i.permissions.manage_messages = False
    await bot.mafia_slash.callback(i, None, None); check(20 in bot.mafia_tables and i.followup.send.called, "/mafia opens a lobby")
    await bot.mafia_slash.callback(i, "end", None); check(20 not in bot.mafia_tables, "/mafia end")
    await bot.mafia_slash.callback(i, "stats", SimpleNamespace(id=U[4])); check(str(U[4]) in i.followup.send.call_args.kwargs["embed"].description, "/mafia stats user")

async def doctor_game():
    """Overdose, revive, shame and the reveal switch, through the real loop."""
    bot.MAFIA_NIGHT = bot.MAFIA_VOTE = 5; bot.MAFIA_DAY = 0.05; bot.MAFIA_MIN_NIGHT = 0.01; bot.MAFIA_TICK = 0.005
    ch = Channel(40); await bot.handle_prefix(message(ch, U[0], "P mafia")); t = bot.mafia_tables[40]; lab = "Dead players' roles: show/hide"
    check("hidden until the end" in words(ch.sent[-1]), "hidden by default"); bot.maf_join(t, U[1], "x")
    i = await press(t.view, lab, U[1]); check("Only the host" in i.shown()["embed"].description and not t.reveal, "host only")
    i = await press(t.view, lab, U[0]); check("shown right away" in i.shown()["embed"].description and t.reveal, "switched on")
    for u in U[2:7]: bot.maf_join(t, u, f"P{u}")
    bot.maf_begin(t, U[0]); t.game.roles = dict(zip(U, ["doctor", "mafia", "mafia", "detective", "villager", "villager", "villager"])); g = t.game
    async def night(*moves):
        await until(lambda: g.phase == "night" and isinstance(t.view, bot.MafiaRoleView) and "Night" in words(t.message), "night")
        for mv in moves: g.pick(*mv)
        r = g.round; await until(lambda: g.phase == "day" or g.round > r or t.closed, "dawn"); await until(lambda: t.closed or "Day" in words(t.message), "day post"); return words(t.message)
    async def vote(who=None):
        await until(lambda: isinstance(t.view, bot.MafiaVoteView), "vote")
        for u in g.alive[:]: g.vote(u, who if who and u != who else m.SKIP)
    tx = await night((U[0], U[4], "overdose"), (U[1], U[4]), (U[2], U[4]), (U[3], U[1]))
    check(f"<@{U[4]}> was found dead" in tx and "They were 🧑‍🌾 **Villager**" in tx and g.overdosed == {U[0]: [U[4]]}, "role shown when switched on")
    check("overdosed" in t.doctor_notes[U[0]] and "overdosed" in bot.maf_secret_embed(t, U[0]).description, "doctor hears how it went"); await vote()
    tx = await night((U[0], U[4], "revive"), (U[1], U[5]), (U[2], U[5]), (U[3], U[2])); check(f"<@{U[4]}> was **revived**" in tx and U[4] in g.alive and U[5] not in g.alive, "revived in the morning"); await vote(U[6])
    await night((U[0], U[0]), (U[1], U[3]), (U[2], U[3]), (U[3], U[4])); await until(lambda: t.closed or isinstance(t.view, bot.MafiaVoteView), "x")
    if not t.closed: await vote(U[4])
    await t.task; end = words(ch.sent[-1]); check("The mafia wins" in end and "Shame" in end and f"<@{U[0]}> gave <@{U[4]}> a **lethal overdose**" in end, "shamed, even though the victim came back")
    check(bot.maf_shame_embed(t, "town") is None, "no shame when the town wins")

async def test_mode():
    ch = Channel(30); await bot.handle_prefix(message(ch, U[0], "P mafia test")); check("loser" in words(ch.sent[-1]) and 30 not in bot.mafia_tables, "owner only")
    own = bot.OWNER_ID
    for bad_ in ("4", "16", "7 jester", "lots"): await bot.handle_prefix(message(ch, own, f"P mafia test {bad_}")); check("❌" in words(ch.sent[-1]) and 30 not in bot.mafia_tables, f"refused {bad_}")
    before = len(bot.mafia_stats.data["games"])
    bot.MAFIA_NIGHT = bot.MAFIA_VOTE = 0.3; bot.MAFIA_TEST_DAY = 0.05; bot.MAFIA_MIN_NIGHT = 0.01; bot.MAFIA_TICK = 0.005
    real = bot.random.uniform; bot.random.uniform = lambda a, b: 0.01
    ends = set()
    for n, role in ((7, "mafia"), (10, "jester"), (13, "vigilante"), (15, "doctor"), (5, "detective"), (9, "villager")):
        DMS.clear(); ch = Channel(30 + n); await bot.handle_prefix(message(ch, own, f"P mafia test {n} {role}")); t = bot.mafia_tables[ch.id]
        check(t.game.roles[own] == role and collections.Counter(t.game.roles.values()) == collections.Counter(m.role_list(n)), f"role {role} {n}")
        if role == "mafia":
            await until(lambda: t.team_chat, "chat"); x = dm(own, "hi"); await bot.maf_dm_message(x); check(any("test reply" in d for d in DMS[own]) and x.add_reaction.called, "fake teammate answers")
        await asyncio.wait_for(t.task, 60)
        check(role == "mafia" or not DMS[own], "only DMed when mafia")
        everything = " ".join(words(x) for x in ch.sent)
        check(not any(f"<@{i}>" in everything for i in range(1, 16)) and "🤖 **Bot 1**" in everything, "fake players shown by name")
        pings = [x.kw["content"] for x in ch.sent if x.kw["content"]]; check(pings == [f"<@{own}>"], pings)
        check("Test game" in words(ch.sent[-1]) or "Nobody has done" in words(ch.sent[-1]), words(ch.sent[-1])[:80])
    bot.random.uniform = real
    check(len(bot.mafia_stats.data["games"]) == before and bot.mafia_stats.get(own)["games"] == 0, "test games never count")
    # P as: the real name is looked up
    ch = Channel(60); await bot.handle_prefix(message(ch, own, "P mafia")); msg = message(ch, own, f"P as <@{U[5]}> mafia join")
    msg.guild.fetch_member = AsyncMock(return_value=SimpleNamespace(display_name="Jack Sparrow")); msg.guild.get_member = lambda i: None
    await bot.handle_prefix(msg); t = bot.mafia_tables[60]; check(t.name(U[5]) == "Jack Sparrow", "P as uses the real name"); bot.maf_close(t)

async def chat_test():
    own = bot.OWNER_ID; DMS.clear(); SEEN.clear(); ch = Channel(50); lab = "My role"
    await bot.handle_prefix(message(ch, U[0], f"P mafia testchat <@{U[1]}>")); check("loser" in words(ch.sent[-1]) and 50 not in bot.mafia_tables, "owner only")
    for bad_ in ("", " hello", f" <@{own}>"): await bot.handle_prefix(message(ch, own, "P mafia testchat" + bad_)); check("❌" in words(ch.sent[-1]) and 50 not in bot.mafia_tables, f"refused {bad_!r}")
    before = len(bot.mafia_stats.data["games"])
    await bot.handle_prefix(message(ch, own, f"P mafia testchat <@{U[1]}>")); t = bot.mafia_tables[50]
    check(ch.sent[-1].kw["content"] == f"<@{own}> <@{U[1]}>" and not t.room, "both pinged, nobody muted")
    i = await press(t.view, lab, own); check([b.label for b in i.shown()["view"].children] == ["Message team", "Get messages: in the channel"], "only the chat buttons")
    await talk(i.shown()["view"], own, "hello"); check("hello" in DMS[U[1]][-1] and not seen(U[1]), "not pressed yet: DM")
    await bot.maf_dm_message(dm(U[1], "from my DMs")); check("from my DMs" in seen(own)[-1], "answer from DMs")
    k = await press(t.view, lab, U[1]); t.last_said.clear(); await talk(i.shown()["view"], own, "now here"); check("now here" in seen(U[1])[-1], "pressed: in the channel")
    t.last_said.clear(); await talk(k.shown()["view"], U[1], "same"); check("same" in seen(own)[-1], "and back")
    # each player picks how messages reach them
    win = (await press(t.view, lab, U[1])).shown()["view"]; GM = "Get messages: "
    async def write(text): t.last_said.clear(); a, b = len(seen(U[1])), len(DMS[U[1]]); await bot.maf_say(t, own, text); return len(seen(U[1])) - a, len(DMS[U[1]]) - b
    check(await write("a") == (1, 0), "channel by default")
    k = await press(win, GM + "in the channel", U[1]); check("You'll get your team's messages here" in DMS[U[1]][-1] and await write("b") == (0, 1), "DMs only")
    k = await press(k.shown()["view"], GM + "in my DMs", U[1]); check(await write("c") == (1, 1), "both")
    k = await press(k.shown()["view"], GM + "both", U[1]); check(await write("d") == (1, 0), "back to the channel")
    CLOSED.add(U[1]); k = await press(k.shown()["view"], GM + "in the channel", U[1]); check("can't DM you" in k.edit_original_response.call_args.kwargs["embed"].description and t.how[U[1]] == "channel", "closed DMs: stays in the channel")
    t.how[U[1]] = "dm"; check(await write("e") == (1, 0) and not t.missed, "DM fails later: channel is the backup"); CLOSED.clear(); check(own not in t.how, "the other player's choice is untouched")
    i = await press(t.view, lab, U[2]); check("not in this game" in i.shown()["embed"].description, "nobody else")
    await bot.handle_prefix(message(ch, own, "P mafia end")); await asyncio.sleep(0.02); check(50 not in bot.mafia_tables and t.task.done() and len(bot.mafia_stats.data["games"]) == before, "ends, no stats")
    old = bot.MAFIA_CHAT_TEST_SECONDS; bot.MAFIA_CHAT_TEST_SECONDS = 0.02; await bot.handle_prefix(message(ch, own, f"P mafia testchat <@{U[1]}>")); await bot.mafia_tables[50].task
    check("test is over" in words(ch.sent[-1]) and 50 not in bot.mafia_tables, "ends by itself"); bot.MAFIA_CHAT_TEST_SECONDS = old

class RoomChannel(Channel, discord.TextChannel):
    __slots__ = ("sent", "fail", "own", "me_perms", "guild", "__dict__")
    def __init__(self, cid, guild): Channel.__init__(self, cid); self.guild = guild; self.own = {}; self.me_perms = {}
    def permissions_for(self, who):
        return SimpleNamespace(manage_messages=getattr(who, "id", 0) == 900, manage_roles=True) if who is not self.guild.me else SimpleNamespace(**{**{a: True for a, _ in bot.MAFIA_ROOM_NEEDS}, **self.me_perms})
    def overwrites_for(self, o): return discord.PermissionOverwrite.from_pair(discord.Permissions(self.own.get(o.id, (0, 0))[0]), discord.Permissions(self.own.get(o.id, (0, 0))[1]))
def room_msg(ch, uid, text, admin=False):
    x = message(ch, uid, text); x.guild = ch.guild; x.author.guild_permissions = SimpleNamespace(manage_guild=admin); x.delete = AsyncMock(); return x
async def rooms():
    guild = SimpleNamespace(id=5, me=object()); ch, other = RoomChannel(70, guild), RoomChannel(71, guild); byid = {70: ch, 71: other}; guild.get_channel = byid.get
    class Http:
        refuse_big = False
        async def edit_channel_permissions(self, cid, uid, a, d, kind, reason=None):
            if self.refuse_big and discord.Permissions(int(d)).add_reactions: raise discord.Forbidden(MagicMock(status=403), "no")
            assert kind == 1; byid[cid].own[uid] = (int(a), int(d))
        async def delete_channel_permissions(self, cid, uid, reason=None): byid[cid].own.pop(uid, None)
    http = Http(); bot.bot_client = client(http=http)
    say = lambda c, u, text, admin=False: bot.handle_prefix(room_msg(c, u, text, admin))
    await say(ch, U[0], "P mafia channel <#70>"); check("Only server admins" in words(ch.sent[-1]) and bot.mafia_rooms.channel(5) is None, "admins only")
    await say(ch, U[0], "P mafia channel <#99>", True); check("Name a text channel" in words(ch.sent[-1]), "bad channel")
    ch.me_perms = {"manage_roles": False}; await say(ch, U[0], "P mafia channel <#70>", True); check("Manage Permissions" in words(ch.sent[-1]) and "Manage Messages" not in words(ch.sent[-1]), "says what's missing"); ch.me_perms = {}
    await say(ch, U[0], "P mafia channel <#70>", True); check("✅" in words(ch.sent[-1]) and "⚠️" not in words(ch.sent[-1]) and m.MafiaRooms(bot.mafia_rooms.path).channel(5) == 70, "set and saved")
    await say(other, U[0], "P mafia"); check("played in <#70>" in words(other.sent[-1]) and 71 not in bot.mafia_tables, "other channels refused")
    await say(other, bot.OWNER_ID, "P mafia test"); check("played in <#70>" in words(other.sent[-1]), "test too")
    # game: 0 mafia, 1 doctor, 2 detective, 3-5 villagers; player 3 had own permissions before
    view = discord.Permissions(view_channel=True, send_messages=True).value; ch.own[U[3]] = (view, 0)
    bot.MAFIA_NIGHT = bot.MAFIA_VOTE = 5; bot.MAFIA_DAY = 0.3; bot.MAFIA_MIN_NIGHT = 0.01; bot.MAFIA_TICK = 0.005
    t = await open_game(ch, 6, ["mafia", "doctor", "detective", "villager", "villager", "villager"]); g = t.game
    await until(lambda: isinstance(t.view, bot.MafiaRoleView), "night"); check(t.room and "Only living players can talk" in words(t.message), "room announced")
    alive, outsider, stop = room_msg(ch, U[1], "hi"), room_msg(ch, 5555, "", True), room_msg(ch, 900, "P mafia end")
    check(not await bot.maf_hush(alive) and not alive.delete.called, "living players talk"); check(await bot.maf_hush(outsider) and outsider.delete.called, "outsiders deleted, even pictures"); check(not await bot.maf_hush(stop), "moderators can still end")
    away = room_msg(other, 5555, "hi"); check(not await bot.maf_hush(away), "other channels untouched")
    g.pick(U[0], U[3]); g.pick(U[1], U[1]); g.pick(U[2], U[0]); await until(lambda: g.phase == "day" and U[3] in bot.mafia_rooms.muted(70), "death")
    a, d = map(discord.Permissions, ch.own[U[3]]); check(d.send_messages and d.add_reactions and not a.send_messages and a.view_channel, "dead: muted but still reads")
    dead = room_msg(ch, U[3], "it was him"); check(await bot.maf_hush(dead) and dead.delete.called, "dead admin's message deleted")
    check(m.MafiaRooms(bot.mafia_rooms.path).muted(70) == {U[3]: [view, 0]}, "old permissions saved for a restart")
    await say(ch, U[0], "P mafia channel off", True); check("game is running" in words(ch.sent[-1]), "no changes mid-game")
    http.refuse_big = True; await until(lambda: isinstance(t.view, bot.MafiaVoteView), "vote")
    for u in g.alive[:]: g.vote(u, U[4] if u != U[4] else U[5])
    await until(lambda: g.round == 2 and U[4] in ch.own, "voted out"); d = discord.Permissions(ch.own[U[4]][1]); check(d.send_messages and not d.add_reactions, "falls back to a plain mute"); http.refuse_big = False
    g.pick(U[1], U[3], "revive"); g.pick(U[0], U[1]); g.pick(U[2], U[5]); await until(lambda: U[3] in g.alive and ch.own.get(U[3]) == (view, 0), "revived player can talk again")
    check(U[3] not in bot.mafia_rooms.muted(70) and U[4] in bot.mafia_rooms.muted(70) and not await bot.maf_hush(room_msg(ch, U[3], "I'm back")), "only the revived one is unmuted")
    await say(ch, U[2], "P mafia leave"); check(U[2] in ch.own or t.closed, "leaver muted")
    await say(ch, 900, "P mafia end"); await until(lambda: t.task.done(), "ended")
    check(ch.own == {U[3]: (view, 0)} and bot.mafia_rooms.muted(70) == {}, f"everyone back to normal {ch.own}")
    after = room_msg(ch, 5555, "gg"); check(not await bot.maf_hush(after), "free talk after the game")
    # left over from a crash
    bot.mafia_rooms.remember(70, U[6], None); ch.own[U[6]] = (0, 2048); await bot.maf_unmute_leftovers(); check(U[6] not in ch.own and bot.mafia_rooms.muted_channels() == [], "restart unmutes")
    await say(ch, U[0], "P mafia channel off", True); check(bot.mafia_rooms.channel(5) is None, "off")
    bot.bot_client = None

async def main():
    await lobby_tests(); await full_game(); await other_games(); await slash(); await doctor_game(); await test_mode(); await chat_test(); await rooms()
asyncio.run(main())

bot.flags.set("noprefix", True)
for text, ok in (("mafia", True), ("mafia join", True), ("mafia top weekly", True), (f"mafia stats <@{U[0]}>", True), ("lb mafia", True), ("mafia test 10 jester", True), ("mafia test this please", False), ("mafia channel <#123>", True), ("mafia channel off", True), (f"mafia testchat <@{U[0]}>", True), ("mafia channel sucks", False), ("mafia is fun", False), ("mafia start already guys", False)):
    r = bot.match_noprefix(message(Channel(1), bot.OWNER_ID, text)); check((r is not None) == ok, f"no-prefix {text!r}")
bot.flags.set("noprefix", False)
print("fails=", fails)
sys.exit(1 if fails else 0)
