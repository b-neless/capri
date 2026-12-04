"""User settings: a validated JSON document written atomically.

Secrets are never stored here — only the *name* of a credential held in the
system vault. Unknown keys are ignored so older builds can read newer files.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from capri.core.permissions.policy import AutonomyMode

log = logging.getLogger(__name__)

SETTINGS_VERSION = 1


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=True)


class ProviderConfig(_Model):
    kind: Literal["ollama", "lmstudio", "llamacpp", "anthropic", "openai", "gemini", "openai_compatible"] = "ollama"
    base_url: str = ""
    model: str = ""
    timeout_s: float = Field(120.0, ge=5, le=900)


class ModelSettings(_Model):
    mode: Literal["local", "hybrid", "cloud"] = "local"
    primary: ProviderConfig | None = None
    fallback: ProviderConfig | None = None
    max_steps: int = Field(8, ge=1, le=30)
    max_task_seconds: int = Field(120, ge=10, le=1800)
    max_output_tokens: int = Field(1024, ge=128, le=16384)
    temperature: float = Field(0.3, ge=0.0, le=2.0)


class GeneralSettings(_Model):
    autonomy_mode: AutonomyMode = AutonomyMode.ASSISTANT
    close_to_tray: bool = True
    start_minimized: bool = False
    performance_mode: Literal["balanced", "gaming", "max_intelligence", "battery"] = "balanced"
    concise_replies: bool = False
    tray_notice_shown: bool = False


class AppearanceSettings(_Model):
    theme: Literal["dark", "light"] = "dark"
    animations: bool = True


class OverlaySettings(_Model):
    enabled: bool = True
    click_through: bool = True


class HotkeySettings(_Model):
    enabled: bool = True
    toggle_overlay: str = "Ctrl+Alt+O"
    show_capri: str = "Ctrl+Alt+C"
    emergency_stop: str = "Ctrl+Alt+Shift+X"


class PrivacySettings(_Model):
    store_conversations: bool = True
    memory_from_conversation: bool = True


class UpdateSettings(_Model):
    channel: Literal["stable", "beta"] = "stable"
    auto_check: bool = True
    auto_download: bool = True
    check_interval_hours: int = Field(6, ge=1, le=168)


class Settings(_Model):
    version: int = SETTINGS_VERSION
    first_run_complete: bool = False
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    models: ModelSettings = Field(default_factory=ModelSettings)
    appearance: AppearanceSettings = Field(default_factory=AppearanceSettings)
    overlay: OverlaySettings = Field(default_factory=OverlaySettings)
    hotkeys: HotkeySettings = Field(default_factory=HotkeySettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    updates: UpdateSettings = Field(default_factory=UpdateSettings)


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._listeners: list[Callable[[Settings], None]] = []
        self._settings = self._load()

    @property
    def current(self) -> Settings:
        with self._lock:
            return self._settings

    def update(self, mutate: Callable[[Settings], None]) -> Settings:
        """Apply a change to a copy, validate it, persist atomically, then notify listeners."""
        with self._lock:
            working = self._settings.model_copy(deep=True)
            mutate(working)
            validated = Settings.model_validate(working.model_dump())
            self._write(validated)
            self._settings = validated
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(validated)
            except Exception:
                log.exception("Settings listener failed")
        return validated

    def on_change(self, listener: Callable[[Settings], None]) -> None:
        self._listeners.append(listener)

    def _load(self) -> Settings:
        if not self._path.exists():
            return Settings()
        try:
            return Settings.model_validate(json.loads(self._path.read_text(encoding="utf-8")))
        except Exception:
            broken = self._path.with_suffix(".corrupt.json")
            log.exception("Settings file unreadable; keeping a copy at %s and using defaults", broken)
            try:
                os.replace(self._path, broken)
            except OSError:
                pass
            return Settings()

    def _write(self, settings: Settings) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        temp.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temp, self._path)
