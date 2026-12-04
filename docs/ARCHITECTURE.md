# CAPRI architecture

## Overview

```
 ┌──────────────────────────── PySide6 UI (capri.ui) ─────────────────────────────┐
 │ MainWindow: Command Centre · Conversation · Gaming · Memory · System · Settings │
 │ OverlayManager/OverlayWindow (HUD) · Tray · GlobalHotkeys (RegisterHotKey)      │
 └───────────────▲──────────────────────────────────────────────┬─────────────────┘
        QtBus (core events → GUI thread)            run_in_background (thread pool)
 ┌───────────────┴──────────────────────────────────────────────▼─────────────────┐
 │                         Assistant (capri.core.agent)                            │
 │  1 stop / approval answers → 2 deterministic parser (intents) → 3 agent loop    │
 │                                                       └→ 4 offline basic mode    │
 ├──────────────────────────────────────────────────────────────────────────────────┤
 │ ToolExecutor: validate (pydantic) → PermissionEngine → ApprovalBroker → timeout   │
 │               → verify → AuditLog            ToolRegistry (built-in tools)       │
 ├──────────────────────────────────────────────────────────────────────────────────┤
 │ Counters · Memory (FTS5) · Timers · OverlayController · Conversations · Settings │
 │ ModelManager → Ollama / OpenAI-compatible / Anthropic adapters                   │
 ├──────────────────────────────────────────────────────────────────────────────────┤
 │ SQLite (WAL, secure_delete, versioned migrations, pre-migration backups)         │
 └──────────────────────────────────────────────────────────────────────────────────┘
 Services: system_info (psutil) · updates (signed feed → Velopack)
```

`capri.core` is pure Python with no Qt imports, so the whole engine runs headless in tests and in the packaged
self-test. The UI is a thin layer that renders state and forwards requests.

## Request flow

1. **Stop and approvals first.** "stop" cancels every running task and declines pending approvals. A typed
   "yes"/"no" only resolves an approval when exactly one is pending; otherwise the user must click the card.
2. **Deterministic fast path.** `intents/parser.py` turns everyday commands (counters, overlay, timers, memory,
   time, system status) into structured `Command`s. They execute through the same `ToolExecutor` with
   `Origin.USER`. No model call, no network, millisecond latency.
3. **Agent loop.** Anything else goes to `AgentLoop` with the routed model. The loop is bounded by steps, wall
   time, tool calls and output tokens; checks cancellation between steps; and stops at any approval.
4. **Offline basic mode.** Without a model, CAPRI explains what it can do and how to connect one.

## Trust boundaries

| Source | Treated as |
| --- | --- |
| The user's typed/spoken request | Authenticated user intent (`Origin.USER`) |
| CAPRI's runtime policy (`agent/prompts.py`) | Guidance to the model, **not** a security control |
| Model output | A proposal. Executes only if the permission engine allows it (`Origin.MODEL`) |
| Tool results marked `UNTRUSTED`, web/files/screen | Data. Wrapped in `<untrusted_content>` and **taints** the task |
| Settings/permissions | Changed only through the UI or user commands, never by tools |

Once a task is tainted, any model-proposed action of MEDIUM risk or with sensitive capabilities
(`network.send`, `files.write`, `messages.send`, `code.execute`) needs explicit approval. HIGH risk always needs
approval; CRITICAL is never permitted. Approvals are bound to a SHA-256 fingerprint of tool + canonical arguments +
task, single-use and expire after five minutes.

## Tools

Every capability is a `ToolSpec`: name, description, pydantic input schema (sent to models as JSON Schema),
risk, side effects, capabilities, timeout, idempotency, output trust, optional human summary and verification.
Non-idempotent calls repeated within one task are suppressed (duplicate-action protection).

## Models

`ModelManager` builds adapters from settings and the credential store, honours the privacy mode (`local` drops
cloud providers entirely), and the assistant falls back to the secondary route only if the first fails before any
side effect happened. Adapters implement the documented APIs: Ollama `/api/chat` (+ `/api/tags`, `/api/show`),
OpenAI Chat Completions (also LM Studio, llama.cpp `llama-server`, Gemini's OpenAI-compatible endpoint, custom),
and Anthropic Messages. Streaming and tool calls are normalised to `ModelResponse`/`ToolCall`.

## Overlay

`OverlayController` owns a validated `OverlayLayout` (bounded widgets, anchors, colours, sizes) persisted in
SQLite. `OverlayManager` keeps one transparent, frameless, top-most, click-through, non-activating window per
monitor in use. It repaints only on state changes (and once a second while a timer is shown). No injection or
graphics hooks are used, so it works over windowed/borderless games but not exclusive fullscreen.

## Persistence

See [DATA.md](DATA.md). User data lives in `%APPDATA%\CAPRI`, separate from the Velopack install directory, so
updates and reinstalls never touch it.

## Distribution and updates

PyInstaller produces a directory build (`dist/CAPRI`); Velopack packs it into `CAPRI-win-Setup.exe`, published as
**CAPRI.exe**, plus full/delta `.nupkg` packages and `releases.win.json`. CAPRI's updater verifies an Ed25519
signature on that feed with a public key compiled into the app, verifies the package's SHA-256 and size, stages it
next to a feed listing only that package and lets Velopack apply it from the staging directory when CAPRI exits.
See [RELEASING.md](RELEASING.md) and [SECURITY.md](../SECURITY.md).

## Startup safety

`StartupGuard` counts starts that never became healthy (20 s of uptime). After three, CAPRI starts in **safe
mode** (no overlay, hotkeys or update installs) so the user can still reach settings and data.
