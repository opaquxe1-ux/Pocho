import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, base64, hashlib, os, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import bot
from backup import Backup, BackupError

class FakeHub(Backup):
    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.repo_files = {}; self.calls = []; self.fail = None
    def _request(self, method, name, body=None, raw=False):
        self.calls.append((method, name, raw))
        if self.fail: raise BackupError(self.fail)
        if method == "GET":
            if name not in self.repo_files: return None
            return self.repo_files[name] if raw else {"sha": hashlib.sha1(self.repo_files[name]).hexdigest()}
        assert method == "PUT" and body["message"].startswith("Backup ")
        if name in self.repo_files: assert body["sha"] == hashlib.sha1(self.repo_files[name]).hexdigest()
        else: assert "sha" not in body
        self.repo_files[name] = base64.b64decode(body["content"]); return {}

d = tempfile.mkdtemp()
paths = [os.path.join(d, n) for n in ("blocklist.json", "roles.json", "game_history.jsonl")]
b = FakeHub("me/backup", "tok", paths)
assert b.enabled and not Backup("", "t", paths).enabled and not Backup("r", "", paths).enabled
# first upload: only files that exist
open(paths[0], "w").write('{"blacklist": [7]}'); open(paths[2], "w").write('{"x":1}\n')
assert sorted(b.backup_sync()) == ["blocklist.json", "game_history.jsonl"] and "roles.json" not in b.repo_files
# nothing changed -> no GitHub calls at all
b.calls.clear(); assert b.backup_sync() == [] and b.calls == []
# change one file -> only that one is uploaded (with the old sha)
open(paths[2], "a").write('{"x":2}\n'); assert b.backup_sync() == ["game_history.jsonl"] and b.repo_files["game_history.jsonl"].count(b"\n") == 2
# force re-uploads nothing new if identical in repo
assert b.backup_sync(force=True) == []
# a fresh process (no memory of hashes) sees identical repo content and doesn't re-commit
b2 = FakeHub("me/backup", "tok", paths); b2.repo_files = dict(b.repo_files); assert b2.backup_sync() == []
# wiped host: restore brings the files back (and only missing ones)
for p in paths: 
    if os.path.exists(p): os.unlink(p)
open(paths[1], "w").write('{"emojis": [1]}')            # one file survived
b3 = FakeHub("me/backup", "tok", paths); b3.repo_files = dict(b.repo_files)
assert sorted(b3.restore_missing()) == ["blocklist.json", "game_history.jsonl"]
assert open(paths[0]).read() == '{"blacklist": [7]}' and open(paths[1]).read() == '{"emojis": [1]}'
assert open(paths[2]).read().count("\n") == 2
assert b3.backup_sync() == ["roles.json"]                # only the surviving, never-uploaded file goes up; restored ones do not
# errors
b4 = FakeHub("me/backup", "tok", paths); b4.fail = "GitHub answered 403."
try: b4.backup_sync(); raise SystemExit("should fail")
except BackupError: pass
assert b4.restore_missing() == []                           # restore never raises
off = Backup(None, None, paths); assert off.restore_missing() == []
try: off.backup_sync(); raise SystemExit("should fail")
except BackupError as e: assert "BACKUP_REPO" in str(e)
# the token is never part of an error message
import urllib.error, urllib.request
real = Backup("me/backup", "SECRET-TOKEN", paths)
def boom(*a, **k): raise urllib.error.HTTPError("u", 403, "no", {}, None)
orig = urllib.request.urlopen; urllib.request.urlopen = boom
try: real._request("GET", "x")
except BackupError as e: assert "SECRET" not in str(e) and "403" in str(e)
def boom2(*a, **k): raise urllib.error.URLError("dns")
urllib.request.urlopen = boom2
try: real._request("GET", "x")
except BackupError as e: assert "SECRET" not in str(e) and "reach" in str(e)
urllib.request.urlopen = orig
print("backup core OK")

# owner command
def msg(text, uid):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.guild = MagicMock(); m.channel.id = 1; m.channel.send = AsyncMock(); m.delete = AsyncMock(); return m
async def main():
    bot.backup = FakeHub("me/backup", "tok", paths); bot.backup.repo_files = {}
    m = msg("p backup", bot.OWNER_ID); await bot.handle_prefix(m)
    assert "Backed up" in m.channel.send.call_args.args[0] and "roles.json" in m.channel.send.call_args.args[0]
    bot.backup.fail = "GitHub answered 403."; m = msg("p backup", bot.OWNER_ID); await bot.handle_prefix(m); assert "❌ GitHub answered 403" in m.channel.send.call_args.args[0]
    m = msg("p backup", 5); await bot.handle_prefix(m); assert "loser" in m.channel.send.call_args.args[0]
    bot.backup = Backup(None, None, paths); m = msg("p backup", bot.OWNER_ID); await bot.handle_prefix(m); assert "BACKUP_REPO" in m.channel.send.call_args.args[0]
    print("ALL BACKUP TESTS PASSED")
asyncio.run(main())
