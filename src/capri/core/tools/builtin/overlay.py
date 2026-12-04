from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from capri.core.counters.names import is_generic_reference
from capri.core.overlay.schema import ANCHORS
from capri.core.permissions.policy import Risk
from capri.core.tools.base import ToolContext, ToolError, ToolInput, ToolSpec
from capri.core.tools.builtin.deps import ToolDeps

Anchor = Literal[
    "top_left", "top_center", "top_right", "center_left", "center_right", "bottom_left", "bottom_center",
    "bottom_right",
]
assert set(Anchor.__args__) == set(ANCHORS)  # type: ignore[attr-defined]


class VisibleIn(ToolInput):
    visible: bool


class ShowCounterIn(ToolInput):
    counter: str = Field(max_length=80)
    visible: bool = True
    anchor: Anchor | None = None


class StyleIn(ToolInput):
    counter: str | None = Field(None, description="Counter whose widget to restyle; omit for all visible widgets.")
    anchor: Anchor | None = None
    color: str | None = Field(None, max_length=20, description="Colour name (e.g. green) or #RRGGBB.")
    scale: float | None = Field(None, ge=0.25, le=4, description="Multiply the text size, e.g. 0.8 for smaller.")
    show_label: bool | None = Field(None, description="False to show only the number.")
    monitor: int | None = Field(None, ge=0, le=8, description="0 = primary display, 1 = second display, ...")


class FocusIn(ToolInput):
    counter: str = Field(max_length=80, description="The only counter to keep visible.")


def overlay_tools(deps: ToolDeps) -> list[ToolSpec]:
    overlay = deps.overlay

    def counter_id(name: str) -> int:
        if is_generic_reference(name):
            counters = deps.counters.list_counters()
            if len(counters) == 1:
                return counters[0].id
            raise ToolError("Which counter? " + ", ".join(c.name for c in counters))
        return deps.counters.resolve(name).id

    def set_visible(args: VisibleIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"visible": overlay.set_visible(args.visible).visible}

    def show_counter(args: ShowCounterIn, _ctx: ToolContext) -> dict[str, Any]:
        widget = overlay.show_counter(counter_id(args.counter), args.visible, anchor=args.anchor)
        return {"widget": widget.model_dump(mode="json")}

    def style(args: StyleIn, _ctx: ToolContext) -> dict[str, Any]:
        widget_id = None
        if args.counter is not None:
            cid = counter_id(args.counter)
            widget = overlay.layout.widget_for_counter(cid) or overlay.show_counter(cid, True)
            widget_id = widget.id
        changed = overlay.configure(widget_id, anchor=args.anchor, color=args.color, scale=args.scale,
                                    show_label=args.show_label, monitor=args.monitor)
        if not changed:
            raise ToolError("There is nothing visible on the overlay to change yet.")
        return {"widgets": [w.model_dump(mode="json") for w in changed]}

    def focus(args: FocusIn, _ctx: ToolContext) -> dict[str, Any]:
        cid = counter_id(args.counter)
        widget = overlay.layout.widget_for_counter(cid) or overlay.show_counter(cid, True)
        overlay.hide_all_except({widget.id})
        return {"visible_widget": widget.id}

    def state(_args: ToolInput, _ctx: ToolContext) -> dict[str, Any]:
        return overlay.layout.model_dump(mode="json")

    return [
        ToolSpec("overlay_set_visible", "Show or hide the whole on-screen overlay.", VisibleIn, set_visible,
                 Risk.LOW, idempotent=True),
        ToolSpec("overlay_show_counter", "Show (or hide) a counter on the overlay, optionally at a screen corner.",
                 ShowCounterIn, show_counter, Risk.LOW, idempotent=True),
        ToolSpec("overlay_style", "Move, recolour, resize or simplify overlay widgets.", StyleIn, style,
                 Risk.LOW, idempotent=True),
        ToolSpec("overlay_focus_counter", "Hide every overlay widget except one counter.", FocusIn, focus,
                 Risk.LOW, idempotent=True),
        ToolSpec("overlay_state", "Describe what is currently on the overlay.", ToolInput, state, Risk.READ_ONLY,
                 idempotent=True),
    ]
