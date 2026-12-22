import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile, random
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, ranked
from moderation import Blocklist
from history import GameHistory
from game import Game, Card, GameError
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.history = GameHistory(tempfile.mktemp(suffix=".jsonl")); bot.ratings = ranked.Ratings(tempfile.mktemp(suffix=".json"))
OWNER = bot.OWNER_ID

def etext(c):
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields]) if e else ""
def msg(text, uid=1, gid=555):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"User{uid}"
    m.author.mention = f"<@{uid}>"; m.author.send = AsyncMock(); m.guild = MagicMock(); m.guild.id = gid
    m.channel.id = 7; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def say(text, uid=1, gid=555):
    m = msg(text, uid, gid); await bot.handle_prefix(m); return m
def inter(uid=1, gid=555):
    i = MagicMock(); i.user.id = uid; i.user.display_name = f"User{uid}"; i.guild_id = gid
    i.response.send_message = AsyncMock(); i.followup.send = AsyncMock(); return i

# ---- 1. +2 and +4 stack on each other in both orders
def fresh(n=3):
    g = Game(list(range(1, n + 1)), random.Random(5)); g.pending = 0; g.pending_kind = None; g.turn = 0; g.direction = 1; g.color = "R"
    g.discard = [Card("R", "5")]; return g
g = fresh(); g.hands[1] = [Card(None, "+4"), Card("R", "1")]; g.hands[2] = [Card("B", "+2"), Card("B", "2")]; g.hands[3] = [Card("G", "+2"), Card("G", "3")]
g.play(1, Card(None, "+4"), "G"); assert g.pending == 4 and g.pending_kind == "+4"
g.play(2, Card("B", "+2")); assert g.pending == 6 and g.current == 3          # +2 on +4 (the new one)
g.hands[3].append(Card(None, "+4")); g.play(3, Card(None, "+4"), "R"); assert g.pending == 10   # +4 on +2
g.hands[1].append(Card("Y", "+2")); assert g.can_play(Card("Y", "+2"), 1) and not g.can_play(Card("R", "7"), 1)
g.draw(1); assert g.pending == 0
# a plain card never answers a penalty; ranked strict finish still bans a last-card draw
g = fresh(2); g.strict_finish = True; g.hands[1] = [Card(None, "+4")]; assert not g.can_play(Card(None, "+4"), 1)
assert "any order" in bot.rules_embed().fields[[f.name for f in bot.rules_embed().fields].index("Draw cards stack")].value

