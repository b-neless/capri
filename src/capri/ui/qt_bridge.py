"""Bridges between the Qt-free core and the GUI thread."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from capri.core.events import EventBus

log = logging.getLogger(__name__)


class QtBus(QObject):
    """Re-emits every core event as a Qt signal, delivered on the GUI thread."""

    event = Signal(str, object)

    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        self._unsubscribe = bus.subscribe(EventBus.WILDCARD, self._forward)

    def _forward(self, topic: str, payload: Any) -> None:
        self.event.emit(topic, payload)

    def close(self) -> None:
        self._unsubscribe()


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)


class _Job(QRunnable):
    def __init__(self, fn: Callable[..., Any], signals: _Signals, with_progress: bool) -> None:
        super().__init__()
        self._fn = fn
        self._signals = signals
        self._with_progress = with_progress
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self._fn(self._signals.progress.emit) if self._with_progress else self._fn()
        except Exception as exc:
            log.error("Background job failed: %s", "".join(traceback.format_exception(exc)))
            self._signals.failed.emit(str(exc) or type(exc).__name__)
            return
        self._signals.done.emit(result)


_alive: set[_Signals] = set()


def run_in_background(
    fn: Callable[..., Any],
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    on_progress: Callable[[Any], None] | None = None,
) -> None:
    """Run ``fn`` on the thread pool; callbacks run on the GUI thread.

    If ``on_progress`` is given, ``fn`` receives an ``emit(value)`` callable.
    """
    signals = _Signals()
    _alive.add(signals)

    def finish(result: Any) -> None:
        _alive.discard(signals)
        if on_done:
            on_done(result)

    def fail(message: str) -> None:
        _alive.discard(signals)
        if on_error:
            on_error(message)

    signals.done.connect(finish)
    signals.failed.connect(fail)
    if on_progress:
        signals.progress.connect(on_progress)
    QThreadPool.globalInstance().start(_Job(fn, signals, on_progress is not None))
