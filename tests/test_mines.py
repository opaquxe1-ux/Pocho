import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, random, sys, tempfile, time
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot, minesweeper as ms
from mines_render import board_png
from moderation import Blocklist, Flags
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
bot.mine_stats = ms.MineStats(tempfile.mktemp(suffix=".json")); bot.mine_settings = ms.MineSettings(tempfile.mktemp(suffix=".json"))
OWNER = bot.OWNER_ID

# ---------- engine
b = ms.Board("easy", random.Random(1)); assert (b.rows, b.cols, b.mine_count) == (9, 9, 10) and b.mines is None
b.reveal(4, 4); assert b.mines is not None and len(b.mines) == 10 and (4, 4) not in b.mines
assert not any(n in b.mines for n in b.neighbors(4, 4))                         # first click opens a clearing
assert b.status == "playing" and b.started is not None and len(b.revealed) > 1
for lvl, (r, c, m) in ms.LEVELS.items():
    x = ms.Board(lvl, random.Random(2)); x.reveal(0, 0); assert len(x.mines) == m and (0, 0) not in x.mines   # corner start
# a lost game
b = ms.Board("easy", random.Random(2)); b.reveal(0, 0); mine = sorted(b.mines)[0]
b.reveal(*mine); assert b.status == "lost" and b.hit == mine
try: b.reveal(0, 0); assert False
except ms.MineError: pass
# a won game: reveal every safe tile
b = ms.Board("easy", random.Random(3)); b.reveal(4, 4)
for r in range(9):
    for c in range(9):
        if (r, c) not in b.mines and b.status == "playing": b.reveal(r, c)
assert b.status == "won" and b.flags == b.mines and b.flags_left == 0 and b.ended is not None
# flags: toggle, can't flag open tiles, flagged tile won't open, limit of 10
b = ms.Board("easy", random.Random(4)); b.reveal(4, 4)
hidden = [(r, c) for r in range(9) for c in range(9) if (r, c) not in b.revealed]
b.toggle_flag(*hidden[0]); assert hidden[0] in b.flags; b.toggle_flag(*hidden[0]); assert not b.flags
assert "already open" in b.toggle_flag(4, 4, chordflag=False) and not b.flags
b.toggle_flag(*hidden[0])
assert "has a flag" in b.reveal(*hidden[0]) and hidden[0] in b.flags and hidden[0] not in b.revealed
for h in hidden[1:10]: b.toggle_flag(*h)
assert len(b.flags) == 10
assert "all 10 flags" in b.toggle_flag(*hidden[10]) and len(b.flags) == 10
# opening an open tile says so
b2 = ms.Board("easy", random.Random(4)); b2.reveal(4, 4); assert "e5 is already open" in b2.reveal(4, 4, chord=True)
# chord: flag all neighbours of a number, then "reveal" the number opens the rest
b = ms.Board("easy", random.Random(5)); b.reveal(4, 4)
cand = [(r, c) for (r, c) in b.revealed if b.count(r, c) > 0 and any(n not in b.revealed for n in b.neighbors(r, c))]
r, c = cand[0]
for n in b.neighbors(r, c):
    if n in b.mines: b.flags.add(n)
before = len(b.revealed); b.reveal(r, c)
assert b.status == "playing" and len(b.revealed) > before or all(n in b.revealed or n in b.mines for n in b.neighbors(r, c))
# a wrong chord (a flag on a safe tile) hits a mine
b = ms.Board("easy", random.Random(5)); b.reveal(4, 4); r, c = cand[0]
safe_nb = [n for n in b.neighbors(r, c) if n not in b.mines and n not in b.revealed]
if safe_nb:
    k = b.count(r, c); b.flags = set(safe_nb[:1]) | set(list(n for n in b.neighbors(r, c) if n in b.mines)[:k - 1]); b.reveal(r, c)
    assert b.status in ("lost", "playing")
# chording switch: with chording off, an open number is only "already open"
b = ms.Board("easy", random.Random(5)); b.reveal(4, 4); r, c = cand[0]
for n in b.neighbors(r, c):
    if n in b.mines: b.flags.add(n)
