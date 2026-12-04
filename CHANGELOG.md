# Changelog

All notable changes to CAPRI are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [SemVer](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-04

First working vertical slice.

### Added
- Desktop app with Command Centre, Conversation, Gaming, Memory, System and Settings pages; system tray;
  close-to-tray; single-instance; dark and light themes; CAPRI icon and presence orb.
- Offline command engine: counters (create, add, subtract, set, reset, undo, pause, sessions, rates, goals),
  timers, overlay control, memory (remember, recall, forget, private conversations), time and system status.
- Transparent click-through overlay with movable, recolourable, resizable counter and timer widgets, edit mode
  and multi-monitor support. `Ctrl+Alt+O` toggles it.
- Optional intelligence via Ollama, LM Studio, llama.cpp, Anthropic, OpenAI, Gemini or any OpenAI-compatible
  endpoint, with local/hybrid/cloud privacy modes and fallback.
- Bounded, permission-checked agent loop; action-bound approvals; prompt-injection taint tracking; audit log;
  emergency stop (`Ctrl+Alt+Shift+X`).
- Persistent memory with full-text search; credentials refused and stored only in Windows Credential Manager.
- Signed, verified automatic updates via Velopack; safe mode after repeated failed starts.
- CI (Linux core tests, Windows UI tests, PyInstaller build, packaged self-test, Velopack packing) and a tag-driven
  release workflow.
