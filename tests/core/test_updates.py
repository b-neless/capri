import base64
import hashlib
import json
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from capri.services.updates.feed import (
    FeedError,
    Version,
    parse_feed,
    select_update,
    verify_file,
    verify_signature,
)
from capri.services.updates.service import UpdateService, UpdateState


@pytest.mark.parametrize(
    ("low", "high"),
    [("0.1.0", "0.1.1"), ("0.9.9", "0.10.0"), ("1.0.0-beta.2", "1.0.0-beta.10"), ("1.0.0-beta.9", "1.0.0"),
     ("1.0.0-alpha", "1.0.0-beta")],
)
def test_version_ordering(low, high):
    assert Version.parse(low) < Version.parse(high)


def keypair():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return private, base64.b64encode(public).decode()


def feed_bytes(*assets):
    return json.dumps({"Assets": list(assets)}).encode()


def asset(version, data=b"pkg", kind="Full", name=None):
    return {"PackageId": "CAPRI", "Version": version, "Type": kind, "FileName": name or f"CAPRI-{version}-full.nupkg",
            "SHA256": hashlib.sha256(data).hexdigest(), "Size": len(data), "NotesMarkdown": "notes"}


def test_signature_verification():
    private, public = keypair()
    data = feed_bytes(asset("0.2.0"))
    signature = base64.b64encode(private.sign(data)).decode()
    assert verify_signature(data, signature, public)
    assert not verify_signature(data + b" ", signature, public)
    _, other_public = keypair()
    assert not verify_signature(data, signature, other_public)
    assert not verify_signature(data, "not base64!", public)


def test_selection_never_downgrades_and_respects_channel():
    assets = parse_feed(feed_bytes(asset("0.0.9"), asset("0.2.0"), asset("0.3.0-beta.1"),
                                   asset("0.4.0", kind="Delta")))
    current = Version.parse("0.1.0")
    assert str(select_update(assets, current, "CAPRI", allow_prerelease=False).version) == "0.2.0"
    assert str(select_update(assets, current, "CAPRI", allow_prerelease=True).version) == "0.3.0-beta.1"
    assert select_update(assets, Version.parse("0.2.0"), "CAPRI", allow_prerelease=False) is None


def test_feed_rejects_path_traversal():
    with pytest.raises(FeedError):
        parse_feed(feed_bytes(asset("0.2.0", name="..\\..\\evil.exe")))


def test_verify_file(tmp_path):
    path = tmp_path / "p.nupkg"
    path.write_bytes(b"pkg")
    assert verify_file(path, hashlib.sha256(b"pkg").hexdigest(), 3)
    assert not verify_file(path, hashlib.sha256(b"other").hexdigest(), 3)


class FakeDownloader:
    def __init__(self, files):
        self.files = files
        self.downloaded = []

    def get_bytes(self, url, timeout=30):
        name = url.rsplit("/", 1)[-1]
        if name not in self.files:
            raise FileNotFoundError(url)
        return self.files[name]

    def get_json(self, url, timeout=30):
        return json.loads(self.files["api"])

    def download(self, url, target, progress=None):
        self.downloaded.append(url)
        target.write_bytes(self.files[url.rsplit("/", 1)[-1]])
        if progress:
            progress(100)


class FakeManager:
    def __init__(self, source):
        self.source = source
        self.applied = None

    def check_for_updates(self):
        return {"source": self.source}

    def download_updates(self, info):
        pass

    def wait_exit_then_apply_updates(self, info, silent, restart, args):
        self.applied = ("on_exit", info)


class FakeVelopack:
    def __init__(self):
        self.managers = []

    def UpdateManager(self, source):  # noqa: N802 - mirrors the real API
        manager = FakeManager(source)
        self.managers.append(manager)
        return manager


def make_service(tmp_path, monkeypatch, files, public):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    velopack = FakeVelopack()
    service = UpdateService(current_version="0.1.0", repo="b-neless/capri", staging_dir=tmp_path / "stage",
                            public_key=public, channel=lambda: "stable", downloader=FakeDownloader(files),
                            velopack_module=velopack)
    return service, velopack


def test_full_update_flow_stages_only_verified_package(tmp_path, monkeypatch):
    private, public = keypair()
    feed = feed_bytes(asset("0.2.0", data=b"new build"))
    files = {"releases.win.json": feed, "releases.win.json.sig": base64.b64encode(private.sign(feed)),
             "CAPRI-0.2.0-full.nupkg": b"new build"}
    service, velopack = make_service(tmp_path, monkeypatch, files, public)
    assert service.check().available.version == Version.parse("0.2.0")
    status = service.download()
    assert status.state is UpdateState.READY
    staged = tmp_path / "stage" / "0.2.0"
    assert velopack.managers[0].source == str(staged)
    assert json.loads((staged / "releases.win.json").read_text())["Assets"][0]["Version"] == "0.2.0"
    assert service.apply_on_exit()
    assert velopack.managers[0].applied[0] == "on_exit"


def test_tampered_feed_is_rejected(tmp_path, monkeypatch):
    private, public = keypair()
    feed = feed_bytes(asset("0.2.0", data=b"good"))
    tampered = feed_bytes(asset("0.2.0", data=b"evil"))
    files = {"releases.win.json": tampered, "releases.win.json.sig": base64.b64encode(private.sign(feed)),
             "CAPRI-0.2.0-full.nupkg": b"evil"}
    service, velopack = make_service(tmp_path, monkeypatch, files, public)
    status = service.download()
    assert status.state is UpdateState.ERROR and "signature" in status.message
    assert velopack.managers == []


def test_corrupt_package_is_discarded(tmp_path, monkeypatch):
    private, public = keypair()
    feed = feed_bytes(asset("0.2.0", data=b"expected"))
    files = {"releases.win.json": feed, "releases.win.json.sig": base64.b64encode(private.sign(feed)),
             "CAPRI-0.2.0-full.nupkg": b"corrupted"}
    service, velopack = make_service(tmp_path, monkeypatch, files, public)
    status = service.download()
    assert status.state is UpdateState.ERROR and "integrity" in status.message
    assert not (tmp_path / "stage" / "0.2.0" / "CAPRI-0.2.0-full.nupkg").exists()
    assert velopack.managers == []


def test_unsigned_builds_disable_updates(tmp_path, monkeypatch):
    service, _ = make_service(tmp_path, monkeypatch, {}, public="")
    assert service.check().state is UpdateState.UNSUPPORTED
