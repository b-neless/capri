"""Check a Velopack output folder with CAPRI's own updater code before anything is published.

  python scripts/verify_release.py <Releases dir> <channel> <version> [--unsigned]

Proves that an installed CAPRI would accept this release: the feed parses, it offers exactly this version as a
full package, the package matches the SHA-256 and size in the feed, and (unless --unsigned, used by CI builds)
the feed signature verifies against the public key compiled into CAPRI.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from capri.services.updates.feed import (  # noqa: E402
    Version,
    channel_feed_name,
    parse_feed,
    select_update,
    verify_file,
    verify_signature,
)
from capri.services.updates.trusted_key import UPDATE_PUBLIC_KEY  # noqa: E402


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    unsigned = "--unsigned" in sys.argv
    if len(args) != 3:
        print(__doc__)
        return 2
    folder, channel, version = Path(args[0]), args[1], Version.parse(args[2])
    feed_path = folder / channel_feed_name(channel)
    feed = feed_path.read_bytes()
    if unsigned:
        print("Signature check skipped (--unsigned).")
    else:
        signature = (folder / (feed_path.name + ".sig")).read_text(encoding="ascii")
        if not verify_signature(feed, signature, UPDATE_PUBLIC_KEY):
            print("FAIL: the feed signature does not verify with CAPRI's embedded public key.")
            return 1
        print("Feed signature verifies with the embedded public key.")
    assets = parse_feed(feed)
    asset = select_update(assets, Version.parse("0.0.0"), "CAPRI", allow_prerelease=version.is_prerelease)
    if asset is None or asset.version != version:
        print(f"FAIL: the feed does not offer CAPRI {version} as a full package: {[str(a.version) for a in assets]}")
        return 1
    if not verify_file(folder / asset.file_name, asset.sha256, asset.size):
        print(f"FAIL: {asset.file_name} does not match the SHA-256/size in the feed.")
        return 1
    print(f"OK: {feed_path.name} offers {asset.file_name} ({asset.size:,} bytes), SHA-256 verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
