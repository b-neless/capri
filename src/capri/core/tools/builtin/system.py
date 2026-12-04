from __future__ import annotations

from datetime import datetime
from typing import Any

from capri.core.permissions.policy import Risk
from capri.core.tools.base import ToolContext, ToolInput, ToolSpec
from capri.core.tools.builtin.deps import ToolDeps


def system_tools(deps: ToolDeps) -> list[ToolSpec]:
    def status(_args: ToolInput, _ctx: ToolContext) -> dict[str, Any]:
        return deps.system_snapshot()

    def now(_args: ToolInput, _ctx: ToolContext) -> dict[str, Any]:
        local = datetime.now().astimezone()
        return {"local_time": local.strftime("%H:%M"), "date": local.strftime("%A %d %B %Y"),
                "timezone": str(local.tzinfo)}

    return [
        ToolSpec("system_status", "Current CPU, memory and disk usage, uptime and the busiest processes. Values "
                 "are measured; anything not listed (e.g. GPU temperature) is not available.", ToolInput, status,
                 Risk.READ_ONLY, idempotent=True),
        ToolSpec("time_now", "The current local date and time.", ToolInput, now, Risk.READ_ONLY, idempotent=True),
    ]
