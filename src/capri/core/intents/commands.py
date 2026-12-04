"""Structured commands produced by the deterministic parser."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    pass


# --- counters ------------------------------------------------------------------------
@dataclass(frozen=True)
class CreateCounter(Command):
    name: str


@dataclass(frozen=True)
class AdjustCounter(Command):
    name: str | None
    amount: float | None  # None = the counter's step
    implicit: bool = False  # inferred from a statement ("I died"); only applied if the counter exists


@dataclass(frozen=True)
class SetCounter(Command):
    name: str | None
    value: float


@dataclass(frozen=True)
class ResetCounter(Command):
    name: str | None


@dataclass(frozen=True)
class QueryCounter(Command):
    name: str | None
    detailed: bool = False


@dataclass(frozen=True)
class ListCounters(Command):
    pass


@dataclass(frozen=True)
class UndoCounter(Command):
    name: str | None


@dataclass(frozen=True)
class PauseCounter(Command):
    name: str | None
    paused: bool


@dataclass(frozen=True)
class NewSession(Command):
    name: str | None


@dataclass(frozen=True)
class DeleteCounter(Command):
    name: str


# --- memory --------------------------------------------------------------------------
@dataclass(frozen=True)
class Remember(Command):
    content: str


@dataclass(frozen=True)
class Recall(Command):
    query: str | None


@dataclass(frozen=True)
class Forget(Command):
    query: str


@dataclass(frozen=True)
class PrivateConversation(Command):
    pass


# --- timers --------------------------------------------------------------------------
@dataclass(frozen=True)
class StartTimer(Command):
    seconds: float
    label: str = ""


@dataclass(frozen=True)
class TimerStatus(Command):
    pass


@dataclass(frozen=True)
class CancelTimer(Command):
    pass


# --- overlay -------------------------------------------------------------------------
@dataclass(frozen=True)
class OverlayVisibility(Command):
    visible: bool | None  # None = toggle


@dataclass(frozen=True)
class OverlayShowCounter(Command):
    name: str | None
    visible: bool
    anchor: str | None = None


@dataclass(frozen=True)
class OverlayStyle(Command):
    name: str | None
    anchor: str | None = None
    color: str | None = None
    scale: float | None = None
    show_label: bool | None = None
    monitor: int | None = None


@dataclass(frozen=True)
class OverlayFocus(Command):
    name: str | None


# --- general -------------------------------------------------------------------------
@dataclass(frozen=True)
class Stop(Command):
    pass


@dataclass(frozen=True)
class Help(Command):
    pass


@dataclass(frozen=True)
class TimeNow(Command):
    pass


@dataclass(frozen=True)
class SystemStatus(Command):
    pass


@dataclass(frozen=True)
class ApprovalAnswer(Command):
    approve: bool


@dataclass(frozen=True)
class Clarify(Command):
    """The request is understood but needs more information."""

    message: str


@dataclass(frozen=True)
class NotYetSupported(Command):
    message: str
