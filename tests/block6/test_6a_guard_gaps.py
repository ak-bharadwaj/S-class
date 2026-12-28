"""PR 6a-6 tests: prove central zero-digest guard closes str subclass, mapping key, and bytes gaps."""
from __future__ import annotations

from sclass.product.registry import find_zero_digest_evidence_path

ZERO = "sha256:" + "0" * 64


class _StrSub(str):
    pass


def test_zero_digest_guard_str_subclass_rejected() -> None:
    hit = find_zero_digest_evidence_path({"artifact_digest": _StrSub(ZERO)})
    assert hit is not None


def test_zero_digest_guard_mapping_key_rejected() -> None:
    hit = find_zero_digest_evidence_path({ZERO: "value"})
    assert hit is not None


def test_zero_digest_guard_bytes_rejected() -> None:
    hit = find_zero_digest_evidence_path({"artifact_digest": bytes(32)})
    assert hit is not None
    hit_ascii = find_zero_digest_evidence_path({"artifact_digest": ZERO.encode("ascii")})
    assert hit_ascii is not None
