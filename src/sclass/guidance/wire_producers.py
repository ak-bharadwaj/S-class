"""Wire-Contract Gate Input Evaluators (Layer 8 `guidance`, shared with `mcp.wire`).

Placed under `sclass.guidance` so `sclass.guidance.producers` and `sclass.mcp.wire.producers`
satisfy strict downward acyclic layering (`mcp -> guidance -> product`).
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

from sclass.config.canonical import (
    is_nonzero_canonical_digest,
    is_nonzero_sha256_digest_any,
    is_zero_digest,
    SHA256_HEX_RE,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import RegistryAuthority, evaluate

__all__ = [
    "evaluate_wire_envelope_must",
    "evaluate_wire_idempotency_must",
    "evaluate_wire_session_bindings_must",
]


def evaluate_wire_envelope_must(
    *,
    raw_request: Mapping[str, Any],
    response_envelope: Mapping[str, Any],
    registry_authority: RegistryAuthority,
) -> GateOutput:
    """Produce PD-CH7-016 verdict from a real MCPRequestEnvelope and MCPResponseEnvelope pair."""
    req_view = {
        "protocol_version": raw_request.get("protocol_version") if isinstance(raw_request, Mapping) else None,
        "task_id": raw_request.get("task_ref") if isinstance(raw_request, Mapping) else None,
        "session_id": raw_request.get("session_binding_ref") if isinstance(raw_request, Mapping) else None,
    }
    return evaluate(
        "PD-CH7-016",
        {
            "request": req_view,
            "response": dict(response_envelope),
        },
        authority=registry_authority,
    )


def evaluate_wire_idempotency_must(
    *,
    idempotent_replay_bytes_equal: bool,
    conflict_detected: bool,
    version_conflict_typed_error: bool,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    """Produce PD-CH7-009 verdict from real TransportIdempotencyStore outcomes."""
    return evaluate(
        "PD-CH7-009",
        {
            "idempotent_under_request_identity": idempotent_replay_bytes_equal,
            "conflict_detected": conflict_detected,
            "version_conflict_typed_error": version_conflict_typed_error,
        },
        authority=registry_authority,
    )


def evaluate_wire_session_bindings_must(
    *,
    session_bindings: Optional[Mapping[str, Any]],
    transport_claims_canonical_authority: bool,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    """Produce PD-CH7-012 verdict from real SessionBindingRecord & transport authority detector."""
    bindings_payload: Any = dict(session_bindings) if isinstance(session_bindings, Mapping) else (
        {} if session_bindings is None else session_bindings
    )
    out = evaluate(
        "PD-CH7-012",
        {
            "session_bindings": bindings_payload,
            "transport_claims_canonical_authority": transport_claims_canonical_authority,
        },
        authority=registry_authority,
    )
    if out.state != GateState.SATISFIED:
        return out
    for field in ("task_id", "target_snapshot", "canonical_revision"):
        val = bindings_payload.get(field)
        if type(val) is not str or not val.strip():
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH7-012",
                detail=f"Session identity missing required string binding: {field}",
            )
    snap = bindings_payload["target_snapshot"].strip()
    if is_zero_digest(snap) or (
        (snap.lower().startswith("sha256:") or bool(SHA256_HEX_RE.match(snap)))
        and not is_nonzero_sha256_digest_any(bindings_payload["target_snapshot"], lowercase_only=True)
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH7-012",
            detail="Session identity target_snapshot must not be a zero or malformed digest",
        )
    for field in ("pinned_skill_digests", "pinned_pack_digests"):
        val = session_bindings.get(field) if isinstance(session_bindings, Mapping) else None
        seq = bindings_payload.get(field) if isinstance(bindings_payload, Mapping) else None
        if seq is None:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH7-012",
                detail=f"Session identity missing required binding: {field}",
            )
        if not isinstance(seq, (list, tuple, set, frozenset)) or len(seq) == 0:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH7-012",
                detail=f"Session identity {field} must be a non-empty digest collection",
            )
        iter_seq = sorted(seq, key=repr) if isinstance(seq, (set, frozenset)) else seq
        for idx, dig in enumerate(iter_seq):
            if not is_nonzero_canonical_digest(dig):
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-CH7-012",
                    detail=f"Session identity {field}[{idx}] must be a non-zero lowercase canonical sha256 digest",
                )
    return out
