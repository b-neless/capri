"""Cooperative cancellation for tasks, tool calls and model requests."""

from __future__ import annotations

import threading
import uuid


class CancelledError(Exception):
    """Raised when work is cancelled by the user, emergency stop or a budget."""


class CancellationToken:
    def __init__(self, parent: CancellationToken | None = None) -> None:
        self._event = threading.Event()
        self._reason = ""
        self._parent = parent

    def cancel(self, reason: str = "cancelled") -> None:
        if not self._event.is_set():
            self._reason = reason
            self._event.set()

    @property
    def cancelled(self) -> bool:
        if self._event.is_set():
            return True
        if self._parent is not None and self._parent.cancelled:
            self._reason = self._parent.reason
            return True
        return False

    @property
    def reason(self) -> str:
        return self._reason

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise CancelledError(self._reason or "cancelled")

    def child(self) -> CancellationToken:
        return CancellationToken(parent=self)


class TaskRegistry:
    """Tracks the cancellation tokens of running tasks so they can all be stopped at once."""

    def __init__(self) -> None:
        self._tokens: dict[str, CancellationToken] = {}
        self._lock = threading.Lock()

    def start(self, task_id: str | None = None) -> tuple[str, CancellationToken]:
        task_id = task_id or uuid.uuid4().hex
        token = CancellationToken()
        with self._lock:
            self._tokens[task_id] = token
        return task_id, token

    def finish(self, task_id: str) -> None:
        with self._lock:
            self._tokens.pop(task_id, None)

    def cancel(self, task_id: str, reason: str = "cancelled by user") -> bool:
        with self._lock:
            token = self._tokens.get(task_id)
        if token is None:
            return False
        token.cancel(reason)
        return True

    def cancel_all(self, reason: str = "emergency stop") -> int:
        with self._lock:
            tokens = list(self._tokens.values())
        for token in tokens:
            token.cancel(reason)
        return len(tokens)

    def active_count(self) -> int:
        with self._lock:
            return len(self._tokens)
