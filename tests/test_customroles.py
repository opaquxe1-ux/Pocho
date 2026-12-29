import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord
import bot, customroles as crl
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json")); bot.prefix_enabled = True
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)

OWNER = bot.OWNER_ID; A, B, C, D = 111111111111111111, 222222222222222222, 333333333333333333, 444444444444444444
GUILD = 999999999999999999

# ---- store
st = crl.CustomRoles(tempfile.mktemp(suffix=".json"))
st.create(1, "test123", "T", A)
check(st.get(1)["shortcut"] == "t", "shortcut lowercased")
for bad in ("", "a b", "x" * 13, "create", "list", "ä"):
    try: crl.clean_shortcut(bad); check(False, f"bad shortcut {bad!r}")
    except crl.RoleError: pass
try: st.create(2, "other", "t", A); check(False, "same owner same shortcut")
except crl.RoleError: pass
st.create(2, "other", "t", B); check(True, "another owner may reuse it")
check(st.find(A, "T")[0] == 1 and st.find(B, "t")[0] == 2 and st.find(C, "t") is None, "find per person")
check(st.add_coowner(1, C) and not st.add_coowner(1, C), "coowner added once")
try: st.add_coowner(1, A); check(False, "owner can't be co")
except crl.RoleError: pass
check(st.level(C, 1) == "co" and st.level(C, 2) is None, "levels")
try: st.add_coowner(1, B); check(False, "co with clashing shortcut")
except crl.RoleError: pass
st.add_wearer(1, D); st.transfer(1, C)
e = st.get(1); check(e["owner"] == C and e["wearers"] == [D] and C not in e["co"], "transfer keeps wearers, promotes co")
check(st.level(A, 1) is None, "old owner has nothing after transfer")
check(st.clear_wearers(1) == [D] and st.get(1)["wearers"] == [], "clear wearers")
st2 = crl.CustomRoles(st.path); check(st2.get(1)["owner"] == C, "persists")
check(st.forget_missing({2}) == [1] and st.get(1) is None, "forget deleted roles")

# ---- fake discord
class Role:
    def __init__(self, i, name): self.id = i; self.name = name; self.mention = f"<@&{i}>"; self.members = []; self.deleted = False
    async def delete(self, reason=None): self.deleted = True
class Member:
    def __init__(self, i, bot_=False): self.id = i; self.roles = []; self.bot = bot_
    async def add_roles(self, r, reason=None): self.roles.append(r); r.members.append(self)
    async def remove_roles(self, r, reason=None): self.roles.remove(r); r.members.remove(self)
class Guild:
    def __init__(self):
        self.members = {x: Member(x) for x in (OWNER, A, B, C, D)}; self.members[555] = Member(555, True)
        self.roles = [Role(1, "everyone")]; self.next = 100
    def get_member(self, i): return self.members.get(i)
    async def fetch_member(self, i):
        if i in self.members: return self.members[i]
        raise discord.NotFound(MagicMock(status=404), "x")
    def get_role(self, i): return next((r for r in self.roles if r.id == i), None)
    async def create_role(self, **kw):
        self.next += 1; r = Role(self.next, kw["name"]); self.roles.append(r); return r
g = Guild()
bot.SUPPORT_GUILD_ID = GUILD
bot.custom_roles = crl.CustomRoles(tempfile.mktemp(suffix=".json"))
bot.bot_client = MagicMock(); bot.bot_client.get_guild = lambda i: g if i == GUILD else None
bot.asyncio.sleep = AsyncMock()
sent = []
def msg(uid, content, guild_id=GUILD):
    m = MagicMock(); m.author.id = uid; m.author.__str__ = lambda s: "tester"; m.guild.id = guild_id; m.content = content
    async def send(*a, **kw): sent.append(kw); return MagicMock()
    m.channel.send = send; m.delete = AsyncMock(); return m
def run(uid, content, guild_id=GUILD):
    sent.clear(); m = msg(uid, content, guild_id)
    handled = asyncio.run(bot.handle_prefix(m)); return handled, list(sent)
