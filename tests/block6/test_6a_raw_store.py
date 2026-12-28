"""PR 6a-5 tests: content-addressed raw artifact store."""
from __future__ import annotations

import pathlib
import pytest

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.collectors.raw import (
    RawArtifactCorrupt,
    RawArtifactError,
    RawArtifactMissing,
    RawArtifactStore,
)


def test_raw_store_content_addressed_roundtrip(tmp_path: pathlib.Path) -> None:
    store = RawArtifactStore(tmp_path / "evidence")
    assert store.root == (tmp_path / "evidence").resolve()
    data = b'{"passed": 3}\n'
    dig = store.store_bytes(data)
    assert dig == digest_bytes(data)
    assert store.has_valid(dig) is True
    assert store.load_bytes(dig) == data
    assert store.store_bytes(data) == dig


def test_raw_store_tampered_byte_fails_verify(tmp_path: pathlib.Path) -> None:
    store = RawArtifactStore(tmp_path / "evidence")
    dig = store.store_bytes(b"original-bytes")
    path = store.artifact_path(dig)
    path.write_bytes(b"tampered-bytes")
    assert store.has_valid(dig) is False
    with pytest.raises(RawArtifactCorrupt):
        store.load_bytes(dig)
    with pytest.raises(RawArtifactCorrupt):
        store.store_bytes(b"original-bytes")


def test_raw_store_path_traversal_rejected(tmp_path: pathlib.Path) -> None:
    store = RawArtifactStore(tmp_path / "evidence")
    for bad in ("../../etc/passwd", "/etc/passwd", "sha256:" + "0" * 64, "not-a-digest"):
        with pytest.raises(ValueError):
            store.artifact_path(bad)
        assert store.has_valid(bad) is False
    other = tmp_path / "outside.bin"
    other.write_bytes(b"secret")
    sym_dig = digest_bytes(b"secret")
    (store.root / sym_dig.split(":", 1)[1]).symlink_to(other)
    with pytest.raises(RawArtifactCorrupt):
        store.load_bytes(sym_dig)


def test_raw_store_missing_digest_fails_closed(tmp_path: pathlib.Path) -> None:
    with pytest.raises(RawArtifactError):
        RawArtifactStore(123)  # type: ignore[arg-type]
    with pytest.raises(RawArtifactError):
        RawArtifactStore("   ")
    store = RawArtifactStore(tmp_path / "evidence")
    missing_dig = digest_bytes(b"never-stored")
    assert store.has_valid(missing_dig) is False
    with pytest.raises(RawArtifactMissing):
        store.load_bytes(missing_dig)
    with pytest.raises(RawArtifactError):
        store.store_bytes("not-bytes")
