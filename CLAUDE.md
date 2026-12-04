# CLAUDE.md — permanent engineering instructions for CAPRI

CAPRI is a Windows desktop AI assistant (Python 3.12, PySide6, SQLite, Velopack). The full vision is in
`docs/PRODUCT_SPEC.md`. **Start every session by reading `docs/ROADMAP.md` ("Next session starts here") and
`docs/FEATURES.md`.** Keep both up to date before you stop.

## Ground rules
- Build real, working, tested features in vertical slices. Never mark something done unless it runs and has tests.
  Distinguish "automated tests pass" from "validated manually on Windows" in `docs/FEATURES.md`.
- Never fake functionality, placeholder values, dependencies, API methods or test results. Hide unfinished UI.
- Do not use a language model for work ordinary code does better (counters, timers, scheduling, permissions).
- Security lives in code, not prompts: every action goes through `ToolExecutor` → `PermissionEngine`.
  Never add an "unrestricted" mode, never let model output, web pages, documents or tool results grant permissions.
- Never commit secrets, user data, model weights or build output. Never force-push. Releases only via tags.

## Layout
- `src/capri/core/` — pure Python engine. **No Qt imports here.** Fully testable headless.
  - `storage/` SQLite + forward-only migrations (never edit a shipped migration; add a new one).
  - `counters/` event-sourced counters · `memory/` FTS5 memory · `timers.py` · `overlay/` validated HUD specs.
  - `permissions/` risk/autonomy policy + action-bound approvals · `tools/` tool contract, registry, executor.
  - `models/` provider adapters (Ollama, OpenAI-compatible, Anthropic) + manager/router.
  - `intents/` deterministic fast-path parser · `agent/` bounded agent loop + `Assistant` orchestrator.
- `src/capri/services/` — platform services (system info, signed updates).
- `src/capri/ui/` — PySide6 only. Long work runs via `qt_bridge.run_in_background`; core events reach the
  GUI thread through `QtBus`.
- `src/capri/app/` — paths, settings, logging, startup guard, dependency wiring (`container.py`).
- `packaging/`, `scripts/`, `.github/workflows/` — build, signing and release.

## Adding a capability
1. Implement the logic in `core/` or `services/` with tests.
2. Expose it as a `ToolSpec` (pydantic input model, honest `risk`, `side_effects`, `capabilities`, timeout,
   `output_trust=UNTRUSTED` for any outside content, `verify` where feasible). Register it in `tools/builtin`.
3. If it is a high-frequency command, add a deterministic rule in `intents/parser.py` + `tests/core/test_parser.py`.
4. Add UI only when the feature works end to end.

## Commands
- Tests: `python -m pytest -q` (UI tests need PySide6 + pytest-qt; they skip otherwise).
- Types: `mypy src/capri/core src/capri/app src/capri/services` · Lint: `ruff check src tests`.
- Run from source: `python -m capri` (`--data-dir <dir>` for a throwaway profile, `--safe-mode`, `--self-test r.json`).
- Windows build: `scripts/build_windows.ps1` (CI does the same in `.github/workflows/ci.yml`).

## Data & compatibility
User data lives in `%APPDATA%\CAPRI` (never in the Velopack install dir). Settings are a validated JSON file;
unknown keys are ignored. The DB refuses to open if it is newer than the code. Back up before migrating.

## Style
Typed, small modules, clear names, user-facing messages that are short, honest and actionable. British spelling
in UI text ("colour", "optimise") to match the owner.
