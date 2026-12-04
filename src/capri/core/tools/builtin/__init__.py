"""Built-in tools. ``build_builtin_tools`` returns every spec wired to the given services."""

from __future__ import annotations

from capri.core.tools.base import ToolSpec
from capri.core.tools.builtin.counters import counter_tools
from capri.core.tools.builtin.memory import memory_tools
from capri.core.tools.builtin.overlay import overlay_tools
from capri.core.tools.builtin.system import system_tools
from capri.core.tools.builtin.timers import timer_tools
from capri.core.tools.builtin.deps import ToolDeps

__all__ = ["ToolDeps", "build_builtin_tools"]


def build_builtin_tools(deps: ToolDeps) -> list[ToolSpec]:
    return [
        *counter_tools(deps),
        *memory_tools(deps),
        *overlay_tools(deps),
        *timer_tools(deps),
        *system_tools(deps),
    ]
