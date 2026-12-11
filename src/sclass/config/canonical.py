"""Single Authoritative Product/Runtime Constants & Canonical Serialization Primitives (W6 / F-10).

Layer 2 (`sclass.config`) — depends strictly on Python stdlib + frozen semantics/runtime
when needed, never on higher packages (`workspace`, `workers`, `verification`, `qualification`,
`product`, `guidance`, `intelligence`, `mcp`, `cli`, `<root>`).
"""
from __future__ import annotations

import enum
import hashlib
import json
import re
from typing import Any, FrozenSet, Tuple

__all__ = [
    "AuthorityClass",
    "Phase",
    "STANDARD_LIFECYCLE_PHASES",
    "REQUIRED_PLAYBOOK_PHASES",
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "REGISTERED_WORK_TYPES",
    "DEFAULT_QUESTION_BATCH_CAP",
    "PROTOCOL_VERSION",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "DEFAULT_PROTOCOL_VERSION",
    "SHA256_HEX_RE",
    "SHA256_PREFIXED_RE",
    "is_valid_sha256_hex",
    "is_valid_sha256_digest",
    "is_nonzero_canonical_digest",
    "is_nonzero_sha256_digest_any",
    "is_zero_digest",
    "canonical_json_bytes",
    "canonical_json_str",
    "sha256_hex_bytes",
    "compute_sha256_json",
]


class AuthorityClass(str, enum.Enum):
    """Single canonical AuthorityClass enum (derived from Appendix A schema enum).

    Classification is process metadata, NOT trust or canonical authority.
    Matches Appendix A schemas (`common_phase_artifact.json`, `metric_report.json`).
    """

    PROCESS_ARTIFACT = "PROCESS_ARTIFACT"
    DOCUMENTATION = "DOCUMENTATION"
    PROJECTION = "PROJECTION"
    GUIDANCE = "GUIDANCE"
    IMPLEMENTATION_METADATA = "IMPLEMENTATION_METADATA"


class Phase(str, enum.Enum):
    """Single canonical P0-P11 lifecycle phase enum (Section 2.5)."""

    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"
    P5 = "P5"
    P6 = "P6"
    P7 = "P7"
    P8 = "P8"
    P9 = "P9"
    P10 = "P10"
    P11 = "P11"


STANDARD_LIFECYCLE_PHASES: Tuple[str, ...] = tuple(p.value for p in Phase)
REQUIRED_PLAYBOOK_PHASES: FrozenSet[str] = frozenset(STANDARD_LIFECYCLE_PHASES)

QUALIFIED_EVALUATOR_BOUNDARY: str = "QUALIFIED_EVALUATOR"

REGISTERED_WORK_TYPES: FrozenSet[str] = frozenset({
    "FEATURE",
    "BUG_FIX",
    "REFACTOR",
    "MIGRATION_UPGRADE",
    "SPIKE_RESEARCH",
    "INCIDENT_HOTFIX",
    "MAINTENANCE",
})

DEFAULT_QUESTION_BATCH_CAP: int = 5
PROTOCOL_VERSION: str = "1.0"
DEFAULT_PROTOCOL_VERSION: str = PROTOCOL_VERSION
SUPPORTED_PROTOCOL_VERSIONS: FrozenSet[str] = frozenset({"1.0", "v1", "1.0.0"})

SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
SHA256_PREFIXED_RE = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")


def is_valid_sha256_hex(
    value: Any,
    *,
    allow_zero: bool = False,
    lowercase_only: bool = False,
    strict_whitespace: bool = False,
) -> bool:
    """Validate a raw 64-hex SHA-256 digest string (strict str check)."""
    if type(value) is not str:
        return False
    cleaned = value if strict_whitespace else value.strip()
    if not SHA256_HEX_RE.match(cleaned):
        return False
    if lowercase_only and cleaned != cleaned.lower():
        return False
    if not allow_zero and cleaned == "0" * 64:
        return False
    return True


def is_valid_sha256_digest(
    value: Any,
    *,
    require_prefix: bool = False,
    allow_zero: bool = False,
    lowercase_only: bool = False,
    strict_whitespace: bool = False,
) -> bool:
    """Validate a 'sha256:<64-hex>' or optional raw 64-hex SHA-256 digest string."""
    if type(value) is not str:
        return False
    cleaned = value if strict_whitespace else value.strip()
    if require_prefix:
        if not cleaned.startswith("sha256:"):
            return False
        hex_part = cleaned[7:]
        return is_valid_sha256_hex(
            hex_part,
            allow_zero=allow_zero,
            lowercase_only=lowercase_only,
            strict_whitespace=strict_whitespace,
        )
    m = SHA256_PREFIXED_RE.match(cleaned)
    if not m:
        return False
    if lowercase_only and cleaned != cleaned.lower():
        return False
    if not allow_zero and m.group(1) == "0" * 64:
        return False
    return True


def is_nonzero_canonical_digest(value: Any) -> bool:
    """Return True iff value is a valid non-zero canonical lowercase 'sha256:<64-hex>' digest."""
    if type(value) is not str:
        return False
    return is_valid_sha256_digest(
        value,
        require_prefix=True,
        allow_zero=False,
        lowercase_only=True,
        strict_whitespace=True,
    )


def is_nonzero_sha256_digest_any(value: Any, *, lowercase_only: bool = True) -> bool:
    """Return True iff value is a non-zero 64-hex SHA-256 digest (prefixed 'sha256:' or bare)."""
    if type(value) is not str:
        return False
    return is_valid_sha256_digest(
        value,
        require_prefix=False,
        allow_zero=False,
        lowercase_only=lowercase_only,
        strict_whitespace=True,
    )


def is_zero_digest(value: Any) -> bool:
    """Return True iff value is a 64-zero SHA-256 placeholder (with or without 'sha256:' prefix)."""
    if type(value) is not str:
        return False
    cleaned = value.strip().lower()
    return cleaned == "0" * 64 or cleaned == "sha256:" + "0" * 64


def canonical_json_str(obj: Any, *, default_str: bool = False) -> str:
    """Deterministic UTF-8 canonical JSON string with sorted keys and compact separators."""
    if default_str:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_json_bytes(obj: Any, *, default_str: bool = False) -> bytes:
    """Deterministic UTF-8 canonical JSON bytes."""
    return canonical_json_str(obj, default_str=default_str).encode("utf-8")


def sha256_hex_bytes(data: bytes) -> str:
    """Return lowercase 64-hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_prefixed(data: Any) -> str:
    """Return 'sha256:<64-hex>' digest of raw bytes or UTF-8 string."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def compute_sha256_json(obj: Any, *, default_str: bool = False) -> str:
    """Return lowercase 64-hex SHA-256 digest of canonical UTF-8 JSON."""
    return hashlib.sha256(canonical_json_bytes(obj, default_str=default_str)).hexdigest()
