# Pocho handover

Read this before changing anything. It is for whoever works on the bot next (usually a new Claude chat).
If this file and the code disagree, trust the code, and fix this file.

Last updated: 2027-01-02, after pull request #119.

## Working with the owner

- The owner only has a phone: the GitHub website, the FadeHost panel and Discord. Never ask for a terminal or a PC.
- Explain things simply and directly. Say exactly what to tap or type. Avoid vague names and jargon.
- Ask before big decisions and wait for the answer. For small ones, pick something sensible and say what you picked.
- When something is reported broken, look at the screenshot closely and check the code before answering.

## How a change gets out

1. Make a branch from the newest `main`. Never stack on an unmerged branch.
2. Run all tests: `bash tests/run_tests.sh` (a few minutes). It prints only failing files, then `finished`.
3. Check that the updater accepts the code: `check_loads` in `updater.py` with every top-level `.py` file must return without an error.
4. Open a pull request to `main`. If `gh pr create` is refused, use `gh api repos/opaquxe1-ux/Pocho/pulls`.
   Before pushing more to an open pull request, check that it isn't merged already.
5. The owner merges it, then sends `P update` in Discord. End replies with a short summary, the link and that reminder.

`P update` only installs **top-level `.py` files** (names with letters, digits and `_`, at most 2 MB each) and `requirements.txt`.
Fonts, pictures and word lists must therefore be packed into `.py` files. A new library or a new required environment variable needs
a real redeploy on the host, so avoid both. To undo a change, use **Revert** on the merged
pull request on GitHub, merge that, then `P update`. There was a `P rollback` command; it was removed on purpose.

## Hard rules

- Never put a token in code, chat, logs or error messages, and never ask for one. Tokens are only in the host's environment variables.
- This repo is public. No player data in it, ever. The backup repo is a different one and must stay private.
- The host is free and small: 256 MB memory, 3 GB disk. Draw pictures one at a time, in threads, and keep caches small.
- The host (FadeHost) stops bots that look like they hide code. It did so on 2 January 2027 because the updater saved the old version as
  encoded text. Never write encoded or packed code to the host. They checked the rest (packed fonts, `exec` loading, `P update`) and said it can stay.
- Every reply is an embed. Exceptions: the `P profile` picture is sent as a plain image, and the "I'm missing Embed Links" notice is text.
- Owner commands answer everyone else with `hahahahaha loser`.
- Don't ping people unless they need to know (`NO_PINGS`).

## Checklist for a new feature

- [ ] Prefix command, slash command, and **no-prefix mode** (`match_noprefix`; ordinary chat must not trigger it)
- [ ] `P commands` (`COMMAND_PAGES`, `commands_page`): its own page rather than lines under "more"
- [ ] Owner commands in `P oc` (`OWNER_HELP`, `OWNER_PAGES`, `OWNER_PAGE_OF`)
- [ ] A new entry on top of `ENTRIES` in `whatsnew.py`, and the version in `tests/test_cosmetics.py`
- [ ] Numbers the owner may want to change go in `bot_panel.py`
- [ ] `P stats` and `P profile` if it's a game. Games also pay coins (`bot_coins.py`) and use `channel_block`
- [ ] Tests in `tests/`
- [ ] New data file: path variable and docstring line in `bot.py`, the backup list in `bot.py`, the list of variables in `updater.py`,
      `tests/run_tests.sh` and `.gitignore`

## How the code is put together

- `bot.py` is the Discord part. It runs the `bot_*.py` files **inside its own namespace** with `_include(...)`, so they share every name.
  A function with the same name in a later file silently replaces the earlier one, so use a prefix (`shop_`, `profile_`, `panel_`).
  `bot_panel` comes after everything it changes, and `bot_slash` is last.
- Files without `bot_` have no Discord code: rules, saving and drawing. They are easy to test.
- Data is kept in JSON files written through a temporary file, and copied to the private backup repo every 10 minutes.
- The `/pocho` slash group is full (25). New slash commands are top-level ones in `EXTRA_SLASH`.
- `myid` in a command means yourself (`fill_myid`).
- Views inherit from `GuardedView`. Anything that takes coins must be safe against double taps and price changes while it's open.

| Part | Files |
|---|---|
| Pocho (Uno-style), ranked, solo bot | `game.py`, `cards.py`, `ranked.py`, `matchmaking.py`, `pochobot.py`, `bot_pochobot.py` |
| Chess and the daily puzzle | `chessgame.py`, `chess_*.py`, `bot_chess.py`, `puzzles*.py`, `bot_puzzle.py` |
| 4 in a Row, Tic-Tac-Toe, Battleship | `fourrow*.py`, `tictactoe*.py`, `battleship*.py`, `twoplayer.py`, `bot_fourrow.py`, `bot_minigames.py` |
| Minesweeper | `minesweeper.py`, `minescomp.py`, `mines_render.py`, `bot_mines.py` |
| Mafia | `mafia.py`, `bot_mafia.py` |
| Board cosmetics, victory emojis | `cosmetics.py`, `bot_cosmetics.py`, `winemojis.py`, `bot_fun.py` |
| Custom roles and tags (support server only) | `customroles.py`, `roletags.py`, `bot_roles.py` |
| Profiles | `profilecard.py`, `profilestore.py`, `profile_fonts.py`, `bot_profile.py` |
| Coins, shop, prices | `coins.py`, `shopart.py`, `prices.py`, `bot_coins.py`, `bot_shop.py` |
| Owner panel, updates, backups, errors | `panelstore.py`, `bot_panel.py`, `updater.py`, `backup.py`, `errorlog.py` |

## Decisions worth knowing

**Coins**
- They are called "coins", not "P coins" (tried and undone). The emoji slot is `pocho_coin`.
- Chatting in the official server pays now and then, with an embed. Players disliked the old emoji reaction, so don't bring it back.
  It was made rarer on purpose, and it stays quiet in channels with a running game.
- Sending coins has a daily limit so people can't farm on spare accounts.

**Shop and profiles**
- `P shop` (coins) is different from `P market`. Galaxy, Near and the other board skins are not for sale for coins.
- Everyone has a free normal profile. Custom profiles (own pictures) cost coins when `P profile prices on` is set:
  a price for a new one, 2 hours of free changes, then a price for 30 minutes of changes. GIFs cost extra, once per profile.
- Nobody loses a profile or a bought item when prices or the shop change. Removed items stay with the people who own them.
- The profile layout is the owner's: badges on top, the name above the title, no box around the name unless the player turns it on.
- Uploaded pictures are checked by people. `P profile clear` removes them from all of someone's profiles.
- Raise `PROFILE_DRAWING` in `bot_profile.py` when the drawing changes, or old cached GIF cards stay.

**Mafia**
- 5 to 15 players. Every mafia member has their own kill and they don't know each other ("Mafia 1", "Mafia 2").
  They talk through the bot with private messages in the channel, or by DM.
- The role of someone who dies is not shown unless the host turns that on.
- The doctor can heal (risky if it's the same person night after night) or revive once per game. This was softened after players complained.
- The server can have one Mafia channel, where dead players are muted and messages from others are deleted.

**Other**
- Custom roles are cosmetic only, have no permissions, and only the owner can create them.
- The owner can show an Owner or a Developer tag, with custom emojis.

## Ideas that are not built

- Ready-made profile looks ("presets") in the shop
- Slash commands for editing a profile
- Fewer mafia per game, if the town keeps losing

The moderation bot for the support server is a separate project with its own repo.

## Keeping this file useful

Update it in the same pull request when a decision or a rule here changes. Keep it short: the details belong in the code.
