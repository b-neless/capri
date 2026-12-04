"""Persistent conversation history (honours private mode and the 'store conversations' setting)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from capri.core.clock import Clock, to_iso, utcnow
from capri.core.storage.db import Database


class ConversationStore:
    def __init__(self, db: Database, *, enabled: Callable[[], bool] = lambda: True, clock: Clock = utcnow):
        self._db = db
        self._enabled = enabled
        self._clock = clock

    def new(self, *, private: bool = False, title: str = "") -> int:
        now = to_iso(self._clock())
        cur = self._db.execute(
            "INSERT INTO conversations (title, private, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (title[:120], int(private), now, now),
        )
        return int(cur.lastrowid or 0)

    def is_private(self, conversation_id: int) -> bool:
        return bool(self._db.scalar("SELECT private FROM conversations WHERE id = ?", (conversation_id,)))

    def make_private(self, conversation_id: int) -> None:
        """Stop storing this conversation and erase what was stored so far."""
        with self._db.transaction() as conn:
            conn.execute("UPDATE conversations SET private = 1 WHERE id = ?", (conversation_id,))
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))

    def append(self, conversation_id: int, role: str, content: str, meta: dict[str, Any] | None = None) -> None:
        if not self._enabled() or self.is_private(conversation_id):
            return
        now = to_iso(self._clock())
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, meta, created_at) VALUES (?, ?, ?, ?, ?)",
                (conversation_id, role, content, json.dumps(meta or {}, default=str), now),
            )
            title = content.strip().splitlines()[0][:80] if role == "user" and content.strip() else None
            if title:
                conn.execute(
                    "UPDATE conversations SET updated_at = ?, title = CASE WHEN title = '' THEN ? ELSE title END"
                    " WHERE id = ?",
                    (now, title, conversation_id),
                )
            else:
                conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))

    def messages(self, conversation_id: int, limit: int = 40) -> list[tuple[str, str]]:
        rows = self._db.query(
            "SELECT role, content FROM (SELECT * FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?)"
            " ORDER BY id",
            (conversation_id, limit),
        )
        return [(str(r["role"]), str(r["content"])) for r in rows]

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._db.query(
            "SELECT c.id, c.title, c.updated_at, COUNT(m.id) AS message_count FROM conversations c"
            " LEFT JOIN messages m ON m.conversation_id = c.id WHERE c.private = 0"
            " GROUP BY c.id HAVING message_count > 0 ORDER BY c.updated_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]

    def delete(self, conversation_id: int) -> None:
        self._db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def delete_all(self) -> int:
        return int(self._db.execute("DELETE FROM conversations").rowcount)
