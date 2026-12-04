import json
import time
from datetime import timedelta

import pytest
from pydantic import Field

from capri.core.audit import AuditLog
from capri.core.cancellation import CancellationToken
from capri.core.permissions import (
    ApprovalBroker,
    AutonomyMode,
    Origin,
    PermissionEngine,
    Risk,
    Verdict,
)
from capri.core.permissions.approvals import fingerprint
from capri.core.tools import ToolContext, ToolExecutor, ToolInput, ToolRegistry, ToolSpec


class EchoIn(ToolInput):
    text: str = Field(max_length=20)


class FreeIn(ToolInput):
    text: str


def engine(mode=AutonomyMode.ASSISTANT, disabled=frozenset()):
    return PermissionEngine(lambda: mode, lambda: disabled)


@pytest.mark.parametrize(
    ("mode", "risk", "origin", "tainted", "expected"),
    [
        (AutonomyMode.ASSISTANT, Risk.READ_ONLY, Origin.MODEL, True, Verdict.ALLOW),
        (AutonomyMode.ASSISTANT, Risk.LOW, Origin.MODEL, False, Verdict.ALLOW),
        (AutonomyMode.ASSISTANT, Risk.MEDIUM, Origin.MODEL, False, Verdict.REQUIRE_APPROVAL),
        (AutonomyMode.ASSISTANT, Risk.MEDIUM, Origin.USER, False, Verdict.ALLOW),
        (AutonomyMode.SUPERVISED, Risk.MEDIUM, Origin.MODEL, False, Verdict.ALLOW),
        (AutonomyMode.SUPERVISED, Risk.MEDIUM, Origin.MODEL, True, Verdict.REQUIRE_APPROVAL),
        (AutonomyMode.SUPERVISED, Risk.HIGH, Origin.USER, False, Verdict.REQUIRE_APPROVAL),
        (AutonomyMode.TRUSTED_ROUTINE, Risk.HIGH, Origin.ROUTINE, False, Verdict.REQUIRE_APPROVAL),
        (AutonomyMode.SUPERVISED, Risk.CRITICAL, Origin.USER, False, Verdict.DENY),
        (AutonomyMode.CONVERSATION, Risk.LOW, Origin.MODEL, False, Verdict.DENY),
        (AutonomyMode.CONVERSATION, Risk.LOW, Origin.USER, False, Verdict.ALLOW),
        (AutonomyMode.CONVERSATION, Risk.READ_ONLY, Origin.MODEL, False, Verdict.ALLOW),
    ],
)
def test_permission_matrix(mode, risk, origin, tainted, expected):
    decision = engine(mode).evaluate(tool="t", risk=risk, origin=origin, tainted=tainted)
    assert decision.verdict is expected


def test_tainted_context_gates_sensitive_low_risk_capabilities():
    e = engine()
    d = e.evaluate(tool="send", risk=Risk.LOW, origin=Origin.MODEL, tainted=True,
                   capabilities=frozenset({"network.send"}))
    assert d.verdict is Verdict.REQUIRE_APPROVAL


def test_disabled_capability_denies():
    e = engine(disabled=frozenset({"desktop.control"}))
    d = e.evaluate(tool="click", risk=Risk.LOW, origin=Origin.USER, capabilities=frozenset({"desktop.control"}))
    assert d.verdict is Verdict.DENY


def test_approval_is_bound_single_use_and_expires(clock):
    broker = ApprovalBroker(clock=clock, ttl=timedelta(minutes=5))
    args = {"counter": "deaths"}
    req = broker.request(tool="counter_delete", args=args, task_id="t1", origin=Origin.MODEL, summary="s",
                         reason="r", risk=Risk.HIGH)
    assert not broker.consume(req.fingerprint)  # not yet approved
    broker.approve(req.id)
    assert not broker.consume(fingerprint("counter_delete", {"counter": "wins"}, "t1"))  # other args
    assert not broker.consume(fingerprint("counter_delete", args, "t2"))  # other task
    assert broker.consume(req.fingerprint)
    assert not broker.consume(req.fingerprint)  # single use
    req2 = broker.request(tool="x", args={}, task_id="t3", origin=Origin.MODEL, summary="s", reason="r",
                          risk=Risk.HIGH)
    clock.advance(minutes=6)
    assert broker.approve(req2.id) is None  # expired


