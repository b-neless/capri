from __future__ import annotations

from typing import Any

from pydantic import Field

from capri.core.counters import CounterExistsError, CounterService, format_number
from capri.core.counters.names import is_generic_reference
from capri.core.permissions.policy import Risk
from capri.core.tools.base import ToolContext, ToolError, ToolInput, ToolSpec
from capri.core.tools.builtin.deps import ToolDeps

_COUNTER_FIELD = Field(description="Counter name, matched loosely (e.g. 'deaths', 'my death counter').", max_length=80)


class CounterCreateIn(ToolInput):
    name: str = Field(min_length=1, max_length=60, description="Short name, e.g. 'Deaths' or 'Diamonds'.")
    step: float = Field(1, description="Default amount added per increment.")
    goal: float | None = Field(None, description="Optional target value.")
    unit: str = Field("", max_length=20)
    show_on_overlay: bool = Field(True, description="Show the counter on the on-screen overlay.")


class CounterRefIn(ToolInput):
    counter: str = _COUNTER_FIELD


class CounterAdjustIn(ToolInput):
    counter: str = _COUNTER_FIELD
    amount: float = Field(1, description="Positive to add, negative to subtract.", ge=-1e9, le=1e9)


class CounterSetIn(ToolInput):
    counter: str = _COUNTER_FIELD
    value: float = Field(ge=-1e12, le=1e12)


class CounterUpdateIn(ToolInput):
    counter: str = _COUNTER_FIELD
    new_name: str | None = Field(None, max_length=60)
    goal: float | None = None
    clear_goal: bool = False
    unit: str | None = Field(None, max_length=20)
    step: float | None = None


class CounterSessionIn(ToolInput):
    counter: str | None = Field(None, description="Counter name, or omit to start a new session for all counters.")


class EmptyIn(ToolInput):
    pass


def _resolve(service: CounterService, name: str) -> Any:
    if is_generic_reference(name):
        counters = service.list_counters()
        if len(counters) == 1:
            return counters[0]
        raise ToolError("Which counter? " + (", ".join(c.name for c in counters) or "There are no counters yet."))
    return service.resolve(name)


def counter_tools(deps: ToolDeps) -> list[ToolSpec]:
    svc = deps.counters

    def create(args: CounterCreateIn, _ctx: ToolContext) -> dict[str, Any]:
        try:
            counter = svc.create(args.name, step=args.step, goal=args.goal, unit=args.unit)
            created = True
        except CounterExistsError as exc:
            counter = exc.counter
            created = False
        if args.show_on_overlay:
            deps.overlay.show_counter(counter.id, True)
        return {"created": created, "counter": counter.to_dict()}

    def adjust(args: CounterAdjustIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        updated = svc.adjust(counter.id, args.amount, source="assistant")
        return {"counter": updated.to_dict(), "previous_value": counter.value}

    def set_value(args: CounterSetIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        return {"counter": svc.set_value(counter.id, args.value, source="assistant").to_dict()}

    def reset(args: CounterRefIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        return {"counter": svc.reset(counter.id, source="assistant").to_dict(), "previous_value": counter.value}

    def undo(args: CounterRefIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        event = svc.undo_last(counter.id)
        return {"undone": event is not None, "counter": svc.get(counter.id).to_dict()}

    def get(args: CounterRefIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        return svc.stats(counter.id).to_dict()

    def list_all(_args: EmptyIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"counters": [c.to_dict() for c in svc.list_counters()]}

    def pause(args: CounterRefIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"counter": svc.set_paused(_resolve(svc, args.counter).id, True).to_dict()}

    def resume(args: CounterRefIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"counter": svc.set_paused(_resolve(svc, args.counter).id, False).to_dict()}

    def new_session(args: CounterSessionIn, _ctx: ToolContext) -> dict[str, Any]:
        target = None if args.counter is None else _resolve(svc, args.counter).id
        return {"counters": [c.to_dict() for c in svc.new_session(target)]}

    def update(args: CounterUpdateIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        updated = svc.update(
            counter.id, name=args.new_name, unit=args.unit, step=args.step, goal=args.goal, clear_goal=args.clear_goal
        )
        return {"counter": updated.to_dict()}

    def delete(args: CounterRefIn, _ctx: ToolContext) -> dict[str, Any]:
        counter = _resolve(svc, args.counter)
        svc.delete(counter.id)
        return {"deleted": counter.name}

    def verify_adjust(args: CounterAdjustIn, output: dict[str, Any], _ctx: ToolContext) -> bool:
        stored = svc.get(output["counter"]["id"])
        return abs(stored.value - (output["previous_value"] + args.amount)) < 1e-9

    return [
        ToolSpec("counter_list", "List all counters with their current values.", EmptyIn, list_all,
                 Risk.READ_ONLY, idempotent=True),
        ToolSpec("counter_get", "Get a counter's value and statistics (session total, lifetime total, "
                 "hourly rate, average interval, goal progress).", CounterRefIn, get, Risk.READ_ONLY,
                 idempotent=True),
        ToolSpec("counter_create", "Create a new counter (e.g. deaths, wins, diamonds) and optionally show it on "
                 "the overlay. Returns the existing counter if the name is already used.", CounterCreateIn, create,
                 Risk.LOW, side_effects="creates a local counter", idempotent=True,
                 summarize=lambda a: f"Create counter '{a.name}'"),
        ToolSpec("counter_adjust", "Add to or subtract from a counter. Use one call with the total amount.",
                 CounterAdjustIn, adjust, Risk.LOW, side_effects="changes a counter value",
                 summarize=lambda a: f"Change '{a.counter}' by {format_number(a.amount)}", verify=verify_adjust),
        ToolSpec("counter_set", "Set a counter to an exact value.", CounterSetIn, set_value, Risk.LOW,
                 side_effects="changes a counter value", idempotent=True,
                 summarize=lambda a: f"Set '{a.counter}' to {format_number(a.value)}"),
        ToolSpec("counter_reset", "Reset a counter to zero (history and lifetime totals are kept).", CounterRefIn,
                 reset, Risk.LOW, side_effects="resets a counter", idempotent=True,
                 summarize=lambda a: f"Reset '{a.counter}' to 0"),
        ToolSpec("counter_undo", "Undo the most recent change to a counter.", CounterRefIn, undo, Risk.LOW,
                 side_effects="reverts the last counter change", summarize=lambda a: f"Undo last change to '{a.counter}'"),
        ToolSpec("counter_pause", "Pause a counter so it ignores increments, keeping its value.", CounterRefIn,
                 pause, Risk.LOW, idempotent=True),
        ToolSpec("counter_resume", "Resume a paused counter.", CounterRefIn, resume, Risk.LOW, idempotent=True),
        ToolSpec("counter_new_session", "Start a new session (session totals and rates restart; lifetime totals "
                 "are kept).", CounterSessionIn, new_session, Risk.LOW),
        ToolSpec("counter_update", "Rename a counter or change its goal, unit or step.", CounterUpdateIn, update,
                 Risk.LOW, idempotent=True),
        ToolSpec("counter_delete", "Permanently delete a counter and its history. Needs user approval.",
                 CounterRefIn, delete, Risk.HIGH, side_effects="permanently deletes a counter and its history",
                 idempotent=True, summarize=lambda a: f"Permanently delete the counter '{a.counter}' and its history"),
    ]
