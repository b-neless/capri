"""Gaming: counters with live stats, sessions, overlay visibility and export."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from capri.core.clock import format_duration
from capri.core.counters import CounterError, format_number
from capri.ui.widgets import page_header

COLUMNS = ["Counter", "Value", "This session", "Per hour", "Lifetime", "Goal", "Overlay", ""]


class GamingPage(QWidget):
    def __init__(self, container: Any, qt_bus: Any, overlay_manager: Any) -> None:
        super().__init__()
        self._c = container
        self._overlay_manager = overlay_manager
        self._refresh_pending = False

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.addWidget(page_header(
            "Gaming", "Counters you can update by voice or text, with session stats and an on-screen overlay. "
            "Tip: say “add one death” or press + below."))

        create = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("New counter name, e.g. Deaths")
        self.name_input.returnPressed.connect(self.create_counter)
        self.goal_input = QDoubleSpinBox()
        self.goal_input.setRange(0, 1e9)
        self.goal_input.setDecimals(0)
        self.goal_input.setSpecialValueText("No goal")
        self.goal_input.setToolTip("Optional goal")
        add = QPushButton("Create counter")
        add.setObjectName("Primary")
        add.clicked.connect(self.create_counter)
        create.addWidget(self.name_input, 1)
        create.addWidget(self.goal_input)
        create.addWidget(add)
        root.addLayout(create)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.table, 1)

        actions = QHBoxLayout()
        session = QPushButton("Start new session")
        session.setToolTip("Session totals and hourly rates restart; lifetime totals are kept.")
        session.clicked.connect(self.new_session)
        edit = QPushButton("Edit overlay layout")
        edit.clicked.connect(lambda: overlay_manager.set_edit_mode(not overlay_manager.edit_mode))
        export = QPushButton("Export…")
        export.clicked.connect(self.export)
        for button in (session, edit, export):
            actions.addWidget(button)
        actions.addStretch(1)
        root.addLayout(actions)

        qt_bus.event.connect(self._on_event)
        self._ticker = QTimer(self)
        self._ticker.setInterval(15000)
        self._ticker.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        self.refresh()
        self._ticker.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._ticker.stop()
        super().hideEvent(event)

    def _on_event(self, topic: str, _payload: Any) -> None:
        if topic.startswith("counter.") or topic == "overlay.changed":
            if not self._refresh_pending:
                self._refresh_pending = True
                QTimer.singleShot(80, self.refresh)

    def refresh(self) -> None:
        self._refresh_pending = False
        if self._c.closed:
            return
        counters = self._c.counters.list_counters()
        layout = self._c.overlay.layout
        self.table.setRowCount(len(counters))
        for row, counter in enumerate(counters):
            stats = self._c.counters.stats(counter.id)
            values = [
                counter.name + ("  (paused)" if counter.paused else ""),
                format_number(counter.value),
                f"{format_number(stats.session_total)} in {format_duration(stats.session_elapsed_s)}",
                "—" if stats.rate_per_hour is None else f"{stats.rate_per_hour:.1f}",
                format_number(stats.lifetime_total),
                "—" if counter.goal is None else f"{format_number(counter.goal)} ({(stats.goal_progress or 0):.0%})",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)
            widget = layout.widget_for_counter(counter.id)
            box = QCheckBox()
            box.setChecked(bool(widget and widget.visible))
            box.toggled.connect(lambda checked, cid=counter.id: self._c.overlay.show_counter(cid, checked))
            self.table.setCellWidget(row, 6, self._centered(box))
            self.table.setCellWidget(row, 7, self._buttons(counter.id))
        self.table.resizeRowsToContents()

    @staticmethod
    def _centered(widget: QWidget) -> QWidget:
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignCenter)
        return holder

    def _buttons(self, counter_id: int) -> QWidget:
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(4)
        specs = [("+", "Add one", lambda: self._act(lambda: self._c.counters.increment(counter_id))),
                 ("−", "Subtract one", lambda: self._act(lambda: self._c.counters.adjust(
                     counter_id, -self._c.counters.get(counter_id).step))),
                 ("Undo", "Undo the last change", lambda: self._act(lambda: self._c.counters.undo_last(counter_id))),
                 ("Reset", "Reset to zero (lifetime kept)", lambda: self._act(lambda: self._c.counters.reset(counter_id))),
                 ("Delete", "Delete counter and history", lambda: self.delete(counter_id))]
        for label, tip, handler in specs:
            button = QPushButton(label)
            button.setObjectName("Danger" if label == "Delete" else "Small")
            button.setToolTip(tip)
            button.clicked.connect(handler)
            layout.addWidget(button)
        return holder

    def _act(self, fn: Any) -> None:
        try:
            fn()
        except CounterError as exc:
            QMessageBox.information(self, "CAPRI", str(exc))

    def create_counter(self) -> None:
        name = self.name_input.text().strip()
        if not name:
            return
        goal = self.goal_input.value() or None
        try:
            counter = self._c.counters.create(name, goal=goal)
        except CounterError as exc:
            QMessageBox.information(self, "CAPRI", str(exc))
            return
        self._c.overlay.show_counter(counter.id, True)
        self.name_input.clear()
        self.goal_input.setValue(0)

    def new_session(self) -> None:
        self._c.counters.new_session()

    def delete(self, counter_id: int) -> None:
        counter = self._c.counters.get(counter_id)
        answer = QMessageBox.question(
            self, "Delete counter", f"Permanently delete “{counter.name}” and its entire history?\n"
            "This can't be undone.")
        if answer == QMessageBox.StandardButton.Yes:
            self._c.counters.delete(counter_id)
            self._c.audit.record(actor="user", action="counter_delete", decision="confirmed_in_ui", outcome="ok",
                                 args={"counter": counter.name})

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export counters", str(self._c.paths.exports_dir /
                                              "capri-counters.json"), "JSON (*.json)")
        if not path:
            return
        data = [self._c.counters.export(c.id) for c in self._c.counters.list_counters()]
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, default=str)
