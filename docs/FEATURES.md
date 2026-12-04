# Feature tracker

Honest status of every capability. Update this file at the end of every session.

**Legend**
- ✅ **Done** — implemented and covered by automated tests that have been observed passing.
- 🧪 **Built, awaiting CI** — implemented with tests, but the tests need Windows/Qt and have not yet been
  observed passing (the development environment had no Qt).
- 🟡 **Needs manual Windows check** — can only be fully proven on a real Windows PC.
- 🔶 **Partial** — part of the requirement works; the gap is noted.
- ⬜ **Not started**

_Last updated: 2026-12-04 (session 1). Core tests: 183 passing on Linux (Python 3.13)._

## Foundation & distribution (spec §2–4)
| Feature | Status | Notes |
| --- | --- | --- |
| Project structure, docs, CLAUDE.md, ADRs | ✅ | |
| Automated tests (pytest), type checks (mypy) | ✅ | Core suite; `tests/ui` runs on Windows CI |
| GitHub Actions CI (Linux core + Windows build) | 🧪 | First run happens on this PR |
| PyInstaller directory build + Windows version metadata | 🧪 | `packaging/capri.spec` |
| Packaged self-test (`CAPRI.exe --self-test`) | 🧪 | Runs in CI against the frozen exe |
| Velopack one-click installer published as `CAPRI.exe` | 🧪 | CI packs it; install test is marked experimental |
| Start-menu/desktop shortcuts, Apps & Features entry, uninstall | 🟡 | Provided by Velopack; verify on a clean PC |
| Single instance (second launch focuses the running app) | 🧪 | `QLocalServer` |
| Signed update feed verification (Ed25519 + SHA-256, no downgrade) | ✅ | `tests/core/test_updates.py` |
| Velopack hand-off, apply on exit / "Restart to update" | 🔶 | Logic tested with a fake Velopack; real upgrade test not done |
| Release workflow (tags, channels, signing, checksums, provenance) | 🧪 | Needs signing key secret + lockfile before first release |
| Real upgrade test with data preservation | ⬜ | Phase 8 |
| Lockfile | 🔶 | CI generates `requirements/windows.lock.txt`; commit it from the CI artifact |
| Authenticode code signing | 🔶 | Supported when a certificate secret is configured |
| Safe mode after repeated failed starts | ✅ | `StartupGuard` |
| Last-known-good rollback | ⬜ | Velopack keeps no previous version by default |

## Intelligence (spec §5–7, §34)
| Feature | Status | Notes |
| --- | --- | --- |
| Deterministic offline command parser | ✅ | ~60 phrase tests incl. the spec's examples |
| Bounded agent loop (steps/time/tool-call/token budgets, cancel) | ✅ | |
| Tool contract (schemas, risk, side effects, timeout, verify, dedupe) | ✅ | |
| Provider adapters: Ollama, OpenAI-compatible (OpenAI, LM Studio, llama.cpp, Gemini, custom), Anthropic | ✅ | Request/response/stream formats tested against documented shapes; not yet tested against live servers |
| Privacy modes (local/hybrid/cloud) and primary→fallback routing | ✅ | |
| Model manager UI (list models, test connection, keys in Credential Manager) | 🧪 | |
| Capability detection (Ollama `/api/show`) | 🔶 | Tools/vision flags; no hardware-aware routing yet |
| Hardware inspection & model recommendations | 🔶 | RAM-based hint only; no GPU/VRAM detection |
| Built-in model downloader | ⬜ | |
| Runtime policy / personality prompt | ✅ | `agent/prompts.py` |
| Cost budgets for paid APIs | ⬜ | Token usage is tracked per task; no spend limit yet |

## Voice (spec §8)
| Feature | Status |
| --- | --- |
| Microphone, push-to-talk, wake word, STT, TTS, interruption | ⬜ Phase 3 |

## Vision & context (spec §9–10)
| Feature | Status |
| --- | --- |
| Screen capture, OCR, visual analysis, activity timeline | ⬜ Phase 6 |

## Memory (spec §11)
| Feature | Status | Notes |
| --- | --- | --- |
| Persistent memories with categories & metadata | ✅ | |
| Full-text search ranked by relevance/importance/confidence/recency | ✅ | FTS5 + BM25 |
| Refuses passwords, keys, tokens, card numbers | ✅ | |
| Correct (supersede with provenance), delete (incl. index + old versions), export, expiry | ✅ | |
| Memory page (search, edit, delete, export) | 🧪 | |
| Relevant memories injected into model context | ✅ | |
| Vector/semantic search | ⬜ | |
| Private conversations / conversation history | ✅ | |

