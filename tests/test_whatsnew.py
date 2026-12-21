import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, os, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
src = open(_os.path.join(_HERE, "test_chess.py")).read()
exec(src[:src.index("def play(")])
exec(src[src.index("# ---------- bot"):src.index("async def main():")])
import whatsnew as wn
E = [{"version": "3", "title": "c", "sections": []}, {"version": "2", "title": "b", "sections": []}, {"version": "1", "title": "a", "sections": []}]
assert [e["version"] for e in wn.new_entries(None, E)] == ["3"]            # never announced: just the latest
assert [e["version"] for e in wn.new_entries("3", E)] == []                # up to date
assert [e["version"] for e in wn.new_entries("1", E)] == ["3", "2"]        # skipped two releases
assert [e["version"] for e in wn.new_entries("zzz", E)] == ["3"]           # unknown: latest only
many = [{"version": str(n), "title": "", "sections": []} for n in range(9, 0, -1)]
assert len(wn.new_entries("1", many)) == 3
p = tempfile.mktemp(suffix=".json"); assert wn.load_seen(p) is None; wn.save_seen(p, "2"); assert wn.load_seen(p) == "2"
open(p, "w").write("garbage"); assert wn.load_seen(p) is None
assert wn.ENTRIES[0]["version"] != wn.ENTRIES[1]["version"]
for e in bot.whatsnew_embeds(wn.ENTRIES):                                   # every real entry fits Discord's limits
    assert len(e.title) <= 256 and len(e.fields) <= 25 and all(len(f.value) <= 1024 and len(f.name) <= 256 for f in e.fields) and len(e) <= 6000

async def main():
    bot.WHATSNEW_PATH = tempfile.mktemp(suffix=".json"); bot.RESTART_PATH = tempfile.mktemp(suffix=".json")
    ch = make_channel(7); client = MagicMock(); client.get_channel = lambda c: ch
    # a restart/update leaves a marker; the bot says it's back and posts what's new, once
    open(bot.RESTART_PATH, "w").write("7"); await bot.announce_back_online(client)
    assert ch.sent[0][0][0] == "✅ Back online." and len(ch.sent) == 2
    emb = ch.sent[1][1]["embeds"]; assert len(emb) == 1 and emb[0].title.startswith("🆕 What's new in Pocho " + wn.ENTRIES[0]["version"]) and len(emb[0].fields) >= 1
    assert wn.load_seen(bot.WHATSNEW_PATH) == wn.ENTRIES[0]["version"]
    open(bot.RESTART_PATH, "w").write("7"); await bot.announce_back_online(client)      # same version again: only "Back online"
    assert len(ch.sent) == 3 and ch.sent[2][0][0] == "✅ Back online."
    await bot.announce_back_online(client); assert len(ch.sent) == 3                      # no marker (plain redeploy): nothing
    wn.save_seen(bot.WHATSNEW_PATH, "1.3"); open(bot.RESTART_PATH, "w").write("7"); await bot.announce_back_online(client)
    assert [e.title.split()[5] for e in ch.sent[-1][1]["embeds"]] == [x["version"] + ":" for x in wn.ENTRIES[:wn.ENTRIES.index(next(y for y in wn.ENTRIES if y["version"] == "1.3"))]][:3]
    # P whatsnew for anyone
    m = msg("p whatsnew", 3, ch); await bot.handle_prefix(m); assert m.channel.send.call_args.kwargs["embeds"][0].title.startswith("🆕")
    m = msg("p changelog", 3, ch); await bot.handle_prefix(m); assert m.channel.send.call_args.kwargs["embeds"]
    assert "`P whatsnew`" in bot.commands_text(3)
    print("ALL WHATSNEW TESTS PASSED")
asyncio.run(main())
