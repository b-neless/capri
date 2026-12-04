"""Validated overlay widget specifications.

The AI composes overlay content by producing these structured specs — never
arbitrary UI code. Everything is bounded (sizes, text length, colours) so a
spec cannot break the renderer or hide the screen.
"""

from __future__ import annotations

import re
import uuid
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

ANCHORS = (
    "top_left",
    "top_center",
    "top_right",
    "center_left",
    "center_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
)

COLOR_NAMES: dict[str, str] = {
    "cyan": "#38E1FF",
    "blue": "#3B8BFF",
    "green": "#3DDC84",
    "lime": "#A6F04A",
    "teal": "#2EC4B6",
    "red": "#FF4D5E",
    "orange": "#FF9F43",
    "yellow": "#FFD43B",
    "gold": "#F5C542",
    "purple": "#A970FF",
    "violet": "#8F6BFF",
    "magenta": "#FF4FD8",
    "pink": "#FF7AB6",
    "white": "#FFFFFF",
    "grey": "#B8C2CC",
    "gray": "#B8C2CC",
    "black": "#000000",
}

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def resolve_color(value: str) -> str | None:
    value = value.strip().lower()
    if value in COLOR_NAMES:
        return COLOR_NAMES[value]
    if _HEX.match(value):
        return value.upper()
    return None


class WidgetKind(str, Enum):
    COUNTER = "counter"
    TIMER = "timer"
    TEXT = "text"


class WidgetStyle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    font_size: int = Field(22, ge=8, le=96)
    color: str = "#38E1FF"
    background: str | None = "#000000"
    background_opacity: float = Field(0.45, ge=0.0, le=1.0)
    show_label: bool = True

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        resolved = resolve_color(value)
        if resolved is None:
            raise ValueError("colour must be a known colour name or #RRGGBB")
        return resolved

    @field_validator("background")
    @classmethod
    def _background(cls, value: str | None) -> str | None:
        if value is None:
            return None
        resolved = resolve_color(value)
        if resolved is None:
            raise ValueError("background must be a known colour name or #RRGGBB")
        return resolved


class OverlayWidget(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    kind: WidgetKind
    counter_id: int | None = None
    timer_id: int | None = None
    text: str = Field("", max_length=200)
    anchor: str = "top_right"
    # Free placement (used after dragging in edit mode): fractions of the screen.
    free_x: float | None = Field(None, ge=0.0, le=1.0)
    free_y: float | None = Field(None, ge=0.0, le=1.0)
    monitor: int = Field(0, ge=0, le=8)
    visible: bool = True
    style: WidgetStyle = Field(default_factory=WidgetStyle)

    @field_validator("anchor")
    @classmethod
    def _anchor(cls, value: str) -> str:
        value = value.strip().lower().replace(" ", "_").replace("centre", "center")
        if value not in ANCHORS:
            raise ValueError(f"anchor must be one of {', '.join(ANCHORS)}")
        return value


class OverlayLayout(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field("default", min_length=1, max_length=60)
    profile: str | None = None
    visible: bool = True
    opacity: float = Field(1.0, ge=0.2, le=1.0)
    widgets: list[OverlayWidget] = Field(default_factory=list, max_length=32)

    def widget_for_counter(self, counter_id: int) -> OverlayWidget | None:
        for widget in self.widgets:
            if widget.kind is WidgetKind.COUNTER and widget.counter_id == counter_id:
                return widget
        return None

    def widget(self, widget_id: str) -> OverlayWidget | None:
        for widget in self.widgets:
            if widget.id == widget_id:
                return widget
        return None
