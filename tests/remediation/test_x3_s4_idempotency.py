"""X3 Session S4 kill-tests for src/sclass/mcp/wire/idempotency.py."""
from __future__ import annotations

import hashlib
import pathlib
import sqlite3
from dataclasses import FrozenInstanceError

import pytest

from sclass.config.canonical import canonical_json_bytes
from sclass.mcp.wire.idempotency import IdempotencyLookup, TransportIdempotencyStore


def test_idempotency_lookup_is_frozen_and_stores_defaults() -> None:
    lk = IdempotencyLookup(status="MISS", identity_digest="sha256:a", request_digest="sha256:b")
    assert lk.status == "MISS"
    assert lk.identity_digest == "sha256:a"
    assert lk.request_digest == "sha256:b"
    assert lk.stored_response_bytes is None
    assert lk.stored_request_digest is None
    with pytest.raises(FrozenInstanceError):
        lk.status = "REPLAY"  # type: ignore[misc]


def test_identity_digest_exact_canonical_schema_and_task_ref_coalescing() -> None:
    expected_payload = canonical_json_bytes(
        {
            "idempotency_key": "k-1",
            "method": "status",
            "principal_ref": "human:alice",
            "session_binding_ref": "sb-1",
            "task_ref": "TASK-1",
        }
    )
    expected = f"sha256:{hashlib.sha256(expected_payload).hexdigest()}"
    got = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:alice",
        method="status",
        task_ref="TASK-1",
        session_binding_ref="sb-1",
        idempotency_key="k-1",
    )
    assert got == expected

    # task_ref=None and task_ref="" must produce identical identity digest
    dig_none = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:alice",
        method="status",
        task_ref=None,
        session_binding_ref="sb-1",
        idempotency_key="k-1",
    )
    dig_empty = TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:alice",
        method="status",
        task_ref="",
        session_binding_ref="sb-1",
        idempotency_key="k-1",
    )
    expected_empty = f"sha256:{hashlib.sha256(canonical_json_bytes({'idempotency_key': 'k-1', 'method': 'status', 'principal_ref': 'human:alice', 'session_binding_ref': 'sb-1', 'task_ref': ''})).hexdigest()}"
    assert dig_none == expected_empty
    assert dig_empty == expected_empty
    assert dig_none != got

    # Varying each individual identity field changes the digest
    assert dig_empty != TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:bob", method="status", task_ref="", session_binding_ref="sb-1", idempotency_key="k-1"
    )
    assert dig_empty != TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:alice", method="next_step", task_ref="", session_binding_ref="sb-1", idempotency_key="k-1"
    )
    assert dig_empty != TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:alice", method="status", task_ref="", session_binding_ref="sb-2", idempotency_key="k-1"
    )
    assert dig_empty != TransportIdempotencyStore.compute_identity_digest(
        principal_ref="human:alice", method="status", task_ref="", session_binding_ref="sb-1", idempotency_key="k-2"
    )


def test_store_schema_count_miss_replay_conflict_and_record_bytes_or_obj(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "idem.sqlite"
    store = TransportIdempotencyStore(db_path)
    try:
        assert store.SCHEMA_SQL.strip().startswith("CREATE TABLE IF NOT EXISTS mcp_transport_idempotency")
        assert store.count() == 0

        miss = store.lookup(
            principal_ref="human:alice",
            method="artifact_submit",
            task_ref=None,
            session_binding_ref="sb-1",
            idempotency_key="k-bytes",
            request_digest="sha256:" + "a" * 64,
        )
        assert miss.status == "MISS"
        assert miss.stored_response_bytes is None
        assert miss.stored_request_digest is None

        # Record raw bytes with task_ref=None (verifies task_ref or "" on INSERT)
        raw_resp = b'{"ok":true}'
        stored_b = store.record(
            principal_ref="human:alice",
            method="artifact_submit",
            task_ref=None,
            session_binding_ref="sb-1",
            idempotency_key="k-bytes",
            request_digest="sha256:" + "a" * 64,
            response=raw_resp,
        )
        assert stored_b == raw_resp
        assert store.count() == 1

        # Verify SQLite column stored empty string (not NULL) for task_ref
        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute(
                "SELECT task_ref, request_digest, response_bytes FROM mcp_transport_idempotency"
            ).fetchone()
            assert row == ("", "sha256:" + "a" * 64, raw_resp)
        finally:
            conn.close()

        replay = store.lookup(
            principal_ref="human:alice",
            method="artifact_submit",
            task_ref="",
            session_binding_ref="sb-1",
            idempotency_key="k-bytes",
            request_digest="sha256:" + "a" * 64,
        )
        assert replay.status == "REPLAY"
        assert replay.stored_response_bytes == raw_resp
        assert replay.stored_request_digest == "sha256:" + "a" * 64

        conflict = store.lookup(
            principal_ref="human:alice",
            method="artifact_submit",
            task_ref=None,
            session_binding_ref="sb-1",
            idempotency_key="k-bytes",
            request_digest="sha256:" + "b" * 64,
        )
        assert conflict.status == "CONFLICT"
        assert conflict.stored_response_bytes is None
        assert conflict.stored_request_digest == "sha256:" + "a" * 64

        # Record dict object (canonicalized via canonical_json_bytes)
        stored_dict = store.record(
            principal_ref="human:alice",
            method="status",
            task_ref="TASK-9",
            session_binding_ref="sb-1",
            idempotency_key="k-dict",
            request_digest="sha256:" + "c" * 64,
            response={"b": 2, "a": 1},
        )
        assert stored_dict == b'{"a":1,"b":2}'
        assert store.count() == 2

        replay_dict = store.lookup(
            principal_ref="human:alice",
            method="status",
            task_ref="TASK-9",
            session_binding_ref="sb-1",
            idempotency_key="k-dict",
            request_digest="sha256:" + "c" * 64,
        )
        assert replay_dict.status == "REPLAY"
        assert replay_dict.stored_response_bytes == b'{"a":1,"b":2}'
    finally:
        store.close()
