# Roadmap

The full vision is in [PRODUCT_SPEC.md](PRODUCT_SPEC.md); detailed status is in [FEATURES.md](FEATURES.md).
Every phase must leave CAPRI runnable and tested.

## Next session starts here

**v0.1.0 is published** (https://github.com/b-neless/capri/releases/tag/v0.1.0) with a signed update feed. The
update-signing secret is configured; the owner holds the only offline backup of the private key.

1. **Manual Windows validation** of the 🟡 items in FEATURES.md on a real PC (first run from `CAPRI.exe`, tray,
   hotkeys, overlay over a borderless game, Credential Manager, uninstall). Record results in FEATURES.md.
2. **Real upgrade test** (Phase 8): with v0.1.0 installed and some data, publish v0.1.1 and confirm the signed
   update downloads, installs on restart and keeps the data. Then automate an upgrade test in CI.
3. Start **Phase 3 (voice)**: microphone capture + push-to-talk + faster-whisper STT in a worker process, then TTS
   (Piper/Kokoro), then wake word (openWakeWord custom "Capri" model or fallback). Route transcripts through
   `Assistant.handle(channel="voice")`; voice must never approve HIGH-risk actions.

**Release how-to for this environment:** tag pushes and the Actions secrets API are blocked from the cloud
workspace, so release by merging to `main` and pushing `git push origin main:release/vX.Y.Z` (see RELEASING.md).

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
| 8 Automatic updates | Real upgrade test with data preservation, delta staging, rollback | 🔶 Signed releases live since v0.1.0; upgrade test pending |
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
