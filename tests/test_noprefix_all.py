# Every command shown in the help pages must also work when the owner's no-prefix mode is on.
import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import re, sys
from unittest.mock import MagicMock
sys.path.insert(0, _ROOT)
import bot
bot.flags.set("noprefix", True)
bot.custom_roles.data = {"roles": {"1": {"name": "t", "shortcut": "x", "owner": 1, "co": [], "wearers": []}}}   # the help says "x"
P = str(bot.PREFIX)
text = bot.commands_text(bot.OWNER_ID) + "\n" + bot.OWNER_HELP
fails = 0
cmds = set()
for s in set(re.findall(r"`([^`]+)`", text)):
    if s.startswith(P):
        body = re.sub(r"\[[^\]]*\]", "", s[len(P):]).strip()
        body = re.sub(r"(\w+)\|[\w|]+", r"\1", body)
        body = (body.replace("#channel", "<#123456789012345678>").replace("<country>", "germany").replace("<name>", "x").replace("@user", "<@123456789012345678>")
                .replace("@role", "<@&123456789012345678>").replace("<custom emoji>", "<:a:123456789012345678>"))
        cmds.add(body)
skip = {"enable ...", "tag x"}            # placeholders from the help text, not real commands
for body in sorted(cmds - skip):
    m = MagicMock(); m.author.id = bot.OWNER_ID; m.content = body
    r = bot.match_noprefix(m)
    if r is None or r[0] != body.split()[0].lower():
        fails += 1; print("FAIL no-prefix does not run:", body)
need_args = {"reveal", "flag", "move", "role", "nuke", "timed", "disable", "enable"}
for c in sorted(bot.PREFIX_COMMANDS | bot.OWNER_COMMANDS | bot.EMOJI_COMMANDS):
    if c in need_args: continue
    m = MagicMock(); m.author.id = bot.OWNER_ID; m.content = c
    if bot.match_noprefix(m) is None: fails += 1; print("FAIL bare command not matched:", c)
for chat in ("tag me", "debug this is broken", "chess history please now", "role models are great"):
    m = MagicMock(); m.author.id = bot.OWNER_ID; m.content = chat
    if bot.match_noprefix(m) is not None: fails += 1; print("FAIL chat taken as a command:", chat)
print("checked", len(cmds), "help commands; fails=", fails)
sys.exit(1 if fails else 0)
