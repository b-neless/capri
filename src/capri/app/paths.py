"""Where CAPRI keeps its data.

User data lives *outside* the Velopack install directory (``%LOCALAPPDATA%\\CAPRI``),
because Velopack replaces the app directory on every update and removes it on
uninstall. Data is stored in ``%APPDATA%\\CAPRI`` on Windows so that updates and
reinstalls never touch memories, counters or settings.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

DATA_DIR_ENV = "CAPRI_DATA_DIR"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "capri.db"

    @property
    def settings_file(self) -> Path:
        return self.root / "settings.json"

    @property
    def startup_state_file(self) -> Path:
        return self.root / "startup_state.json"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def backups_dir(self) -> Path:
        return self.root / "backups"

    @property
    def cache_dir(self) -> Path:
        return self.root / "cache"

    @property
    def updates_dir(self) -> Path:
        return self.cache_dir / "updates"

    @property
    def exports_dir(self) -> Path:
        return self.root / "exports"

    def ensure(self) -> AppPaths:
        for directory in (self.root, self.logs_dir, self.backups_dir, self.cache_dir, self.exports_dir):
            directory.mkdir(parents=True, exist_ok=True)
        return self


def default_data_root() -> Path:
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "CAPRI"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CAPRI"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "capri"


def resolve_paths(root: Path | None = None) -> AppPaths:
    return AppPaths(root or default_data_root()).ensure()
