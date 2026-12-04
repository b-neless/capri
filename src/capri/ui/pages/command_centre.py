"""Command Centre: CAPRI's status at a glance plus quick actions."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from capri.core.clock import format_duration, utcnow
from capri.core.counters import format_number
from capri.ui.widgets import card, page_header


class CommandCentrePage(QWidget):
    navigate = Signal(str)

    def __init__(self, container: Any, qt_bus: Any, overlay_manager: Any, stop_all: Any) -> None:
        super().__init__()
        self._c = container
        self._overlay_manager = overlay_manager
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.addWidget(page_header("Command Centre", "Everything CAPRI is doing, in one place."))
        if container.safe_mode:
            banner = QLabel("Safe mode: CAPRI had trouble starting several times, so the overlay, hotkeys and "
                            "automatic update installs are paused. Check for an update in Settings → Updates.")
            banner.setObjectName("Banner")
            banner.setWordWrap(True)
            root.addWidget(banner)

        grid = QGridLayout()
        grid.setSpacing(14)
        self._labels: dict[str, QLabel] = {}
        specs = [("intelligence", "Intelligence", 0, 0, 1, 2), ("autonomy", "Autonomy", 0, 2, 1, 1),
                 ("counters", "Counters", 1, 0, 1, 1), ("timers", "Timers", 1, 1, 1, 1),
                 ("memory", "Memory", 1, 2, 1, 1), ("overlay", "Overlay", 2, 0, 1, 1),
                 ("updates", "Updates", 2, 1, 1, 2)]
        for key, title, row, col, rs, cs in specs:
            frame, layout = card(title)
            label = QLabel("…")
            label.setWordWrap(True)
            layout.addWidget(label)
            layout.addStretch(1)
            self._labels[key] = label
            grid.addWidget(frame, row, col, rs, cs)
        root.addLayout(grid)

        actions = QHBoxLayout()
        talk = QPushButton("Talk to CAPRI")
        talk.setObjectName("Primary")
        talk.clicked.connect(lambda: self.navigate.emit("conversation"))
        counters = QPushButton("Counters")
        counters.clicked.connect(lambda: self.navigate.emit("gaming"))
        overlay = QPushButton("Show / hide overlay")
        overlay.clicked.connect(lambda: overlay_manager.toggle())
        edit = QPushButton("Edit overlay layout")
        edit.clicked.connect(lambda: overlay_manager.set_edit_mode(not overlay_manager.edit_mode))
        stop = QPushButton("Stop everything")
        stop.setObjectName("Danger")
        stop.clicked.connect(stop_all)
        for button in (talk, counters, overlay, edit, stop):
            actions.addWidget(button)
        actions.addStretch(1)
        root.addLayout(actions)
        root.addStretch(1)

        self._update_text = "…"
        qt_bus.event.connect(self._on_event)
        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def set_update_text(self, text: str) -> None:
        self._update_text = text
        self._labels["updates"].setText(text)

    def showEvent(self, event) -> None:  # noqa: N802
        self.refresh()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _on_event(self, topic: str, _payload: Any) -> None:
        if self.isVisible() and topic.split(".")[0] in ("counter", "memory", "timer", "overlay"):
            self.refresh()

    def refresh(self) -> None:
        c = self._c
        if c.closed:
            return
        self._labels["intelligence"].setText(c.models.describe())
        self._labels["autonomy"].setText(c.settings.general.autonomy_mode.label)
        counters = c.counters.list_counters()
        self._labels["counters"].setText(
            "\n".join(f"{x.name}: {format_number(x.value)}" for x in counters[:6]) or "No counters yet.")
        now = utcnow()
        timers = c.timers.active()
        self._labels["timers"].setText(
            "\n".join(f"{t.title}: {format_duration(t.remaining_s(now))}" for t in timers[:4]) or "No timers running.")
        self._labels["memory"].setText(f"{c.memory.count()} memories stored on this PC.")
        layout = c.overlay.layout
        visible = sum(1 for w in layout.widgets if w.visible)
        if not self._overlay_manager.enabled:
            overlay_text = "Disabled in settings." if not c.safe_mode else "Paused (safe mode)."
        else:
            overlay_text = f"{'Visible' if layout.visible else 'Hidden'} · {visible} widget(s)"
        self._labels["overlay"].setText(overlay_text)
        self._labels["updates"].setText(self._update_text)