def text(res): return " ".join((x.get("embed").description or "") for x in res if x.get("embed"))

# ---- commands
h, r = run(A, "P role create <@%d> x Fun" % A); check("Only the bot owner" in text(r), "non-owner can't create")
h, r = run(OWNER, f"P role create <@{A}> x Fun Club #ff8800"); check("Made" in text(r), f"create: {text(r)}")
rid = next(iter(bot.custom_roles.data["roles"]))
check(g.get_role(int(rid)).name == "Fun Club" and bot.custom_roles.get(int(rid))["owner"] == A, "role made with name and owner")
check(g.members[A].roles == [], "creating does not make the owner wear it")
h, r = run(OWNER, f"P role create <@{A}> x Again"); check("already manages" in text(r), "duplicate shortcut refused")
check(all(x.get("embed") is not None for x in r), "replies are embeds")

h, r = run(A, f"P role <@{B}> x"); check("Gave" in text(r) and g.get_role(int(rid)) in g.members[B].roles, "owner gives role")
h, r = run(A, f"P role <@{B}> X"); check("Took" in text(r) and g.members[B].roles == [], "second use removes, case-insensitive")
h, r = run(A, f"P role <@555> x"); check("Bots" in text(r), "no bots")
h, r = run(A, f"P role 777777777777777777 x"); check("isn't in the support server" in text(r), "not in server")
h, r = run(C, f"P role <@{B}> x"); check("don't manage" in text(r), "stranger can't give")
h, r = run(A, f"P role <@{B}> zz"); check("don't manage" in text(r), "unknown shortcut")

h, r = run(A, f"P role coown <@{C}> x"); check("co-owner" in text(r) and not any(x.get("view") for x in r), "coown no accept button")
h, r = run(C, f"P role <@{D}> x"); check("Gave" in text(r), "co-owner can give")
h, r = run(C, f"P role coown <@{B}> x"); check("Only the owner" in text(r), "co can't add co")
h, r = run(C, f"P role transfer <@{B}> x"); check("Only the owner" in text(r), "co can't transfer")
h, r = run(C, f"P role purge x"); check("Only the owner" in text(r), "co can't purge")
h, r = run(A, "P roles"); check("`x`" in text(r) and "owner" in text(r), "owner sees role")
h, r = run(C, "P roles"); check("co-owner" in text(r), "co sees role tagged")
h, r = run(D, "P roles"); check("don't own" in text(r), "wearer doesn't see it")
h, r = run(D, f"P roles <@{A}>"); check("only see your own" in text(r), "others can't look up")
h, r = run(OWNER, f"P roles <@{A}>"); check("`x`" in text(r), "bot owner can look up")

# ---- name and colour (owner and co-owner), and myid
R = g.get_role(int(rid)); edits = []
async def edit(reason=None, **kw):
    edits.append(kw); R.name = kw.get("name", R.name)
R.edit = edit
def fresh(): bot.role_styled.clear()
h, r = run(A, "P role color x #FF8800"); check(edits[-1]["colour"].value == 0xFF8800 and "#ff8800" in text(r), "owner recolours")
h, r = run(A, "P role color x red"); check("Try again in" in text(r) and len(edits) == 1, "cooldown"); fresh()
h, r = run(C, "P role colour x pink"); check(edits[-1]["colour"].value == crl.COLORS["pink"], "co-owner recolours"); fresh()
h, r = run(A, "P role color x none"); check(edits[-1]["colour"].value == 0 and "no colour" in text(r), "colour off"); fresh()
check(crl.parse_color("#000") == 1 and crl.parse_color("ff8800") == 0xFF8800, "black and no-hash codes")
h, r = run(A, "P role color x sparkly"); check("don't know that colour" in text(r) and not bot.role_styled, "bad colour costs nothing")
h, r = run(C, "P role name x Cool  myid Kids"); check(edits[-1] == {"name": "Cool myid Kids"} and bot.custom_roles.get(int(rid))["name"] == "Cool myid Kids" and bot.custom_roles.get(int(rid))["shortcut"] == "x", "co-owner renames, shortcut stays"); fresh()
g.roles.append(Role(77, "Night Crew")); n = len(edits)
for bad in ("Admin", "𝗔𝗱𝗺𝗶𝗻", "Head Mod", "S t a f f", "m.o.d", "@everyone", "night-crew", "x" * 51):
    h, r = run(A, f"P role name x {bad}"); check("❌" in text(r) and len(edits) == n, f"name refused: {bad}")
