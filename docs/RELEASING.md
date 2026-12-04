# Releasing CAPRI

Releases are built and published only by `.github/workflows/release.yml`, triggered by pushing a version tag.
Nothing is published from a developer machine, and unfinished builds never reach the stable channel.

## One-time setup (repository owner)

1. **Update-signing key (required — configured 2026-12-04).** Run `python scripts/update_signing.py generate` on a
   trusted machine (only needed again to rotate the key).
   - Add the *private* key as the repository secret **`CAPRI_UPDATE_SIGNING_KEY`**
     (Settings → Secrets and variables → Actions).
   - Paste the *public* key into `src/capri/services/updates/trusted_key.py` and commit it.
   - Keep an offline copy of the private key. Losing it means installed copies can't verify future updates
     (they'd need a manual reinstall).
2. **Release environment (recommended).** Settings → Environments → `release` → add yourself as a required
   reviewer so every release waits for your approval.
3. **Code signing (recommended).** Without an Authenticode certificate Windows SmartScreen warns on first run.
   Add `WINDOWS_CERT_PFX_BASE64` (base64 of the .pfx) and `WINDOWS_CERT_PASSWORD` secrets; the workflow passes
   them to `vpk pack --signParams`. Azure Trusted Signing is also supported by Velopack (`--azureTrustedSignFile`)
   if preferred.
4. **Lockfile.** `requirements/windows.lock.txt` is committed. When dependencies in `pyproject.toml` change,
   delete it and push: CI regenerates it (artifact `windows-lockfile`, also printed in the job log) — commit the
   new file. Releases refuse to build without it.

## Cutting a release

1. Update `__version__` in `src/capri/__init__.py` and add a `## [X.Y.Z]` section to `CHANGELOG.md`.
2. Merge to `main` with CI green.
3. Either tag and push (`git tag vX.Y.Z && git push origin vX.Y.Z`), or push a branch named `release/vX.Y.Z`
   pointing at a commit that is already on `main` (`git push origin main:release/vX.Y.Z`). In the branch form the
   workflow refuses commits not merged into `main` and creates the tag itself only after all checks pass. Use
   `vX.Y.Z-beta.N` for the beta channel.
4. The workflow: verifies the tag matches the code, verifies the signing key matches the embedded public key,
   installs locked dependencies, runs all tests, builds with PyInstaller, runs the packaged self-test, fetches the
   previous release for deltas, packs with Velopack, signs the feed, writes `SHA256SUMS.txt`, attests build
   provenance, uploads to a draft release, adds `CAPRI.exe` + signature + checksums, then publishes.

## Channels

| Tag | Velopack channel | Feed file | Who gets it |
| --- | --- | --- | --- |
| `v1.2.3` | `win` | `releases.win.json` | Everyone (stable) |
| `v1.2.3-beta.1` | `win-beta` | `releases.win-beta.json` | Users who chose Beta in Settings → Updates |

The user-facing download is always `CAPRI.exe` on the latest stable release
(`https://github.com/b-neless/capri/releases/latest/download/CAPRI.exe`).

## What still needs validation

The first tagged release must be checked manually on a clean Windows PC (install, shortcuts, update to a second
version with data preserved, uninstall). Track results in `docs/FEATURES.md`.
