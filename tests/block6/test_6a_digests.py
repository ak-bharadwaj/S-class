"""PR 6a-4 tests: sole canonical SHA-256 digest helper and TD-30 emitted-digest scan."""
from __future__ import annotations

import hashlib
import pytest

from sclass.lifecycle.collectors.digests import (
    CanonicalDigestError,
    digest_bytes,
    digest_canonical_json,
    digest_text_lf,
    is_canonical_digest,
    require_canonical_digest,
    scan_emitted_digests,
)

ZERO = "sha256:" + "0" * 64


class _StrSub(str):
    pass


class _BytesSub(bytes):
    pass


def test_digest_helper_canonical_sha256_64hex() -> None:
    d_b = digest_bytes(b"hello")
    assert d_b == "sha256:" + hashlib.sha256(b"hello").hexdigest()
    assert is_canonical_digest(d_b) is True
    assert require_canonical_digest(d_b) == d_b

    assert digest_text_lf("a\r\nb") == digest_text_lf("a\nb")
    assert digest_canonical_json({"b": 1, "a": 2}) == digest_canonical_json({"a": 2, "b": 1})
    assert is_canonical_digest(ZERO) is False


def test_digest_helper_rejects_wrong_types_and_subclasses() -> None:
    valid = digest_bytes(b"abc")
    for bad in (
        None,
        123,
        True,
        b"abc",
        _StrSub(valid),
        _StrSub(ZERO),
        ZERO,
        "sha256:" + "a" * 63,
        "sha256:" + "A" * 64,
        "DIGEST-FIT-001",
        "sha256:bind",
        "",
    ):
        assert is_canonical_digest(bad) is False
        with pytest.raises(CanonicalDigestError):
            require_canonical_digest(bad, field="test_field")

    for bad_bytes in (None, "str", bytearray(b"x"), _BytesSub(b"x")):
        with pytest.raises(CanonicalDigestError):
            digest_bytes(bad_bytes)

    for bad_text in (None, b"str", 42, _StrSub("abc")):
        with pytest.raises(CanonicalDigestError):
            digest_text_lf(bad_text)

    with pytest.raises(ValueError):
        digest_canonical_json({"x": float("nan")})


def test_td30_emitted_digests_scan() -> None:
    good_dig = digest_bytes(b"real-payload")
    good_record = {
        "must_id": "PD-CH2-026",
        "source_digest": good_dig,
        "nested": {"event_head_hash": good_dig, "optional_digest": None},
        "digest_list": [good_dig],
        "items": [{"artifact_digest": good_dig}],
    }
    assert scan_emitted_digests(good_record) == []

    bad_record = {
        "must_id": "PD-CH2-040",
        "source_digest": "DIGEST-FIT-001",
        "nested": {"event_head_hash": ZERO},
        "digest_list": ["sha256:bind", good_dig],
        "items": [{"artifact_digest": _StrSub(good_dig)}],
    }
    bad = scan_emitted_digests(bad_record)
    assert len(bad) == 4
    assert any("source_digest" in b for b in bad)
    assert any("event_head_hash" in b for b in bad)
    assert any("digest_list[0]" in b for b in bad)
    assert any("artifact_digest" in b for b in bad)
    assert scan_emitted_digests({123: "ignored"}) == []
