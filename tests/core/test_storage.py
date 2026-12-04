import sqlite3

import pytest

from capri.core.storage import Database, DatabaseTooNewError
from capri.core.storage.migrations import MIGRATIONS, Migration


def test_migrations_apply_once(tmp_path):
    db = Database(tmp_path / "a.db", backups_dir=tmp_path / "backups")
    assert db.migrate() == [m.version for m in MIGRATIONS]
    assert db.migrate() == []
    assert db.schema_version() == MIGRATIONS[-1].version
    db.close()


def test_newer_database_is_refused(tmp_path):
    db = Database(tmp_path / "a.db")
    db.migrate()
    db.execute("INSERT INTO schema_migrations VALUES (999, 'future', '2099-01-01')")
    db.close()
    reopened = Database(tmp_path / "a.db")
    with pytest.raises(DatabaseTooNewError):
        reopened.migrate()
    reopened.close()


def test_existing_data_is_backed_up_before_migrating(tmp_path):
    backups = tmp_path / "backups"
    db = Database(tmp_path / "a.db", backups_dir=backups)
    db.migrate()
    db.execute("INSERT INTO conversations (title, created_at, updated_at) VALUES ('keep me', 'x', 'x')")
    extra = (*MIGRATIONS, Migration(MIGRATIONS[-1].version + 1, "test column",
                                    ("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0",)))
    assert db.migrate(extra) == [MIGRATIONS[-1].version + 1]
    files = list(backups.glob("capri-pre-migration-*.db"))
    assert len(files) == 1
    copy = sqlite3.connect(files[0])
    assert copy.execute("SELECT title FROM conversations").fetchone()[0] == "keep me"
    copy.close()
    assert db.scalar("SELECT pinned FROM conversations") == 0
    db.close()


def test_failed_migration_rolls_back(tmp_path):
    db = Database(tmp_path / "a.db")
    db.migrate()
    bad = (*MIGRATIONS, Migration(MIGRATIONS[-1].version + 1, "broken",
                                  ("CREATE TABLE ok_table (id INTEGER)", "THIS IS NOT SQL")))
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(bad)
    assert db.schema_version() == MIGRATIONS[-1].version
    assert db.query_one("SELECT name FROM sqlite_master WHERE name = 'ok_table'") is None
    db.close()


def test_nested_transactions_roll_back_inner_only(db):
    with db.transaction() as conn:
        conn.execute("INSERT INTO conversations (title, created_at, updated_at) VALUES ('outer', 'x', 'x')")
        with pytest.raises(RuntimeError):
            with db.transaction() as inner:
                inner.execute("INSERT INTO conversations (title, created_at, updated_at) VALUES ('inner', 'x', 'x')")
                raise RuntimeError("boom")
    titles = [r["title"] for r in db.query("SELECT title FROM conversations")]
    assert titles == ["outer"]
