from __future__ import annotations

from typing import Any

from pydantic import Field

from capri.core.clock import format_duration
from capri.core.permissions.policy import Risk
from capri.core.tools.base import ToolContext, ToolInput, ToolSpec
from capri.core.tools.builtin.deps import ToolDeps


class TimerStartIn(ToolInput):
    seconds: float = Field(ge=1, le=7 * 24 * 3600)
    label: str = Field("", max_length=80)
    show_on_overlay: bool = True


class TimerCancelIn(ToolInput):
    timer_id: int | None = Field(None, description="Omit to cancel all running timers.")


def timer_tools(deps: ToolDeps) -> list[ToolSpec]:
    svc = deps.timers

    def start(args: TimerStartIn, _ctx: ToolContext) -> dict[str, Any]:
        timer = svc.start(args.seconds, args.label)
        if args.show_on_overlay:
            deps.overlay.show_timer(timer.id, timer.title)
        return {"id": timer.id, "label": timer.title, "due_at": timer.due_at.isoformat()}

    def list_active(_args: ToolInput, _ctx: ToolContext) -> dict[str, Any]:
        from capri.core.clock import utcnow

        now = utcnow()
        return {"timers": [{"id": t.id, "label": t.title, "remaining": format_duration(t.remaining_s(now))}
                           for t in svc.active()]}

    def cancel(args: TimerCancelIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"cancelled": [t.id for t in svc.cancel(args.timer_id)]}

    return [
        ToolSpec("timer_start", "Start a countdown timer. CAPRI notifies when it ends (while CAPRI is running).",
                 TimerStartIn, start, Risk.LOW, side_effects="starts a timer",
                 summarize=lambda a: f"Start a {format_duration(a.seconds)} timer"),
        ToolSpec("timer_list", "List running timers and time remaining.", ToolInput, list_active, Risk.READ_ONLY,
                 idempotent=True),
        ToolSpec("timer_cancel", "Cancel a timer, or all running timers.", TimerCancelIn, cancel, Risk.LOW,
                 idempotent=True),
    ]
