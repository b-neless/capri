# Roadmap

The full vision is in [PRODUCT_SPEC.md](PRODUCT_SPEC.md); detailed status is in [FEATURES.md](FEATURES.md).
Every phase must leave CAPRI runnable and tested.

## Next session starts here

1. **Check CI on the open PR** (`.github/workflows/ci.yml`). The Windows job runs the Qt UI tests, PyInstaller
   build, packaged self-test and Velopack packing for the first time. Fix anything it finds; this code was written
   without Qt available.
2. **Commit the lockfile** from the `windows-lockfile` CI artifact to `requirements/windows.lock.txt`.
3. **Owner actions before the first release** (see RELEASING.md): generate the update-signing key, add the
   secret, commit the public key, create the `release` environment; optionally add a code-signing certificate.
4. Tag `v0.1.0`, then validate the install/uninstall on a clean Windows PC and record results in FEATURES.md.
5. Start **Phase 3 (voice)**: microphone capture + push-to-talk + faster-whisper STT running in a worker
   process, then TTS (Piper/Kokoro), then wake word (openWakeWord custom "Capri" model or fallback). Route
   transcripts through `Assistant.handle(channel="voice")` and keep voice unable to approve HIGH-risk actions.

## Phases

| Phase | Scope | Status |
| --- | --- | --- |
| 0 Foundation | Architecture, docs, tests, packaging strategy | ✅ Done |
| 1 Desktop app | Main window, tray, settings, DB, conversation, branding, first build, CI | 🧪 Built — awaiting first Windows CI run |
| 2 Core intelligence | Providers, routing, tool schemas, permissions, bounded agent | ✅ Done (live-server testing pending) |
| 3 Voice | Mic, push-to-talk, STT, wake word, TTS, interruption, echo/self-trigger protection | ⬜ Next |
| 4 Memory | Persistent memory, search, correction, deletion | ✅ Done (vector search later) |
| 5 Gaming counters & overlay | Counters, sessions, overlay widgets, layout editing | 🔶 Counters ✅, overlay 🧪; game profiles + auto-detection remain |
| 6 Vision | Windows Graphics Capture, OCR, vision models, event detectors, teaching mode | ⬜ |
| 7 Desktop operation | App discovery/launch, window management, UI Automation, safe multi-step tasks | ⬜ |
| 8 Automatic updates | Real upgrade test with data preservation, delta staging, rollback | 🔶 Pipeline + verification built |
| 9 Knowledge & productivity | Files, documents, web research, reminders, calendar | ⬜ |
| 10 Advanced automation | Background jobs, workflows, teaching mode, reviewed scripts, integrations | ⬜ |
| 11 Extensibility | Plugins, MCP, capability discovery, dev workspace | ⬜ |
| 12 Optimisation & polish | Profiling, latency, UX, hardening | ⬜ |

## Known limitations (v0.1)
- No voice, screen understanding or desktop control yet.
- The overlay cannot draw over exclusive-fullscreen games (by design: no injection).
- Update installs use full packages from the verified staging path (deltas are not yet staged).
- GPU usage/temperatures are not read.
- Hotkeys are fixed defaults (shown in Settings) until a key-binding editor is added.
