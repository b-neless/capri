"""Update checks, verified downloads and Velopack hand-off.

Flow: fetch signed feed → verify Ed25519 signature → pick a strictly newer full
package → download it → verify SHA-256 and size → stage it next to a feed that
lists only that package → let Velopack install from the staging directory when
CAPRI exits (or immediately, if the user clicks "Restart now"). Updates are
never applied while CAPRI is running, so a game, recording or task is never
interrupted.
"""

from __future__ import annotations

import logging
import shutil
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from capri.services.updates.feed import (
    FeedAsset,
    FeedError,
    Version,
    channel_feed_name,
    parse_feed,
    select_update,
    single_asset_feed,
    verify_file,
    verify_signature,
)

log = logging.getLogger(__name__)

PACKAGE_ID = "CAPRI"
VELOPACK_CHANNELS = {"stable": "win", "beta": "win-beta"}


class UpdateState(str, Enum):
    UNSUPPORTED = "unsupported"
    IDLE = "idle"
    CHECKING = "checking"
    UP_TO_DATE = "up_to_date"
    DOWNLOADING = "downloading"
    READY = "ready"
    ERROR = "error"


@dataclass
class UpdateStatus:
    state: UpdateState
    message: str
    available: FeedAsset | None = None
    progress: int = 0


class Downloader:
    """HTTP access for the updater (requests-based, injectable for tests)."""

    def get_bytes(self, url: str, timeout: float = 30) -> bytes:
        import requests

        response = requests.get(url, timeout=timeout, headers={"User-Agent": "CAPRI-Updater"})
        if response.status_code == 404:
            raise FileNotFoundError(url)
        response.raise_for_status()
        return response.content

    def get_json(self, url: str, timeout: float = 30) -> Any:
        import json

        return json.loads(self.get_bytes(url, timeout))

    def download(self, url: str, target: Path, progress: Callable[[int], None] | None = None) -> None:
        import requests

        with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "CAPRI-Updater"}) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            temp = target.with_suffix(target.suffix + ".part")
            with temp.open("wb") as handle:
                for chunk in response.iter_content(1 << 16):
                    handle.write(chunk)
                    done += len(chunk)
                    if progress and total:
                        progress(int(done * 100 / total))
            temp.replace(target)


def _velopack() -> Any:
    try:
        import velopack  # type: ignore[import-not-found]
    except Exception:
        return None
    return velopack


