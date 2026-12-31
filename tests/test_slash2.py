import os as _os; _HERE = _os.path.dirname(_os.path.abspath(__file__)); _ROOT = _os.path.dirname(_HERE)
import asyncio, sys, tempfile
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, _ROOT)
import discord, bot
from moderation import Blocklist
bot.blocklist = Blocklist(tempfile.mktemp(suffix=".json"))
OWNER = bot.OWNER_ID
fails = 0
def check(c, m):
    global fails
    if not c: fails += 1; print("FAIL", m)
def inter(uid=OWNER):
    i = MagicMock(); i.user.id = uid; i.user.display_name = f"U{uid}"; i.user.mention = f"<@{uid}>"; i.guild_id = 5; i.channel_id = 9
    i.guild = MagicMock(); i.guild.id = 5
    i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock(return_value=MagicMock())
    return i
def emb(call): return call.kwargs["embed"]
async def main():
    c = bot.make_client(False)
    names = sorted(x.name for x in c.tree.get_commands())
    check(names == ["battleship", "coins", "commands", "cosmetics", "mafia", "nuke", "pay", "pocho", "profile", "puzzle", "shop", "tictactoe", "top", "whatsnew", "winemoji"], names)
    check(len(bot.pocho.commands) <= 25, "pocho group within Discord's limit")
    # cosmetics
    i = inter(); await bot.cosmetics_inventory_cmd.callback(i); check("inventory" in emb(i.response.send_message.call_args).title.lower() and i.response.send_message.call_args.kwargs["ephemeral"], "inv")
    i = inter(); await bot.cosmetics_equip_cmd.callback(i, "ice"); check("✅" in emb(i.response.send_message.call_args).description and bot.cosmetic_store.equipped(OWNER, "chess") == "ice", "equip ice (owner)")
    i = inter(77); await bot.cosmetics_equip_cmd.callback(i, "lava"); check("don't have" in emb(i.response.send_message.call_args).description, "equip without access refused")
    i = inter(); await bot.cosmetics_unequip_cmd.callback(i, "chess"); check(bot.cosmetic_store.equipped(OWNER, "chess") != "ice", "unequip")
    i = inter(); await bot.cosmetics_unequip_cmd.callback(i, None); check("✅" in emb(i.response.send_message.call_args).description or "weren't" in emb(i.response.send_message.call_args).description, "unequip all")
    i = inter(); await bot.cosmetics_owned_cmd.callback(i); check(i.response.send_message.await_count == 1, "owned")
    # winemoji
    i = inter(5); await bot.winemoji_set_cmd.callback(i, "🦊", None); check(bot.win_emoji.get(5, "ms") == "🦊" and bot.win_emoji.get(5, "chess") == "🦊", "winemoji set all")
    i = inter(5); await bot.winemoji_set_cmd.callback(i, "🐙", "chess"); check(bot.win_emoji.get(5, "chess") == "🐙" and bot.win_emoji.get(5, "ms") == "🦊", "winemoji set one game")
    i = inter(5); await bot.winemoji_set_cmd.callback(i, "random", None); check(bot.win_emoji.get(5, "ms") is None, "winemoji random")
    i = inter(5); await bot.winemoji_show_cmd.callback(i); check("victory emoji" in emb(i.response.send_message.call_args).description, "winemoji show")
    i = inter(5); await bot.winemoji_list_cmd.callback(i); check(i.followup.send.await_count == 1 and i.followup.send.call_args.kwargs["wait"] is True, "winemoji list")
    i = inter(5); await bot.winemoji_submit_cmd.callback(i, "not an emoji", "x"); check("Paste a custom emoji" in str(emb(i.followup.send.call_args).description), "submit asks for a custom emoji")
    # nuke
    bot.nuke_last.clear()
    i = inter(5); await bot.nuke_slash_cmd.callback(i, "Japan"); kw = i.followup.send.call_args.kwargs
    check("Japan" in kw["embed"].description and kw["file"].filename == "nuke.gif", "nuke gif")
    i = inter(5); await bot.nuke_slash_cmd.callback(i, "Japan"); check("recharging" in str(i.followup.send.call_args), "nuke cooldown")
    i = inter(6); await bot.nuke_slash_cmd.callback(i, "Narnia"); check("real country" in str(i.followup.send.call_args), "nuke bad country")
    # commands + whatsnew
    for page, title in ((None, "Commands"), ("chess", "Chess"), ("4row", "4 in a Row"), ("other", "Settings & more")):
        i = inter(5); await bot.commands_slash_cmd.callback(i, page); kw = i.followup.send.call_args.kwargs
        check(kw["embed"].title == title and isinstance(kw["view"], bot.CommandsView), f"commands {page}")
    i = inter(5); await bot.whatsnew_slash_cmd.callback(i); check(i.response.send_message.call_args.kwargs["embeds"], "whatsnew")
asyncio.run(main())
print("fail=", fails)
