from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from capri.core.counters import CounterService
from capri.core.memory import MemoryService
from capri.core.overlay import OverlayController
from capri.core.timers import TimerService


@dataclass
class ToolDeps:
    counters: CounterService
    memory: MemoryService
    overlay: OverlayController
    timers: TimerService
    system_snapshot: Callable[[], dict[str, Any]]
