# Architecture decision records

## ADR-001 — Python 3.12 + PySide6 for the desktop app (2026-12-04)
**Context.** The spec allows Python/PySide6 or .NET with isolated AI workers. CAPRI's AI ecosystem (faster-whisper,
openWakeWord, Silero VAD, OpenCV, local model clients) is Python-first.
**Decision.** Python 3.12 with PySide6 (LGPL, Qt 6) for UI; a Qt-free `capri.core` engine; heavy inference will
run in separate worker processes later so the UI never blocks.
**Consequences.** One language end to end, direct access to the AI ecosystem, rich native-feeling UI. Startup and
footprint must be watched; PyInstaller directory builds keep start-up fast.

## ADR-002 — Velopack for install and updates (2026-12-04)
**Decision.** PyInstaller `--onedir` build packed by Velopack (`vpk pack`). The Velopack `Setup.exe` is published
as `CAPRI.exe`: one-click per-user install to `%LOCALAPPDATA%\CAPRI`, Start-menu + desktop shortcuts, Apps & Features
entry, clean uninstall, delta updates. `velopack.App().run()` is the first call in `main()`.
**Why not a custom installer.** Fragile; Velopack is maintained, signs, and does deltas.

## ADR-003 — Signed update feed on top of Velopack (2026-12-04)
**Context.** Velopack verifies package hashes against the feed, but the feed itself comes from GitHub over HTTPS.
The spec forbids executing untrusted update payloads, and the AI must not be able to influence updates.
**Decision.** The release workflow signs `releases.<channel>.json` with Ed25519 (private key only in GitHub
secrets). CAPRI embeds the public key, verifies the signature and package SHA-256, then hands Velopack a local
staging directory containing only the verified package. No key → updates disabled; release workflow refuses to
publish. Updates apply on exit or explicit "Restart now".
**Trade-off.** The staged path uses full packages (no deltas) until delta files are also staged and verified.

## ADR-004 — Deterministic fast path before any model (2026-12-04)
Counters, timers, overlay and memory commands are parsed by rules and executed through the same permission-checked
executor. They work offline, cost nothing, take milliseconds and never misremember numbers. Anything the parser is
not confident about goes to the model.

## ADR-005 — SQLite with event-sourced counters and FTS5 memory (2026-12-04)
Counters are sums of immutable events (undo marks events undone), giving exact history, corrections, session and
lifetime totals. Memory uses FTS5 with BM25 ranking weighted by importance, confidence and recency. Vector search
will be added alongside, not instead (embeddings need a model and must stay optional).

## ADR-006 — User data outside the install directory (2026-12-04)
`%APPDATA%\CAPRI` holds the DB, settings, logs and backups. Velopack replaces the install directory on update and
removes it on uninstall, so keeping data separate guarantees updates never lose data and uninstall never deletes it
unexpectedly.

## ADR-007 — Permission enforcement in code with action-bound approvals (2026-12-04)
Risk levels × origin × autonomy mode × taint decide ALLOW / REQUIRE_APPROVAL / DENY. Approvals are bound to a
fingerprint of the exact call, single-use and time-limited. There is deliberately no mode that disables checks.

## ADR-008 — Licence placeholder (2026-12-04)
No licence was specified. The repository is "All rights reserved" until the owner chooses one; third-party
licences are tracked in `THIRD_PARTY_NOTICES.md`. PySide6 is used under the LGPL v3 via dynamic linking.
