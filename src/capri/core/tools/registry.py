"""Dynamic registry of available tools."""

from __future__ import annotations

import threading
from typing import Any

from capri.core.tools.base import ToolSpec


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._lock = threading.Lock()

    def register(self, spec: ToolSpec) -> None:
        with self._lock:
            if spec.name in self._tools:
                raise ValueError(f"Tool {spec.name!r} is already registered")
            self._tools[spec.name] = spec

    def register_all(self, specs: list[ToolSpec]) -> None:
        for spec in specs:
            self.register(spec)

    def unregister(self, name: str) -> None:
        with self._lock:
            self._tools.pop(name, None)

    def get(self, name: str) -> ToolSpec | None:
        with self._lock:
            return self._tools.get(name)

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._tools)

    def all(self) -> list[ToolSpec]:
        with self._lock:
            return [self._tools[name] for name in sorted(self._tools)]

    def schemas(self, names: list[str] | None = None) -> list[dict[str, Any]]:
        specs = self.all() if names is None else [s for s in self.all() if s.name in names]
        return [spec.model_schema() for spec in specs]