## Gaming, counters, overlay (spec §12–14)
| Feature | Status | Notes |
| --- | --- | --- |
| Counters: create, adjust, set, reset, undo, pause, delete | ✅ | Event-sourced |
| Sessions, lifetime totals, hourly rate, average interval, goals + alerts | ✅ | |
| Counter export | ✅ | |
| Gaming page (table, +/−, undo, reset, sessions, overlay toggles) | 🧪 | |
| Overlay: transparent, click-through, top-most, no focus stealing | 🧪 🟡 | Verify over a real borderless game |
| Overlay: anchors, colours, size, label/number-only, multi-monitor, opacity | ✅ (state) 🧪 (rendering) | |
| Overlay edit mode with drag-and-drop | 🧪 🟡 | |
| Overlay commands by text ("make it green", "top right") | ✅ | |
| Timers on overlay | ✅ (state) 🧪 (rendering) | |
| Game profiles, auto game detection | ⬜ | |
| Visual event detectors, teaching mode | ⬜ | Phase 6 |

## Desktop, files, web, productivity (spec §15–21)
| Feature | Status |
| --- | --- |
| Timers (persistent, fire once, missed-while-closed notice) | ✅ |
| System status (CPU, RAM, disk, uptime, top processes, CAPRI's own use) | ✅ (GPU/temps not read — stated honestly) |
| App launching, window management, UI Automation | ⬜ Phase 7 |
| File/document tools, indexing | ⬜ Phase 9 |
| Web research, browser automation | ⬜ Phase 9 |
| Reminders, calendar, tasks, routines | ⬜ Phase 9 |
| Integrations (Spotify, OBS, Discord, …) | ⬜ |

## Security & control (spec §29–30)
| Feature | Status | Notes |
| --- | --- | --- |
| Permission engine (risk × origin × autonomy mode × taint) | ✅ | |
| Action-bound, single-use, expiring approvals | ✅ | |
| Prompt-injection taint tracking | ✅ | Tested with a malicious page fixture |
| Audit log (redacted) + Activity log view | ✅ / 🧪 | |
| Emergency stop (`Ctrl+Alt+Shift+X`, tray, button, "stop") | ✅ (logic) 🧪 (hotkey) | |
| Global hotkeys via `RegisterHotKey` | 🧪 🟡 | |
| Credentials in Windows Credential Manager | 🧪 🟡 | `keyring` WinVault backend |
| Secret redaction in logs | ✅ | |
| Per-app exclusions, network allow-lists, sandboxed code | ⬜ | Arrive with the features that need them |

## UI (spec §27–28)
| Feature | Status |
| --- | --- |
| Main window: Command Centre, Conversation, Gaming, Memory, System, Settings | 🧪 |
| Dark/light theme, cyan accent, custom icon | 🧪 |
| Presence orb with states, static low-power mode | 🧪 |
| System tray, close-to-tray, notifications, full quit | 🧪 🟡 |
| Compact floating assistant mode | ⬜ |

## Spec §35 acceptance scenarios
| # | Scenario | Status |
| --- | --- | --- |
| 1–4 | Fresh install from CAPRI.exe, no wizard, shortcuts, relaunch | 🧪 🟡 (CI install test is experimental) |
| 5–6 | Create/increment counter **by voice** | ⬜ (works by text ✅) |
| 7 | Value appears in configurable overlay | ✅ state / 🧪 render |
| 8 | Counter survives restart | ✅ |
| 9 | Visual detector counts distinct events | ⬜ |
| 10–12 | Remember, retrieve after restart, inspect/correct/delete | ✅ |
| 13 | Analyse a permitted screenshot | ⬜ |
| 14–15 | Open apps / safe multi-step desktop task | ⬜ |
| 16–17 | Cancel a task / emergency stop prevents pending actions | ✅ |
| 18–19 | Mic mute / observation off | ⬜ (no mic or capture yet) |
| 20 | Malicious page can't grant permissions | ✅ |
| 21 | Unavailable model doesn't crash | ✅ |
| 22 | Offline counters/timers keep working | ✅ |
| 23 | Scheduled task survives restart | ✅ (timers) |
| 24–25 | Update preserves data / corrupt update rejected | ⬜ / ✅ |
| 26 | Failed background tasks visible | 🔶 (audit log) |
| 27 | Responsive while model works | 🧪 (worker threads) |
| 28 | Gaming mode reduces resource use | 🔶 (shorter replies; no capture to throttle yet) |
| 29 | Uninstall doesn't delete unrelated files | 🟡 |
| 30 | Claims match tested functionality | ✅ (this file) |
