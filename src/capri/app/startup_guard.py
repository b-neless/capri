"""Crash-loop detection.

``begin()`` is called at startup and ``mark_healthy()`` once the UI has been up
for a while. If several starts in a row never became healthy, CAPRI starts in
safe mode (no overlay, hotkeys or automatic update installs) so the user can
still open settings, export data or roll forward to a fixed release.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

FAILURE_THRESHOLD = 3


class StartupGuard:
    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict[str, int | bool]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return {"pending": bool(data.get("pending")), "failures": int(data.get("failures", 0))}
        except (OSError, ValueError):
            return {"pending": False, "failures": 0}

    def _write(self, data: dict[str, int | bool]) -> None:
        try:
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("Could not write startup state")

    def begin(self) -> bool:
        """Record a startup attempt. Returns True if CAPRI should start in safe mode."""
        state = self._read()
        failures = int(state["failures"]) + (1 if state["pending"] else 0)
        self._write({"pending": True, "failures": failures})
        if failures >= FAILURE_THRESHOLD:
            log.warning("CAPRI failed to start %s times in a row; starting in safe mode", failures)
            return True
        return False

    def mark_healthy(self) -> None:
        self._write({"pending": False, "failures": 0})

    def mark_clean_exit(self) -> None:
        state = self._read()
        self._write({"pending": False, "failures": int(state["failures"]) if state["pending"] else 0})
