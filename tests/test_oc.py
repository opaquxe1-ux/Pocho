import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
def etext(c):
    """Text of a send call: the message text, or an embed's title, description and fields."""
    if c is None: return ""
    if c.args: return c.args[0]
    e = c.kwargs.get("embed")
    if e is None: return c.kwargs.get("content", "") or ""
    return "\n".join([e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields])
import discord, bot
OWNER = bot.OWNER_ID; bot.prefix_enabled = True
def msg(text, uid=OWNER):
    m = MagicMock(); m.content = text; m.author.id = uid; m.author.bot = False; m.author.mention = f"<@{uid}>"
    m.author.send = AsyncMock(); m.guild = MagicMock(); m.channel.id = 1; m.channel.send = AsyncMock(); m.delete = AsyncMock(); return m
def said(m): return etext(m.channel.send.call_args)
async def main():
    full = bot.OWNER_HELP
    assert len(bot.split_message(full)) >= 1 and "\n".join(bot.split_message(full)) == full and all(len(p) <= 1900 for p in bot.split_message(full))
    assert len(bot.split_message("x\n" * 3000)) > 1 and all(len(p) <= 1900 for p in bot.split_message("x\n" * 3000))
    # P oc and P owner commands and P owner -> DM the owner, nothing public except the confirmation
    for t in ["p oc all", "p owner commands all", "P OC all", "P OC dm all"]:
        m = msg(t); await bot.handle_prefix(m)
        sent = "".join(etext(c) for c in m.author.send.call_args_list); assert sent.replace("\n","").replace(" ","")[:200] == ("Owner commands\n"+full.split("\n",1)[1]).replace("\n","").replace(" ","")[:200] and "Owner commands" in sent and bot.OWNER_HELP.split("\n")[-1] in sent, t
        assert "Sent to your DMs" in said(m) and "Owner commands" not in said(m)
    # P oc v -> shown in the channel for everyone (no mention-reply, no auto delete)
    for t in ["p oc v all", "p owner commands v all"]:
        m = msg(t); await bot.handle_prefix(m)
        assert "Owner commands" in "".join(etext(c) for c in m.channel.send.call_args_list) and bot.OWNER_HELP.split("\n")[-1] in "".join(etext(c) for c in m.channel.send.call_args_list) and not m.author.send.await_count
        assert "delete_after" not in m.channel.send.call_args.kwargs
    # P oc dm @user -> to that user
    target = MagicMock(); target.send = AsyncMock(); c = MagicMock(); c.fetch_user = AsyncMock(return_value=target); bot.bot_client = c
    m = msg("p oc dm all <@333333333333333333>"); await bot.handle_prefix(m)
    c.fetch_user.assert_awaited_with(333333333333333333); assert bot.OWNER_HELP.split("\n")[-1] in "".join(etext(x) for x in target.send.call_args_list)
    assert "Sent to <@333333333333333333>'s DMs" in said(m) and not m.author.send.await_count
    m = msg("p oc dm all 333333333333333333"); await bot.handle_prefix(m); assert c.fetch_user.await_count == 2
    # failures
    target.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403, reason="x"), "closed"))
    m = msg("p oc dm <@333333333333333333>"); await bot.handle_prefix(m); assert "couldn't DM" in said(m)
    m = msg("p oc"); m.author.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403, reason="x"), "closed")); await bot.handle_prefix(m); assert "couldn't DM" in said(m) and "oc v" in said(m)
    for t, expect in [("p oc dm nobody", "Say who"), ("p oc banana", "Use `P oc`"), ("p owner banana", "Did you mean")]:
        m = msg(t); await bot.handle_prefix(m); assert expect in said(m), (t, said(m))
    # everyone else gets mocked and no DMs go out
    for t in ["p oc", "p oc v", "p oc dm <@5>", "p owner commands"]:
        m = msg(t, uid=5); await bot.handle_prefix(m); assert "loser" in said(m) and not m.author.send.await_count
    print("ALL OC TESTS PASSED")
asyncio.run(main())
