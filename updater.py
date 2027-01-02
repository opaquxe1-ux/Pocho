"""Lets the owner update the bot's code from GitHub without redeploying on the host.

Downloads the latest code of a branch from GitHub (the contents API, no git program needed),
checks that it loads, then replaces the .py files next to the bot. The caller restarts afterwards.

Environment variables:
  UPDATE_REPO    "yourname/Pocho"   (default: opaquxe1-ux/Pocho)
  UPDATE_BRANCH  default "main"
  UPDATE_TOKEN   a fine-grained token with Contents READ on that repo (needed because it is private)
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from typing import Optional

API = "https://api.github.com"
MAX_BYTES = 8 * 1024 * 1024
MAX_FILE = 2 * 1024 * 1024
# Only plain source files in the top folder of the repository are ever touched.
ALLOWED = re.compile(r"^[A-Za-z0-9_]+\.py$|^requirements\.txt$")


class UpdateError(Exception):
    pass


class Updater:
    def __init__(self, repo: Optional[str], token: Optional[str], branch: Optional[str], app_dir: str):
        self.repo = (repo or "").strip().strip("/")
        self.token = (token or "").strip()
        self.branch = (branch or "main").strip() or "main"
        self.app_dir = app_dir
        # Left over from `P rollback`, which is gone. The host stops bots that keep encoded copies of code, so never bring that back.
        for leftover in ("previous_version.json", "previous_version.json.new"):
            try:
                os.remove(os.path.join(app_dir, leftover))
            except OSError:
                pass
        for folder in ("previous_version", "previous_version_new"):
            shutil.rmtree(os.path.join(app_dir, folder), ignore_errors=True)

    @property
    def enabled(self) -> bool:
        return bool(self.repo and self.token)

    def download(self) -> dict[str, bytes]:
        """The latest source files of the branch, by file name."""
        url = f"{API}/repos/{self.repo}/zipball/{self.branch}"
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pocho-bot-update",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = resp.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as err:
            raise UpdateError(
                f"GitHub answered {err.code}. Check UPDATE_REPO and that UPDATE_TOKEN has "
                "Contents read on that repo."
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise UpdateError(f"Couldn't reach GitHub ({type(err).__name__}).") from None
        if len(payload) > MAX_BYTES:
            raise UpdateError("The download was bigger than expected, so I stopped.")
        return self.read_zip(payload)

    @staticmethod
    def read_zip(payload: bytes) -> dict[str, bytes]:
        try:
            archive = zipfile.ZipFile(io.BytesIO(payload))
        except zipfile.BadZipFile:
            raise UpdateError("GitHub sent something that isn't a zip file.") from None
        files: dict[str, bytes] = {}
        for info in archive.infolist():
            parts = info.filename.split("/")
            # GitHub wraps everything in one folder: "<repo>-<sha>/file.py"
            if info.is_dir() or len(parts) != 2 or not ALLOWED.match(parts[1]):
                continue
            if info.file_size > MAX_FILE:
                raise UpdateError(f"{parts[1]} is unexpectedly large.")
            files[parts[1]] = archive.read(info)
        if "bot.py" not in files:
            raise UpdateError("The download has no bot.py, so I left everything as it was.")
        return files

    def changed(self, files: dict[str, bytes]) -> list[str]:
        out = []
        for name, data in sorted(files.items()):
            path = os.path.join(self.app_dir, name)
            try:
                with open(path, "rb") as f:
                    same = f.read() == data
            except OSError:
                same = False
            if not same:
                out.append(name)
        return out

    def check_loads(self, files: dict[str, bytes]) -> None:
        """Import the new code in a throwaway folder first, so a broken update never goes live."""
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in files.items():
                if name.endswith(".py"):
                    with open(os.path.join(tmp, name), "wb") as f:
                        f.write(data)
            env = dict(os.environ)
            for key in ("ACTIVE_FILE", "HISTORY_FILE", "BLOCKLIST_FILE", "ROLES_FILE", "RATINGS_FILE",
                        "PREFIXES_FILE", "FLAGS_FILE", "RESTART_FILE", "MINES_FILE", "MINES_SETTINGS_FILE", "CHESS_FILE", "CHESS_STATS_FILE", "CHESS_SETTINGS_FILE", "WINEMOJI_FILE", "WINEMOJI_LIBRARY_FILE", "COSMETICS_FILE", "FOURROW_FILE", "FOURROW_STATS_FILE", "WHATSNEW_FILE", "ERRORS_FILE", "TICTACTOE_FILE", "TICTACTOE_STATS_FILE", "BATTLESHIP_FILE", "BATTLESHIP_STATS_FILE", "GAMELOG_FILE", "PERIODSTATS_FILE", "PUZZLE_FILE", "CUSTOMROLES_FILE", "ROLETAGS_FILE", "MAFIA_STATS_FILE", "MAFIA_ROOMS_FILE", "PROFILES_FILE", "PRICES_FILE", "PANEL_FILE", "PROFILE_DIR", "COINS_FILE"):
                env[key] = os.path.join(tmp, key.lower() + ".tmp")
            for key in ("DISCORD_TOKEN", "BACKUP_REPO", "BACKUP_TOKEN", "UPDATE_TOKEN"):
                env.pop(key, None)  # the test import needs no secrets
            try:
                result = subprocess.run(
                    [sys.executable, "-c", "import bot"], cwd=tmp, env=env,
                    capture_output=True, timeout=60,
                )
            except subprocess.TimeoutExpired:
                raise UpdateError("The new code took too long to load, so I didn't install it.") from None
            if result.returncode != 0:
                raise UpdateError(
                    "The new code doesn't load (it would crash the bot), so I didn't install it."
                )

    def install(self, files: dict[str, bytes], names: list[str]) -> None:
        """Write the changed files, keeping the old ones so they can be put back on failure."""
        old = {}
        try:
            for name in names:
                path = os.path.join(self.app_dir, name)
                try:
                    with open(path, "rb") as f:
                        old[name] = f.read()
                except OSError:
                    old[name] = None
                tmp = path + ".new"
                with open(tmp, "wb") as f:
                    f.write(files[name])
                os.replace(tmp, path)
        except OSError as err:
            for name, data in old.items():
                path = os.path.join(self.app_dir, name)
                if data is None:
                    shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else None
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    with open(path, "wb") as f:
                        f.write(data)
            raise UpdateError(f"Couldn't write the files ({type(err).__name__}); nothing was changed.") from None

    def update_sync(self) -> list[str]:
        """Download, check and install. Returns the names of the files that changed."""
        if not self.enabled:
            raise UpdateError("Updating isn't set up. Add the UPDATE_TOKEN environment variable.")
        files = self.download()
        names = self.changed(files)
        if not names:
            return []
        self.check_loads(files)
        self.install(files, names)
        return names
