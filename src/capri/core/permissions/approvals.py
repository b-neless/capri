"""Action-bound approvals.

An approval is bound to the exact tool, canonical arguments and task that were
shown to the user (a SHA-256 fingerprint). It is single-use and expires. A
"yes" therefore cannot authorise a different action, different arguments or a
later task.
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from capri.core.clock import Clock, utcnow
from capri.core.events import EventBus
from capri.core.permissions.policy import Origin, Risk


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    CONSUMED = "consumed"


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    tool: str
    args: dict[str, Any]
    task_id: str
    origin: Origin
    fingerprint: str
    summary: str
    reason: str
    risk: Risk
    created_at: datetime
    expires_at: datetime
    status: ApprovalStatus = ApprovalStatus.PENDING


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def fingerprint(tool: str, args: dict[str, Any], task_id: str) -> str:
    return hashlib.sha256(canonical_json([tool, args, task_id]).encode("utf-8")).hexdigest()


class ApprovalBroker:
    def __init__(self, bus: EventBus | None = None, clock: Clock = utcnow, ttl: timedelta = timedelta(minutes=5)):
        self._requests: dict[str, ApprovalRequest] = {}
        self._lock = threading.Lock()
        self._bus = bus
        self._clock = clock
        self._ttl = ttl

    def request(
        self,
        *,
        tool: str,
        args: dict[str, Any],
        task_id: str,
        origin: Origin,
        summary: str,
        reason: str,
        risk: Risk,
    ) -> ApprovalRequest:
        fp = fingerprint(tool, args, task_id)
        now = self._clock()
        with self._lock:
            self._expire_locked(now)
            for existing in self._requests.values():
                if existing.fingerprint == fp and existing.status is ApprovalStatus.PENDING:
                    return existing
            req = ApprovalRequest(
                id=uuid.uuid4().hex[:12],
                tool=tool,
                args=json.loads(canonical_json(args)),
                task_id=task_id,
                origin=origin,
                fingerprint=fp,
                summary=summary,
                reason=reason,
                risk=risk,
                created_at=now,
                expires_at=now + self._ttl,
            )
            self._requests[req.id] = req
        self._publish("approval.requested", req)
        return req

    def get(self, request_id: str) -> ApprovalRequest | None:
        with self._lock:
            self._expire_locked(self._clock())
            return self._requests.get(request_id)

    def pending(self) -> list[ApprovalRequest]:
        with self._lock:
            self._expire_locked(self._clock())
            return sorted(
                (r for r in self._requests.values() if r.status is ApprovalStatus.PENDING),
                key=lambda r: r.created_at,
            )

    def approve(self, request_id: str) -> ApprovalRequest | None:
        return self._transition(request_id, ApprovalStatus.APPROVED)

    def deny(self, request_id: str) -> ApprovalRequest | None:
        return self._transition(request_id, ApprovalStatus.DENIED)

    def deny_all(self) -> int:
        count = 0
        for req in self.pending():
            if self.deny(req.id):
                count += 1
        return count

    def consume(self, fp: str) -> bool:
        """Use an approval exactly once. Returns True only for an approved, unexpired, matching request."""
        with self._lock:
            self._expire_locked(self._clock())
            for req in self._requests.values():
                if req.fingerprint == fp and req.status is ApprovalStatus.APPROVED:
                    self._requests[req.id] = replace(req, status=ApprovalStatus.CONSUMED)
                    return True
        return False

    def _transition(self, request_id: str, status: ApprovalStatus) -> ApprovalRequest | None:
        with self._lock:
            self._expire_locked(self._clock())
            req = self._requests.get(request_id)
            if req is None or req.status is not ApprovalStatus.PENDING:
                return None
            updated = replace(req, status=status)
            self._requests[request_id] = updated
        self._publish("approval.resolved", updated)
        return updated

    def _expire_locked(self, now: datetime) -> None:
        for req_id, req in list(self._requests.items()):
            if req.status in (ApprovalStatus.PENDING, ApprovalStatus.APPROVED) and now >= req.expires_at:
                self._requests[req_id] = replace(req, status=ApprovalStatus.EXPIRED)
            elif req.status is not ApprovalStatus.PENDING and now - req.created_at > timedelta(hours=1):
                del self._requests[req_id]

    def _publish(self, topic: str, payload: Any) -> None:
        if self._bus is not None:
            self._bus.publish(topic, payload)
