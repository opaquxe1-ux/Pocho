"""The "what's new" notes the bot posts after an update (no Discord code).

Add a new entry at the TOP of ENTRIES whenever you ship something, with a new version string.
After `P update` / `P restart` the bot posts every entry newer than the last one it announced
(at most 3), then remembers the newest version so it never repeats itself.
"""
import json
import os
import tempfile
from typing import Optional

# Newest first. Each section is (heading, [lines]).
ENTRIES = [
    {
        "version": "4.8",
        "title": "Quieter chat coins",
        "sections": [
            ("🪙 Coins", [
                "No more coin reactions. When you get coins for chatting in the official server, the bot says so in a message, and it happens less often.",
            ]),
        ],
    },
    {
        "version": "4.7",
        "title": "Several profiles",
        "sections": [
            ("🗂️ Profiles", [
                "Make up to 5 custom profiles with `P profile new`, each with its own pictures, icon, title and colours.",
                "`P profile list` shows them all and lets you switch. Nothing is lost when you do.",
                "`P inv` has a new page for your profiles and what you bought for them.",
                "If you already had your own pictures, that look is now your first custom profile.",
            ]),
        ],
    },
    {
        "version": "4.6",
        "title": "The P shop is open",
        "sections": [
            ("🛍️ P shop", [
                "Spend your coins in `P shop`: 6 backgrounds, 6 icons and 9 titles for your profile.",
                "Pick something to see it on your own profile before you buy it.",
                "Things you own are in `P profile edit`. Uploading your own pictures is still free.",
            ]),
        ],
    },
    {
        "version": "4.5",
        "title": "Pay your friends",
        "sections": [
            ("🪙 Coins", [
                "Send coins to a friend with `P pay @user 100` or `/pay`, up to 2,000 a day. Bigger payments ask you first.",
            ]),
        ],
    },
    {
        "version": "4.4",
        "title": "Coins",
        "sections": [
            ("🪙 Coins", [
                "You earn coins now! Beat the bot for 10 (easy) to 100 (expert), beat a person for 60, and still get 20% when you lose.",
                "Chatting in the official server gives you some coins now and then too.",
                "`P coins` shows yours, `P coins top` the richest players, and `P coins help` how it all works. They're on your profile too.",
                "There's nothing to buy yet, so start saving.",
            ]),
        ],
    },
    {
        "version": "4.3",
        "title": "Moving profiles",
        "sections": [
            ("🖼️ Profiles", [
                "Your profile background and icon can be GIFs now. Send `P profile background` or `P profile icon` with a GIF attached, and the whole card moves.",
                "GIFs play their first 4 seconds in a loop. `P commands profile` lists every profile command.",
            ]),
        ],
    },
    {
        "version": "4.2",
        "title": "New profiles",
        "sections": [
            ("🖼️ Profiles", [
                "`P profile` has a whole new look: your picture in the middle, badges on top, your results in every game down the sides, and your rank as a title.",
                "Make it yours with `P profile edit`: three backgrounds, your own colours for every part, and your name in a box or not.",
                "Use your own pictures: send `P profile background` or `P profile icon` with a picture attached.",
            ]),
        ],
    },
    {
        "version": "4.1",
        "title": "Mafia: calmer doctors",
        "sections": [
            ("💉 Doctor", [
                "Doctors can't overdose people on purpose any more. Healing the same person several nights in a row can still kill them (25%, 50%, then 75%), so it's a gamble.",
                "Healing yourself always has at least a 5% chance of killing you.",
                "Revive still works once per game.",
            ]),
        ],
    },
    {
        "version": "4.0",
        "title": "Style your own role",
        "sections": [
            ("🎭 Custom roles", [
                "Role owners and co-owners can change their role's name and colour: `P role name x New Name` and `P role color x #ff8800` (colour names like `red` work too).",
            ]),
            ("👤 myid", [
                "Write `myid` instead of @user or a user ID to mean yourself, in any command that takes a user. For example `P role myid x`.",
            ]),
        ],
    },
    {
        "version": "3.9",
        "title": "Every mafia member kills",
        "sections": [
            ("🔪 Mafia", [
                "Every mafia member now has their own kill each night, instead of one kill for the whole team.",
                "Mafia members pick how team messages reach them: in the channel, by DM or both.",
            ]),
        ],
    },
    {
        "version": "3.8",
        "title": "Mafia gets darker",
        "sections": [
            ("🔪 Mafia", [
                "The mafia no longer know who the others are. They chat anonymously as Mafia 1, Mafia 2 and so on, and can kill each other by accident.",
                "The doctor picks each night: heal, give a lethal overdose, or (once per game) revive someone who's out. Healing the same person night after night gets risky, and evil doctors are shamed if the town loses.",
                "The detective can make one anonymous announcement per game. Games of 13 or more have a second doctor.",
                "The host picks in the lobby if dead players' roles are shown. `P mafia channel #channel` gives Mafia its own channel, where only living players can talk.",
            ]),
        ],
    },
    {
        "version": "3.7",
        "title": "Mafia",
        "sections": [
            ("🔪 New game: Mafia", [
                "Open a lobby with `P mafia` or `/mafia` (5 to 15 players, best with 7 or more). A few of you are secretly mafia, and the town has to vote them out.",
                "Roles: mafia, doctor, detective, villager, plus a jester from 10 players and a vigilante from 13. Your role and night action are private, behind one button.",
                "The mafia plot in a secret chat that only they can see, right in the channel, and votes show who voted for whom.",
                "`P mafia rules` explains everything. `P mafia stats`, `P mafia history` and `P mafia top` keep score.",
            ]),
        ],
    },
    {
        "version": "3.6",
        "title": "Tags from your roles",
        "sections": [
            ("🏷️ Role tags", [
                "If you hold a staff role in the support server, the bot shows your tag on its replies, and it goes away when you lose the role.",
                "Holding more than one? `P tag` lists yours, `P tag <name>` picks which one shows, `P tag none` hides it and `P tag auto` goes back to your highest role's.",
            ]),
        ],
    },
    {
        "version": "3.5",
        "title": "Custom roles in the support server",
        "sections": [
            ("🎭 P role", [
                "Role owners give roles with `P role @user x` (x is the role's shortcut). Use it again to take the role off. Only works in the support server.",
                "Owners can add co-owners (`P role coown @user x`, who can give and remove the role) and hand over ownership (`P role transfer @user x`, the new owner presses Accept).",
                "`P role purge x` takes the role off everyone, `P role delete x` deletes it. `P roles` lists the roles you own or co-own.",
            ]),
        ],
    },
    {
        "version": "3.4",
        "title": "Play Pocho against the bot",
        "sections": [
            ("🤖 Solo Pocho", [
                "Type `P start bot` (or `/pocho start` with bot: yes) for a two-player game against the bot. It plays a decent game but can be beaten.",
                "Games against the bot don't count in stats, ranks or leaderboards.",
            ]),
        ],
    },
    {
        "version": "3.3",
        "title": "Daily chess puzzle",
        "sections": [
            ("🧩 P puzzle", [
                "`P puzzle` (or `/puzzle`) posts today's puzzle: find the one move that forces checkmate in two. Press **Answer** to type your move privately (like `Qh5` or `d1h5`), **Hint** if you're stuck.",
                "Fewer tries rank higher, and solving on consecutive days builds a streak. `P puzzle top` shows today's solvers and the all-time board. A new puzzle starts every day at midnight UTC.",
            ]),
        ],
    },
    {
        "version": "3.2",
        "title": "Profile cards",
        "sections": [
            ("🪪 P profile", [
                "`P profile` (or `P profile @user`, or `/profile`) draws a card with your results in Pocho, chess, 4 in a Row, Tic-Tac-Toe, Battleship and Minesweeper, your rank, your place on this week's board and the skins you're wearing.",
            ]),
        ],
    },
    {
        "version": "3.1",
        "title": "Daily and weekly leaderboards",
        "sections": [
            ("📅 Fresh boards", [
                "`P lb weekly` and `P lb daily` show this week's and today's top winners across every game. Add a game to narrow it: `P lb chess weekly`, `P lb 4row daily`, `P lb ttt weekly`, `P lb bs daily`, `P lb pocho weekly`. Slash version: `/top`.",
                "Days and weeks follow UTC (a week starts on Monday), and each board says when it resets. Only games against other people count, not games against the bot.",
            ]),
        ],
    },
    {
        "version": "3.0",
        "title": "Game history and replays",
        "sections": [
            ("🎬 History & replays", [
                "`P chess history`, `P 4row history`, `P ttt history` and `P bs history` list your last 10 finished games with a number for each.",
                "`P chess replay` (or `P 4row replay 12`, `P ttt replay`, `P bs replay`) plays a game back as a GIF, move by move. Only the players can replay a game, so it's yours to share.",
            ]),
        ],
    },
    {
        "version": "2.9",
        "title": "Two new games: Tic-Tac-Toe and Battleship",
        "sections": [
            ("❌⭕ Tic-Tac-Toe", [
                "`P ttt @user` challenges someone, `P ttt` opens a game anyone can accept, and `P ttt bot hard` plays the bot (hard never loses). The board is the buttons: press a cell, or type 1 to 9.",
            ]),
            ("🚢 Battleship", [
                "`P bs @user` or `P bs bot hard`. Your five ships are placed at random: press **My fleet** to see them privately and reshuffle until the first shot. On your turn type a spot like `B4`, or press **Fire**. Sink all five ships to win.",
                "`P lb ttt` and `P lb bs` show the leaderboards, `P commands ttt` and `P commands bs` the help, and server admins can switch them with `P disable ttt` / `P disable bs`. Slash versions: `/tictactoe` and `/battleship`.",
            ]),
        ],
    },
    {
        "version": "2.8",
        "title": "More slash commands",
        "sections": [
            ("⌨️ Slash commands", [
                "`/cosmetics` (inventory, equip, unequip, owned), `/winemoji` (set, show, list, submit), `/nuke`, `/commands` and `/whatsnew` now work as slash commands too.",
            ]),
        ],
    },
    {
        "version": "2.7",
        "title": "Help pages, 4 new chess boards and an emoji limit",
        "sections": [
            ("📖 Help pages", [
                "`P commands` now has a page for each game: Pocho, Minesweeper, Chess, 4 in a Row and Settings & more. Use the menu under it, or jump straight to one with `P commands chess`.",
            ]),
            ("🎨 New chess boards", [
                "Lava, Neon, Sakura and Ice: animated boards with embers, a neon grid, falling petals and snow. Ask the owner or a co-owner for access, then `P equip chess lava` (or neon, sakura, ice).",
            ]),
            ("✨ Winemoji", [
                "Each player can now have up to 5 community victory emojis (approved plus waiting).",
            ]),
        ],
    },
    {
        "version": "2.6",
        "title": "A fun one: P nuke",
        "sections": [
            ("☢️ Nuke", [
                "`P nuke Japan` (any country) sends a cartoon mushroom-cloud GIF. Pure joke. There's a short cooldown between launches.",
            ]),
        ],
    },
    {
        "version": "2.5",
        "title": "Community victory emojis",
        "sections": [
            ("✨ Winemoji", [
                "Want a custom Discord emoji as your victory emoji? `P winemoji submit <emoji> name` sends it to the owner, who approves or rejects it.",
                "Approved ones are for everyone: `P winemoji list` shows them and `P winemoji <name>` picks one.",
            ]),
        ],
    },
    {
        "version": "2.4",
        "title": "New chess board: Near",
        "sections": [
            ("🎨 Cosmetics", [
                "A new chess board called Near: a manga panel shows through the light squares. Ask the owner or a co-owner for access, then `P equip chess near`.",
            ]),
        ],
    },
    {
        "version": "2.3",
        "title": "New game: 4 in a Row",
        "sections": [
            ("🔴🟡 4 in a Row", [
                "`P 4row @user` challenges someone, `P 4row` opens a game anyone can accept, and `P 4row bot hard` plays the bot (easy, medium, hard or expert).",
                "On your turn press a column button or just type 1 to 7. Red goes first; four in a row wins.",
                "The winner fills the empty holes with their emoji (`P winemoji 4row 🦊`), and a Rematch button swaps the colors.",
                "`P lb 4row` shows the leaderboard and `P stats` shows your record. Server admins can switch it with `P disable 4row`. Slash version: `/pocho fourrow`.",
            ]),
        ],
    },
    {
        "version": "2.2",
        "title": "Tidier cosmetics and P purge",
        "sections": [
            ("🧹 Purge", [
                "`P purge galaxy` takes access away from everybody at once. Co-owners keep theirs, and owners and co-owners can both use it.",
            ]),
            ("🎨 Tidier replies", [
                "The cosmetic commands (`P equip`, `P share`, `P owned` and the rest) now answer in neat embeds: green when it worked, red when it didn't.",
            ]),
        ],
    },
    {
        "version": "2.1",
        "title": "Cosmetics and the animated Galaxy chess board",
        "sections": [
            ("🎒 Inventory", [
                "`P inv` shows your cosmetics for each game. `P equip chess galaxy` wears one and `P unequip chess` goes back to the normal board.",
                "The owner can share a cosmetic: `P share galaxy @user` gives access (they can wear it), `P coown galaxy @user` makes a co-owner who can also share it. `P unshare` and `P uncoown` take it back. `P owned` shows what you own, with (co) next to the ones you co-own.",
            ]),
            ("♟️ Galaxy board", [
                "An animated starry board with glowing pieces; your last move glides into place. On your turn the board shows your own skin, and against the bot it matches yours.",
                "🧪 Tester board: an animated debug-console board with scrolling PASS/FAIL logs behind the pieces, a typed `> e4 PASS` tag on your last move, and a red `! CHECK` when a king is in check. Everyone with the TESTER badge can wear it automatically with `P equip chess tester`.",
                "💻 Binary board: an animated green terminal board with falling 0s and 1s (the owner can share it).",
            ]),
        ],
    },
    {
        "version": "2.0",
        "title": "Chess bot reactions",
        "sections": [
            ("♟️ Chess", [
                "Type a move like `e4` against the bot and it reacts to your message with ♟️ while it thinks, then replies on the board.",
                "Pick your own reaction with `P winemoji think 🧠` (`default` resets it).",
                "Your move now shows on the board straight away, and a bug that could start two bot searches at once is fixed.",
            ]),
        ],
    },
    {
        "version": "1.9",
        "title": "Chess bot: Expert level and smarter Medium/Hard",
        "sections": [
            ("♟️ Harder bots", [
                "New `P chess bot expert`: a much stronger engine that remembers positions, thinks through trades and searches deep. It takes up to 10 seconds a move.",
                "Medium now looks 4 moves ahead and Hard up to 7, with longer thinking time (3s, 6s and 10s).",
            ]),
        ],
    },
    {
        "version": "1.8",
        "title": "Choose your victory emoji",
        "sections": [
            ("🎉 Win emoji", [
                "`P winemoji 🦊` sets the emoji you fill the board with after you win. `P winemoji ms 🦊` or `P winemoji chess 🦊` sets just one game, and `random` resets it.",
                "Minesweeper races: your emoji now fills your board and your opponent's board too.",
                "Chess: the winner gets an emoji button that fills the empty squares.",
            ]),
        ],
    },
    {
        "version": "1.7",
        "title": "Minesweeper races",
        "sections": [
            ("💣 Race a friend", [
                "`P ms comp @user [easy|medium|hard]` (or `/pocho mines` > race a player) challenges someone. Leave out the user for an open race anyone can accept.",
                "You each get your own random board. First to clear theirs wins, and hitting a mine loses right away.",
                "The winner gets a random emoji button under their board. Tap it again and again to fill the blank tiles with it!",
            ]),
        ],
    },
    {
        "version": "1.6",
        "title": "Server admins can turn games on and off",
        "sections": [
            ("🛡️ Admin tools", [
                "Server admins (Manage Server) can use `P disable pocho|chess|minesweeper [#channel #channel...]` and `P enable ...` for channels in their own server, or `/pocho disable` and `/pocho enable`.",
                "`P disabled` lists what's turned off in your server.",
            ]),
        ],
    },
    {
        "version": "1.5",
        "title": "Saved timed chess settings",
        "sections": [
            ("⏱ Timed chess", [
                "`P chess timed settings` opens a menu to set your minutes, seconds and increment. They're saved and you can change them any time you're not in a game.",
                "`P timed chess @user` starts a timed game with your saved settings. `P chess @user timed 10 20 5` still works for a one-off.",
            ]),
        ],
    },
    {
        "version": "1.4",
        "title": "Chess, timed games and channel rules",
        "sections": [
            ("♟️ Chess", [
                "`P chess @user` challenges someone, `P chess` opens a game anyone can accept. Type moves like `e4` or `Nf3`.",
                "`P chess bot easy|medium|hard` plays the bot. Games against the bot never count in stats.",
                "**Timed chess:** `P chess @user timed 15 30 15` (minutes, seconds, increment). A move faster than the seconds earns the increment. Change it with the **Time settings** button.",
                "The board turns to face whoever is to move. Resign, draw offers, `P lb chess` and chess stats in `P stats`.",
                "Untimed games forfeit after 30 minutes without a move.",
            ]),
            ("📌 One game per channel", [
                "Only one of Pocho, chess or Minesweeper can run in a channel at a time. Use another channel for a second game.",
            ]),
            ("🛠️ Owner", [
                "`P disable pocho|chess|minesweeper [#channel]` turns a game off in a channel, `P enable ...` turns it back on, `P disabled` lists them.",
                "`P debug` now shows chess, Minesweeper, turned-off games and whether the background loops are running.",
            ]),
        ],
    },
    {
        "version": "1.3",
        "title": "Minesweeper upgrades",
        "sections": [
            ("💣 Minesweeper", [
                "Chording and chord flagging, with `P ms settings` to switch each on or off.",
                "`P ms`, `P ms hard` and bare tiles work. Tiles you already opened are reported instead of failing.",
                "`P lb mines wins` shows the players with the most wins.",
            ]),
        ],
    },
]

MAX_SHOWN = 3


def new_entries(seen: Optional[str], entries: Optional[list] = None) -> list[dict]:
    """Entries newer than `seen` (newest first). Nothing seen before: just the latest one."""
    entries = ENTRIES if entries is None else entries
    versions = [e["version"] for e in entries]
    if seen is None or seen not in versions:
        return entries[:1]
    return entries[: versions.index(seen)][:MAX_SHOWN]


def load_seen(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as f:
            value = json.load(f).get("version")
        return str(value) if value else None
    except (OSError, ValueError, AttributeError):
        return None


def save_seen(path: str, version: str) -> None:
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": version}, f)
        os.replace(tmp, path)
    except OSError as err:
        print(f"Couldn't save {path}: {err}")
