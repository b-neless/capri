# Data storage and migration strategy

## Locations (Windows)

| What | Where |
| --- | --- |
| Application files (replaced on update) | `%LOCALAPPDATA%\CAPRI\current\` (managed by Velopack) |
| Database | `%APPDATA%\CAPRI\capri.db` (SQLite, WAL) |
| Settings | `%APPDATA%\CAPRI\settings.json` |
| Logs (rotating, secrets redacted) | `%APPDATA%\CAPRI\logs\` |
| Automatic & manual DB backups | `%APPDATA%\CAPRI\backups\` (last 10 kept) |
| Update staging | `%APPDATA%\CAPRI\cache\updates\` |
| Exports | `%APPDATA%\CAPRI\exports\` |
| Secrets (API keys) | Windows Credential Manager, service `CAPRI` |

`--data-dir <folder>` or the `CAPRI_DATA_DIR` environment variable points CAPRI at a different profile (tests,
portable use). Nothing under the data folder is ever committed to Git.

## Database schema

Defined in `src/capri/core/storage/migrations.py`. Version 1 tables:

- `counters`, `counter_sessions`, `counter_events` — event-sourced counters (value = sum of non-undone deltas).
- `memories` + `memories_fts` (FTS5 external-content index kept in sync by triggers).
- `conversations`, `messages` — chat history (skipped for private conversations or when disabled).
- `audit_log` — every action decision/outcome, arguments redacted.
- `overlay_layouts` — validated JSON layout specs; one is active.
- `timers` — absolute UTC due times; fire exactly once.

## Migration rules

1. Migrations are forward-only, numbered, and **never edited after release** — add a new one.
2. Each migration runs in one transaction as a list of single statements; failure rolls back completely.
3. Before migrating an existing database, CAPRI writes a backup (`capri-pre-migration-vN-<time>.db`).
4. If the database is newer than the running code, CAPRI refuses to open it (prevents downgrade corruption) and
   asks the user to update.
5. Settings are validated with pydantic; unknown keys are ignored (older builds can read newer files); a corrupt
   settings file is kept as `settings.corrupt.json` and defaults are used.
6. Tests in `tests/core/test_storage.py` cover idempotence, rollback, backups and the too-new guard.

## Deletion and retention

- Deleting a memory removes the row, its FTS index entry (trigger) and every superseded earlier version of it;
  `PRAGMA secure_delete=ON` overwrites freed pages. Backups made *before* a deletion still contain the data; the
  Privacy settings explain this and backups can be deleted from the data folder.
- Memories may carry an expiry; expired ones are purged at start-up.
- "Don't remember this conversation" erases stored messages and stops storing that conversation.
- The audit log keeps the most recent 20,000 entries.
- Uninstalling CAPRI leaves the data folder in place; delete `%APPDATA%\CAPRI` to remove everything.