# ---- 2. ranked games are kept apart from casual ones
h = bot.history
h.record(555, 1, [1, 2], 1, 0)                       # casual: user 1 wins
h.record(555, 1, [1, 2], 2, 0, ranked=True)          # ranked game under this server: not counted as casual
h.record(0, 9, [1, 3], 3, 0, ranked=True)            # cross-server ranked game (server 0)
assert h.stats(555, 1)["games"] == 1 and h.stats(555, 2)["games"] == 1 and h.stats(555, 1)["wins"] == 1
assert h.leaderboard(555) == [(1, 1, 1)] or sorted(h.leaderboard(555)) == [(1, 1, 1), (2, 0, 1)]
assert h.games[-1]["ranked"] is True and "ranked" not in h.games[0]
bot.ratings.apply_game([1, 2], 2, set()); bot.ratings.apply_game([1, 3], 3, set())
t = bot.stats_text(555, 1)
assert "Casual" in t and "Ranked" in t and "Games: 1, wins: 1, win rate: 100%" in t and "Games: 2, wins: 0, losses: 2" in t, t
t2 = bot.stats_text(555, 99); assert "No finished casual games here yet" in t2 and "No ranked games yet" in t2
async def main():
    # prefix commands answer in embeds
    m = await say("p stats"); e = m.channel.send.call_args.kwargs["embed"]; assert e.title == "Pocho stats" and "Casual" in e.description and "Ranked" in e.description and "Requested by" in e.footer.text
    m = await say("p lb"); e = m.channel.send.call_args.kwargs["embed"]; assert "Casual leaderboard" in e.title and "lb ranked" in e.description
    m = await say("p lb ranked"); e = m.channel.send.call_args.kwargs["embed"]; assert "Ranked leaderboard" in e.title and "<@3>" in e.description and "W /" in e.description
    m = await say("p rlb"); assert "Ranked leaderboard" in m.channel.send.call_args.kwargs["embed"].title
    m = await say("p history"); d = m.channel.send.call_args.kwargs["embed"].description; assert "ranked" in d and "won against" in d
    m = await say("p rank"); assert m.channel.send.call_args.kwargs["embed"].description
    m = await say("p commands"); e = m.channel.send.call_args.kwargs["embed"]; assert e.title == "Commands" and "`P start`" in e.description and "lb ranked" in e.description
    m = await say("p oc v", OWNER); e = m.channel.send.call_args.kwargs["embed"]; assert e.title.startswith("Owner commands") and "`P ban @user" in e.description
    m = await say("p oc", OWNER); e = m.author.send.call_args.kwargs["embed"]; assert e.title.startswith("Owner commands")
    m = await say("p stats nobody"); assert "Say who" in etext(m.channel.send.call_args) and "embed" not in m.channel.send.call_args.kwargs   # errors stay plain
    m = await say("p blacklist <@31>", OWNER); m = await say("p bans", OWNER); e = m.channel.send.call_args.kwargs["embed"]; assert e.title == "Bans and blacklist" and "[DEVELOPER]" in e.footer.text
    m = await say("p remove <@31> f blacklist", OWNER)
    m = await say("p games", OWNER); assert "No games" in etext(m.channel.send.call_args)
    m = await say("p debug", OWNER); assert m.channel.send.call_args.kwargs["embed"].title == "Debug"
    m = await say("p stats", 1); assert "[DEVELOPER]" not in m.channel.send.call_args.kwargs["embed"].footer.text
    # slash commands answer in embeds, including the ranked mode of /pocho leaderboard
    i = inter(); await bot.stats_cmd.callback(i, None); e = i.response.send_message.call_args.kwargs["embed"]; assert "Casual" in e.description and "Ranked" in e.description
    i = inter(); await bot.leaderboard_cmd.callback(i); assert "Casual" in i.response.send_message.call_args.kwargs["embed"].title
    i = inter(); await bot.leaderboard_cmd.callback(i, "ranked"); assert "Ranked leaderboard" in i.response.send_message.call_args.kwargs["embed"].title
    i = inter(); await bot.history_cmd.callback(i); assert i.response.send_message.call_args.kwargs["embed"].title == "Recent games"
    i = inter(); await bot.rankedlb_cmd.callback(i); assert "Ranked leaderboard" in i.response.send_message.call_args.kwargs["embed"].title
    # long text splits into several embeds, each within Discord's limits
    es = bot.info_embeds("**Big**\n" + "line of text\n" * 1000); assert len(es) > 1 and all(len(e.description) <= 4000 for e in es) and es[0].title == "Big"
    # a bold line that holds a mention is never made a title (titles can't show mentions)
    es = bot.info_embeds("**Stats for <@5>**\nx"); assert es[0].title is None and "<@5>" in es[0].description
    # no-prefix mode: "lb ranked" works as a command for the owner
    from moderation import Flags
    bot.flags = Flags(tempfile.mktemp(suffix=".json")); bot.flags.set("noprefix", True)
    assert bot.match_noprefix(msg("lb ranked", OWNER)) == ("lb", "ranked") and bot.match_noprefix(msg("lb", OWNER)) == ("lb", "")
    for t in ("lb is great", "stats are cool", "rank me please", "history of rome"): assert bot.match_noprefix(msg(t, OWNER)) is None, t
    assert bot.match_noprefix(msg("stats <@5>", OWNER)) == ("stats", "<@5>") and bot.match_noprefix(msg("rank 123456789012345678", OWNER)) is not None
    print("ALL MODES TESTS PASSED")
asyncio.run(main())
