"""A small thread-safe publish/subscribe bus used to decouple services from the UI."""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

Handler = Callable[[str, Any], None]


class EventBus:
    """Synchronous pub/sub. Handlers run on the publishing thread.

    The Qt layer bridges events onto the GUI thread with queued signals, so
    services never need to know which thread they are called from.
    """

    WILDCARD = "*"

    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._lock = threading.RLock()

    def subscribe(self, topic: str, handler: Handler) -> Callable[[], None]:
        with self._lock:
            self._handlers[topic].append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._handlers.get(topic, [])
                if handler in handlers:
                    handlers.remove(handler)

        return unsubscribe

    def publish(self, topic: str, payload: Any = None) -> None:
        with self._lock:
            handlers = list(self._handlers.get(topic, ())) + list(self._handlers.get(self.WILDCARD, ()))
        for handler in handlers:
            try:
                handler(topic, payload)
            except Exception:  # a faulty subscriber must never break the publisher
                log.exception("Event handler failed for topic %s", topic)