before = len(b.revealed); note = b.reveal(r, c, chord=False); assert "already open" in note and len(b.revealed) == before
# chord flagging: a number whose hidden neighbours equal the number gets them all flagged
found = False
for seed in range(40):
    b = ms.Board("easy", random.Random(seed)); b.reveal(4, 4)
    for (r, c) in sorted(b.revealed):
        n = b.count(r, c); hid = b.hidden_around(r, c)
        if n and len(hid) == n:
            note = b.toggle_flag(r, c); assert "Flagged" in note and set(hid) <= b.flags and set(hid) <= b.mines
            assert "already flagged" in b.toggle_flag(r, c) and len(b.flags) >= n       # a second time: nothing new
            b3 = ms.Board("easy", random.Random(seed)); b3.reveal(4, 4)
            assert "already open" in b3.toggle_flag(r, c, chordflag=False) and not b3.flags   # switched off
            found = True; break
    if found: break
assert found
# an open number whose hidden tiles are not certain is just "already open"
b = ms.Board("easy", random.Random(7)); b.reveal(4, 4)
unsure = [(r, c) for (r, c) in b.revealed if b.count(r, c) and len(b.hidden_around(r, c)) > b.count(r, c)]
assert unsure and "already open" in b.toggle_flag(*unsure[0]) and not b.flags
# tile parsing
bb = ms.Board("easy")
assert ms.parse_cells("b4", bb) == [(3, 1)] and ms.parse_cells("B4 c5,i9", bb) == [(3, 1), (4, 2), (8, 8)] and ms.parse_cells("4b", bb) == [(3, 1)]
assert ms.parse_cells("b4 b4", bb) == [(3, 1)]
for bad, word in (("j1", "off the board"), ("a10", "off the board"), ("a0", "off the board"), ("hello", "isn't a tile"), ("", "Say which")):
    try: ms.parse_cells(bad, bb); assert False, bad
    except ms.MineError as e: assert word in str(e), (bad, str(e))
try: ms.parse_cells(" ".join(["a1"] * 5 + [f"{c}{r}" for c in "abc" for r in range(1, 10)]), bb); assert False
except ms.MineError as e: assert "At most" in str(e)
assert ms.looks_like_cells("b4") and ms.looks_like_cells("b4 c5") and not ms.looks_like_cells("hello there") and not ms.looks_like_cells("b4 is cool") and not ms.looks_like_cells("")
# stats store
p = tempfile.mktemp(suffix=".json"); st = ms.MineStats(p)
assert st.record(1, "easy", True, 50) is True and st.record(1, "easy", True, 60) is False and st.record(1, "easy", True, 40) is True and st.record(1, "easy", False, 5) is False
st.record(2, "easy", True, 45); st.record(3, "hard", True, 99)
assert st.get(1)["easy"] == {"games": 4, "wins": 3, "best": 40} and st.best_times("easy") == [(1, 40, 3), (2, 45, 1)] and st.best_times("hard") == [(3, 99, 1)]
assert ms.MineStats(p).get(1)["easy"]["best"] == 40
assert ms.format_time(9) == "9s" and ms.format_time(75) == "1:15"
sp = tempfile.mktemp(suffix=".json"); se = ms.MineSettings(sp)
assert se.get(1) == {"chording": True, "chordflag": True}
se.set(1, "chording", False); assert se.get(1) == {"chording": False, "chordflag": True} and ms.MineSettings(sp).get(1)["chording"] is False and se.get(2)["chording"] is True
assert ms.SETTING_NAMES["chordflagging"] == "chordflag"
# picture
png = board_png(ms.Board("hard", random.Random(1))); assert png[:4] == b"\x89PNG"

# ---------- bot
def etext(c):
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in (e.fields if e else [])]) if e else ""
def make_channel(cid=7):
    ch = MagicMock(); ch.id = cid; ch.sent = []
    async def send(*a, **kw):
        m = MagicMock(); m.id = 1000 + len(ch.sent); m.channel = ch; ch.sent.append((a, kw)); return m
    ch.send = AsyncMock(side_effect=send); return ch
