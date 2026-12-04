"""SQLite access layer with explicit transactions, versioned migrations and pre-migration backups."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from capri.core.clock import to_iso, utcnow
from capri.core.storage.migrations import MIGRATIONS, Migration

log = logging.getLogger(__name__)


class DatabaseTooNewError(RuntimeError):
    """The database was written by a newer CAPRI. Refuse to open it rather than corrupt it."""


class Database:
    """Thread-safe wrapper around a single SQLite connection.

    * Every public method takes the same re-entrant lock, so service methods can
      be called from worker threads.
    * ``transaction()`` nests using savepoints.
    * ``secure_delete`` is on so deleted memories are overwritten in the file.
    """

    def __init__(self, path: str | Path, *, backups_dir: Path | None = None) -> None:
        self.path = str(path)
        self._backups_dir = backups_dir
        self._lock = threading.RLock()
        self._depth = 0
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.execute("PRAGMA secure_delete = ON")
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")

    # -- transactions -----------------------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            savepoint = f"sp_{self._depth}"
            if self._depth == 0:
                self._conn.execute("BEGIN IMMEDIATE")
            else:
                self._conn.execute(f"SAVEPOINT {savepoint}")
            self._depth += 1
            try:
                yield self._conn
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self._conn.execute("ROLLBACK")
                else:
                    self._conn.execute(f"ROLLBACK TO {savepoint}")
                    self._conn.execute(f"RELEASE {savepoint}")
                raise
            else:
                self._depth -= 1
                if self._depth == 0:
                    self._conn.execute("COMMIT")
                else:
                    self._conn.execute(f"RELEASE {savepoint}")

    # -- queries ----------------------------------------------------------------------
    def execute(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def scalar(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> Any:
        row = self.query_one(sql, params)
        return None if row is None else row[0]

    # -- migrations -------------------------------------------------------------------
    def schema_version(self) -> int:
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
            )
            row = self._conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        return int(row[0] or 0)

    def migrate(self, migrations: Sequence[Migration] = MIGRATIONS) -> list[int]:
        """Apply pending migrations. Returns the versions applied."""
        current = self.schema_version()
        latest = max((m.version for m in migrations), default=0)
        if current > latest:
            raise DatabaseTooNewError(
                f"This data was created by a newer version of CAPRI (schema {current}, "
                f"this build understands up to {latest}). Update CAPRI to open it."
            )
        pending = sorted((m for m in migrations if m.version > current), key=lambda m: m.version)
        if not pending:
            return []
        if current > 0:
            self.backup(f"pre-migration-v{current}")
        applied: list[int] = []
        for migration in pending:
            with self.transaction() as conn:
                for statement in migration.statements:
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.name, to_iso(utcnow())),
                )
            log.info("Applied database migration %s (%s)", migration.version, migration.name)
            applied.append(migration.version)
        return applied

    def backup(self, label: str) -> Path | None:
        if self.path == ":memory:" or self._backups_dir is None:
            return None
        self._backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = utcnow().strftime("%Y%m%d-%H%M%S")
        target = self._backups_dir / f"capri-{label}-{stamp}.db"
        with self._lock:
            dest = sqlite3.connect(str(target))
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
        self._prune_backups(keep=10)
        log.info("Database backed up to %s", target)
        return target

    def _prune_backups(self, keep: int) -> None:
        if self._backups_dir is None:
            return
        backups = sorted(self._backups_dir.glob("capri-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in backups[keep:]:
            try:
                old.unlink()
            except OSError:
                log.warning("Could not remove old backup %s", old)

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA optimize")
            except sqlite3.Error:
                pass
            self._conn.close()