class UpdateService:
    def __init__(
        self,
        *,
        current_version: str,
        repo: str,
        staging_dir: Path,
        public_key: str,
        channel: Callable[[], str],
        downloader: Downloader | None = None,
        velopack_module: Any = None,
        on_status: Callable[[UpdateStatus], None] | None = None,
    ) -> None:
        self._current = Version.parse(current_version)
        self._repo = repo
        self._staging = staging_dir
        self._public_key = public_key.strip()
        self._channel = channel
        self._http = downloader or Downloader()
        self._velopack = velopack_module if velopack_module is not None else _velopack()
        self._on_status = on_status or (lambda _s: None)
        self._lock = threading.Lock()
        self._pending: Any = None  # velopack UpdateInfo ready to apply
        self._manager: Any = None
        self.status = UpdateStatus(UpdateState.IDLE, f"CAPRI {self._current}")
        supported, reason = self.supported()
        if not supported:
            self._set(UpdateStatus(UpdateState.UNSUPPORTED, reason))

    @property
    def current_version(self) -> str:
        return str(self._current)

    def supported(self) -> tuple[bool, str]:
        if not getattr(sys, "frozen", False):
            return False, "Development build — updates are delivered to installed copies of CAPRI."
        if not self._public_key:
            return False, "This build has no update-signing key, so automatic updates are disabled for safety."
        if self._velopack is None:
            return False, "The update component is missing from this build."
        return True, ""

    # -- public operations (call from a worker thread) ------------------------------------
    def check(self) -> UpdateStatus:
        supported, reason = self.supported()
        if not supported:
            return self._set(UpdateStatus(UpdateState.UNSUPPORTED, reason))
        if not self._lock.acquire(blocking=False):
            return self.status
        try:
            self._set(UpdateStatus(UpdateState.CHECKING, "Checking for updates…"))
            asset, _feed, _base = self._fetch_verified()
            if asset is None:
                return self._set(UpdateStatus(UpdateState.UP_TO_DATE, f"CAPRI {self._current} is up to date."))
            return self._set(UpdateStatus(UpdateState.IDLE, f"CAPRI {asset.version} is available.", asset))
        except Exception as exc:  # network, verification, disk
            log.warning("Update check failed: %s", exc)
            return self._set(UpdateStatus(UpdateState.ERROR, _friendly(exc)))
        finally:
            self._lock.release()

    def download(self) -> UpdateStatus:
        """Download, verify and stage the newest update. Safe to call repeatedly."""
        supported, reason = self.supported()
        if not supported:
            return self._set(UpdateStatus(UpdateState.UNSUPPORTED, reason))
        if not self._lock.acquire(blocking=False):
            return self.status
        try:
            asset, feed_name, base_url = self._fetch_verified()
            if asset is None:
                return self._set(UpdateStatus(UpdateState.UP_TO_DATE, f"CAPRI {self._current} is up to date."))
            stage = self._staging / str(asset.version)
            stage.mkdir(parents=True, exist_ok=True)
            needed = asset.size * 3 + 50_000_000
            if shutil.disk_usage(stage).free < needed:
                raise OSError("Not enough free disk space to download the update.")
            package = stage / asset.file_name
            if not verify_file(package, asset.sha256, asset.size):
                self._set(UpdateStatus(UpdateState.DOWNLOADING, f"Downloading CAPRI {asset.version}…", asset))
                def report(pct: int, target: FeedAsset = asset) -> None:
                    self._set(UpdateStatus(UpdateState.DOWNLOADING, f"Downloading CAPRI {target.version}… {pct}%",
                                           target, pct))

                self._http.download(f"{base_url}/{asset.file_name}", package, report)
                if not verify_file(package, asset.sha256, asset.size):
                    package.unlink(missing_ok=True)
                    raise FeedError("The downloaded update failed its integrity check and was discarded.")
            local_feed = single_asset_feed(asset)
            for channel in set(VELOPACK_CHANNELS.values()) | {feed_name.split(".")[1]}:
                (stage / channel_feed_name(channel)).write_bytes(local_feed)
            manager = self._velopack.UpdateManager(str(stage))
            info = manager.check_for_updates()
            if not info:
                raise FeedError("The verified update could not be prepared for installation.")
            manager.download_updates(info)
            self._manager, self._pending = manager, info
            self._cleanup(keep=stage)
            return self._set(UpdateStatus(UpdateState.READY,
                                          f"CAPRI {asset.version} is ready — it installs when CAPRI next restarts.",
                                          asset, 100))
        except Exception as exc:
            log.warning("Update download failed: %s", exc)
            return self._set(UpdateStatus(UpdateState.ERROR, _friendly(exc)))
        finally:
            self._lock.release()

    def apply_on_exit(self) -> bool:
        """Ask Velopack to install the staged update after CAPRI exits (no restart)."""
        if self._pending is None or self._manager is None:
            return False
        try:
            self._manager.wait_exit_then_apply_updates(self._pending, True, False, None)
            return True
        except Exception:
            log.exception("Could not schedule update on exit")
            return False

    def restart_now(self) -> None:
        """Install the staged update and restart CAPRI immediately (user-initiated)."""
        if self._pending is None or self._manager is None:
            raise FeedError("No update is ready.")
        self._manager.apply_updates_and_restart(self._pending)

    # -- internals ------------------------------------------------------------------------
    def _fetch_verified(self) -> tuple[FeedAsset | None, str, str]:
        channel = self._channel()
        feed_name = channel_feed_name(VELOPACK_CHANNELS.get(channel, "win"))
        base_url = self._release_base(feed_name, prerelease=channel == "beta")
        feed = self._http.get_bytes(f"{base_url}/{feed_name}")
        signature = self._http.get_bytes(f"{base_url}/{feed_name}.sig").decode("ascii", "replace")
        if not verify_signature(feed, signature, self._public_key):
            raise FeedError("The update feed's signature is invalid, so the update was rejected.")
        asset = select_update(parse_feed(feed), self._current, PACKAGE_ID, allow_prerelease=channel == "beta")
        return asset, feed_name, base_url

    def _release_base(self, feed_name: str, *, prerelease: bool) -> str:
        if not prerelease:
            return f"https://github.com/{self._repo}/releases/latest/download"
        releases = self._http.get_json(f"https://api.github.com/repos/{self._repo}/releases?per_page=15")
        for release in releases:
            if release.get("draft"):
                continue
            names = {a.get("name") for a in release.get("assets", [])}
            if feed_name in names and f"{feed_name}.sig" in names:
                return f"https://github.com/{self._repo}/releases/download/{release['tag_name']}"
        raise FeedError("No beta release is available yet.")

    def _cleanup(self, keep: Path) -> None:
        for child in self._staging.iterdir() if self._staging.exists() else []:
            if child != keep and child.is_dir():
                shutil.rmtree(child, ignore_errors=True)

    def _set(self, status: UpdateStatus) -> UpdateStatus:
        self.status = status
        try:
            self._on_status(status)
        except Exception:
            log.exception("Update status listener failed")
        return status


def _friendly(exc: Exception) -> str:
    if isinstance(exc, FeedError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "No release has been published for this channel yet."
    if isinstance(exc, OSError) and "disk space" in str(exc):
        return str(exc)
    name = type(exc).__name__
    if "Connection" in name or "Timeout" in name:
        return "Couldn't reach the update server. CAPRI will try again later."
    return f"The update check failed ({name}). CAPRI will try again later."
