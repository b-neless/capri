"""Release-feed parsing and verification (pure Python, no network).

Trust model (docs/SECURITY.md, "Updates"):
* The release workflow signs the Velopack feed file (``releases.<channel>.json``)
  with an Ed25519 private key held only in GitHub Actions secrets.
* CAPRI embeds the matching public key and refuses any feed whose signature
  does not verify.
* The package is then checked against the SHA-256 and size in the *signed*
  feed before Velopack is allowed to apply it.
* Versions must be strictly newer than the running version (no downgrades).
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from functools import total_ordering
from pathlib import Path
from typing import Any


class FeedError(Exception):
    pass


_SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str) -> Version:
        match = _SEMVER.match(text.strip())
        if not match:
            raise FeedError(f"'{text}' is not a valid version")
        pre = tuple(match.group(4).split(".")) if match.group(4) else ()
        return cls(int(match.group(1)), int(match.group(2)), int(match.group(3)), pre)

    @property
    def is_prerelease(self) -> bool:
        return bool(self.prerelease)

    def _key(self) -> tuple[Any, ...]:
        # Release > any pre-release of the same version; numeric identifiers compare numerically.
        pre: tuple[Any, ...] = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in self.prerelease)
        return (self.major, self.minor, self.patch, 0 if self.prerelease else 1, pre)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() < other._key()

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{'.'.join(self.prerelease)}" if self.prerelease else base


@dataclass(frozen=True)
class FeedAsset:
    package_id: str
    version: Version
    type: str
    file_name: str
    sha256: str
    size: int
    notes_markdown: str
    raw: dict[str, Any]


def channel_feed_name(channel: str) -> str:
    return f"releases.{channel}.json"


def parse_feed(data: bytes) -> list[FeedAsset]:
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FeedError("The update feed is not valid JSON.") from exc
    assets = []
    for raw in document.get("Assets", []):
        try:
            name = str(raw["FileName"])
            if "/" in name or "\\" in name or name.startswith("."):
                raise FeedError(f"Unsafe file name in feed: {name}")
            assets.append(FeedAsset(
                package_id=str(raw.get("PackageId", "")),
                version=Version.parse(str(raw["Version"])),
                type=str(raw.get("Type", "")),
                file_name=name,
                sha256=str(raw.get("SHA256", "")).lower(),
                size=int(raw.get("Size", 0)),
                notes_markdown=str(raw.get("NotesMarkdown") or ""),
                raw=dict(raw),
            ))
        except (KeyError, ValueError, TypeError) as exc:
            raise FeedError("The update feed has a malformed entry.") from exc
    return assets


def select_update(assets: list[FeedAsset], current: Version, package_id: str,
                  allow_prerelease: bool) -> FeedAsset | None:
    """Newest full package strictly newer than ``current`` (never a downgrade)."""
    candidates = [
        a for a in assets
        if a.type.lower() == "full" and a.package_id == package_id and a.version > current
        and (allow_prerelease or not a.version.is_prerelease) and re.fullmatch(r"[0-9a-f]{64}", a.sha256)
    ]
    return max(candidates, key=lambda a: a.version, default=None)


def verify_signature(feed_bytes: bytes, signature_b64: str, public_key_b64: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64.strip(), validate=True))
        key.verify(base64.b64decode(signature_b64.strip(), validate=True), feed_bytes)
    except (InvalidSignature, ValueError):
        return False
    return True


def verify_file(path: Path, sha256: str, size: int) -> bool:
    if not path.is_file() or (size and path.stat().st_size != size):
        return False
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest() == sha256.lower()


def single_asset_feed(asset: FeedAsset) -> bytes:
    """A feed listing only the verified package, for Velopack's local-directory source."""
    return json.dumps({"Assets": [asset.raw]}, indent=2).encode("utf-8")
