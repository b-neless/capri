# Security

CAPRI can act on your computer, so security is enforced in application code — never only in a prompt.

## Model
- **The model proposes, code decides.** Every action is a declared tool executed by `ToolExecutor`, which
  validates arguments against a strict schema, asks `PermissionEngine`, and records an audit entry.
- **Risk levels.** Read-only and low-risk local actions (counters, notes, overlay) run directly. Actions affecting
  other applications need approval unless directly requested or in supervised/workflow modes. Destructive,
  external, costly or irreversible actions **always** need approval. Critical actions (elevation, credential
  exposure) are not permitted. There is no mode that disables these checks.
- **Action-bound approvals.** An approval covers one exact tool + arguments + task (SHA-256 fingerprint), can be
  used once and expires after five minutes. A generic "yes" cannot authorise something else.
- **Prompt-injection resistance.** Web pages, documents, screen text and other outside content are wrapped as
  untrusted data and *taint* the task. A tainted task can't perform consequential or data-sending actions without
  approval. Content can never change settings, permissions or approvals. Tests:
  `tests/core/test_agent.py::test_prompt_injection_cannot_trigger_actions`.
- **Budgets.** Agent tasks are bounded by steps, time, tool calls and tokens; every task can be cancelled;
  `Ctrl+Alt+Shift+X` (emergency stop) cancels all tasks and pending approvals.
- **Credentials.** API keys live in Windows Credential Manager. They are never written to settings, the database,
  logs or model context. Memory refuses to store passwords, PINs, keys, tokens or card numbers; logs and the audit
  log redact them.
- **Privacy.** Data stays local. No telemetry. Network use is limited to update checks and the model provider you
  configure; "Local only" mode excludes cloud providers.

## Updates
- The release feed is signed with Ed25519 in CI; the private key exists only as a GitHub secret.
- CAPRI verifies the signature with an embedded public key, rejects downgrades, verifies the package SHA-256 and
  size, and only then lets Velopack install it — on exit or when you click "Restart to update".
- Builds without an embedded key have automatic updates disabled. The release workflow refuses to publish unsigned.
- The AI has no tool that can touch the updater, security policy, permissions or CAPRI's own executable.
- Releases include `SHA256SUMS.txt` and GitHub build-provenance attestations. Authenticode signing is supported
  when a certificate is configured.

## Reporting a vulnerability
Please open a private security advisory on GitHub (Security → Advisories → Report a vulnerability) rather than a
public issue.
