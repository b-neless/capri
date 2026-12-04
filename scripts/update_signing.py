"""Update-feed signing (Ed25519).

  python scripts/update_signing.py generate
      Prints a new key pair. Put the PRIVATE key in the GitHub secret CAPRI_UPDATE_SIGNING_KEY and the
      PUBLIC key in src/capri/services/updates/trusted_key.py (commit it). Never commit the private key.

  python scripts/update_signing.py check
      Verifies that $CAPRI_UPDATE_SIGNING_KEY matches the public key embedded in CAPRI. The release
      workflow runs this first so a mismatched key can never ship a release that clients would reject.

  python scripts/update_signing.py sign <feed.json>
      Writes <feed.json>.sig (base64 Ed25519 signature) using $CAPRI_UPDATE_SIGNING_KEY.
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _private_from_env() -> Ed25519PrivateKey:
    raw = os.environ.get("CAPRI_UPDATE_SIGNING_KEY", "").strip()
    if not raw:
        sys.exit("CAPRI_UPDATE_SIGNING_KEY is not set — refusing to publish an unsigned update.")
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(raw))


def _public_b64(key: Ed25519PrivateKey) -> str:
    return base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


def generate() -> None:
    key = Ed25519PrivateKey.generate()
    private = base64.b64encode(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode()
    print("PRIVATE (GitHub secret CAPRI_UPDATE_SIGNING_KEY - keep secret):")
    print(private)
    print("\nPUBLIC (paste into src/capri/services/updates/trusted_key.py):")
    print(_public_b64(key))


def check() -> None:
    from capri.services.updates.trusted_key import UPDATE_PUBLIC_KEY

    if not UPDATE_PUBLIC_KEY.strip():
        sys.exit("No public key is embedded in trusted_key.py — installed copies could not verify updates.")
    if _public_b64(_private_from_env()) != UPDATE_PUBLIC_KEY.strip():
        sys.exit("The signing key does not match the public key embedded in CAPRI.")
    print("Signing key matches the embedded public key.")


def sign(feed: Path) -> None:
    key = _private_from_env()
    signature = base64.b64encode(key.sign(feed.read_bytes())).decode()
    target = feed.with_name(feed.name + ".sig")
    target.write_text(signature, encoding="ascii")
    print(f"Signed {feed.name} -> {target.name}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "generate":
        generate()
    elif command == "check":
        check()
    elif command == "sign" and len(sys.argv) == 3:
        sign(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
