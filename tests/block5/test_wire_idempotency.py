"""Unit tests for TransportIdempotencyStore and IdempotencyLookup (Block 5 wire idempotency)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from sclass.mcp.wire.idempotency import IdempotencyLookup, TransportIdempotencyStore


def test_idempotency_lookup_is_frozen() -> None:
    """IdempotencyLookup must be an immutable dataclass."""
    rec = IdempotencyLookup(
        status="MISS",
        identity_digest="sha256:" + "0" * 64,
        request_digest="req-1",
    )
    with pytest.raises(FrozenInstanceError):
        rec.status = "REPLAY"  # type: ignore[misc]


def test_compute_identity_digest_exact_canonical_vectors() -> None:
    """Identity digest binds every field deterministically with exact canonical shape."""
    d_full = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="p1",
        method="m1",
        task_ref="t1",
        session_binding_ref="s1",
        idempotency_key="k1",
    )
    assert d_full == "sha256:aa0e26404a2cfc277f8e93cdb892922b2279b426af39be89fff03e90890f1f98"

    d_none = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="p1",
        method="m1",
        task_ref=None,
        session_binding_ref=None,
        idempotency_key="k1",
    )
    assert d_none == "sha256:96d3a891d9304bef28782b861359fd08d1ad8256a74b96625007ee4e0a26b3be"
    assert d_full != d_none

    d_other_task = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="p1",
        method="m1",
        task_ref="t2",
        session_binding_ref="s1",
        idempotency_key="k1",
    )
    d_other_sess = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="p1",
        method="m1",
        task_ref="t1",
        session_binding_ref="s2",
        idempotency_key="k1",
    )
    assert len({d_full, d_other_task, d_other_sess}) == 3


def test_store_miss_record_replay_conflict_and_count(tmp_path: Path) -> None:
    """Exercise MISS, REPLAY, CONFLICT, bytes pass-through, persistence, and count()."""
    db_path = tmp_path / "wire_idempotency.sqlite"
    store = TransportIdempotencyStore(db_path)
    try:
        assert store.count() == 0

        miss = store.lookup(
            principal_ref="p1",
            method="m1",
            task_ref="t1",
            session_binding_ref="s1",
            idempotency_key="k1",
            request_digest="req-1",
        )
        assert miss.status == "MISS"
        assert miss.identity_digest == (
            "sha256:aa0e26404a2cfc277f8e93cdb892922b2279b426af39be89fff03e90890f1f98"
        )
        assert miss.request_digest == "req-1"
        assert miss.stored_response_bytes is None
        assert miss.stored_request_digest is None

        resp_bytes = store.record(
            principal_ref="p1",
            method="m1",
            task_ref="t1",
            session_binding_ref="s1",
            idempotency_key="k1",
            request_digest="req-1",
            response={"b": 1, "a": 2},
        )
        assert resp_bytes == b'{"a":2,"b":1}'
        assert store.count() == 1

        replay = store.lookup(
            principal_ref="p1",
            method="m1",
            task_ref="t1",
            session_binding_ref="s1",
            idempotency_key="k1",
            request_digest="req-1",
        )
        assert replay.status == "REPLAY"
        assert replay.stored_response_bytes == b'{"a":2,"b":1}'
        assert replay.stored_request_digest == "req-1"

        conflict = store.lookup(
            principal_ref="p1",
            method="m1",
            task_ref="t1",
            session_binding_ref="s1",
            idempotency_key="k1",
            request_digest="req-2",
        )
        assert conflict.status == "CONFLICT"
        assert conflict.stored_response_bytes is None
        assert conflict.stored_request_digest == "req-1"

        raw_bytes = store.record(
            principal_ref="p1",
            method="m1",
            task_ref="t2",
            session_binding_ref="s1",
            idempotency_key="k2",
            request_digest="req-raw",
            response=b"raw-bytes",
        )
        assert raw_bytes == b"raw-bytes"
        assert store.count() == 2

        # task_ref=None must normalize to "" without sqlite NOT NULL failure on record
        none_bytes = store.record(
            principal_ref="p1",
            method="m1",
            task_ref=None,
            session_binding_ref="s1",
            idempotency_key="k-none",
            request_digest="req-none",
            response={"ok": True},
        )
        assert none_bytes == b'{"ok":true}'
        assert store.lookup(
            principal_ref="p1",
            method="m1",
            task_ref=None,
            session_binding_ref="s1",
            idempotency_key="k-none",
            request_digest="req-none",
        ).status == "REPLAY"
    finally:
        store.close()
