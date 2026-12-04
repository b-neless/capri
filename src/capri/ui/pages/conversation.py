"""Conversation: streaming chat with CAPRI, task summaries and action-bound approval cards."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from capri.core.agent.assistant import AssistantReply
from capri.ui.qt_bridge import run_in_background
from capri.ui.widgets import ApprovalCard, Bubble, page_header

WELCOME = (
    "Hi, I'm **CAPRI**. I already work offline for counters, the overlay, timers and memories — try "
    "“create a counter called deaths”, then “add one death”.\n\nTo ask me anything else, connect an intelligence "
    "model in **Settings → Intelligence** (Ollama is free and runs on your PC). Say “help” any time."
)


class _Stream(QObject):
    chunk = Signal(str)
    state = Signal(str)


class ConversationPage(QWidget):
    busy_changed = Signal(bool)
    open_settings = Signal()

    def __init__(self, container: Any, set_presence: Callable[[str], None]) -> None:
        super().__init__()
        self._container = container
        self._assistant = container.assistant
        self._set_presence = set_presence
        self._busy = False
        self._live: Bubble | None = None
        self._stream = _Stream()
        self._stream.chunk.connect(self._on_chunk)
        self._stream.state.connect(self._set_presence)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        header = QHBoxLayout()
        header.addWidget(page_header("Conversation", "Ask, instruct or just talk. Everyday commands run instantly "
                                     "and offline."), 1)
        self.new_button = QPushButton("New chat")
        self.new_button.clicked.connect(self.new_chat)
        header.addWidget(self.new_button, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self._messages = QVBoxLayout(holder)
        self._messages.setContentsMargins(0, 0, 8, 0)
        self._messages.setSpacing(10)
        self._messages.addStretch(1)
        self._scroll.setWidget(holder)
        root.addWidget(self._scroll, 1)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Message CAPRI…  (try “create a counter called deaths”)")
        self.input.returnPressed.connect(self.send)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("Primary")
        self.send_button.clicked.connect(self.send)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("Danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button)
        row.addWidget(self.stop_button)
        root.addLayout(row)
        self.hint = QLabel("")
        self.hint.setObjectName("Subtle")
        root.addWidget(self.hint)
        self._refresh_hint()

        if not container.settings.first_run_complete:
            self.add_capri(WELCOME)
            container.settings_store.update(lambda s: setattr(s, "first_run_complete", True))

    # -- message list ---------------------------------------------------------------------
    def _add(self, widget: QWidget, align_right: bool) -> None:
        line = QHBoxLayout()
        if align_right:
            line.addStretch(1)
        line.addWidget(widget)
        if not align_right:
            line.addStretch(1)
        self._messages.insertLayout(self._messages.count() - 1, line)
        QTimer.singleShot(30, self._scroll_to_end)

    def _scroll_to_end(self) -> None:
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def add_user(self, text: str) -> Bubble:
        bubble = Bubble(text, from_user=True)
        self._add(bubble, True)
        return bubble

    def add_capri(self, text: str) -> Bubble:
        bubble = Bubble(text, from_user=False)
        self._add(bubble, False)
        return bubble

    def add_approval(self, request: Any) -> None:
        request_id = request.id

        def approve() -> None:
            self._decide(request_id, True)

        def deny() -> None:
            self._decide(request_id, False)

        card = ApprovalCard(request.summary, request.reason, on_approve=approve, on_deny=deny)
        self._add(card, False)

    def message_count(self) -> int:
        return self._messages.count() - 1

    def last_capri_text(self) -> str:
        for index in range(self._messages.count() - 2, -1, -1):
            item = self._messages.itemAt(index)
            line = item.layout() if item is not None else None
            if line is None:
                continue
            for j in range(line.count()):
                widget = line.itemAt(j).widget()
                if isinstance(widget, Bubble) and widget.objectName() == "CapriBubble":
                    return widget.text()
        return ""

    # -- actions --------------------------------------------------------------------------
    def send(self, text: str | None = None) -> None:
        text = (text if isinstance(text, str) else self.input.text()).strip()
        if not text:
            return
        if self._assistant.is_stop_command(text):
            self.input.clear()
            self.add_user(text)
            count = self._assistant.stop_all()
            self.add_capri("Stopped." if count else "Okay — nothing was running.")
            return
        if self._busy:
            self.hint.setText("CAPRI is still working on your last request — press Stop to cancel it.")
            return
        self.input.clear()
        self.add_user(text)
        self._live = self.add_capri("")
        self._set_busy(True)
        stream = self._stream

        def work() -> AssistantReply:
            return self._assistant.handle(
                text,
                on_text=stream.chunk.emit,
                on_event=lambda kind, _data: stream.state.emit("executing" if kind == "tool_start" else "thinking"),
            )

        run_in_background(work, self._on_reply, self._on_error)

    def stop(self) -> None:
        self._assistant.stop_all()
        self.hint.setText("Stopping…")

    def new_chat(self) -> None:
        if self._busy:
            return
        self._assistant.new_conversation()
        while self._messages.count() > 1:
            item = self._messages.takeAt(0)
            line = item.layout()
            if line is not None:
                while line.count():
                    child = line.takeAt(0).widget()
                    if child is not None:
                        child.deleteLater()
        self.add_capri("New conversation. What can I do for you?")

    def _decide(self, request_id: str, approve: bool) -> None:
        action = self._assistant.approve if approve else self._assistant.deny
        run_in_background(lambda: action(request_id), self._on_decision, self._on_error)

    # -- callbacks (GUI thread) -------------------------------------------------------------
    def _on_chunk(self, piece: str) -> None:
        if self._live is not None:
            self._live.append(piece)
            self._scroll_to_end()

    def _on_reply(self, reply: AssistantReply) -> None:
        bubble = self._live or self.add_capri("")
        bubble.set_text(reply.text or "Done.")
        if reply.actions and reply.source == "model":
            bubble.set_text(bubble.text() + "\n\n" + "\n".join(f"✓ {a}" for a in reply.actions[:6]))
        for request in reply.approvals:
            self.add_approval(request)
        self._live = None
        self._set_busy(False)
        self._set_presence("waiting" if reply.approvals else ("error" if reply.error else "idle"))
        self._refresh_hint()

    def _on_decision(self, reply: AssistantReply) -> None:
        self.add_capri(reply.text)
        self._set_presence("error" if reply.error else "idle")

    def _on_error(self, message: str) -> None:
        if self._live is not None:
            self._live.set_text(f"Something went wrong: {message}")
        self._live = None
        self._set_busy(False)
        self._set_presence("error")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.send_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.new_button.setEnabled(not busy)
        self.hint.setText("Working…" if busy else self.hint.text())
        if busy:
            self._set_presence("thinking")
        self.busy_changed.emit(busy)

    def _refresh_hint(self) -> None:
        self.hint.setText(f"Intelligence: {self._container.models.describe()}")
