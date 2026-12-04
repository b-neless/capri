"""Append-only activity log of every action decision and outcome, with secrets redacted."""

from __future__ import annotations

import json
from typing import Any

from capri.core.clock import Clock, to_iso, utcnow
from capri.core.security.secrets import redact, redact_value
from capri.core.storage.db import Database

_MAX_FIELD = 2000


class AuditLog:
    def __init__(self, db: Database, clock: Clock = utcnow) -> None:
        self._db = db
        self._clock = clock

    def record(
        self,
        *,
        actor: str,
        action: str,
        decision: str,
        outcome: str,
        args: dict[str, Any] | None = None,
        detail: str = "",
        task_id: str = "",
    ) -> None:
        args_text = json.dumps(redact_value(args or {}), default=str, ensure_ascii=False)[:_MAX_FIELD]
        self._db.execute(
            "INSERT INTO audit_log (created_at, actor, action, args, decision, outcome, detail, task_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                to_iso(self._clock()),
                actor,
                action,
                args_text,
                decision,
                outcome,
                redact(detail)[:_MAX_FIELD],
                task_id,
            ),
        )

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def prune(self, keep: int = 20_000) -> None:
        self._db.execute(
            "DELETE FROM audit_log WHERE id NOT IN (SELECT id FROM audit_log ORDER BY id DESC LIMIT ?)", (keep,)
        )
