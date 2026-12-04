# CAPRI

<p>
  <a href="https://github.com/b-neless/capri/releases/latest/download/CAPRI.exe"><img alt="Download CAPRI.exe for Windows" src="https://img.shields.io/github/v/release/b-neless/capri?label=Download%20CAPRI.exe&logo=windows&style=for-the-badge&color=38E1FF"></a>
</p>

**[⬇ Download CAPRI.exe](https://github.com/b-neless/capri/releases/latest/download/CAPRI.exe)** — Windows 10/11, 64-bit · one file, no setup wizard, updates itself.

**CAPRI is a personal AI assistant for Windows** — a calm, capable companion that runs on your PC, remembers
what you tell it, keeps exact counters and timers, shows them over your games, and (with an AI model connected)
understands ordinary requests and carries them out with tools you control.

> **Status: early development (v0.1).** The first working slice is built and tested. See
> [docs/FEATURES.md](docs/FEATURES.md) for exactly what works today and what is still planned.

## Install

1. Download **[CAPRI.exe](https://github.com/b-neless/capri/releases/latest/download/CAPRI.exe)**
   (always the latest stable version; release notes and checksums are on the
   [releases page](https://github.com/b-neless/capri/releases/latest)).
2. Double-click it. CAPRI installs itself for your user account (no admin rights, no setup wizard) and opens.
   Until CAPRI is code-signed, Windows SmartScreen may warn on first run: choose *More info → Run anyway*.
3. Next time, open CAPRI from the Start menu or desktop shortcut. CAPRI updates itself automatically.

Uninstall from *Settings → Apps → Installed apps → CAPRI*. Your data (in `%APPDATA%\CAPRI`) is kept unless you
delete it.

## What works now

- **Works offline, instantly, with no AI model:** create and update counters by text ("create a counter called
  deaths", "add one death", "subtract two", "show me the total and the hourly rate", "undo that"), sessions and
  lifetime totals, goals, timers ("start a timer for twenty minutes"), memories ("remember that…", "what do you
  remember about…", "forget…").
- **Overlay/HUD:** a transparent, click-through, always-on-top display of counters and timers that never steals
  game focus. Move, resize and recolour by command or drag in edit mode. `Ctrl+Alt+O` toggles it.
- **Intelligence (optional):** connect Ollama, LM Studio, llama.cpp (all free and local), or Anthropic, OpenAI,
  Gemini or any OpenAI-compatible endpoint with your own API key. CAPRI then handles open-ended requests with a
  bounded, permission-checked agent loop.
- **Safety:** every action passes a permission layer written in code; destructive actions always ask first with
  an approval bound to the exact action; untrusted content can't grant itself permissions; credentials are kept in
  Windows Credential Manager and never stored in memory or logs. `Ctrl+Alt+Shift+X` is the emergency stop.
- **Updates:** signed, verified, delta-capable updates from GitHub Releases that install on next restart, never
  mid-game.

Voice, screen understanding, desktop automation and the rest of the [product vision](docs/PRODUCT_SPEC.md) are on
the [roadmap](docs/ROADMAP.md).

## For developers

```powershell
python -m pip install -e ".[dev,build]"
python -m pytest -q
python -m capri --data-dir .\scratch-profile
```

- Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Decisions: [docs/DECISIONS.md](docs/DECISIONS.md)
- Data & migrations: [docs/DATA.md](docs/DATA.md) · Releasing: [docs/RELEASING.md](docs/RELEASING.md)
- Security: [SECURITY.md](SECURITY.md) · Troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- Engineering rules for AI-assisted development: [CLAUDE.md](CLAUDE.md)

Claude Code builds CAPRI. CAPRI's own runtime intelligence uses whichever model provider you configure in the app.
