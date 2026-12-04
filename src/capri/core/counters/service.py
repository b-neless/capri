"""Universal counters.

Every change is stored as an event; the current value is the sum of active
(not undone) event deltas. This makes values reconstructable and correctable,
keeps a timestamped history and lets statistics such as hourly rates be
computed exactly, without involving a language model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from capri.core.clock import Clock, from_iso, to_iso, utcnow
from capri.core.counters.names import best_match, display_name, name_key
from capri.core.events import EventBus
from capri.core.storage.db import Database

MAX_ABS_VALUE = 1e15


class CounterError(Exception):
    """Base class for user-facing counter errors (messages are shown to the user)."""


class CounterNotFoundError(CounterError):
    pass


class CounterExistsError(CounterError):
    def __init__(self, counter: Counter) -> None:
        super().__init__(f"You already have a counter called {counter.name}.")
        self.counter = counter


class CounterPausedError(CounterError):
    pass


def format_number(value: float | None) -> str:
    if value is None:
        return "—"
    if math.isfinite(value) and float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class Counter:
    id: int
    name: str
    key: str
    description: str
    unit: str
    step: float
    goal: float | None
    profile: str | None
    paused: bool
    value: float
    session_id: int | None
    created_at: datetime
    updated_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "step": self.step,
            "goal": self.goal,
            "paused": self.paused,
            "profile": self.profile,
        }


@dataclass(frozen=True)
class CounterEvent:
    id: int
    counter_id: int
    session_id: int | None
    kind: str
    delta: float
    source: str
    note: str
    created_at: datetime
    undone_at: datetime | None


@dataclass(frozen=True)
class CounterStats:
    counter: Counter
    session_total: float
    lifetime_total: float
    session_started_at: datetime | None
    session_elapsed_s: float
    session_event_count: int
    rate_per_hour: float | None
    average_interval_s: float | None
    last_event_at: datetime | None
    goal_progress: float | None

    def to_dict(self) -> dict[str, Any]:
        data = self.counter.to_dict()
        data.update(
            {
                "session_total": self.session_total,
                "lifetime_total": self.lifetime_total,
                "session_elapsed_seconds": round(self.session_elapsed_s, 1),
                "rate_per_hour": None if self.rate_per_hour is None else round(self.rate_per_hour, 2),
                "average_interval_seconds": None
                if self.average_interval_s is None
                else round(self.average_interval_s, 1),
                "goal_progress": None if self.goal_progress is None else round(self.goal_progress, 3),
            }
        )
        return data


class CounterService:
    def __init__(self, db: Database, bus: EventBus | None = None, clock: Clock = utcnow) -> None:
        self._db = db
        self._bus = bus
        self._clock = clock

    # -- creation & lookup --------------------------------------------------------------
    def create(
        self,
        name: str,
        *,
        description: str = "",
        unit: str = "",
        step: float = 1,
        goal: float | None = None,
        profile: str | None = None,
    ) -> Counter:
        shown = display_name(name)[:60]
        key = name_key(shown)
        if not shown or not key:
            raise CounterError("A counter needs a name, for example 'deaths' or 'diamonds'.")
        if not math.isfinite(step) or step == 0 or abs(step) > MAX_ABS_VALUE:
            raise CounterError("The step must be a non-zero number.")
        existing = self._row_by_key(key)
        if existing is not None:
            raise CounterExistsError(self._to_counter(existing))
        now = to_iso(self._clock())
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO counters (name, name_key, description, unit, step, goal, profile, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (shown, key, description, unit, step, goal, profile, now, now),
            )
            counter_id = int(cur.lastrowid or 0)
            conn.execute(
                "INSERT INTO counter_sessions (counter_id, started_at) VALUES (?, ?)", (counter_id, now)
            )
        counter = self.get(counter_id)
        self._publish("counter.created", counter)
        return counter

    def get(self, counter_id: int) -> Counter:
        row = self._db.query_one("SELECT * FROM counters WHERE id = ?", (counter_id,))
        if row is None:
            raise CounterNotFoundError(f"Counter #{counter_id} does not exist.")
        return self._to_counter(row)

    def list_counters(self) -> list[Counter]:
        rows = self._db.query("SELECT * FROM counters ORDER BY created_at, id")
        return [self._to_counter(row) for row in rows]

    def find(self, name: str) -> Counter | None:
        rows = self._db.query("SELECT id, name_key FROM counters")
        match = best_match(name, [(int(r["id"]), str(r["name_key"])) for r in rows])
        return None if match is None else self.get(match)

    def resolve(self, name: str) -> Counter:
        counter = self.find(name)
        if counter is None:
            names = ", ".join(c.name for c in self.list_counters()) or "none yet"
            raise CounterNotFoundError(f"I couldn't find a counter called '{name}'. Your counters: {names}.")
        return counter

    # -- changes ------------------------------------------------------------------------
    def adjust(self, counter_id: int, delta: float, *, source: str = "manual", note: str = "") -> Counter:
        counter = self.get(counter_id)
        if counter.paused:
            raise CounterPausedError(f"{counter.name} is paused. Say 'resume counting {counter.name}' first.")
        self._check_number(delta)
        if delta == 0:
            return counter
        self._check_number(counter.value + delta)
        return self._record(counter, "adjust", delta, source, note)

    def increment(self, counter_id: int, *, source: str = "manual") -> Counter:
        counter = self.get(counter_id)
        return self.adjust(counter_id, counter.step, source=source)

    def set_value(self, counter_id: int, value: float, *, source: str = "manual", note: str = "") -> Counter:
        counter = self.get(counter_id)
        self._check_number(value)
        delta = value - counter.value
        if delta == 0:
            return counter
        return self._record(counter, "set", delta, source, note)

    def reset(self, counter_id: int, *, source: str = "manual") -> Counter:
        counter = self.get(counter_id)
        if counter.value == 0:
            return counter
        return self._record(counter, "reset", -counter.value, source, "reset")

    def undo_last(self, counter_id: int) -> CounterEvent | None:
        """Undo the most recent active event. Returns the undone event, if any."""
        counter = self.get(counter_id)
        row = self._db.query_one(
            "SELECT * FROM counter_events WHERE counter_id = ? AND undone_at IS NULL ORDER BY id DESC LIMIT 1",
            (counter_id,),
        )
        if row is None:
            return None
        now = to_iso(self._clock())
        with self._db.transaction() as conn:
            conn.execute("UPDATE counter_events SET undone_at = ? WHERE id = ?", (now, row["id"]))
            conn.execute("UPDATE counters SET updated_at = ? WHERE id = ?", (now, counter_id))
        updated = self.get(counter.id)
        self._publish("counter.changed", updated)
        return self._to_event(self._db.query_one("SELECT * FROM counter_events WHERE id = ?", (row["id"],)))

    def set_paused(self, counter_id: int, paused: bool) -> Counter:
        self.get(counter_id)
        self._db.execute(
            "UPDATE counters SET paused = ?, updated_at = ? WHERE id = ?",
            (int(paused), to_iso(self._clock()), counter_id),
        )
        counter = self.get(counter_id)
        self._publish("counter.changed", counter)
        return counter

    def update(
        self,
        counter_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        unit: str | None = None,
        step: float | None = None,
        goal: float | None = None,
        clear_goal: bool = False,
    ) -> Counter:
        counter = self.get(counter_id)
        fields: dict[str, Any] = {}
        if name is not None:
            shown = display_name(name)[:60]
            key = name_key(shown)
            if not key:
                raise CounterError("That isn't a usable counter name.")
            clash = self._row_by_key(key)
            if clash is not None and int(clash["id"]) != counter_id:
                raise CounterExistsError(self._to_counter(clash))
            fields.update(name=shown, name_key=key)
        if description is not None:
            fields["description"] = description
        if unit is not None:
            fields["unit"] = unit[:20]
        if step is not None:
            if step == 0 or not math.isfinite(step):
                raise CounterError("The step must be a non-zero number.")
            fields["step"] = step
        if clear_goal:
            fields["goal"] = None
        elif goal is not None:
            self._check_number(goal)
            fields["goal"] = goal
        if not fields:
            return counter
        fields["updated_at"] = to_iso(self._clock())
        assignments = ", ".join(f"{column} = ?" for column in fields)
        self._db.execute(f"UPDATE counters SET {assignments} WHERE id = ?", (*fields.values(), counter_id))
        updated = self.get(counter_id)
        self._publish("counter.changed", updated)
        return updated

    def delete(self, counter_id: int) -> Counter:
        counter = self.get(counter_id)
        self._db.execute("DELETE FROM counters WHERE id = ?", (counter_id,))
        self._publish("counter.deleted", counter)
        return counter

    def new_session(self, counter_id: int | None = None, label: str = "") -> list[Counter]:
        """End the open session and start a fresh one (for one counter or all of them)."""
        now = to_iso(self._clock())
        ids = [counter_id] if counter_id is not None else [c.id for c in self.list_counters()]
        with self._db.transaction() as conn:
            for cid in ids:
                conn.execute(
                    "UPDATE counter_sessions SET ended_at = ? WHERE counter_id = ? AND ended_at IS NULL",
                    (now, cid),
                )
                conn.execute(
                    "INSERT INTO counter_sessions (counter_id, label, started_at) VALUES (?, ?, ?)",
                    (cid, label, now),
                )
        counters = [self.get(cid) for cid in ids]
        for counter in counters:
            self._publish("counter.changed", counter)
        return counters

    # -- statistics ---------------------------------------------------------------------
    def stats(self, counter_id: int) -> CounterStats:
        counter = self.get(counter_id)
        now = self._clock()
        session = self._open_session(counter_id)
        lifetime = float(
            self._db.scalar(
                "SELECT COALESCE(SUM(delta), 0) FROM counter_events"
                " WHERE counter_id = ? AND kind = 'adjust' AND undone_at IS NULL",
                (counter_id,),
            )
        )
        session_total = 0.0
        started: datetime | None = None
        elapsed = 0.0
        times: list[datetime] = []
        if session is not None:
            started = from_iso(session["started_at"])
            elapsed = max(0.0, (now - started).total_seconds()) if started else 0.0
            session_total = float(
                self._db.scalar(
                    "SELECT COALESCE(SUM(delta), 0) FROM counter_events WHERE session_id = ?"
                    " AND kind = 'adjust' AND undone_at IS NULL",
                    (session["id"],),
                )
            )
            rows = self._db.query(
                "SELECT created_at FROM counter_events WHERE session_id = ? AND kind = 'adjust'"
                " AND delta > 0 AND undone_at IS NULL ORDER BY id",
                (session["id"],),
            )
            times = [t for t in (from_iso(r["created_at"]) for r in rows) if t is not None]
        rate = session_total / (elapsed / 3600.0) if elapsed >= 60 else None
        interval = None
        if len(times) >= 2:
            interval = (times[-1] - times[0]).total_seconds() / (len(times) - 1)
        last = self._db.scalar(
            "SELECT MAX(created_at) FROM counter_events WHERE counter_id = ? AND undone_at IS NULL",
            (counter_id,),
        )
        progress = None
        if counter.goal not in (None, 0):
            progress = max(0.0, counter.value / float(counter.goal))
        return CounterStats(
            counter=counter,
            session_total=session_total,
            lifetime_total=lifetime,
            session_started_at=started,
            session_elapsed_s=elapsed,
            session_event_count=len(times),
            rate_per_hour=rate,
            average_interval_s=interval,
            last_event_at=from_iso(last),
            goal_progress=progress,
        )

    def history(self, counter_id: int, limit: int = 50) -> list[CounterEvent]:
        rows = self._db.query(
            "SELECT * FROM counter_events WHERE counter_id = ? ORDER BY id DESC LIMIT ?", (counter_id, limit)
        )
        return [self._to_event(r) for r in rows]

    def export(self, counter_id: int) -> dict[str, Any]:
        counter = self.get(counter_id)
        events = self._db.query("SELECT * FROM counter_events WHERE counter_id = ? ORDER BY id", (counter_id,))
        sessions = self._db.query(
            "SELECT * FROM counter_sessions WHERE counter_id = ? ORDER BY id", (counter_id,)
        )
        return {
            "counter": counter.to_dict(),
            "sessions": [dict(r) for r in sessions],
            "events": [dict(r) for r in events],
        }

    # -- internals ----------------------------------------------------------------------
    def _record(self, counter: Counter, kind: str, delta: float, source: str, note: str) -> Counter:
        now = to_iso(self._clock())
        session = self._open_session(counter.id)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO counter_events (counter_id, session_id, kind, delta, source, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (counter.id, None if session is None else session["id"], kind, delta, source, note[:200], now),
            )
            conn.execute("UPDATE counters SET updated_at = ? WHERE id = ?", (now, counter.id))
        updated = self.get(counter.id)
        self._publish("counter.changed", updated)
        goal = updated.goal
        if goal is not None and counter.value < goal <= updated.value:
            self._publish("counter.goal_reached", updated)
        return updated

    def _open_session(self, counter_id: int) -> Any:
        return self._db.query_one(
            "SELECT * FROM counter_sessions WHERE counter_id = ? AND ended_at IS NULL ORDER BY id DESC LIMIT 1",
            (counter_id,),
        )

    def _row_by_key(self, key: str) -> Any:
        return self._db.query_one("SELECT * FROM counters WHERE name_key = ?", (key,))

    def _to_counter(self, row: Any) -> Counter:
        value = float(
            self._db.scalar(
                "SELECT COALESCE(SUM(delta), 0) FROM counter_events WHERE counter_id = ? AND undone_at IS NULL",
                (row["id"],),
            )
        )
        session = self._open_session(int(row["id"]))
        created = from_iso(row["created_at"])
        updated = from_iso(row["updated_at"])
        assert created is not None and updated is not None
        return Counter(
            id=int(row["id"]),
            name=str(row["name"]),
            key=str(row["name_key"]),
            description=str(row["description"]),
            unit=str(row["unit"]),
            step=float(row["step"]),
            goal=None if row["goal"] is None else float(row["goal"]),
            profile=row["profile"],
            paused=bool(row["paused"]),
            value=round(value, 6),
            session_id=None if session is None else int(session["id"]),
            created_at=created,
            updated_at=updated,
        )

    @staticmethod
    def _to_event(row: Any) -> CounterEvent:
        created = from_iso(row["created_at"])
        assert created is not None
        return CounterEvent(
            id=int(row["id"]),
            counter_id=int(row["counter_id"]),
            session_id=row["session_id"],
            kind=str(row["kind"]),
            delta=float(row["delta"]),
            source=str(row["source"]),
            note=str(row["note"]),
            created_at=created,
            undone_at=from_iso(row["undone_at"]),
        )

    @staticmethod
    def _check_number(value: float) -> None:
        if not math.isfinite(value) or abs(value) > MAX_ABS_VALUE:
            raise CounterError("That number is out of range.")

    def _publish(self, topic: str, payload: Any) -> None:
        if self._bus is not None:
            self._bus.publish(topic, payload)
