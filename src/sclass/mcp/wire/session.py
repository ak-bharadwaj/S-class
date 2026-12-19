"""Canonical session identity binding & transport authority rejection (PD-CH7-012)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

from sclass.config.canonical import is_nonzero_canonical_digest, is_zero_digest
from sclass.guidance.provenance import StateBindingProvenance
from sclass.mcp.wire.schemas import canonical_json_bytes

__all__ = [
    "SessionBindingRecord",
    "SessionRegistry",
    "TRANSPORT_AUTHORITY_CLAIM_KEYS",
    "detect_transport_authority_claim",
]

TRANSPORT_AUTHORITY_CLAIM_KEYS = frozenset(
    {
        "phase_status",
        "approved",
        "approval",
        "is_approved",
        "authoritative",
        "is_authoritative",
        "canonical_authority",
        "canonical_approval",
        "canonical_phase_status",
        "authority_override",
        "transport_claims_canonical_authority",
        "state_binding_override",
        "phase_override",
        "binding_override",
        "approval_override",
        "decision_override",
        "role_override",
        "bypass_gate",
        "skip_gate",
        "override_gate",
        "force_satisfied",
        "mark_satisfied",
        "grant_approval",
        "trusted",
        "verified",
    }
)

ALLOWED_TRANSPORT_METADATA_KEYS = frozenset(
    {
        "transport_session_uuid",
        "client_name",
        "client_version",
        "ide_name",
        "ide_version",
        "request_timestamp_hint",
        "trace_id",
        "correlation_id",
    }
)


def detect_transport_authority_claim(obj: Any, *, allow_only_transport_keys: bool = False) -> Optional[str]:
    """Recursively detect any transport key attempting to assert canonical phase/approval authority.

    When allow_only_transport_keys=True (for top-level transport_metadata dicts), any unlisted
    key is rejected fail-closed (MF-05).
    """
    if isinstance(obj, Mapping):
        for key, val in obj.items():
            k_lower = str(key).strip().lower()
            if k_lower in TRANSPORT_AUTHORITY_CLAIM_KEYS:
                return f"Transport metadata key {key!r} cannot claim canonical authority"
            if allow_only_transport_keys and k_lower not in ALLOWED_TRANSPORT_METADATA_KEYS:
                return f"Unlisted transport metadata key {key!r} rejected fail-closed"
            nested = detect_transport_authority_claim(val)
            if nested is not None:
                return nested
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            nested = detect_transport_authority_claim(item)
            if nested is not None:
                return nested
    return None


@dataclass(frozen=True)
class SessionBindingRecord:
    """Canonical session binding anchored to EngineeringState (never transport UUID alone)."""

    session_binding_ref: str
    principal_ref: str
    task_ref: str
    target_snapshot_ref: str
    canonical_revision: str
    state_binding_digest: str
    pinned_skill_digests: Tuple[str, ...]
    pinned_pack_digests: Tuple[str, ...]
    requested_capabilities: Tuple[str, ...]
    transport_session_uuid: Optional[str] = None  # strictly external non-authoritative metadata

    def to_bindings_dict(self) -> Dict[str, Any]:
        """Return dict matching evaluate_pd_ch7_012_session_identity_bindings REQUIRED_SESSION_BINDINGS."""
        return {
            "task_id": self.task_ref,
            "target_snapshot": self.target_snapshot_ref,
            "canonical_revision": self.canonical_revision,
            "pinned_skill_digests": list(self.pinned_skill_digests),
            "pinned_pack_digests": list(self.pinned_pack_digests),
        }


class SessionRegistry:
    """In-memory projection of canonical session bindings keyed by session_binding_ref."""

    def __init__(self) -> None:
        self._sessions: Dict[str, SessionBindingRecord] = {}

    def open_session(
        self,
        *,
        principal_ref: str,
        task_ref: str,
        target_snapshot_ref: str,
        requested_capabilities: Tuple[str, ...],
        provenance: StateBindingProvenance,
        pinned_skill_digests: Tuple[str, ...],
        pinned_pack_digests: Tuple[str, ...],
        transport_session_uuid: Optional[str] = None,
    ) -> SessionBindingRecord:
        if provenance.status != "SOURCED" or provenance.binding is None or provenance.binding_digest is None:
            raise ValueError(f"Cannot bind session when StateBinding provenance is BLOCKED: {provenance.reason_code}")
        if not pinned_skill_digests or not pinned_pack_digests:
            raise ValueError("pinned_skill_digests and pinned_pack_digests must be non-empty")
        if is_zero_digest(target_snapshot_ref):
            raise ValueError("target_snapshot_ref must not be a zero digest")
        for d in tuple(pinned_skill_digests) + tuple(pinned_pack_digests):
            if not is_nonzero_canonical_digest(d):
                raise ValueError(f"Pinned digest must be canonical non-zero lowercase sha256: {d!r}")

        canonical_rev = f"{provenance.binding.objective_revision}@{provenance.binding.workgraph_revision}"
        seed = canonical_json_bytes(
            {
                "canonical_revision": canonical_rev,
                "pinned_pack_digests": list(pinned_pack_digests),
                "pinned_skill_digests": list(pinned_skill_digests),
                "principal_ref": principal_ref,
                "state_binding_digest": str(provenance.binding_digest),
                "target_snapshot_ref": target_snapshot_ref,
                "task_ref": task_ref,
            }
        )
        ref = f"sb-session-{hashlib.sha256(seed).hexdigest()[:32]}"
        rec = SessionBindingRecord(
            session_binding_ref=ref,
            principal_ref=principal_ref,
            task_ref=task_ref,
            target_snapshot_ref=target_snapshot_ref,
            canonical_revision=canonical_rev,
            state_binding_digest=str(provenance.binding_digest),
            pinned_skill_digests=tuple(pinned_skill_digests),
            pinned_pack_digests=tuple(pinned_pack_digests),
            requested_capabilities=tuple(requested_capabilities),
            transport_session_uuid=transport_session_uuid,
        )
        self._sessions[ref] = rec
        return rec

    def get(self, session_binding_ref: str) -> Optional[SessionBindingRecord]:
        return self._sessions.get(session_binding_ref)
