"""Non-authoritative SQLite transport idempotency ledger (PD-CH7-009).

Stored in a dedicated sidecar SQLite file (<db_path>.mcp_transport.sqlite) outside
canonical SQLiteEventStore. Dropping this file cannot change any canonical state or gate verdict.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import threading
from dataclasses import dataclass
from typing import Any, Optional

from sclass.mcp.wire.schemas import canonical_json_bytes

__all__ = ["IdempotencyLookup", "TransportIdempotencyStore"]


@dataclass(frozen=True)
class IdempotencyLookup:
    """Outcome of querying transport idempotency ledger for an incoming request."""

    status: str  # "MISS" | "REPLAY" | "CONFLICT"
    identity_digest: str
    request_digest: str
    stored_response_bytes: Optional[bytes] = None
    stored_request_digest: Optional[str] = None


class TransportIdempotencyStore:
    """Dedicated non-authoritative SQLite cache for idempotent MCP v1 protocol retries."""

    SCHEMA_SQL = """
    CREATE TABLE IF NOT EXISTS mcp_transport_idempotency (
        identity_digest TEXT PRIMARY KEY,
        principal_ref TEXT NOT NULL,
        method TEXT NOT NULL,
        task_ref TEXT NOT NULL,
        session_binding_ref TEXT NOT NULL,
        idempotency_key TEXT NOT NULL,
        request_digest TEXT NOT NULL,
        response_bytes BLOB NOT NULL
    );
    """

    def __init__(self, transport_db_path: str | pathlib.Path) -> None:
        self.db_path = str(transport_db_path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        with self._lock:
            self._conn.execute(self.SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def compute_identity_digest(
        *,
        principal_ref: str,
        method: str,
        task_ref: Optional[str],
        session_binding_ref: str,
        idempotency_key: str,
    ) -> str:
        """Compute canonical identity digest over (principal_ref, method, task_ref, session_binding_ref, idempotency_key)."""
        payload = canonical_json_bytes(
            {
                "idempotency_key": idempotency_key,
                "method": method,
                "principal_ref": principal_ref,
                "session_binding_ref": session_binding_ref,
                "task_ref": task_ref or "",
            }
        )
        return f"sha256:{hashlib.sha256(payload).hexdigest()}"

    def lookup(
        self,
        *,
        principal_ref: str,
        method: str,
        task_ref: Optional[str],
        session_binding_ref: str,
        idempotency_key: str,
        request_digest: str,
    ) -> IdempotencyLookup:
        """Look up existing response bytes or detect VERSION_CONFLICT on digest mismatch."""
        identity_dig = self.compute_identity_digest(
            principal_ref=principal_ref,
            method=method,
            task_ref=task_ref,
            session_binding_ref=session_binding_ref,
            idempotency_key=idempotency_key,
        )
        with self._lock:
            row = self._conn.execute(
                "SELECT request_digest, response_bytes FROM mcp_transport_idempotency WHERE identity_digest = ?",
                (identity_dig,),
            ).fetchone()
        if row is None:
            return IdempotencyLookup(
                status="MISS",
                identity_digest=identity_dig,
                request_digest=request_digest,
            )
        stored_req_dig, stored_resp_bytes = str(row[0]), bytes(row[1])
        if stored_req_dig != request_digest:
            return IdempotencyLookup(
                status="CONFLICT",
                identity_digest=identity_dig,
                request_digest=request_digest,
                stored_request_digest=stored_req_dig,
            )
        return IdempotencyLookup(
            status="REPLAY",
            identity_digest=identity_dig,
            request_digest=request_digest,
            stored_response_bytes=stored_resp_bytes,
            stored_request_digest=stored_req_dig,
        )

    def record(
        self,
        *,
        principal_ref: str,
        method: str,
        task_ref: Optional[str],
        session_binding_ref: str,
        idempotency_key: str,
        request_digest: str,
        response: Any,
    ) -> bytes:
        """Persist exact canonical response UTF-8 bytes under identity_digest."""
        identity_dig = self.compute_identity_digest(
            principal_ref=principal_ref,
            method=method,
            task_ref=task_ref,
            session_binding_ref=session_binding_ref,
            idempotency_key=idempotency_key,
        )
        resp_bytes = response if isinstance(response, bytes) else canonical_json_bytes(response)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO mcp_transport_idempotency (
                    identity_digest, principal_ref, method, task_ref,
                    session_binding_ref, idempotency_key, request_digest, response_bytes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    identity_dig,
                    principal_ref,
                    method,
                    task_ref or "",
                    session_binding_ref,
                    idempotency_key,
                    request_digest,
                    resp_bytes,
                ),
            )
            self._conn.commit()
        return resp_bytes

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM mcp_transport_idempotency").fetchone()
        return int(row[0]) if row else 0
