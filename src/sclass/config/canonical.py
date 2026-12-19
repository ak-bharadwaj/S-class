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
    "strict_json_loads",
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


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant rejected: {token!r}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON object key rejected: {k!r}")
        out[k] = v
    return out


def strict_json_loads(raw: str | bytes) -> Any:
    """Parse JSON strictly: reject duplicate object keys and NaN/Infinity constants (MF-04)."""
    if isinstance(raw, (bytes, bytearray)):
        text = raw.decode("utf-8")
    elif isinstance(raw, str):
        text = raw
    else:
        raise TypeError(f"strict_json_loads expects str or bytes, got {type(raw).__name__}")
    return json.loads(
        text,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_json_constant,
    )


def _validate_canonical_json_keys(obj: Any) -> None:
    """Recursively reject non-str dict keys (int, bool, float, None, etc.) before canonical JSON encoding (MF-04)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if type(k) is not str:
                raise TypeError(f"Canonical JSON object key must be str, got {type(k).__name__}: {k!r}")
            _validate_canonical_json_keys(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _validate_canonical_json_keys(item)


def canonical_json_str(obj: Any, *, default_str: bool = False) -> str:
    """Deterministic UTF-8 canonical JSON string with sorted keys, compact separators, and allow_nan=False."""
    _validate_canonical_json_keys(obj)
    if default_str:
        return json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
            default=str,
        )
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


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
