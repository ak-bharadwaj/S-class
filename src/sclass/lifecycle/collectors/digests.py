"""Sole canonical SHA-256 digest helper for Block 6 collectors (TD-30 / L11 / L12).

Every digest emitted by Block 6 collectors has the exact form:
    "sha256:" + 64 lowercase hexadecimal characters
computed over real bytes. Subclasses of ``str`` or ``bytes``, zero digests,
placeholders, and opaque fixture tokens are rejected fail-closed.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, List

_HEX64_RE = re.compile(r"\Asha256:[0-9a-f]{64}\Z")
def _is_all_zero_digest(value: str) -> bool:
    return value[7:].strip("0") == ""


class CanonicalDigestError(ValueError):
    """Raised when a digest or digest input fails strict canonical validation."""


def is_canonical_digest(value: object) -> bool:
    """Return True iff value is an exact ``str`` matching non-zero ``sha256:<64 hex>``."""
    if type(value) is not str:
        return False
    if not _HEX64_RE.match(value):
        return False
    return not _is_all_zero_digest(value)


def require_canonical_digest(value: object, *, field: str = "digest") -> str:
    """Validate and return a non-zero canonical digest string, or raise."""
    if type(value) is not str:
        raise CanonicalDigestError(f"{field}: expected exact str, got {type(value).__name__}")
    if not _HEX64_RE.match(value):
        raise CanonicalDigestError(f"{field}: invalid canonical digest format: {value!r}")
    if _is_all_zero_digest(value):
        raise CanonicalDigestError(f"{field}: zero digest is forbidden")
    return value


def digest_bytes(data: object) -> str:
    """Compute canonical ``sha256:<64 hex>`` over exact ``bytes``."""
    if type(data) is not bytes:
        raise CanonicalDigestError(f"digest_bytes requires exact bytes, got {type(data).__name__}")
    hex_val = hashlib.sha256(data).hexdigest()
    return f"sha256:{hex_val}"


def digest_text_lf(text: object) -> str:
    """Compute canonical ``sha256:<64 hex>`` over exact ``str`` with CRLF normalized to LF."""
    if type(text) is not str:
        raise CanonicalDigestError(f"digest_text_lf requires exact str, got {type(text).__name__}")
    normalized = text.replace("\r\n", "\n").encode("utf-8")
    return digest_bytes(normalized)


def digest_canonical_json(obj: Any) -> str:
    """Compute canonical ``sha256:<64 hex>`` over deterministic JSON (no NaN/Infinity)."""
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True)
    return digest_bytes(raw.encode("utf-8"))


def _is_digest_key(key: object) -> bool:
    if type(key) is not str:
        return False
    low = key.lower()
    return "digest" in low or low.endswith("_hash") or low == "event_head_hash"


def scan_emitted_digests(record: Any, *, path: str = "") -> List[str]:
    """Return dotted paths of any non-canonical, zero, or opaque digest values in a record."""
    bad: List[str] = []
    if isinstance(record, Mapping):
        for k, v in record.items():
            child_path = f"{path}.{k}" if path else str(k)
            if _is_digest_key(k):
                if isinstance(v, (list, tuple)):
                    for idx, item in enumerate(v):
                        if not is_canonical_digest(item):
                            bad.append(f"{child_path}[{idx}]={item!r}")
                elif v is None:
                    # Optional digest fields may explicitly be None; callers check requiredness separately.
                    continue
                elif not is_canonical_digest(v):
                    bad.append(f"{child_path}={v!r}")
            else:
                bad.extend(scan_emitted_digests(v, path=child_path))
    elif isinstance(record, Sequence) and not isinstance(record, (str, bytes, bytearray)):
        for idx, item in enumerate(record):
            bad.extend(scan_emitted_digests(item, path=f"{path}[{idx}]"))
    return bad