for ok in ("Modern Art", "Homeowners Club", "★ ★"): check(crl.check_member_name(ok, ["Night Crew"]) == ok, f"name fine: {ok}")
h, r = run(D, "P role name x Mine"); check("don't manage" in text(r) and len(edits) == n, "wearers can't rename")
h, r = run(A, "P role name x"); check("Use `" in text(r), "usage")
h, r = run(OWNER, "P role name x Admin Pals"); check(edits[-1] == {"name": "Admin Pals"}, "bot owner may use any name"); fresh(); g.roles.pop()
h, r = run(A, "P role MYID x"); check(R in g.members[A].roles and f"<@{A}>" in text(r), "myid gives it to yourself"); run(A, "P role myid x"); check(R not in g.members[A].roles, "and takes it off")
h, r = run(OWNER, f"P roles myid"); check("only see" not in text(r) and "❌" not in text(r), "roles myid")
check(bot.fill_myid("stats", "myid", 5) == "<@5>" and bot.fill_myid("share", "wine <@1> myid", 5) == "wine <@1> <@5>" and bot.fill_myid("stats", "notmyid", 5) == "notmyid", "myid is a whole word")
check(bot.fill_myid("as", "<@1> stats myid", 5) == "<@1> stats myid" and bot.fill_myid("role", "create myid x my myid", 5) == "create <@5> x my myid", "as and create")
bot.flags.set("noprefix", True)
for line, want in (("role myid x", ("role", f"<@{OWNER}> x")), ("stats myid", ("stats", f"<@{OWNER}>")), ("profile myid", ("profile", f"<@{OWNER}>")), ("role color x red", ("role", "color x red")), ("role name ideas anyone", None), ("chess myid", ("chess", f"<@{OWNER}>"))):
    check(bot.match_noprefix(msg(OWNER, line)) == want, f"no-prefix {line}: {bot.match_noprefix(msg(OWNER, line))}")
bot.flags.set("noprefix", False)

# transfer with accept button
h, r = run(A, f"P role transfer <@{B}> x"); view = r[0]["view"]
check(view is not None, "transfer has a view")
def press(view, name, uid):
    inter = MagicMock(); inter.user.id = uid; inter.guild_id = GUILD
    inter.response.send_message = AsyncMock(); inter.edit_original_response = AsyncMock(); inter.response.edit_message = AsyncMock()
    ok = asyncio.run(view.interaction_check(inter))
    if ok: asyncio.run(getattr(view, name).callback(inter))
    return ok, inter
ok, _ = press(view, "accept", A); check(not ok, "only the receiver can answer")
check(bot.custom_roles.get(int(rid))["owner"] == A, "nothing moved yet")
ok, i = press(view, "accept", B); check(ok and bot.custom_roles.get(int(rid))["owner"] == B, "accept moves ownership")
check(g.members[D].roles != [] , "wearer unchanged by transfer")
check(bot.custom_roles.level(C, int(rid)) == "co", "co-owner kept after transfer")
h, r = run(A, f"P role <@{B}> x"); check("don't manage" in text(r), "old owner lost control")
h, r = run(A, f"P role transfer <@{B}> x"); h, r = run(A, f"P role transfer <@{C}> x"); check("don't manage" in text(r), "old owner can't transfer")
h, r = run(B, f"P role transfer <@{A}> x"); view = r[0]["view"]; ok, i = press(view, "decline", A)
check(bot.custom_roles.get(int(rid))["owner"] == B, "decline keeps owner")

