"""Release tooling: embedded key, release verifier and notes extraction."""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from capri import __version__
from capri.services.updates.trusted_key import UPDATE_PUBLIC_KEY

ROOT = Path(__file__).resolve().parents[2]


def test_embedded_update_key_is_a_valid_ed25519_public_key():
    raw = base64.b64decode(UPDATE_PUBLIC_KEY, validate=True)
    assert len(raw) == 32
    Ed25519PublicKey.from_public_bytes(raw)


def _release_folder(tmp_path: Path, version: str, payload: bytes = b"package") -> Path:
    folder = tmp_path / "Releases"
    folder.mkdir()
    name = f"CAPRI-{version}-full.nupkg"
    (folder / name).write_bytes(payload)
    feed = {"Assets": [{"PackageId": "CAPRI", "Version": version, "Type": "Full", "FileName": name,
                        "SHA1": hashlib.sha1(payload).hexdigest(),  # noqa: S324 - mirrors Velopack's feed
                        "SHA256": hashlib.sha256(payload).hexdigest(), "Size": len(payload),
                        "NotesMarkdown": "", "NotesHtml": ""}]}
    (folder / "releases.win.json").write_text(json.dumps(feed))
    return folder


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_release.py"), *args],
                          capture_output=True, text=True, check=False)


def test_verify_release_accepts_matching_unsigned_feed(tmp_path):
    folder = _release_folder(tmp_path, "0.1.0")
    result = _run(str(folder), "win", "0.1.0", "--unsigned")
    assert result.returncode == 0, result.stdout


def test_verify_release_rejects_wrong_package(tmp_path):
    folder = _release_folder(tmp_path, "0.1.0")
    (folder / "CAPRI-0.1.0-full.nupkg").write_bytes(b"tampered")
    assert _run(str(folder), "win", "0.1.0", "--unsigned").returncode == 1


def test_verify_release_rejects_signature_from_another_key(tmp_path):
    folder = _release_folder(tmp_path, "0.1.0")
    other = Ed25519PrivateKey.generate()
    signature = base64.b64encode(other.sign((folder / "releases.win.json").read_bytes())).decode()
    (folder / "releases.win.json.sig").write_text(signature)
    result = _run(str(folder), "win", "0.1.0")
    assert result.returncode == 1 and "signature" in result.stdout


def test_release_notes_for_current_version(tmp_path):
    target = tmp_path / "notes.md"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "release_notes.py"), __version__, str(target)],
                   check=True)
    text = target.read_text(encoding="utf-8")
    assert "### Added" in text and text.strip() != f"CAPRI {__version__}"
