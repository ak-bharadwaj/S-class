"""Centralized non-authoritative SQLite helpers for S-Class (TD-28 / C9).

All sqlite3 imports and SQL statements outside the frozen kernel live inside
`src/sclass/reference_impl/` so higher layers cannot scatter ad-hoc SQLite access.
"""
from __future__ import annotations

import pathlib
import sqlite3
from typing import Any, Optional, Tuple

SQLiteError = sqlite3.Error

_IDEMPOTENCY_SCHEMA_SQL = """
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


def open_in_memory_sqlite() -> sqlite3.Connection:
    """Open an isolated in-memory SQLite connection."""
    return sqlite3.connect(":memory:")


def inspect_sqlite_pragmas(db_path: str | pathlib.Path) -> Tuple[str, Any]:
    """Read journal_mode and foreign_keys PRAGMA state for diagnostics."""
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode;")
        journal_mode = str(cur.fetchone()[0]).lower()
        cur.execute("PRAGMA foreign_keys;")
        fk = cur.fetchone()[0]
        return journal_mode, fk
    finally:
        conn.close()


class SQLiteTransportIdempotencyLedger:
    """Non-authoritative SQLite backend for MCP v1 transport idempotency."""

    def __init__(self, transport_db_path: str | pathlib.Path) -> None:
        self.db_path = str(transport_db_path)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(_IDEMPOTENCY_SCHEMA_SQL)
        self._conn.commit()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def lookup_row(self, identity_digest: str) -> Optional[Tuple[str, bytes]]:
        """Return (request_digest, response_bytes) for identity_digest if present."""
        row = self._conn.execute(
            "SELECT request_digest, response_bytes FROM mcp_transport_idempotency WHERE identity_digest = ?",
            (identity_digest,),
        ).fetchone()
        if row is None:
            return None
        return str(row[0]), bytes(row[1])

    def insert_row(
        self,
        *,
        identity_digest: str,
        principal_ref: str,
        method: str,
        task_ref: str,
        session_binding_ref: str,
        idempotency_key: str,
        request_digest: str,
        response_bytes: bytes,
    ) -> None:
        """Persist one canonical response row and commit."""
        self._conn.execute(
            """
            INSERT INTO mcp_transport_idempotency (
                identity_digest, principal_ref, method, task_ref,
                session_binding_ref, idempotency_key, request_digest, response_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identity_digest,
                principal_ref,
                method,
                task_ref,
                session_binding_ref,
                idempotency_key,
                request_digest,
                response_bytes,
            ),
        )
        self._conn.commit()

    def count_rows(self) -> int:
        """Return number of stored idempotency rows."""
        row = self._conn.execute("SELECT COUNT(*) FROM mcp_transport_idempotency").fetchone()
        return int(row[0]) if row else 0