# purge and delete
h, r = run(B, "P role purge x"); view = r[0]["view"]
ok, _ = press(view, "confirm", A); check(not ok, "only asker confirms")
ok, _ = press(view, "confirm", B)
check(g.members[D].roles == [] and bot.custom_roles.get(int(rid)) is not None, "purge removes from all, keeps role")
h, r = run(B, "P role delete x"); view = r[0]["view"]; ok, _ = press(view, "cancel", B)
check(bot.custom_roles.get(int(rid)) is not None, "cancel keeps it")
h, r = run(B, "P role delete x"); view = r[0]["view"]; ok, _ = press(view, "confirm", B)
check(bot.custom_roles.get(int(rid)) is None and g.get_role(int(rid)) is None or g.roles[-1].deleted, "delete removes role")

# hand-deleted role is forgotten
run(OWNER, f"P role create <@{A}> q Quiet"); rid2 = int(next(iter(bot.custom_roles.data["roles"])))
g.roles = [x for x in g.roles if x.id != rid2]
h, r = run(A, "P roles"); check("don't own" in text(r), "role deleted in Discord is forgotten")

# other servers
h, r = run(OWNER, f"P role <@{A}> x", guild_id=12345); check("only work in the support server" in text(r), "other servers refused")
h, r = run(OWNER, "P roles", guild_id=12345); check("only work in the support server" in text(r), "roles refused elsewhere")
h, r = run(A, "P role"); check("shortcut" in text(r), "usage shown")

# no-prefix mode doesn't eat chat
bot.flags.set("noprefix", True) if hasattr(bot.flags, "set") else None
for line in ("role models are great", "roles are fun"):
    m = msg(OWNER, line); check(bot.match_noprefix(m) is None, f"chat ignored: {line}")
m = msg(OWNER, f"role <@{A}> x"); check(bot.match_noprefix(m) == ("role", f"<@{A}> x"), "noprefix role works")

# ---- P server roles
class R2(Role):
    def __init__(self, i, name, pos, hoist=False): super().__init__(i, name); self.position = pos; self.hoist = hoist
    def is_default(self): return self.position == 0
g.roles = [R2(1, "@everyone", 0), R2(10, "Mod", 5, True), R2(11, "Fun", 2), R2(12, "Pocho", 7)]
h, r = run(D, "P server roles"); tx = text(r)
check(h and tx.index("<@&12>") < tx.index("<@&10>") < tx.index("<@&11>"), "server roles sorted high to low")
check("<@&10> **(H)**" in tx and "<@&11> **(H)**" not in tx and "<@&1>" not in tx, "H only on hoisted, no @everyone")
check("` 1.` <@&12>" in tx and "` 3.` <@&11>" in tx, "numbered 1, 2, 3 from the top")
h, r = run(D, "P server roles", guild_id=12345); check("only works in the support server" in text(r), "server roles refused elsewhere")
h, r = run(D, "P server"); check(h and not any(x.get("embed") for x in r), "plain server stays owner-only")
m = msg(OWNER, "server roles"); check(bot.match_noprefix(m) == ("server", "roles"), "noprefix works")

# ---- owner tag switch
check("[DEVELOPER]" in bot.badge(OWNER), "default tag is developer")
h, r = run(OWNER, "P tag owner")
check("[OWNER]" in bot.badge(OWNER) and "[OWNER]" in bot.footer_for(MagicMock(id=OWNER, display_name="x")), "tag is owner now")
h, r = run(A, "P tag developer"); check(bot.flags.get("tag_owner") is True, "non-owner can't switch it")
h, r = run(OWNER, "P tag developer"); check("[DEVELOPER]" in bot.badge(OWNER) and "[DEVELOPER]" in bot.footer_for(MagicMock(id=OWNER, display_name="x")), "back to developer")
check("[DEVELOPER]" not in bot.badge(A), "others never get it")
check(bot.footer_for(MagicMock(id=OWNER, display_name="Till")) == "Requested by [DEVELOPER] Till", "footer has no emoji")

print("fails=", fails)
sys.exit(1 if fails else 0)
