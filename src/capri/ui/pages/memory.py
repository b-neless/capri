"""Memory: search, inspect, correct, export and delete everything CAPRI remembers."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from capri.core.memory import CATEGORIES, MemoryRejectedError
from capri.ui.widgets import page_header


class MemoryPage(QWidget):
    def __init__(self, container: Any, qt_bus: Any) -> None:
        super().__init__()
        self._c = container
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.addWidget(page_header(
            "Memory", "Everything CAPRI remembers about you. It's stored only on this PC, never includes passwords or "
            "keys, and you can correct or delete any of it."))
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search memories…")
        self.search.textChanged.connect(lambda _t: self._debounce.start())
        self.category = QComboBox()
        self.category.addItem("All categories", None)
        for category in CATEGORIES:
            self.category.addItem(category.title(), category)
        self.category.currentIndexChanged.connect(lambda _i: self.refresh())
        add = QPushButton("Add memory…")
        add.clicked.connect(self.add)
        row.addWidget(self.search, 1)
        row.addWidget(self.category)
        row.addWidget(add)
        root.addLayout(row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Memory", "Category", "Source", "Updated"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setWordWrap(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.doubleClicked.connect(lambda _i: self.edit())
        root.addWidget(self.table, 1)

        actions = QHBoxLayout()
        for label, handler, name in (("Edit…", self.edit, "Small"), ("Delete", self.delete, "Danger"),
                                     ("Export all…", self.export, "Small"),
                                     ("Delete everything…", self.delete_all, "Danger")):
            button = QPushButton(label)
            button.setObjectName(name)
            button.clicked.connect(handler)
            actions.addWidget(button)
        actions.addStretch(1)
        root.addLayout(actions)

        self._debounce.timeout.connect(self.refresh)
        qt_bus.event.connect(lambda topic, _p: self.refresh() if topic == "memory.changed" else None)
        self.refresh()

    def refresh(self) -> None:
        if self._c.closed:
            return
        query = self.search.text().strip()
        category = self.category.currentData()
        if query:
            memories = [h.memory for h in self._c.memory.search(query, limit=100, category=category)]
        else:
            memories = self._c.memory.list_memories(category=category, limit=500)
        self.table.setRowCount(len(memories))
        for row, memory in enumerate(memories):
            content = QTableWidgetItem(memory.content)
            content.setData(Qt.ItemDataRole.UserRole, memory.id)
            self.table.setItem(row, 0, content)
            self.table.setItem(row, 1, QTableWidgetItem(memory.category))
            self.table.setItem(row, 2, QTableWidgetItem(memory.source.replace("_", " ")))
            self.table.setItem(row, 3, QTableWidgetItem(memory.updated_at.astimezone().strftime("%d %b %Y %H:%M")))
        self.table.resizeRowsToContents()

    def _selected_ids(self) -> list[int]:
        rows = {index.row() for index in self.table.selectedIndexes()}
        ids = []
        for row in sorted(rows):
            item = self.table.item(row, 0)
            if item is not None:
                ids.append(int(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def add(self) -> None:
        text, ok = QInputDialog.getMultiLineText(self, "Add memory", "What should CAPRI remember?")
        if ok and text.strip():
            try:
                self._c.memory.remember(text, source="user")
            except MemoryRejectedError as exc:
                QMessageBox.warning(self, "Not saved", str(exc))

    def edit(self) -> None:
        ids = self._selected_ids()
        if len(ids) != 1:
            return
        memory = self._c.memory.get(ids[0])
        text, ok = QInputDialog.getMultiLineText(self, "Correct memory", "Memory:", memory.content)
        if ok and text.strip() and text.strip() != memory.content:
            try:
                self._c.memory.supersede(memory.id, text)
            except MemoryRejectedError as exc:
                QMessageBox.warning(self, "Not saved", str(exc))

    def delete(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        noun = "this memory" if len(ids) == 1 else f"these {len(ids)} memories"
        if QMessageBox.question(self, "Delete", f"Permanently delete {noun}?") == QMessageBox.StandardButton.Yes:
            self._c.memory.forget(ids)

    def delete_all(self) -> None:
        answer = QMessageBox.question(self, "Delete all memories",
                                      "Permanently delete everything CAPRI remembers? This can't be undone.")
        if answer == QMessageBox.StandardButton.Yes:
            self._c.memory.forget_all()

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export memories", str(self._c.paths.exports_dir /
                                              "capri-memories.json"), "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self._c.memory.export())
