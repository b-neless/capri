"""Overlay state: which widgets exist, where they are and how they look.

The Qt overlay window only renders this state, so every overlay command
(voice, chat, AI tool call or drag-and-drop) is testable without a display.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from capri.core.clock import Clock, to_iso, utcnow
from capri.core.events import EventBus
from capri.core.overlay.schema import OverlayLayout, OverlayWidget, WidgetKind, resolve_color
from capri.core.storage.db import Database

DEFAULT_LAYOUT = "default"


class OverlayError(Exception):
    pass


class OverlayController:
    def __init__(self, db: Database, bus: EventBus | None = None, clock: Clock = utcnow) -> None:
        self._db = db
        self._bus = bus
        self._clock = clock
        self._lock = threading.RLock()
        self._layout = self._load_active()
        if bus is not None:
            bus.subscribe("counter.deleted", self._on_counter_deleted)
            bus.subscribe("timer.finished", self._on_timer_finished)

    # -- reading ------------------------------------------------------------------------
    @property
    def layout(self) -> OverlayLayout:
        with self._lock:
            return self._layout.model_copy(deep=True)

    def layout_names(self) -> list[str]:
        return [str(r["name"]) for r in self._db.query("SELECT name FROM overlay_layouts ORDER BY name")]

    # -- visibility ---------------------------------------------------------------------
    def set_visible(self, visible: bool) -> OverlayLayout:
        return self._mutate(lambda layout: setattr(layout, "visible", visible))

    def toggle(self) -> OverlayLayout:
        return self._mutate(lambda layout: setattr(layout, "visible", not layout.visible))

    def set_opacity(self, opacity: float) -> OverlayLayout:
        return self._mutate(lambda layout: setattr(layout, "opacity", max(0.2, min(1.0, opacity))))

    # -- widgets ------------------------------------------------------------------------
    def show_counter(self, counter_id: int, visible: bool = True, anchor: str | None = None) -> OverlayWidget:
        def change(layout: OverlayLayout) -> None:
            widget = layout.widget_for_counter(counter_id)
            if widget is None:
                if not visible:
                    return
                if len(layout.widgets) >= 32:
                    raise OverlayError("The overlay already has the maximum number of widgets.")
                widget = OverlayWidget(kind=WidgetKind.COUNTER, counter_id=counter_id, anchor=anchor or "top_right")
                layout.widgets.append(widget)
            widget.visible = visible
            if anchor is not None:
                widget.anchor = OverlayWidget(kind=WidgetKind.TEXT, anchor=anchor).anchor
                widget.free_x = widget.free_y = None
            if visible:
                layout.visible = True

        layout = self._mutate(change)
        widget = layout.widget_for_counter(counter_id)
        if widget is None:  # hidden a widget that never existed
            return OverlayWidget(kind=WidgetKind.COUNTER, counter_id=counter_id, visible=False)
        return widget

    def show_timer(self, timer_id: int, label: str = "") -> OverlayWidget:
        widget = OverlayWidget(kind=WidgetKind.TIMER, timer_id=timer_id, text=label[:200], anchor="top_center")

        def change(layout: OverlayLayout) -> None:
            layout.widgets = [w for w in layout.widgets if w.kind is not WidgetKind.TIMER or w.timer_id != timer_id]
            layout.widgets.append(widget)
            layout.visible = True

        self._mutate(change)
        return widget

    def hide_all_except(self, keep_widget_ids: set[str]) -> OverlayLayout:
        def change(layout: OverlayLayout) -> None:
            for widget in layout.widgets:
                widget.visible = widget.id in keep_widget_ids
            layout.visible = True

        return self._mutate(change)

    def configure(
        self,
        widget_id: str | None = None,
        *,
        anchor: str | None = None,
        color: str | None = None,
        scale: float | None = None,
        font_size: int | None = None,
        show_label: bool | None = None,
        monitor: int | None = None,
        background: str | None = None,
        clear_background: bool = False,
    ) -> list[OverlayWidget]:
        """Restyle one widget, or every visible widget when ``widget_id`` is None."""
        resolved_color = None
        if color is not None:
            resolved_color = resolve_color(color)
            if resolved_color is None:
                raise OverlayError(f"I don't know the colour '{color}'.")
        resolved_background = None
        if background is not None and not clear_background:
            resolved_background = resolve_color(background)
            if resolved_background is None:
                raise OverlayError(f"I don't know the colour '{background}'.")
        if anchor is not None:
            anchor = OverlayWidget(kind=WidgetKind.TEXT, anchor=anchor).anchor
        changed_ids: list[str] = []

        def change(layout: OverlayLayout) -> None:
            targets = [w for w in layout.widgets if (w.id == widget_id if widget_id else w.visible)]
            if widget_id and not targets:
                raise OverlayError("That overlay widget no longer exists.")
            for widget in targets:
                if anchor is not None:
                    widget.anchor = anchor
                    widget.free_x = widget.free_y = None
                if resolved_color is not None:
                    widget.style.color = resolved_color
                if scale is not None:
                    widget.style.font_size = int(max(8, min(96, round(widget.style.font_size * scale))))
                if font_size is not None:
                    widget.style.font_size = int(max(8, min(96, font_size)))
                if show_label is not None:
                    widget.style.show_label = show_label
                if monitor is not None:
                    widget.monitor = max(0, min(8, monitor))
                if clear_background:
                    widget.style.background = None
                elif resolved_background is not None:
                    widget.style.background = resolved_background
                changed_ids.append(widget.id)

        layout = self._mutate(change)
        return [w for w in layout.widgets if w.id in changed_ids]

    def move_widget(self, widget_id: str, free_x: float, free_y: float, monitor: int | None = None) -> None:
        def change(layout: OverlayLayout) -> None:
            widget = layout.widget(widget_id)
            if widget is None:
                raise OverlayError("That overlay widget no longer exists.")
            widget.free_x = max(0.0, min(1.0, free_x))
            widget.free_y = max(0.0, min(1.0, free_y))
            if monitor is not None:
                widget.monitor = monitor

        self._mutate(change)

    def remove_widget(self, widget_id: str) -> None:
        self._mutate(lambda layout: setattr(layout, "widgets", [w for w in layout.widgets if w.id != widget_id]))

    # -- layouts ------------------------------------------------------------------------
    def save_as(self, name: str, profile: str | None = None) -> OverlayLayout:
        with self._lock:
            layout = self._layout.model_copy(deep=True)
            layout.name = name.strip()[:60] or DEFAULT_LAYOUT
            layout.profile = profile
            self._layout = layout
            self._persist(layout)
        self._publish()
        return self.layout

    def load(self, name: str) -> OverlayLayout:
        row = self._db.query_one("SELECT spec FROM overlay_layouts WHERE name = ?", (name,))
        if row is None:
            raise OverlayError(f"There is no saved layout called '{name}'.")
        with self._lock:
            self._layout = OverlayLayout.model_validate_json(row["spec"])
            self._persist(self._layout)
        self._publish()
        return self.layout

    # -- internals ----------------------------------------------------------------------
    def _mutate(self, change: Any) -> OverlayLayout:
        with self._lock:
            working = self._layout.model_copy(deep=True)
            change(working)
            validated = OverlayLayout.model_validate(working.model_dump())
            self._layout = validated
            self._persist(validated)
        self._publish()
        return self.layout

    def _persist(self, layout: OverlayLayout) -> None:
        now = to_iso(self._clock())
        with self._db.transaction() as conn:
            conn.execute("UPDATE overlay_layouts SET active = 0 WHERE name != ?", (layout.name,))
            conn.execute(
                "INSERT INTO overlay_layouts (name, profile, spec, active, updated_at) VALUES (?, ?, ?, 1, ?)"
                " ON CONFLICT(name) DO UPDATE SET profile = excluded.profile, spec = excluded.spec,"
                " active = 1, updated_at = excluded.updated_at",
                (layout.name, layout.profile, layout.model_dump_json(), now),
            )

    def _load_active(self) -> OverlayLayout:
        row = self._db.query_one("SELECT spec FROM overlay_layouts WHERE active = 1 ORDER BY updated_at DESC LIMIT 1")
        if row is None:
            return OverlayLayout(name=DEFAULT_LAYOUT)
        try:
            return OverlayLayout.model_validate(json.loads(row["spec"]))
        except Exception:
            return OverlayLayout(name=DEFAULT_LAYOUT)

    def _on_counter_deleted(self, _topic: str, counter: Any) -> None:
        counter_id = getattr(counter, "id", None)
        self._mutate(
            lambda layout: setattr(
                layout,
                "widgets",
                [w for w in layout.widgets if not (w.kind is WidgetKind.COUNTER and w.counter_id == counter_id)],
            )
        )

    def _on_timer_finished(self, _topic: str, timer: Any) -> None:
        timer_id = getattr(timer, "id", None)
        self._mutate(
            lambda layout: setattr(
                layout,
                "widgets",
                [w for w in layout.widgets if not (w.kind is WidgetKind.TIMER and w.timer_id == timer_id)],
            )
        )

    def _publish(self) -> None:
        if self._bus is not None:
            self._bus.publish("overlay.changed", self.layout)
