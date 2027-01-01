"""Canonical pack digest pinning gate (SD-11, Master §6.3, PACK-PINNING, B7-R17).

Rank 7 — zero imports from ``sclass.product``, ``sclass.lifecycle``, or ``sclass.mcp``.

Rule (B7-R17):
- ``RESOLVED`` (signature valid, trusted publisher, licence/provenance verified, not
  quarantined, not revoked, schema/content/evidence digests valid): returns
  ``(content_digest,)`` with ``trusted=True``.
- ``UNSIGNED_CANDIDATE``: returns ``()`` in production mode (default
  ``allow_unsigned_candidate=False``). Returns ``(content_digest,)`` ONLY when the caller
  explicitly opts into rehearsal/honest-candidate mode (``allow_unsigned_candidate=True``),
  and the caller MUST mark the pin ``trusted=False``.
- ``QUARANTINED`` / ``INVALID`` / ``REVOKED`` (or any non-verdict / missing digest):
  always returns ``()``.
"""
from __future__ import annotations

from typing import Any

from sclass.config.canonical import is_nonzero_sha256_digest_any
from sclass.knowledge.verify import VerifiedPackVerdict


def pinnable_digests(
    verdict: VerifiedPackVerdict,
    *,
    allow_unsigned_candidate: bool = False,
) -> tuple[str, ...]:
    """Return content digests eligible to be pinned into new StepPacks (B7-R17)."""
    if type(allow_unsigned_candidate) is not bool:
        raise TypeError("allow_unsigned_candidate must be an exact bool")
    if not isinstance(verdict, VerifiedPackVerdict):
        return ()
    if verdict.revoked or not verdict.decision_log.valid:
        return ()
    pack = verdict.pack
    if not pack.ok_schema or not pack.content_digest_matches or not pack.evidence_digest_matches:
        return ()
    if pack.manifest.get("trust_tier") in ("REVOKED", "QUARANTINED") or pack.manifest.get("revocation_ref") is not None:
        return ()
    dig = pack.computed_content_digest
    if type(dig) is not str or not is_nonzero_sha256_digest_any(dig, lowercase_only=True):
        return ()
    status = verdict.resolution_status
    if status == "RESOLVED" and verdict.trusted is True and not verdict.lint.quarantined:
        return (dig,)
    if (
        status == "UNSIGNED_CANDIDATE"
        and allow_unsigned_candidate
        and bool(verdict.lint.reasons)
        and all(r == "signature_missing" for r in verdict.lint.reasons)
    ):
        return (dig,)
    return ()


def pinning_descriptor(
    verdict: VerifiedPackVerdict,
    *,
    allow_unsigned_candidate: bool = False,
) -> dict[str, Any]:
    """Return ``{digests, trusted, resolution_status}`` for StepPack compilers and gates."""
    digests = pinnable_digests(verdict, allow_unsigned_candidate=allow_unsigned_candidate)
    is_verdict = isinstance(verdict, VerifiedPackVerdict)
    if not is_verdict:
        return {"digests": (), "trusted": is_verdict, "resolution_status": "INVALID"}
    trusted = bool(digests) and verdict.resolution_status == "RESOLVED" and verdict.trusted is True
    return {
        "digests": digests,
        "trusted": trusted,
        "resolution_status": verdict.resolution_status,
    }