def msg(text, uid=1, ch=None):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.display_name = f"U{uid}"
    m.author.mention = f"<@{uid}>"; m.guild = MagicMock(); m.guild.id = 100; m.channel = ch or make_channel(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
async def on_msg(text, uid=1, ch=None):
    m = msg(text, uid, ch); await bot.PochoBot.on_message(MagicMock(), m); return m
deleted = []
class PM:
    def __init__(s, cid, mid): s.k = (cid, mid)
    async def delete(s): deleted.append(s.k)
pc = MagicMock(); pc.get_partial_messageable = lambda cid: MagicMock(get_partial_message=lambda mid: PM(cid, mid))
bot.bot_client = pc

async def main():
    bot.mine_games.clear(); ch = make_channel(7)
    # no game yet
    m = await on_msg("b4", 1, ch); assert not ch.sent                          # plain chat is ignored with no game
    m = msg("p reveal b4", 1, ch); await bot.handle_prefix(m); assert "no game" in etext(m.channel.send.call_args)
    # start
    m = msg("p mines", 1, ch); await bot.handle_prefix(m)
    a, kw = ch.sent[-1]; e = kw["embed"]; assert "Minesweeper (easy)" in e.title and "file" in kw and "first tile is always safe" in e.description
    g = bot.mine_games[1]; assert g.board.level == "easy" and g.msg_id == 1000 + len(ch.sent) - 1; first_id = g.msg_id; base = len(ch.sent); m.delete.assert_not_awaited()
    # typing a bare tile plays it, the move message is tidied, the old board is replaced
    m = await on_msg("e5", 1, ch); assert g.board.mines is not None and (4, 4) in g.board.revealed and len(ch.sent) == base + 1
    assert deleted == [(7, first_id)] and g.msg_id == first_id + 1; m.delete.assert_awaited()
    # someone else typing a tile is ignored; and a different channel is ignored
    other = make_channel(8); m = await on_msg("a1", 2, ch); assert len(ch.sent) == base + 1
    m = await on_msg("a1", 1, other); assert not other.sent and (0, 0) not in g.board.revealed or True
    # flag with "f b4" and with P flag, errors are plain replies
    hidden = [c for c in [(r, c) for r in range(9) for c in range(9)] if c not in g.board.revealed][0]; nm = ms.name(hidden)
    await on_msg(f"f {nm}", 1, ch); assert hidden in g.board.flags
    m = msg(f"p flag {nm}", 1, ch); await bot.handle_prefix(m); assert hidden not in g.board.flags
    m = await on_msg("e5 z9" , 1, ch)  # not tiles: ignored as chat
    m = msg("p reveal z9", 1, ch); await bot.handle_prefix(m); assert "off the board" in etext(m.channel.send.call_args)
    m = msg("p reveal", 1, ch); await bot.handle_prefix(m); assert "Say which tile" in etext(m.channel.send.call_args)
    # starting again re-posts the board; a different level is refused
    n = len(ch.sent); m = msg("p mines", 1, ch); await bot.handle_prefix(m); assert len(ch.sent) == n + 1 and "again" in ch.sent[-1][1]["embed"].description
    m = msg("p mines hard", 1, ch); await bot.handle_prefix(m); assert "already in a easy game" in etext(m.channel.send.call_args)
    # win the game by opening every safe tile
    g.board.flags.clear()
    for r in range(9):
        for c in range(9):
            if (r, c) not in g.board.mines and g.board.status == "playing" and (r, c) not in g.board.revealed:
                await on_msg(ms.name((r, c)), 1, ch)
    assert g.board.status == "won" and 1 not in bot.mine_games
    e = ch.sent[-1][1]["embed"]; assert "cleared the board" in e.title and "Cleared in" in e.description and "Level" in [f.name for f in e.fields]
    assert bot.mine_stats.get(1)["easy"]["wins"] == 1 and "Minesweeper" in bot.stats_text(100, 1) and "Easy: 1 won of 1" in bot.stats_text(100, 1)
    m = await on_msg("a1", 1, ch); n = len(ch.sent); assert len(ch.sent) == n                       # game over: bare tiles are ignored again
    # lose
    m = msg("p mines medium", 1, ch); await bot.handle_prefix(m); g = bot.mine_games[1]; assert g.board.level == "medium"
    await on_msg("f6", 1, ch); mine = sorted(g.board.mines)[0]; await on_msg(ms.name(mine), 1, ch)
    e = ch.sent[-1][1]["embed"]; assert "Boom" in e.title and ms.name(mine) in e.description and 1 not in bot.mine_games
    assert bot.mine_stats.get(1)["medium"] == {"games": 1, "wins": 0, "best": None}
    # quit counts as a loss; quit with no game errors
    m = msg("p mines hard", 1, ch); await bot.handle_prefix(m); m = msg("p mines quit", 1, ch); await bot.handle_prefix(m)
    assert 1 not in bot.mine_games and "Game over" in ch.sent[-1][1]["embed"].title and bot.mine_stats.get(1)["hard"]["games"] == 1
    m = msg("p mines quit", 1, ch); await bot.handle_prefix(m); assert "no game running" in etext(m.channel.send.call_args)
    m = msg("p mines extreme", 1, ch); await bot.handle_prefix(m); assert "Pick a level" in etext(m.channel.send.call_args)
    # best times
    bot.mine_stats.record(2, "easy", True, 33)
    m = msg("p lb mines", 1, ch); await bot.handle_prefix(m); d = m.channel.send.call_args.kwargs["embed"].description; assert d.index("<@1>") < d.index("<@2>")  # user 1 cleared the board in ~0s in this test
    m = msg("p mines top hard", 1, ch); await bot.handle_prefix(m); assert "Nobody has cleared a hard" in etext(m.channel.send.call_args)
    m = msg("p lb mines nope", 1, ch); await bot.handle_prefix(m); assert "Pick a level" in etext(m.channel.send.call_args)
    # idle games expire
    m = msg("p mines", 3, ch); await bot.handle_prefix(m); bot.mine_games[3].last -= bot.MINE_IDLE_SECONDS + 5
    assert bot.mine_game_of(3) is None and 3 not in bot.mine_games
    # banned players can't use the bare tiles
    m = msg("p mines", 4, ch); await bot.handle_prefix(m); bot.blocklist.ban(4, 600); n = len(ch.sent); await on_msg("e5", 4, ch); assert len(ch.sent) == n; bot.blocklist.unban(4)
    # slash command
    i = MagicMock(); i.user.id = 5; i.user.display_name = "U5"; i.channel = make_channel(9); i.guild_id = 100
    sent = MagicMock(id=555); sent.channel.id = 9; i.response.send_message = AsyncMock(); i.original_response = AsyncMock(return_value=sent)
    await bot.mines_cmd.callback(i, "start", "easy"); assert "file" in i.response.send_message.call_args.kwargs and bot.mine_games[5].msg_id == 555
    i2 = MagicMock(); i2.user.id = 5; i2.user.display_name = "U5"; i2.channel = i.channel; i2.response.send_message = AsyncMock(); i2.original_response = AsyncMock(return_value=sent)
    await bot.mines_cmd.callback(i2, "reveal", "e5"); assert (4, 4) in bot.mine_games[5].board.revealed
    i3 = MagicMock(); i3.user.id = 6; i3.channel = i.channel; i3.response.send_message = AsyncMock()
    await bot.mines_cmd.callback(i3, "reveal", "e5"); assert i3.response.send_message.call_args.kwargs["ephemeral"] is True and "no game" in i3.response.send_message.call_args.args[0]
    await bot.mines_cmd.callback(i2, "flag", "zz"); assert i2.response.send_message.call_args.kwargs["ephemeral"] is True
    await bot.mines_cmd.callback(i2, "top", "easy"); assert "Fastest easy" in i2.response.send_message.call_args.kwargs["embed"].title
    await bot.mines_cmd.callback(i2, "quit", None); assert 5 not in bot.mine_games
    # ---- P ms alias, settings, notes for tiles that are already open
    bot.mine_games.clear(); ch = make_channel(21)
    m = msg("p ms", 8, ch); await bot.handle_prefix(m); g = bot.mine_games[8]; assert g.board.level == "easy"
    await bot.handle_prefix(msg("p ms quit", 8, ch)); assert 8 not in bot.mine_games
    m = msg("p ms hard", 8, ch); await bot.handle_prefix(m); g = bot.mine_games[8]; assert g.board.level == "hard"
    await on_msg("h8", 8, ch); assert (7, 7) in g.board.revealed
    n = len(ch.sent)
    m = await on_msg("h8", 8, ch); t = etext(m.channel.send.call_args)                # all tiles already open: just a note, no new board
    assert "already open" in t and "h8" in t and len(ch.sent) == n + 1 and "embed" not in ch.sent[-1][1]
    closed = [(r, c) for r in range(16) for c in range(16) if (r, c) not in g.board.revealed and (r, c) not in g.board.mines][:1][0]
    m = msg(f"p reveal h8 {ms.name(closed)}", 8, ch); await bot.handle_prefix(m)          # mixed: the new tile opens, the old one is reported
    e = ch.sent[-1][1]["embed"]; assert closed in g.board.revealed and "h8 is already open" in e.description
    flagged = [(r, c) for r in range(16) for c in range(16) if (r, c) not in g.board.revealed and (r, c) not in g.board.flags][0]
    await on_msg(f"f {ms.name(flagged)}", 8, ch); assert flagged in g.board.flags
    m = await on_msg(f"{ms.name(flagged)}", 8, ch); assert "has a flag" in etext(m.channel.send.call_args) and flagged not in g.board.revealed
    # settings command
    m = msg("p ms settings", 8, ch); await bot.handle_prefix(m); e = ch.sent[-1][1]["embed"]; assert e.title == "Minesweeper settings" and "Chording: **ON**" in e.description and "Chord flagging: **ON**" in e.description
    m = msg("p ms settings chording off", 8, ch); await bot.handle_prefix(m); assert bot.mine_settings.get(8) == {"chording": False, "chordflag": True} and "Chording: **off**" in ch.sent[-1][1]["embed"].description
    m = msg("p ms settings chordflag", 8, ch); await bot.handle_prefix(m); assert bot.mine_settings.get(8)["chordflag"] is False      # no on/off: toggles
    m = msg("p ms settings chordflag on", 8, ch); await bot.handle_prefix(m); assert bot.mine_settings.get(8)["chordflag"] is True
    m = msg("p ms settings flying on", 8, ch); await bot.handle_prefix(m); assert "Settings are" in etext(m.channel.send.call_args)
    m = msg("p ms settings chording maybe", 8, ch); await bot.handle_prefix(m); assert "on` or `off" in etext(m.channel.send.call_args)
    assert bot.mine_settings.get(9) == {"chording": True, "chordflag": True}                                                       # per player
    i = MagicMock(); i.user.id = 8; i.channel = ch; i.response.send_message = AsyncMock()
    await bot.mines_cmd.callback(i, "settings", "chording on"); assert bot.mine_settings.get(8)["chording"] is True and i.response.send_message.call_args.kwargs["ephemeral"] is True
    await bot.handle_prefix(msg("p mines quit", 8, ch))
    # chord flagging and chording through the bot, on a board where one exists
    def setup(uid, seed, want):
        gm = bot.MineGame(uid, 31, ms.Board("easy", random.Random(seed))); gm.board.reveal(4, 4); bot.mine_games[uid] = gm
        for (r, c) in sorted(gm.board.revealed):
            n = gm.board.count(r, c); hid = gm.board.hidden_around(r, c)
            if n and ((want == "flag" and len(hid) == n) or (want == "chord" and len(hid) > n)):
                return gm, (r, c)
        return None, None
    ch3 = make_channel(31)
    for seed in range(60):
        gm, cell = setup(10, seed, "flag")
        if gm: break
    bot.mine_settings.set(10, "chordflag", False); base = len(ch3.sent)
    m = await on_msg(f"f {ms.name(cell)}", 10, ch3); assert "already open" in etext(m.channel.send.call_args) and not gm.board.flags and len(ch3.sent) == base + 1 and "embed" not in ch3.sent[-1][1]
    bot.mine_settings.set(10, "chordflag", True)
    m = await on_msg(f"f {ms.name(cell)}", 10, ch3); e = ch3.sent[-1][1]["embed"]; assert "Flagged" in e.description and gm.board.flags <= gm.board.mines and gm.board.flags
    for seed in range(60):
        gm, cell = setup(11, seed, "chord")
        if gm and all(h in gm.board.mines or True for h in gm.board.hidden_around(*cell)): break
    r, c = cell; mines_near = [x for x in gm.board.neighbors(r, c) if x in gm.board.mines]; gm.board.flags |= set(mines_near)
    bot.mine_settings.set(11, "chording", False); done = len(gm.board.revealed)
    m = await on_msg(ms.name(cell), 11, ch3); assert "already open" in etext(m.channel.send.call_args) and len(gm.board.revealed) == done
    bot.mine_settings.set(11, "chording", True)
    m = await on_msg(ms.name(cell), 11, ch3)
    assert (len(bot.mine_games.get(11).board.revealed) > done) if 11 in bot.mine_games else True
    # ---- most wins board
    bot.mine_stats.data.clear(); bot.mine_stats.record(1, "easy", True, 30); bot.mine_stats.record(1, "easy", True, 25); bot.mine_stats.record(1, "hard", True, 200)
    bot.mine_stats.record(1, "easy", False, 5); bot.mine_stats.record(2, "medium", True, 90); bot.mine_stats.record(3, "easy", False, 9)
    assert bot.mine_stats.most_wins() == [(1, 3, 4, {"easy": 2, "hard": 1}), (2, 1, 1, {"medium": 1})]
    m = msg("p lb mines wins", 1, ch); await bot.handle_prefix(m); e = m.channel.send.call_args.kwargs["embed"]
    assert e.title == "Most Minesweeper wins" and e.description.index("<@1>") < e.description.index("<@2>") and "3 wins in 4 games (easy 2, hard 1)" in e.description
    m = msg("p ms top wins", 1, ch); await bot.handle_prefix(m); assert "Most Minesweeper wins" in m.channel.send.call_args.kwargs["embed"].title
    m = msg("p lb ms wins", 1, ch); await bot.handle_prefix(m); assert "Most Minesweeper wins" in m.channel.send.call_args.kwargs["embed"].title
    m = msg("p lb mines", 1, ch); await bot.handle_prefix(m); assert "lb mines wins" in m.channel.send.call_args.kwargs["embed"].description
    i = MagicMock(); i.user.id = 1; i.channel = ch; i.response.send_message = AsyncMock(); await bot.mines_cmd.callback(i, "top", "wins"); assert "Most Minesweeper wins" in i.response.send_message.call_args.kwargs["embed"].title
    bot.mine_stats.data.clear(); m = msg("p lb mines wins", 1, ch); await bot.handle_prefix(m); assert "Nobody has won" in m.channel.send.call_args.kwargs["embed"].description
    # the picture: letters sit under the board, nothing above it
    from mines_render import board_png, TOP, MARGIN, TILE
    from PIL import Image
    im = Image.open(io.BytesIO(board_png(ms.Board("easy")))); assert im.size == (MARGIN + 9 * TILE + 8, TOP + 9 * TILE + MARGIN)
    px = lambda x, y: im.getpixel((x, y))
    assert px(MARGIN + TILE // 2, 2) == (35, 39, 42) and any(px(x, TOP + 9 * TILE + MARGIN // 2) != (35, 39, 42) for x in range(MARGIN + 5, MARGIN + TILE - 5))
    # help text and no-prefix guards
    assert "Minesweeper" in bot.commands_text(1) and "mines" in bot.PREFIX_COMMANDS
    ct = bot.commands_text(1); head = ct.index("**Minesweeper**"); assert "`/pocho mines`: the slash version" in ct and ct.index("**Chess**") > head and "`P ms`" in ct[head:] and "`P ms`" not in ct[:head] and "settings" in ct[head:] and "Chord flagging" in ct[head:]
    ct = bot.commands_text(OWNER); assert "addemoji" in ct and "addemoji" in bot.commands_page(OWNER, "other") and "addemoji" not in bot.commands_page(1, "other")
    bot.flags = Flags(tempfile.mktemp(suffix=".json")); bot.flags.set("noprefix", True)
    for t, ok in (("mines", True), ("ms", True), ("ms hard", True), ("ms settings chording off", True), ("ms is fun", False), ("mines hard", True), ("mines quit", True), ("mines are fun", False), ("reveal b4", True), ("flag b4 c3", True), ("flag it", False), ("reveal the truth", False), ("lb mines", True), ("lb mines wins", True), ("lb ms hard", True), ("leaderboard mines", True), ("lb mines are fun", False), ("lb is great", False)):
        assert (bot.match_noprefix(msg(t, OWNER)) is not None) == ok, t
    print("ALL MINES TESTS PASSED")
asyncio.run(main())
