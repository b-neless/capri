# Roadmap

The full vision is in [PRODUCT_SPEC.md](PRODUCT_SPEC.md); detailed status is in [FEATURES.md](FEATURES.md).
Every phase must leave CAPRI runnable and tested.

## Next session starts here

1. **Owner actions before the first release** (see RELEASING.md): generate the update-signing key, add the
   `CAPRI_UPDATE_SIGNING_KEY` secret, commit the public key to `trusted_key.py`, create the `release`
   environment; optionally add a code-signing certificate. Then tag `v0.1.0`.
2. **Manual Windows validation** of the 🟡 items in FEATURES.md (tray, hotkeys, overlay over a borderless game,
   Credential Manager, uninstall), using the CI-built `CAPRI.exe` artifact or the first release.
3. **Real upgrade test** (Phase 8): install v0.1.0, add data, release v0.1.1, confirm the signed update installs
   on restart and data survives. Then automate it in CI.
4. Start **Phase 3 (voice)**: microphone capture + push-to-talk + faster-whisper STT in a worker process, then TTS
   (Piper/Kokoro), then wake word (openWakeWord custom "Capri" model or fallback). Route transcripts through
   `Assistant.handle(channel="voice")`; voice must never approve HIGH-risk actions.

## Phases

| Phase | Scope | Status |
| --- | --- | --- |
| 0 Foundation | Architecture, docs, tests, packaging strategy | ✅ Done |
| 1 Desktop app | Main window, tray, settings, DB, conversation, branding, first build, CI | ✅ Done (CI-verified; manual desktop checks pending) |
| 2 Core intelligence | Providers, routing, tool schemas, permissions, bounded agent | ✅ Done (live-server testing pending) |
| 3 Voice | Mic, push-to-talk, STT, wake word, TTS, interruption, echo/self-trigger protection | ⬜ Next |
| 4 Memory | Persistent memory, search, correction, deletion | ✅ Done (vector search later) |
| 5 Gaming counters & overlay | Counters, sessions, overlay widgets, layout editing | 🔶 Counters + overlay ✅; voice control, game profiles, auto-detection remain |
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
