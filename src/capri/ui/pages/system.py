"""System: measured resource usage, CAPRI's own footprint and the activity log."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from capri.ui.qt_bridge import run_in_background
from capri.ui.widgets import card, page_header


class SystemPage(QWidget):
    def __init__(self, container: Any) -> None:
        super().__init__()
        self._c = container
        self._loading = False
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.addWidget(page_header("System", "Live, measured values. CAPRI only polls while this page is open."))

        grid = QGridLayout()
        self._values: dict[str, QLabel] = {}
        for index, (key, title) in enumerate((("cpu", "CPU"), ("ram", "Memory"), ("disk", "System drive"),
                                              ("capri", "CAPRI itself"))):
            frame, layout = card(title)
            value = QLabel("…")
            value.setObjectName("BigNumber")
            detail = QLabel("")
            detail.setObjectName("Subtle")
            layout.addWidget(value)
            layout.addWidget(detail)
            self._values[key] = value
            self._values[key + "_detail"] = detail
            grid.addWidget(frame, 0, index)
        root.addLayout(grid)

        tabs = QTabWidget()
        self.processes = self._table(["Process", "Memory (MB)"])
        self.activity = self._table(["Time", "Who", "Action", "Decision", "Outcome", "Detail"])
        tabs.addTab(self.processes, "Top processes")
        tabs.addTab(self.activity, "Activity log")
        root.addWidget(tabs, 1)
        note = QLabel("GPU usage and temperatures are not read yet — CAPRI won't guess them.")
        note.setObjectName("Subtle")
        root.addWidget(note)

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)

    @staticmethod
    def _table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(headers)):
            table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        return table

    def showEvent(self, event) -> None:  # noqa: N802
        self.refresh()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        if self._loading or self._c.closed:
            return
        self._loading = True
        from capri.services.system_info import snapshot

        run_in_background(snapshot, self._show, lambda _m: setattr(self, "_loading", False))
        self._show_activity()

    def _show(self, s: dict[str, Any]) -> None:
        self._loading = False
        if self._c.closed:
            return
        self._values["cpu"].setText(f"{s['cpu_percent']:.0f}%")
        self._values["cpu_detail"].setText(f"{s['cpu_count']} logical processors")
        self._values["ram"].setText(f"{s['memory_percent']:.0f}%")
        self._values["ram_detail"].setText(f"{s['memory_used_gb']:.1f} of {s['memory_total_gb']:.1f} GB")
        self._values["disk"].setText(f"{s['disk_free_gb']:.0f} GB free")
        self._values["disk_detail"].setText(f"of {s['disk_total_gb']:.0f} GB · up {s['uptime_hours']:.1f} h")
        self._values["capri"].setText(f"{s['capri_memory_mb']:.0f} MB")
        self._values["capri_detail"].setText(f"{s['capri_cpu_percent']:.1f}% CPU")
        top = s.get("top_memory", [])
        self.processes.setRowCount(len(top))
        for row, proc in enumerate(top):
            self.processes.setItem(row, 0, QTableWidgetItem(proc["name"]))
            self.processes.setItem(row, 1, QTableWidgetItem(f"{proc['memory_mb']:.0f}"))

    def _show_activity(self) -> None:
        entries = self._c.audit.recent(200)
        self.activity.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            for col, key in enumerate(("created_at", "actor", "action", "decision", "outcome", "detail")):
                value = str(entry.get(key, ""))
                if key == "created_at":
                    value = value[:19].replace("T", " ")
                self.activity.setItem(row, col, QTableWidgetItem(value))
