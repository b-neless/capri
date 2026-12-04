"""Transparent, always-on-top, click-through HUD.

* Renders the ``OverlayLayout`` from ``OverlayController``; values come live from
  the counter and timer services, never from placeholders.
* Never takes focus (``WindowDoesNotAcceptFocus`` + ``WA_ShowWithoutActivating``),
  is click-through by default, and repaints only when state changes (plus once
  a second while a timer is visible).
* No injection or rendering hooks: it is an ordinary top-level window, so it
  shows over borderless/windowed games but not over exclusive fullscreen.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from capri.core.clock import format_duration, utcnow
from capri.core.counters import format_number
from capri.core.overlay import OverlayLayout, OverlayWidget, WidgetKind

log = logging.getLogger(__name__)

MARGIN = 24
GAP = 8
PAD_X = 14
PAD_Y = 8


@dataclass
class _Placed:
    widget: OverlayWidget
    rect: QRect
    text: str


class OverlayWindow(QWidget):
    def __init__(self, container: Any, monitor: int) -> None:
        super().__init__(None)
        self._container = container
        self.monitor = monitor
        self._layout: OverlayLayout = container.overlay.layout
        self._edit = False
        self._placed: list[_Placed] = []
        self._drag: tuple[str, QPoint] | None = None
        self.setWindowTitle("CAPRI Overlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._apply_flags()
        self._fit_screen()

    # -- configuration --------------------------------------------------------------------
    def _apply_flags(self) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.NoDropShadowWindowHint)
        if not self._edit:
            flags |= Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
        self.setWindowFlags(flags)

    def _fit_screen(self) -> None:
        screens = QGuiApplication.screens()
        screen = screens[self.monitor] if self.monitor < len(screens) else QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

    def set_layout(self, layout: OverlayLayout) -> None:
        self._layout = layout
        self.update()

    def set_edit_mode(self, enabled: bool) -> None:
        if enabled == self._edit:
            return
        visible = self.isVisible()
        self._edit = enabled
        self._apply_flags()
        self._fit_screen()
        if visible or enabled:
            self.show()
        if enabled:
            self.raise_()
            self.activateWindow()
        self.update()

    def widgets_here(self) -> list[OverlayWidget]:
        screens = len(QGuiApplication.screens()) or 1
        return [w for w in self._layout.widgets if w.visible and min(w.monitor, screens - 1) == self.monitor]

    # -- painting -------------------------------------------------------------------------
    def _text_for(self, widget: OverlayWidget) -> str | None:
        if widget.kind is WidgetKind.COUNTER and widget.counter_id is not None:
            try:
                counter = self._container.counters.get(widget.counter_id)
            except Exception:
                return None
            value = format_number(counter.value)
            if counter.goal is not None:
                value = f"{value} / {format_number(counter.goal)}"
            if counter.paused:
                value += " ⏸"
            return f"{counter.name}  {value}" if widget.style.show_label else value
        if widget.kind is WidgetKind.TIMER and widget.timer_id is not None:
            try:
                timer = self._container.timers.get(widget.timer_id)
            except Exception:
                return None
            if timer.fired_at or timer.cancelled_at:
                return None
            remaining = format_duration(timer.remaining_s(utcnow()))
            label = timer.label or "Timer"
            return f"{label}  {remaining}" if widget.style.show_label else remaining
        if widget.kind is WidgetKind.TEXT:
            return widget.text or None
        return None

    def _place(self, painter: QPainter) -> list[_Placed]:
        area = self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        stacks: dict[str, int] = {}
        placed: list[_Placed] = []
        for widget in self.widgets_here():
            text = self._text_for(widget)
            if not text:
                continue
            font = QFont(painter.font())
            font.setPointSize(widget.style.font_size)
            font.setWeight(QFont.Weight.DemiBold)
            metrics = QFontMetrics(font)
            width = metrics.horizontalAdvance(text) + PAD_X * 2
            height = metrics.height() + PAD_Y * 2
            if widget.free_x is not None and widget.free_y is not None:
                x = int(widget.free_x * self.width())
                y = int(widget.free_y * self.height())
            else:
                anchor = widget.anchor
                offset = stacks.get(anchor, 0)
                stacks[anchor] = offset + height + GAP
                if anchor.endswith("left"):
                    x = area.left()
                elif anchor.endswith("right"):
                    x = area.right() - width
                else:
                    x = area.center().x() - width // 2
                if anchor.startswith("top"):
                    y = area.top() + offset
                elif anchor.startswith("bottom"):
                    y = area.bottom() - height - offset
                else:
                    y = area.center().y() - height // 2 + offset
            rect = QRect(x, y, width, height)
            rect.moveLeft(max(0, min(rect.left(), self.width() - width)))
            rect.moveTop(max(0, min(rect.top(), self.height() - height)))
            placed.append(_Placed(widget, rect, text))
        return placed

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setOpacity(self._layout.opacity)
        if self._edit:
            painter.fillRect(self.rect(), QColor(0, 0, 0, 60))
            painter.setPen(QColor("#38E1FF"))
            hint = "Overlay edit mode — drag widgets to move them. Press Esc or Done in CAPRI to finish."
            painter.drawText(self.rect().adjusted(0, 12, 0, 0), Qt.AlignmentFlag.AlignHCenter, hint)
        self._placed = self._place(painter)
        for item in self._placed:
            style = item.widget.style
            if style.background:
                bg = QColor(style.background)
                bg.setAlphaF(style.background_opacity)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(QRectF(item.rect), 10, 10)
            if self._edit:
                painter.setPen(QPen(QColor("#38E1FF"), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(QRectF(item.rect).adjusted(-3, -3, 3, 3), 12, 12)
            font = QFont(painter.font())
            font.setPointSize(style.font_size)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            shadow = QColor(0, 0, 0, 160)
            painter.setPen(shadow)
            painter.drawText(item.rect.translated(1, 1), Qt.AlignmentFlag.AlignCenter, item.text)
            painter.setPen(QColor(style.color))
            painter.drawText(item.rect, Qt.AlignmentFlag.AlignCenter, item.text)
        painter.end()

    # -- edit-mode dragging ---------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._edit or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        for item in reversed(self._placed):
            if item.rect.contains(pos):
                self._drag = (item.widget.id, pos - item.rect.topLeft())
                return

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        widget_id, grab = self._drag
        top_left = event.position().toPoint() - grab
        for item in self._placed:
            if item.widget.id == widget_id:
                item.rect.moveTopLeft(top_left)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        widget_id, grab = self._drag
        self._drag = None
        top_left = event.position().toPoint() - grab
        fx = max(0.0, min(1.0, top_left.x() / max(1, self.width())))
        fy = max(0.0, min(1.0, top_left.y() / max(1, self.height())))
        try:
            self._container.overlay.move_widget(widget_id, fx, fy, self.monitor)
        except Exception:
            log.exception("Could not move overlay widget")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._edit and event.key() == Qt.Key.Key_Escape:
            manager = getattr(self, "manager", None)
            if manager is not None:
                manager.set_edit_mode(False)


class OverlayManager:
    """Keeps one overlay window per monitor that has visible widgets."""

    def __init__(self, container: Any, qt_bus: Any) -> None:
        self._container = container
        self._windows: dict[int, OverlayWindow] = {}
        self._enabled = container.settings.overlay.enabled and not container.safe_mode
        self.edit_mode = False
        self._ticker = QTimer()
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self._tick)
        qt_bus.event.connect(self._on_event)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.sync()

    def set_edit_mode(self, enabled: bool) -> None:
        self.edit_mode = enabled and self._enabled
        if self.edit_mode and not self._container.overlay.layout.visible:
            self._container.overlay.set_visible(True)
        self.sync()

    def toggle(self) -> bool:
        return self._container.overlay.toggle().visible

    def windows(self) -> list[OverlayWindow]:
        return list(self._windows.values())

    def sync(self) -> None:
        if self._container.closed:
            self.close()
            return
        layout = self._container.overlay.layout
        screens = len(QGuiApplication.screens()) or 1
        wanted: set[int] = set()
        if self._enabled and layout.visible:
            wanted = {min(w.monitor, screens - 1) for w in layout.widgets if w.visible}
            if self.edit_mode:
                wanted.add(0)
        for monitor in list(self._windows):
            if monitor not in wanted:
                self._windows.pop(monitor).close()
        for monitor in wanted:
            window = self._windows.get(monitor)
            if window is None:
                window = OverlayWindow(self._container, monitor)
                window.manager = self  # type: ignore[attr-defined]
                self._windows[monitor] = window
            window.set_layout(layout)
            window.set_edit_mode(self.edit_mode)
            if not window.isVisible():
                window.show()
            window.update()
        has_timer = any(w.kind is WidgetKind.TIMER and w.visible for w in layout.widgets)
        if has_timer and self._windows and not self._ticker.isActive():
            self._ticker.start()
        elif (not has_timer or not self._windows) and self._ticker.isActive():
            self._ticker.stop()

    def _on_event(self, topic: str, _payload: Any) -> None:
        if self._container.closed:
            return
        if topic == "overlay.changed":
            self.sync()
        elif topic.startswith(("counter.", "timer.")):
            for window in self._windows.values():
                window.update()

    def _tick(self) -> None:
        for window in self._windows.values():
            window.update()

    def close(self) -> None:
        self._ticker.stop()
        for window in self._windows.values():
            window.close()
        self._windows.clear()