def _executor(db, specs, mode=AutonomyMode.ASSISTANT):
    registry = ToolRegistry()
    registry.register_all(specs)
    broker = ApprovalBroker()
    return ToolExecutor(registry, engine(mode), broker, AuditLog(db)), broker


def test_executor_validates_and_reports(db):
    calls = []
    spec = ToolSpec("echo", "Echo", EchoIn, lambda a, _c: calls.append(a.text) or {"echo": a.text}, Risk.LOW)
    ex, _ = _executor(db, [spec])
    ctx = ToolContext("t", Origin.MODEL)
    assert ex.execute("nope", {}, ctx).error_kind == "unknown_tool"
    assert ex.execute("echo", {"text": "x" * 50}, ctx).error_kind == "invalid_arguments"
    assert ex.execute("echo", {"text": "hi", "extra": 1}, ctx).error_kind == "invalid_arguments"
    assert ex.execute("echo", '{"text": "hi"}', ctx).output == {"echo": "hi"}
    assert calls == ["hi"]


def test_executor_requires_bound_approval(db):
    ran = []
    spec = ToolSpec("wipe", "Wipe", EchoIn, lambda a, _c: ran.append(a.text) or "done", Risk.HIGH)
    ex, broker = _executor(db, [spec])
    ctx = ToolContext("task-1", Origin.MODEL)
    first = ex.execute("wipe", {"text": "a"}, ctx)
    assert first.error_kind == "approval_required" and ran == []
    broker.approve(first.approval.id)
    assert ex.execute("wipe", {"text": "b"}, ctx).error_kind == "approval_required"  # different args
    assert ran == []
    assert ex.execute("wipe", {"text": "a"}, ctx).ok
    assert ran == ["a"]


def test_duplicate_actions_suppressed_within_task(db):
    count = []
    spec = ToolSpec("bump", "Bump", EchoIn, lambda a, _c: count.append(1), Risk.LOW)
    ex, _ = _executor(db, [spec])
    assert ex.execute("bump", {"text": "a"}, ToolContext("t1", Origin.MODEL)).ok
    assert ex.execute("bump", {"text": "a"}, ToolContext("t1", Origin.MODEL)).error_kind == "duplicate"
    assert ex.execute("bump", {"text": "a"}, ToolContext("t2", Origin.MODEL)).ok
    assert len(count) == 2


def test_timeout_and_cancellation(db):
    def slow(_a, ctx):
        for _ in range(100):
            if ctx.cancel.cancelled:
                return "stopped"
            time.sleep(0.01)
        return "finished"

    spec = ToolSpec("slow", "Slow", EchoIn, slow, Risk.LOW, timeout_s=0.1, idempotent=True)
    ex, _ = _executor(db, [spec])
    assert ex.execute("slow", {"text": "a"}, ToolContext("t", Origin.MODEL)).error_kind == "timeout"
    token = CancellationToken()
    token.cancel()
    assert ex.execute("slow", {"text": "a"}, ToolContext("t", Origin.MODEL, cancel=token)).error_kind == "cancelled"


def test_audit_log_redacts_secrets(db):
    spec = ToolSpec("echo", "Echo", FreeIn, lambda a, _c: "ok", Risk.LOW)
    ex, _ = _executor(db, [spec])
    ex.execute("echo", {"text": "my password is hunter2"}, ToolContext("t", Origin.MODEL))
    stored = AuditLog(db).recent(1)[0]
    assert "hunter2" not in stored["args"]
    assert json.loads(stored["args"])["text"].startswith("my [REDACTED]")
