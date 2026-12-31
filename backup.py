"""Backs up the bot's data files to a private GitHub repository, and restores them when the
host has wiped them. Uses the GitHub contents API, so it needs no git program.

Setup (environment variables on the host):
  BACKUP_REPO   "yourname/pocho-backup"  (a PRIVATE repo)
  BACKUP_TOKEN  a fine-grained token with Contents read+write on that one repo
"""
import base64
import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

API = "https://api.github.com"


class BackupError(Exception):
    pass


class Backup:
    def __init__(self, repo: Optional[str], token: Optional[str], files: list[str]):
        self.repo = (repo or "").strip().strip("/")
        self.token = (token or "").strip()
        self.files = files  # local paths; each is stored under its own file name
        self.last_hash: dict[str, str] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.repo and self.token)

    # ---- GitHub ----

    def _request(self, method: str, name: str, body: Optional[dict] = None, raw: bool = False):
        url = f"{API}/repos/{self.repo}/contents/{urllib.parse.quote(name)}"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pocho-bot-backup",
        }
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = resp.read()
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            raise BackupError(
                f"GitHub answered {err.code}. Check BACKUP_REPO and that the token has "
                "Contents read and write on that repo."
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise BackupError(f"Couldn't reach GitHub ({type(err).__name__}).") from None
        return payload if raw else json.loads(payload or b"{}")

    # ---- restore (runs once at startup, before the data files are read) ----

    def restore_missing(self) -> list[str]:
        """Download any data file that doesn't exist locally. Returns the names restored."""
        if not self.enabled:
            return []
        restored = []
        for path in self.files:
            if os.path.exists(path):
                continue
            try:
                if self.restore_file(path):
                    restored.append(os.path.basename(path))
            except BackupError as err:
                print(f"Backup restore of {os.path.basename(path)} skipped: {err}")
        return restored

    def restore_file(self, path: str) -> bool:
        """Download one file. False if the backup doesn't have it."""
        content = self._request("GET", os.path.basename(path), raw=True)
        if content is None:
            return False
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        os.replace(tmp, path)
        self.last_hash[path] = hashlib.sha256(content).hexdigest()
        return True

    def put_file(self, path: str) -> None:
        """Upload one file that never changes under the same name (profile pictures). Does nothing if it's already there."""
        name = os.path.basename(path)
        if self._request("GET", name) is not None:
            return
        with open(path, "rb") as f:
            self._request("PUT", name, {"message": f"Backup {name}", "content": base64.b64encode(f.read()).decode()})

    # ---- upload ----

    def backup_sync(self, force: bool = False) -> list[str]:
        """Upload every file that changed since the last upload. Returns the names uploaded."""
        if not self.enabled:
            raise BackupError("Backups aren't set up (BACKUP_REPO and BACKUP_TOKEN).")
        done = []
        for path in self.files:
            if not os.path.exists(path):
                continue
            with open(path, "rb") as f:
                content = f.read()
            digest = hashlib.sha256(content).hexdigest()
            if not force and self.last_hash.get(path) == digest:
                continue
            name = os.path.basename(path)
            info = self._request("GET", name)
            sha = info.get("sha") if isinstance(info, dict) else None
            if sha is not None and self._request("GET", name, raw=True) == content:
                self.last_hash[path] = digest  # already identical in the repo
                continue
            body = {"message": f"Backup {name}", "content": base64.b64encode(content).decode()}
            if sha:
                body["sha"] = sha
            self._request("PUT", name, body)
            self.last_hash[path] = digest
            done.append(name)
        return done
