# Troubleshooting

**Windows says "Windows protected your PC" when opening CAPRI.exe.** Early builds may not be code-signed yet.
Click *More info → Run anyway*. Signed builds remove this warning (see RELEASING.md).

**The overlay doesn't appear over my game.** Set the game to *Borderless* or *Windowed* mode. Exclusive fullscreen
does not allow other windows on top, and CAPRI deliberately never injects into games. Also check
*Settings → Overlay & hotkeys → Enable the on-screen overlay*, and press `Ctrl+Alt+O`.

**A hotkey doesn't work.** Another program may already use it. The log (`%APPDATA%\CAPRI\logs\capri.log`) lists
any hotkey CAPRI couldn't register.

**"I can't answer that without an intelligence model."** Everyday commands work offline; for everything else
connect a model in *Settings → Intelligence*. For a free local model install Ollama (ollama.com), run
`ollama pull <model>` for a tool-capable model, choose *Ollama*, click *List models*, pick it and *Save*.

**"Couldn't connect to http://localhost:11434."** Ollama isn't running. Start it from the Start menu.

**"The provider rejected the API key."** Re-enter the key in *Settings → Intelligence*. Chat subscriptions
(Claude.ai, ChatGPT Plus) do not include API access; API keys come from the provider's developer console.

**CAPRI started in safe mode.** It failed to start several times in a row. Check *Settings → Updates* for a fix,
or look at `%APPDATA%\CAPRI\logs\capri.log` and `crash.log`. Safe mode clears itself after a healthy start.

**"This data was created by a newer version of CAPRI."** You opened your data with an older CAPRI. Install the
latest version; CAPRI refuses to open newer data so nothing is corrupted.

**Updates say "disabled for safety".** That build has no update-signing key embedded (development builds). Install
the official release.

**Where is my data? How do I reset CAPRI?** `%APPDATA%\CAPRI`. Quit CAPRI (tray → Quit) and rename that folder to
start fresh; backups are in its `backups` subfolder.

**Running from source:** `python -m capri --data-dir .\scratch` uses a throwaway profile. `--safe-mode` disables
overlay/hotkeys/update installs. `--self-test report.json` runs the automated self-test.
