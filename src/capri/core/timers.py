"""Deterministic, persistent timers.

Timers are stored with an absolute UTC due time, so they survive restarts.
CAPRI can only *notify* while it is running: a timer that came due while CAPRI
was closed or the PC was asleep is reported as missed on the next start.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from capri.core.clock import Clock, from_iso, human_duration, to_iso, utcnow
from capri.core.events import EventBus
from capri.core.storage.db import Database

MIN_SECONDS = 1
MAX_SECONDS = 7 * 24 * 3600


class TimerError(Exception):
    pass


@dataclass(frozen=True)
class Timer:
    id: int
    label: str
    duration_s: float
    created_at: datetime
    due_at: datetime
    fired_at: datetime | None
    cancelled_at: datetime | None

    def remaining_s(self, now: datetime) -> float:
        return max(0.0, (self.due_at - now).total_seconds())

    @property
    def title(self) -> str:
        return self.label or f"{human_duration(self.duration_s)} timer"


class TimerService:
    def __init__(self, db: Database, bus: EventBus | None = None, clock: Clock = utcnow) -> None:
        self._db = db
        self._bus = bus
        self._clock = clock

    def start(self, seconds: float, label: str = "") -> Timer:
        if not MIN_SECONDS <= seconds <= MAX_SECONDS:
            raise TimerError("Timers can run from one second up to seven days.")
        now = self._clock()
        due = now + timedelta(seconds=seconds)
        cur = self._db.execute(
            "INSERT INTO timers (label, duration_s, created_at, due_at) VALUES (?, ?, ?, ?)",
            (label.strip()[:80], float(seconds), to_iso(now), to_iso(due)),
        )
        timer = self.get(int(cur.lastrowid or 0))
        self._publish("timer.started", timer)
        return timer

    def get(self, timer_id: int) -> Timer:
        row = self._db.query_one("SELECT * FROM timers WHERE id = ?", (timer_id,))
        if row is None:
            raise TimerError(f"Timer #{timer_id} does not exist.")
        return _to_timer(row)

    def active(self) -> list[Timer]:
        rows = self._db.query(
            "SELECT * FROM timers WHERE fired_at IS NULL AND cancelled_at IS NULL ORDER BY due_at"
        )
        return [_to_timer(r) for r in rows]

    def cancel(self, timer_id: int | None = None) -> list[Timer]:
        """Cancel one timer, or all active timers when ``timer_id`` is None."""
        targets = self.active() if timer_id is None else [self.get(timer_id)]
        now = to_iso(self._clock())
        cancelled = []
        for timer in targets:
            if timer.fired_at is None and timer.cancelled_at is None:
                self._db.execute("UPDATE timers SET cancelled_at = ? WHERE id = ?", (now, timer.id))
                cancelled.append(self.get(timer.id))
                self._publish("timer.finished", cancelled[-1])
        return cancelled

    def tick(self) -> list[Timer]:
        """Fire every timer that is due. Each timer fires exactly once."""
        now = self._clock()
        rows = self._db.query(
            "SELECT * FROM timers WHERE fired_at IS NULL AND cancelled_at IS NULL AND due_at <= ? ORDER BY due_at",
            (to_iso(now),),
        )
        fired: list[Timer] = []
        for row in rows:
            cur = self._db.execute(
                "UPDATE timers SET fired_at = ? WHERE id = ? AND fired_at IS NULL", (to_iso(now), row["id"])
            )
            if cur.rowcount == 1:
                timer = self.get(int(row["id"]))
                fired.append(timer)
                self._publish("timer.fired", timer)
                self._publish("timer.finished", timer)
        return fired

    def _publish(self, topic: str, payload: object) -> None:
        if self._bus is not None:
            self._bus.publish(topic, payload)


def _to_timer(row: Any) -> Timer:
    created = from_iso(row["created_at"])
    due = from_iso(row["due_at"])
    assert created is not None and due is not None
    return Timer(
        id=int(row["id"]),
        label=str(row["label"]),
        duration_s=float(row["duration_s"]),
        created_at=created,
        due_at=due,
        fired_at=from_iso(row["fired_at"]),
        cancelled_at=from_iso(row["cancelled_at"]),
    )
