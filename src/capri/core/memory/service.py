"""Persistent long-term memory with full-text retrieval.

Memories are user-visible, editable records — not model weights. Retrieval
ranks by text relevance (SQLite FTS5 / BM25) weighted by importance,
confidence and recency. Credentials are rejected outright.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from capri.core.clock import Clock, from_iso, to_iso, utcnow
from capri.core.events import EventBus
from capri.core.security.secrets import describe, find_secrets
from capri.core.storage.db import Database

CATEGORIES = ("semantic", "episodic", "procedural", "preference", "project")
SENSITIVITIES = ("normal", "personal", "sensitive")
MAX_CONTENT = 4000

_STOPWORDS = frozenset(
    """a about above after again all am an and any are as at be because been before being below between both
    but by can could did do does doing don't down during each few for from further had has have having he her
    here hers herself him himself his how i if in into is it it's its itself just know let me more most my
    myself no nor not now of off on once only or other our ours ourselves out over own remember remembered
    same she should so some such tell than that the their theirs them themselves then there these they this
    those through to too under until up very was we were what when where which while who whom why will with
    you your yours yourself yourselves said say saying anything something everything thing things""".split()
)

_PREFERENCE = re.compile(
    r"\b(?:i\s+(?:prefer|like|love|hate|dislike|enjoy|want|need|always|never|usually)|"
    r"i\s+(?:don't|do not)\s+(?:like|want)|my\s+favou?rite|call me)\b",
    re.IGNORECASE,
)
_PROCEDURAL = re.compile(r"\b(?:how to|steps? to|the way to|to fix|workflow|process for|routine)\b", re.I)
_PROJECT = re.compile(r"\bproject\b", re.IGNORECASE)


class MemoryRejectedError(ValueError):
    pass


class MemoryNotFoundError(LookupError):
    pass


def infer_category(content: str) -> str:
    if _PREFERENCE.search(content):
        return "preference"
    if _PROCEDURAL.search(content):
        return "procedural"
    if _PROJECT.search(content):
        return "project"
    return "semantic"


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower()).rstrip(".!")


@dataclass(frozen=True)
class Memory:
    id: int
    uid: str
    content: str
    category: str
    subject: str
    source: str
    app_context: str
    project: str
    confidence: float
    importance: float
    sensitivity: str
    confirmed: bool
    expires_at: datetime | None
    superseded_by: int | None
    created_at: datetime
    updated_at: datetime
    last_accessed_at: datetime | None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("expires_at", "created_at", "updated_at", "last_accessed_at"):
            value = data[key]
            data[key] = None if value is None else to_iso(value)
        return data


@dataclass(frozen=True)
class MemoryHit:
    memory: Memory
    score: float


class MemoryService:
    def __init__(self, db: Database, bus: EventBus | None = None, clock: Clock = utcnow) -> None:
        self._db = db
        self._bus = bus
        self._clock = clock

    # -- writing ------------------------------------------------------------------------
    def remember(
        self,
        content: str,
        *,
        category: str | None = None,
        subject: str = "",
        source: str = "user",
        importance: float = 0.5,
        confidence: float = 1.0,
        project: str = "",
        app_context: str = "",
        sensitivity: str = "normal",
        confirmed: bool = True,
        expires_at: datetime | None = None,
    ) -> Memory:
        content = self._validate_content(content)
        category = category or infer_category(content)
        if category not in CATEGORIES:
            raise MemoryRejectedError(f"Unknown memory category '{category}'.")
        if sensitivity not in SENSITIVITIES:
            raise MemoryRejectedError(f"Unknown sensitivity '{sensitivity}'.")
        duplicate = self._find_duplicate(content)
        now = to_iso(self._clock())
        if duplicate is not None:
            self._db.execute("UPDATE memories SET updated_at = ? WHERE id = ?", (now, duplicate.id))
            return self.get(duplicate.id)
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO memories (uid, content, category, subject, source, app_context, project, confidence,"
                " importance, sensitivity, confirmed, expires_at, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    content,
                    category,
                    subject[:200],
                    source,
                    app_context[:200],
                    project[:200],
                    _clamp(confidence),
                    _clamp(importance),
                    sensitivity,
                    int(confirmed),
                    None if expires_at is None else to_iso(expires_at),
                    now,
                    now,
                ),
            )
            memory_id = int(cur.lastrowid or 0)
        memory = self.get(memory_id)
        self._publish("memory.changed", memory)
        return memory

    def update(
        self,
        memory_id: int,
        *,
        content: str | None = None,
        category: str | None = None,
        importance: float | None = None,
        confirmed: bool | None = None,
    ) -> Memory:
        self.get(memory_id)
        fields: dict[str, Any] = {}
        if content is not None:
            fields["content"] = self._validate_content(content)
        if category is not None:
            if category not in CATEGORIES:
                raise MemoryRejectedError(f"Unknown memory category '{category}'.")
            fields["category"] = category
        if importance is not None:
            fields["importance"] = _clamp(importance)
        if confirmed is not None:
            fields["confirmed"] = int(confirmed)
        if not fields:
            return self.get(memory_id)
        fields["updated_at"] = to_iso(self._clock())
        assignments = ", ".join(f"{column} = ?" for column in fields)
        self._db.execute(f"UPDATE memories SET {assignments} WHERE id = ?", (*fields.values(), memory_id))
        memory = self.get(memory_id)
        self._publish("memory.changed", memory)
        return memory

    def supersede(self, memory_id: int, new_content: str) -> Memory:
        """Replace a fact with a corrected one while keeping provenance of the old record."""
        old = self.get(memory_id)
        new = self.remember(new_content, category=old.category, subject=old.subject, source="user_correction")
        if new.id != old.id:
            self._db.execute(
                "UPDATE memories SET superseded_by = ?, updated_at = ? WHERE id = ?",
                (new.id, to_iso(self._clock()), old.id),
            )
        return new

    def forget(self, memory_ids: list[int]) -> int:
        """Permanently delete memories (rows, FTS index entries via trigger; secure_delete wipes pages)."""
        if not memory_ids:
            return 0
        # Older versions that were corrected into these memories are the same fact: delete them too,
        # so forgetting something never resurfaces a superseded copy.
        targets = set(memory_ids)
        frontier = set(memory_ids)
        while frontier:
            marks = ",".join("?" for _ in frontier)
            rows = self._db.query(f"SELECT id FROM memories WHERE superseded_by IN ({marks})", list(frontier))
            frontier = {int(r["id"]) for r in rows} - targets
            targets |= frontier
        ids = sorted(targets)
        placeholders = ",".join("?" for _ in ids)
        with self._db.transaction() as conn:
            conn.execute(f"UPDATE memories SET superseded_by = NULL WHERE id IN ({placeholders})", ids)
            cur = conn.execute(f"DELETE FROM memories WHERE id IN ({placeholders})", ids)
            deleted = cur.rowcount
        self._publish("memory.changed", None)
        return int(deleted)

    def forget_all(self) -> int:
        with self._db.transaction() as conn:
            deleted = conn.execute("DELETE FROM memories").rowcount
            conn.execute("INSERT INTO memories_fts(memories_fts) VALUES ('rebuild')")
        self._publish("memory.changed", None)
        return int(deleted)

    def purge_expired(self) -> int:
        now = to_iso(self._clock())
        rows = self._db.query("SELECT id FROM memories WHERE expires_at IS NOT NULL AND expires_at <= ?", (now,))
        return self.forget([int(r["id"]) for r in rows])

    # -- reading ------------------------------------------------------------------------
    def get(self, memory_id: int) -> Memory:
        row = self._db.query_one("SELECT * FROM memories WHERE id = ?", (memory_id,))
        if row is None:
            raise MemoryNotFoundError(f"Memory #{memory_id} does not exist.")
        return self._to_memory(row)

    def list_memories(
        self, *, category: str | None = None, limit: int = 200, include_superseded: bool = False
    ) -> list[Memory]:
        clauses = []
        params: list[Any] = []
        if not include_superseded:
            clauses.append("superseded_by IS NULL")
        if category:
            clauses.append("category = ?")
            params.append(category)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._db.query(f"SELECT * FROM memories {where} ORDER BY updated_at DESC LIMIT ?", (*params, limit))
        return [self._to_memory(r) for r in rows]

    def count(self) -> int:
        return int(self._db.scalar("SELECT COUNT(*) FROM memories WHERE superseded_by IS NULL") or 0)

    def search(self, query: str, *, limit: int = 8, category: str | None = None) -> list[MemoryHit]:
        terms = self.query_terms(query)
        if not terms:
            return []
        fts_query = " OR ".join('"' + term.replace('"', '""') + '"*' for term in terms)
        params: list[Any] = [fts_query]
        category_clause = ""
        if category:
            category_clause = "AND m.category = ?"
            params.append(category)
        params.append(limit * 4)
        rows = self._db.query(
            "SELECT m.*, bm25(memories_fts) AS rank FROM memories_fts"
            " JOIN memories m ON m.id = memories_fts.rowid"
            f" WHERE memories_fts MATCH ? AND m.superseded_by IS NULL {category_clause}"
            " ORDER BY rank LIMIT ?",
            params,
        )
        now = self._clock()
        hits: list[MemoryHit] = []
        for row in rows:
            memory = self._to_memory(row)
            relevance = max(0.0, -float(row["rank"]))
            age_days = max(0.0, (now - memory.updated_at).total_seconds() / 86400)
            recency = 1.0 / (1.0 + age_days / 30.0)
            score = relevance * (0.5 + memory.importance) * (0.5 + 0.5 * memory.confidence) * (0.6 + 0.4 * recency)
            hits.append(MemoryHit(memory, score))
        hits.sort(key=lambda h: h.score, reverse=True)
        hits = hits[:limit]
        if hits:
            stamp = to_iso(now)
            ids = [h.memory.id for h in hits]
            self._db.execute(
                f"UPDATE memories SET last_accessed_at = ? WHERE id IN ({','.join('?' for _ in ids)})",
                (stamp, *ids),
            )
        return hits

    @staticmethod
    def query_terms(query: str) -> list[str]:
        words = re.findall(r"[\w']+", query.lower())
        terms = []
        for word in words:
            word = word.strip("'")
            if len(word) < 2 or word in _STOPWORDS or word in terms:
                continue
            terms.append(word)
        return terms[:12]

    def export(self) -> str:
        return json.dumps([m.to_dict() for m in self.list_memories(limit=100_000, include_superseded=True)], indent=2)

    # -- internals ----------------------------------------------------------------------
    def _validate_content(self, content: str) -> str:
        content = re.sub(r"\s+", " ", content or "").strip()
        if not content:
            raise MemoryRejectedError("There's nothing to remember.")
        if len(content) > MAX_CONTENT:
            raise MemoryRejectedError(f"That's too long to store as one memory ({MAX_CONTENT} characters max).")
        secrets = find_secrets(content)
        if secrets:
            raise MemoryRejectedError(
                f"That looks like it contains {describe(secrets[0].kind)}. CAPRI never stores passwords, "
                "keys or card numbers in memory. API keys belong in Settings, which uses Windows Credential Manager."
            )
        return content

    def _find_duplicate(self, content: str) -> Memory | None:
        target = _normalise(content)
        terms = self.query_terms(content)
        if not terms:
            return None
        for hit in self.search(" ".join(terms[:6]), limit=10):
            if _normalise(hit.memory.content) == target:
                return hit.memory
        return None

    @staticmethod
    def _to_memory(row: Any) -> Memory:
        created = from_iso(row["created_at"])
        updated = from_iso(row["updated_at"])
        assert created is not None and updated is not None
        return Memory(
            id=int(row["id"]),
            uid=str(row["uid"]),
            content=str(row["content"]),
            category=str(row["category"]),
            subject=str(row["subject"]),
            source=str(row["source"]),
            app_context=str(row["app_context"]),
            project=str(row["project"]),
            confidence=float(row["confidence"]),
            importance=float(row["importance"]),
            sensitivity=str(row["sensitivity"]),
            confirmed=bool(row["confirmed"]),
            expires_at=from_iso(row["expires_at"]),
            superseded_by=row["superseded_by"],
            created_at=created,
            updated_at=updated,
            last_accessed_at=from_iso(row["last_accessed_at"]),
        )

    def _publish(self, topic: str, payload: Any) -> None:
        if self._bus is not None:
            self._bus.publish(topic, payload)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))
