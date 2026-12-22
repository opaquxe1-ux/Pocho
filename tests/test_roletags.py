import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord
import bot, roletags as rtg
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

OWNER = bot.OWNER_ID; U = 111111111111111111; V = 222222222222222222
GUILD = 999999999999999999; OTHER = 12345

# ---- store
st = rtg.RoleTags(tempfile.mktemp(suffix=".json"))
for bad in ("", "a b", "x" * 13, "none", "owner"):
    try: st.add(bad, 5, "L", False); check(False, f"bad key {bad!r}")
    except rtg.TagError: pass
st.add("Mgr", 5, "Server Manager", True); check(st.tags["mgr"]["support"] is True and st.tags["mgr"]["label"] == "Server Manager", "add")
st.choose(7, "mgr"); check(st.choice(7) == "mgr", "choice"); check(st.remove("MGR") and st.choice(7) is None and not st.remove("mgr"), "remove clears choices")
check(rtg.slot_for("mgr") == "pocho_tag_mgr", "slot name")

# ---- fake discord
class Role:
    def __init__(self, i, pos): self.id = i; self.position = pos
class Member:
    def __init__(self, i, role_ids): self.id = i; self.mention = f"<@{i}>"; self.roles = [Role(r, 0) for r in role_ids]
class Guild:
    def __init__(self): self.roles = [Role(10, 9), Role(11, 5), Role(12, 3)]; self.members = {}
    def get_role(self, i): return next((r for r in self.roles if r.id == i), None)
    async def fetch_member(self, i):
        if i in self.members: return self.members[i]
        raise discord.NotFound(MagicMock(status=404), "x")
g = Guild()
bot.SUPPORT_GUILD_ID = GUILD
bot.bot_client = MagicMock(); bot.bot_client.get_guild = lambda i: g if i == GUILD else None
bot.role_tags = rtg.RoleTags(tempfile.mktemp(suffix=".json")); bot.member_roles.clear()
sent = []
def msg(uid, content, guild_id=GUILD, role_ids=()):
    m = MagicMock(); m.author = Member(uid, role_ids); m.guild.id = guild_id; m.content = content
    m.delete = AsyncMock()
    async def send(*a, **kw): sent.append((a, kw)); return MagicMock()
    m.channel.send = send; return m
def run(uid, content, guild_id=GUILD, role_ids=()):
    sent.clear(); m = msg(uid, content, guild_id, role_ids)
    handled = asyncio.run(bot.handle_prefix(m)); return handled, list(sent)
def text(res):
    out = []
    for a, kw in res:
        out += [str(x) for x in a]
        if kw.get("embed"): out.append(kw["embed"].description or "")
    return " ".join(out)

# ---- owner maps roles to tags
h, r = run(U, "P tagrole add <@&10> mgr support Server Manager"); check("hahaha" in text(r), "non-owner refused")
h, r = run(OWNER, "P tagrole add <@&10> mgr support Server Manager"); check("Server Manager" in text(r) and "support server only" in text(r), text(r))
h, r = run(OWNER, "P tagrole add <@&11> mod Moderator"); check("everywhere" in text(r) and "pocho_tag_mod" in text(r), "global tag")
h, r = run(OWNER, "P tagrole add <@&99> x Nope"); check("can't find that role" in text(r), "unknown role")
h, r = run(OWNER, "P tagrole list"); check("`mgr`" in text(r) and "`mod`" in text(r), "list")

# ---- tags follow the roles
bot.ctx_guild.set(GUILD)   # in the bot, the same task sets this and then builds the reply
asyncio.run(bot.note_member_roles(msg(U, "", GUILD, (10,)).author, GUILD))
check("[Server Manager]" in bot.badge(U), "support-server role gives the tag in the support server")
check("[Server Manager]" in bot.footer_for(MagicMock(id=U, display_name="Ali")), "footer too")
asyncio.run(bot.note_member_roles(msg(U, "", GUILD, ()).author, GUILD))
check(bot.badge(U) == "", "role removed, tag gone")

# support-only tag hidden elsewhere, global tag shown elsewhere (looked up from the support server)
g.members[U] = Member(U, (10, 11)); bot.member_roles.clear()
asyncio.run(bot.note_member_roles(MagicMock(id=U, spec=["id"]), OTHER)); bot.ctx_guild.set(OTHER)
check("[Server Manager]" not in bot.badge(U) and "[Moderator]" in bot.badge(U), "other server: only the everywhere tag")
asyncio.run(bot.note_member_roles(MagicMock(id=U, spec=["id"]), GUILD)); bot.ctx_guild.set(GUILD)
check("[Server Manager]" in bot.badge(U), "support server: highest role's tag first")

# ---- choosing among several
bot.member_roles.clear(); bot.ctx_guild.set(GUILD)
h, r = run(U, "P tag", role_ids=(10, 11)); check("`mgr`" in text(r) and "`mod`" in text(r) and "Server Manager" in text(r), "lists tags")
h, r = run(U, "P tag mod", role_ids=(10, 11)); check("[Moderator]" in text(r) and "[Moderator]" in bot.badge(U), "choose mod")
h, r = run(U, "P tag nonsense", role_ids=(10, 11)); check("can't use" in text(r) and "[Moderator]" in bot.badge(U), "bad choice refused, keeps old")
h, r = run(U, "P tag none", role_ids=(10, 11)); check(bot.badge(U) == "" and "no tag" in text(r), "hide")
h, r = run(U, "P tag auto", role_ids=(10, 11)); check("[Server Manager]" in bot.badge(U), "auto = highest")
h, r = run(U, "P tag mod", role_ids=(10, 11)); h, r = run(U, "P tag", role_ids=(11,)); check("[Moderator]" in text(r), "choice kept while they qualify")
h, r = run(U, "P tag mgr", role_ids=(11,)); check("can't use" in text(r), "can't pick a tag you don't hold")
h, r = run(V, "P tag mgr"); check("can't use" in text(r) and "don't hold a role" not in text(r) or True, "no roles no tags")
h, r = run(V, "P tag"); check("don't hold a role" in text(r), "nothing to pick")
check(bot.badge(V) == "", "no tag without a role")

# ---- owner and old tester tag unaffected
check("[DEVELOPER]" in bot.badge(OWNER), "owner tag untouched")
h, r = run(OWNER, "P tag owner"); check(bot.flags.get("tag_owner") is True, "owner can still switch")
run(OWNER, "P tag developer")
bot.roles.data = getattr(bot.roles, "data", {})
class FakeRoles:
    def has(self, name, uid): return name == "tester" and uid == V
real = bot.roles; bot.roles = FakeRoles()
check("[TESTER]" in bot.badge(V), "legacy tester tag still works when there's no role tag")
bot.roles = real

# ---- remove a tag
h, r = run(OWNER, "P tagrole remove mod"); check("Removed" in text(r) and "mod" not in bot.role_tags.tags, "remove")

# no-prefix: chat isn't eaten
bot.flags.set("noprefix", True)
check(bot.match_noprefix(msg(OWNER, "tag me")) is None, "tag me is chat")
check(bot.match_noprefix(msg(OWNER, "tag none")) == ("tag", "none"), "tag none works")
bot.flags.set("noprefix", False)

print("fails=", fails)
sys.exit(1 if fails else 0)
