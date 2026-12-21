import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, io, os, sys, tempfile, zipfile, shutil
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot, updater as U
from moderation import Blocklist, Flags
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
OWNER = bot.OWNER_ID
SRC = _ROOT

def make_zip(files, wrap="Pocho-abc123"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items(): z.writestr(f"{wrap}/{n}", d)
    return b.getvalue()
def repo_files():
    return {n: open(os.path.join(SRC, n), "rb").read() for n in os.listdir(SRC) if n.endswith(".py") or n == "requirements.txt"}

# ---- zip reading: only top-level source files are accepted
z = make_zip({"bot.py": "x=1", "../evil.py": "bad", "sub/deep.py": "no", "README.md": "no", "game.py": "y=2", "notes.txt": "no"})
got = U.Updater.read_zip(z); assert set(got) == {"bot.py", "game.py"}, got
try: U.Updater.read_zip(make_zip({"game.py": "y"})); assert False
except U.UpdateError as e: assert "bot.py" in str(e)
try: U.Updater.read_zip(b"not a zip"); assert False
except U.UpdateError: pass

# ---- changed / check_loads / install with a real copy of the code
d = tempfile.mkdtemp(); [shutil.copy(os.path.join(SRC, n), d) for n in os.listdir(SRC) if n.endswith(".py")]
up = U.Updater("o/r", "tok", "main", d); files = repo_files()
assert up.changed(files) == ["requirements.txt"] or up.changed(files) == []        # same code: nothing to install
up.check_loads(files)                                                               # current code loads fine
bad = dict(files); bad["game.py"] = b"def broken(:\n"
try: up.check_loads(bad); assert False
except U.UpdateError as e: assert "doesn't load" in str(e) and "tok" not in str(e)
new = dict(files); new["game.py"] = files["game.py"] + b"\n# changed\n"
names = up.changed(new); assert "game.py" in names
up.install(new, names); assert open(os.path.join(d, "game.py"), "rb").read() == new["game.py"]
assert not [n for n in os.listdir(d) if n.endswith(".new")]
# disabled without a token
assert not U.Updater("o/r", "", "main", d).enabled
try: U.Updater("o/r", "", "main", d).update_sync(); assert False
except U.UpdateError as e: assert "UPDATE_TOKEN" in str(e)
# update_sync end to end with a fake download
up2 = U.Updater("o/r", "tok", "main", d); up2.download = lambda: bad
try: up2.update_sync(); assert False
except U.UpdateError: pass
assert open(os.path.join(d, "game.py"), "rb").read() == new["game.py"]            # broken update left files alone
up2.download = lambda: files; assert up2.update_sync() == ["game.py"]               # good update restores

# ---- the owner commands
def msg(text, uid=OWNER, cid=7):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.guild.id = 100; m.channel.id = cid; m.channel.send = AsyncMock(); m.delete = AsyncMock()
    m.channel.permissions_for = MagicMock(return_value=MagicMock(manage_messages=False)); return m
def said(m): return m.channel.send.call_args.args[0] if m.channel.send.call_args and m.channel.send.call_args.args else ""

async def main():
    marker = tempfile.mktemp(); bot.RESTART_PATH = marker
    calls = []; bot.restart_process = lambda: calls.append("exec")
    bot.bot_client = MagicMock(); bot.bot_client.close = AsyncMock()
    bot.backup = MagicMock(enabled=False)
    # not the owner
    m = msg("p restart", uid=42); await bot.handle_prefix(m); assert "hahahahaha" in said(m) and not calls
    m = msg("p update", uid=42); await bot.handle_prefix(m); assert "hahahahaha" in said(m) and not calls
    # plain restart
    bot._restarting = False; bot.sessions.clear()
    m = msg("p restart"); await bot.handle_prefix(m)
    assert calls == ["exec"] and "Restarting" in said(m) and open(marker).read() == "7"; bot.bot_client.close.assert_awaited()
    # a second restart while one is under way
    m = msg("p restart"); await bot.handle_prefix(m); assert calls == ["exec"] and "Already" in said(m)
    # back-online notice, then the marker is gone
    ch = MagicMock(); ch.send = AsyncMock(); cl = MagicMock(); cl.get_channel = MagicMock(return_value=ch)
    await bot.announce_back_online(cl); ch.send.assert_awaited(); assert "Back online" in ch.send.call_args_list[0].args[0] and "embeds" in ch.send.call_args_list[-1].kwargs and not os.path.exists(marker)
    await bot.announce_back_online(cl); assert ch.send.await_count == 2   # back online + what's new, nothing more without a marker
    # running games block a plain restart, force overrides
    bot._restarting = False; calls.clear()
    live = MagicMock(); live.game = object(); bot.sessions[7] = live
    m = msg("p restart"); await bot.handle_prefix(m); assert not calls and "restart force" in said(m)
    m = msg("p restart force"); await bot.handle_prefix(m); assert calls == ["exec"]
    # update: nothing new / installed / error / games running
    bot._restarting = False; calls.clear(); bot.sessions.clear()
    bot.updater = MagicMock(); bot.updater.update_sync = lambda: []
    m = msg("p update"); await bot.handle_prefix(m); assert "up to date" in said(m) and not calls
    bot.updater.update_sync = lambda: ["bot.py", "game.py"]
    m = msg("p update"); await bot.handle_prefix(m); assert "Installed bot.py, game.py" in said(m) and calls == ["exec"]
    bot._restarting = False; calls.clear()
    def boom(): raise U.UpdateError("GitHub answered 404.")
    bot.updater.update_sync = boom
    m = msg("p update"); await bot.handle_prefix(m); assert "404" in said(m) and not calls
    bot.updater.update_sync = lambda: (_ for _ in ()).throw(RuntimeError("secret-token-xyz"))
    m = msg("p update"); await bot.handle_prefix(m); assert "RuntimeError" in said(m) and "secret" not in said(m) and not calls
    bot.updater.update_sync = lambda: ["bot.py"]; bot.sessions[7] = live
    m = msg("p update"); await bot.handle_prefix(m); assert "game(s) are running" in said(m) and not calls
    bot.sessions.clear()
    # a failing relaunch exits cleanly instead of hanging
    def nope(): raise OSError("x")
    bot.restart_process = nope; bot._restarting = False
    try: await bot.handle_prefix(msg("p restart")); assert False
    except SystemExit: pass
    # no-prefix mode: only a lone "restart"/"update" (or "restart force") counts, never a sentence
    bot.flags = Flags(tempfile.mktemp(suffix=".json")); bot.flags.set("noprefix", True)
    for t, ok in (("restart", True), ("update", True), ("restart force", True), ("restart soon", False), ("update me on it", False), ("restart the game please", False)):
        assert (bot.match_noprefix(msg(t)) is not None) == ok, t
    assert "restart" in bot.OWNER_HELP and "update" in bot.OWNER_HELP
    print("ALL RESTART TESTS PASSED")
asyncio.run(main())
