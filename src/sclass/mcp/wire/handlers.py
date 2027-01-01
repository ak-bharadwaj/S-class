"""MCP v1 Wire Router implementing all 7 Appendix D methods (WI-121)."""
from __future__ import annotations

import hashlib
import pathlib
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import sclass_semantics_v6_0_1 as S
from sclass_runtime_v6_0_1 import SClassControlPlane, SQLiteEventStore

from sclass.config.canonical import strict_json_loads
from sclass.guidance.provenance import (
    StateBindingProvenance,
    is_nonzero_canonical_digest,
    resolve_state_binding_provenance,
)
from sclass.mcp.wire.idempotency import TransportIdempotencyStore
from sclass.mcp.wire.schemas import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MAX_RESPONSE_BYTES,
    SUPPORTED_PROTOCOL_VERSIONS,
    WireErrorCode,
    canonical_json_bytes,
    validate_wire_request,
    validate_wire_response,
)
from sclass.mcp.wire.session import (
    SessionBindingRecord,
    SessionRegistry,
    detect_transport_authority_claim,
)
from sclass.product.registry import ProductReleaseVerdict

__all__ = ["DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS", "MCPWireRouter", "WireCallOutcome"]

DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS: Mapping[str, int] = {
    "guidance.read": 5_000,
    "patch.validate": 30_000,
    "status.read": 5_000,
    "artifact.propose": 5_000,
    "failure.report": 10_000,
    "question.answer": 5_000,
}


@dataclass(frozen=True)
class WireCallOutcome:
    """Result of dispatching an MCP v1 wire envelope (envelope strictly matches MCPResponseEnvelope)."""

    envelope: Dict[str, Any]
    canonical_bytes: bytes
    idempotent_replay: bool = False
    version_conflict: bool = False
    transport_claim_rejected: bool = False
    session_record: Optional[SessionBindingRecord] = None
    resource_data: Optional[Dict[str, Any]] = None


def _safe_request_id(raw: Any) -> str:
    """Bound echoed request_id so oversized IDs (>256 bytes) cannot break MAX_RESPONSE_BYTES (MF-05)."""
    if not isinstance(raw, str) or not raw:
        return "invalid-request"
    encoded = raw.encode("utf-8", errors="replace")
    if len(encoded) > 256:
        return f"oversized-request-id-sha256:{hashlib.sha256(encoded).hexdigest()[:16]}"
    return raw


def _make_envelope(
    *,
    protocol_version: str,
    request_id: str,
    result: str,
    next_action: Optional[str],
    resource_refs: Sequence[str],
    gate_state: Optional[str],
    failures: Sequence[Dict[str, str]] = (),
    blocked_reasons: Sequence[str] = (),
    error_code: Optional[WireErrorCode] = None,
    error_message: str = "",
    retryable: Optional[bool] = None,
    authority_class: str = "PROJECTION",
) -> Dict[str, Any]:
    gate_output: Optional[Dict[str, Any]]
    if gate_state is None:
        gate_output = None
    else:
        gate_output = {
            "explain": {"blocked": list(blocked_reasons)},
            "failures": list(failures),
            "state": gate_state,
        }
    error_obj: Optional[Dict[str, Any]]
    if error_code is None:
        error_obj = None
    else:
        error_obj = {"code": error_code.value, "message": error_message or error_code.value}
        if retryable is not None:
            error_obj["retryable"] = bool(retryable)
    return {
        "authority_class": authority_class,
        "error": error_obj,
        "gate_output": gate_output,
        "next_action": next_action,
        "protocol_version": protocol_version,
        "request_id": request_id,
        "resource_refs": list(resource_refs),
        "result": result,
    }


def _failure_entry(must_id: str, check_id: str, payload: Any) -> Dict[str, str]:
    dig = f"sha256:{hashlib.sha256(canonical_json_bytes(payload)).hexdigest()}"
    return {"check_id": check_id, "inputs_digest": dig, "must_id": must_id}


class MCPWireRouter:
    """Versioned, idempotent, fail-closed router for the 7 Appendix D MCP v1 methods."""

    def __init__(
        self,
        *,
        db_path: str | pathlib.Path,
        workspace_id: str = "default",
        transport_db_path: Optional[str | pathlib.Path] = None,
        qualified_capability_timeouts_ms: Optional[Mapping[str, int]] = None,
        pinned_skill_digests: Optional[Sequence[str]] = None,
        pinned_pack_digests: Optional[Sequence[str]] = None,
        pack_resolver: Optional[Callable[[], Mapping[str, Any]]] = None,
        step_pack_compiler: Optional[Callable[..., Dict[str, Any]]] = None,
    ) -> None:
        self.db_path = str(db_path)
        self.workspace_id = workspace_id
        self.transport_db_path = str(transport_db_path) if transport_db_path else f"{self.db_path}.mcp_transport.sqlite"
        self.idempotency = TransportIdempotencyStore(self.transport_db_path)
        self.sessions = SessionRegistry()
        self._qualified_timeouts = dict(
            qualified_capability_timeouts_ms
            if qualified_capability_timeouts_ms is not None
            else DEFAULT_QUALIFIED_CAPABILITY_TIMEOUTS_MS
        )
        self._pinned_skill_digests = tuple(pinned_skill_digests) if pinned_skill_digests is not None else None
        self._pinned_pack_digests = tuple(pinned_pack_digests) if pinned_pack_digests is not None else None
        self._pack_resolver = pack_resolver
        self._resources: Dict[str, Dict[str, Any]] = {}
        self._step_pack_compiler = step_pack_compiler
        self._lock = threading.RLock()

    def close(self) -> None:
        self.idempotency.close()

    def set_step_pack_compiler(self, compiler: Callable[..., Dict[str, Any]]) -> None:
        """Attach canonical StepPack compiler (WI-122) to next_step projection."""
        self._step_pack_compiler = compiler

    def set_pack_resolver(self, resolver: Optional[Callable[[], Mapping[str, Any]]]) -> None:
        """Attach per-request knowledge pack resolver (7e-2)."""
        self._pack_resolver = resolver

    def _resolve_current_pins(self) -> Optional[Dict[str, Any]]:
        """Resolve pinned digests per request; returns None when absent (fail-closed)."""
        if self._pack_resolver is not None:
            resolved = self._pack_resolver()
            if not isinstance(resolved, Mapping):
                return None
            status = str(resolved.get("resolution_status", "INVALID"))
            return {
                "skill_digests": tuple(resolved.get("skill_digests", ())),
                "pack_digests": tuple(resolved.get("pack_digests", ())),
                "resolution_status": status,
                "projection_state": str(resolved.get("projection_state", "")),
                "trusted": bool(resolved.get("trusted", False)),
                "revoked": bool(resolved.get("revoked", False)) or status == "REVOKED",
                "reasons": tuple(resolved.get("reasons", ())),
            }
        if self._pinned_skill_digests is not None and self._pinned_pack_digests is not None:
            return {
                "skill_digests": self._pinned_skill_digests,
                "pack_digests": self._pinned_pack_digests,
                "resolution_status": "EXPLICIT_PIN",
                "projection_state": "",
                "trusted": False,
                "revoked": False,
                "reasons": (),
            }
        return None

    def get_resource(self, ref: str) -> Optional[Dict[str, Any]]:
        """Read non-authoritative projected resource data emitted in resource_refs."""
        return self._resources.get(ref)

    def _load_state_and_provenance(
        self,
        *,
        canonical_state: Optional[S.EngineeringState] = None,
        governing_budget_lineage_id: Optional[str] = None,
    ) -> Tuple[Optional[S.EngineeringState], StateBindingProvenance]:
        state = canonical_state
        if state is None:
            store = SQLiteEventStore(self.db_path)
            try:
                state = store._load_canonical_state(self.workspace_id)
            finally:
                store.close()
        prov = resolve_state_binding_provenance(
            state,
            execution_generation=1,
            governing_budget_lineage_id=governing_budget_lineage_id,
        )
        return state, prov

    def _finalize(
        self,
        envelope: Dict[str, Any],
        *,
        idempotent_replay: bool = False,
        version_conflict: bool = False,
        transport_claim_rejected: bool = False,
        session_record: Optional[SessionBindingRecord] = None,
        resource_data: Optional[Dict[str, Any]] = None,
    ) -> WireCallOutcome:
        ok, err_msg = validate_wire_response(envelope, max_response_bytes=MAX_RESPONSE_BYTES)
        if not ok:
            fallback = _make_envelope(
                protocol_version=str(envelope.get("protocol_version") or "1.0"),
                request_id=_safe_request_id(envelope.get("request_id")),
                result="REJECTED",
                next_action="FIX_RESPONSE_ENVELOPE",
                resource_refs=[],
                gate_state="MISSING",
                failures=[_failure_entry("PD-CH7-016", "RESPONSE_ENVELOPE_CAP_OR_SCHEMA", envelope)],
                blocked_reasons=[err_msg],
                error_code=WireErrorCode.RESOURCE_LIMIT if "bytes exceeds" in err_msg else WireErrorCode.INTERNAL_ERROR,
                error_message=err_msg,
                retryable=False,
            )
            return WireCallOutcome(
                envelope=fallback,
                canonical_bytes=canonical_json_bytes(fallback),
                idempotent_replay=idempotent_replay,
                version_conflict=version_conflict,
                transport_claim_rejected=transport_claim_rejected,
            )
        return WireCallOutcome(
            envelope=envelope,
            canonical_bytes=canonical_json_bytes(envelope),
            idempotent_replay=idempotent_replay,
            version_conflict=version_conflict,
            transport_claim_rejected=transport_claim_rejected,
            session_record=session_record,
            resource_data=resource_data,
        )

    def handle_request(
        self,
        raw_request: Any,
        *,
        canonical_state: Optional[S.EngineeringState] = None,
        governing_budget_lineage_id: Optional[str] = None,
        transport_metadata: Optional[Mapping[str, Any]] = None,
    ) -> WireCallOutcome:
        """Validate envelope, check idempotency and session/transport authority, and dispatch."""
        with self._lock:
            return self._handle_request_locked(
                raw_request,
                canonical_state=canonical_state,
                governing_budget_lineage_id=governing_budget_lineage_id,
                transport_metadata=transport_metadata,
            )

    def _handle_request_locked(
        self,
        raw_request: Any,
        *,
        canonical_state: Optional[S.EngineeringState] = None,
        governing_budget_lineage_id: Optional[str] = None,
        transport_metadata: Optional[Mapping[str, Any]] = None,
    ) -> WireCallOutcome:
        req_id = _safe_request_id(raw_request.get("request_id")) if isinstance(raw_request, Mapping) else "invalid-request"
        raw_proto = (
            str(raw_request.get("protocol_version") or "1.0")
            if isinstance(raw_request, Mapping)
            else "1.0"
        )
        resp_proto = raw_proto if raw_proto in SUPPORTED_PROTOCOL_VERSIONS else "1.0"

        # 1. Envelope / schema / byte cap / protocol version validation (BEFORE side effects)
        ok, err_code, err_detail = validate_wire_request(raw_request)
        if not ok:
            assert err_code is not None
            return self._finalize(
                _make_envelope(
                    protocol_version=resp_proto,
                    request_id=req_id,
                    result="REJECTED",
                    next_action="FIX_REQUEST_ENVELOPE",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-016", err_code.value, {"error": err_detail})],
                    blocked_reasons=[err_detail],
                    error_code=err_code,
                    error_message=err_detail,
                    retryable=False,
                    authority_class="PROJECTION",
                )
            )

        # 2. Transport session metadata cannot assert canonical authority (PD-CH7-012 / MF-05)
        claim_err = detect_transport_authority_claim(raw_request) or (
            detect_transport_authority_claim(transport_metadata, allow_only_transport_keys=True)
            if transport_metadata is not None
            else None
        )
        if claim_err is not None:
            return self._finalize(
                _make_envelope(
                    protocol_version=resp_proto,
                    request_id=req_id,
                    result="REJECTED",
                    next_action="REMOVE_TRANSPORT_AUTHORITY_CLAIM",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-012", "TRANSPORT_AUTHORITY_USURPATION", raw_request)],
                    blocked_reasons=[claim_err],
                    error_code=WireErrorCode.NOT_AUTHORIZED,
                    error_message=claim_err,
                    retryable=False,
                ),
                transport_claim_rejected=True,
            )

        method = str(raw_request["method"])
        principal_ref = str(raw_request["principal_ref"])
        task_ref = raw_request["task_ref"]
        session_ref = str(raw_request["session_binding_ref"])
        idem_key = raw_request["idempotency_key"]
        req_digest = str(raw_request["request_digest"])
        payload: Mapping[str, Any] = raw_request["payload"]

        # 3. Non-authoritative transport idempotency lookup (PD-CH7-009)
        if isinstance(idem_key, str) and idem_key.strip():
            lookup = self.idempotency.lookup(
                principal_ref=principal_ref,
                method=method,
                task_ref=task_ref,
                session_binding_ref=session_ref,
                idempotency_key=idem_key,
                request_digest=req_digest,
            )
            if lookup.status == "REPLAY" and lookup.stored_response_bytes is not None:
                replayed_env = strict_json_loads(lookup.stored_response_bytes)
                return WireCallOutcome(
                    envelope=replayed_env,
                    canonical_bytes=lookup.stored_response_bytes,
                    idempotent_replay=True,
                )
            if lookup.status == "CONFLICT":
                conflict_msg = (
                    f"VERSION_CONFLICT: idempotency key {idem_key!r} already bound to "
                    f"{lookup.stored_request_digest}, got {req_digest}"
                )
                return self._finalize(
                    _make_envelope(
                        protocol_version=resp_proto,
                        request_id=req_id,
                        result="REJECTED",
                        next_action="USE_NEW_IDEMPOTENCY_KEY",
                        resource_refs=[],
                        gate_state="MISSING",
                        failures=[_failure_entry("PD-CH7-009", "VERSION_CONFLICT", raw_request)],
                        blocked_reasons=[conflict_msg],
                        error_code=WireErrorCode.DUPLICATE_REQUEST,
                        error_message=conflict_msg,
                        retryable=False,
                    ),
                    version_conflict=True,
                )

        # 4. Dispatch exact Appendix D method (fail closed on unexpected internal error)
        try:
            outcome = self._dispatch_method(
                method=method,
                protocol_version=resp_proto,
                request_id=req_id,
                principal_ref=principal_ref,
                task_ref=task_ref,
                session_ref=session_ref,
                payload=payload,
                canonical_state=canonical_state,
                governing_budget_lineage_id=governing_budget_lineage_id,
                transport_metadata=transport_metadata,
            )
        except Exception as exc:
            err_msg = f"Internal wire dispatch error ({type(exc).__name__}): {exc}"
            return self._finalize(
                _make_envelope(
                    protocol_version=resp_proto,
                    request_id=req_id,
                    result="REJECTED",
                    next_action="REPORT_INTERNAL_ERROR",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-016", "INTERNAL_ERROR", {"error": err_msg})],
                    blocked_reasons=[err_msg],
                    error_code=WireErrorCode.INTERNAL_ERROR,
                    error_message=err_msg,
                    retryable=False,
                )
            )

        # Record non-authoritative idempotency response bytes for retries
        if isinstance(idem_key, str) and idem_key.strip():
            stored = self.idempotency.record(
                principal_ref=principal_ref,
                method=method,
                task_ref=task_ref,
                session_binding_ref=session_ref,
                idempotency_key=idem_key,
                request_digest=req_digest,
                response=outcome.canonical_bytes,
            )
            outcome = WireCallOutcome(
                envelope=outcome.envelope,
                canonical_bytes=stored,
                idempotent_replay=False,
                version_conflict=outcome.version_conflict,
                transport_claim_rejected=outcome.transport_claim_rejected,
                session_record=outcome.session_record,
                resource_data=outcome.resource_data,
            )
        return outcome

    def _dispatch_method(
        self,
        *,
        method: str,
        protocol_version: str,
        request_id: str,
        principal_ref: str,
        task_ref: Optional[str],
        session_ref: str,
        payload: Mapping[str, Any],
        canonical_state: Optional[S.EngineeringState],
        governing_budget_lineage_id: Optional[str],
        transport_metadata: Optional[Mapping[str, Any]],
    ) -> WireCallOutcome:
        state, prov = self._load_state_and_provenance(
            canonical_state=canonical_state,
            governing_budget_lineage_id=governing_budget_lineage_id,
        )

        if method == "session_open":
            return self._handle_session_open(
                protocol_version=protocol_version,
                request_id=request_id,
                principal_ref=principal_ref,
                payload=payload,
                state=state,
                prov=prov,
                transport_metadata=transport_metadata,
            )
        if method == "next_step":
            return self._handle_next_step(
                protocol_version=protocol_version,
                request_id=request_id,
                session_ref=session_ref,
                payload=payload,
                state=state,
                prov=prov,
            )
        if method == "artifact_submit":
            return self._handle_artifact_submit(
                protocol_version=protocol_version,
                request_id=request_id,
                payload=payload,
            )
        if method == "patch_validate":
            return self._handle_patch_validate(
                protocol_version=protocol_version,
                request_id=request_id,
                payload=payload,
                state=state,
                prov=prov,
            )
        if method == "failure_report":
            return self._handle_failure_report(
                protocol_version=protocol_version,
                request_id=request_id,
                payload=payload,
                canonical_state=canonical_state,
            )
        if method == "developer_question":
            return self._handle_developer_question(
                protocol_version=protocol_version,
                request_id=request_id,
                principal_ref=principal_ref,
                payload=payload,
            )
        if method == "status":
            return self._handle_status(
                protocol_version=protocol_version,
                request_id=request_id,
                principal_ref=principal_ref,
                payload=payload,
                state=state,
                prov=prov,
            )
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="REJECTED",
                next_action="USE_SUPPORTED_METHOD",
                resource_refs=[],
                gate_state="MISSING",
                failures=[_failure_entry("PD-CH7-016", "UNKNOWN_METHOD", {"method": method})],
                blocked_reasons=[f"Unknown method: {method}"],
                error_code=WireErrorCode.INVALID_REQUEST,
                error_message=f"Unknown method: {method}",
                retryable=False,
            )
        )

    def _blocked_provenance_outcome(
        self,
        *,
        protocol_version: str,
        request_id: str,
        prov: StateBindingProvenance,
        must_id: str,
        payload: Mapping[str, Any],
    ) -> WireCallOutcome:
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="BLOCKED",
                next_action="BLOCKED",
                resource_refs=[],
                gate_state="MISSING",
                failures=[_failure_entry(must_id, prov.reason_code, payload)],
                blocked_reasons=[prov.reason_code],
                error_code=WireErrorCode.STALE_BINDING,
                error_message=prov.detail,
                retryable=False,
                authority_class="PROJECTION",
            )
        )

    def _handle_session_open(
        self,
        *,
        protocol_version: str,
        request_id: str,
        principal_ref: str,
        payload: Mapping[str, Any],
        state: Optional[S.EngineeringState],
        prov: StateBindingProvenance,
        transport_metadata: Optional[Mapping[str, Any]],
    ) -> WireCallOutcome:
        if prov.status != "SOURCED" or prov.binding is None:
            return self._blocked_provenance_outcome(
                protocol_version=protocol_version,
                request_id=request_id,
                prov=prov,
                must_id="PD-CH7-012",
                payload=payload,
            )

        requested_caps = tuple(str(c) for c in payload["requested_capabilities"])
        unqualified = [c for c in requested_caps if c not in self._qualified_timeouts]
        if unqualified:
            msg = f"Unqualified capabilities without timeout record: {', '.join(unqualified)}"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="BLOCKED",
                    next_action="QUALIFY_CAPABILITY_OR_FALLBACK",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-012", "ADAPTER_UNAVAILABLE", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.ADAPTER_UNAVAILABLE,
                    error_message=msg,
                    retryable=False,
                )
            )

        snap_ref = str(payload["target_snapshot_ref"])
        if snap_ref != prov.binding.workspace_snapshot_id and snap_ref != str(prov.binding.target_snapshot_digest):
            msg = (
                f"target_snapshot_ref {snap_ref!r} does not match canonical snapshot "
                f"{prov.binding.workspace_snapshot_id!r}"
            )
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="BLOCKED",
                    next_action="REFRESH_TARGET_SNAPSHOT",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-012", "STALE_BINDING", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.STALE_BINDING,
                    error_message=msg,
                    retryable=False,
                )
            )

        transport_uuid = None
        if isinstance(transport_metadata, Mapping) and isinstance(transport_metadata.get("transport_session_uuid"), str):
            transport_uuid = transport_metadata["transport_session_uuid"]

        pins = self._resolve_current_pins()
        if pins is None or pins["revoked"] or pins["resolution_status"] in ("INVALID", "QUARANTINED", "REVOKED"):
            if pins is None:
                reason = "PINNED_PACKS_UNAVAILABLE"
            elif pins["revoked"]:
                reason = "PACK_REVOKED"
            elif pins["resolution_status"] == "QUARANTINED":
                reason = "QUARANTINED_KNOWLEDGE_PACK"
            else:
                reason = "INVALID_KNOWLEDGE_PACK"
            msg = f"Knowledge pack pins unavailable, invalid, quarantined, or revoked: {reason}"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="BLOCKED",
                    next_action="RESOLVE_KNOWLEDGE_PACKS",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH6-012", reason, payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.STALE_BINDING if reason == "PACK_REVOKED" else WireErrorCode.ADAPTER_UNAVAILABLE,
                    error_message=msg,
                    retryable=False,
                )
            )
        sess = self.sessions.open_session(
            principal_ref=principal_ref,
            task_ref=str(payload["task_ref"]),
            target_snapshot_ref=snap_ref,
            requested_capabilities=requested_caps,
            provenance=prov,
            pinned_skill_digests=pins["skill_digests"],
            pinned_pack_digests=pins["pack_digests"],
            transport_session_uuid=transport_uuid,
        )
        res_ref = f"sclass://session/{sess.session_binding_ref}"
        cap_timeouts = {c: self._qualified_timeouts[c] for c in requested_caps}
        res_data = {
            "canonical_revision": sess.canonical_revision,
            "pack_resolution_status": pins["resolution_status"],
            "pack_trusted": pins["trusted"],
            "pinned_pack_digests": list(pins["pack_digests"]),
            "pinned_skill_digests": list(pins["skill_digests"]),
            "qualified_capability_timeouts_ms": cap_timeouts,
            "session_binding_ref": sess.session_binding_ref,
            "state_binding_digest": sess.state_binding_digest,
            "supported_protocol_versions": sorted(SUPPORTED_PROTOCOL_VERSIONS),
        }
        self._resources[res_ref] = res_data
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="OK",
                next_action="CALL_NEXT_STEP",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="GUIDANCE",
            ),
            session_record=sess,
            resource_data=res_data,
        )

    def _handle_next_step(
        self,
        *,
        protocol_version: str,
        request_id: str,
        session_ref: str = "",
        payload: Mapping[str, Any],
        state: Optional[S.EngineeringState],
        prov: StateBindingProvenance,
    ) -> WireCallOutcome:
        if prov.status != "SOURCED" or prov.binding is None or prov.binding_digest is None:
            return self._blocked_provenance_outcome(
                protocol_version=protocol_version,
                request_id=request_id,
                prov=prov,
                must_id="PD-F8-001",
                payload=payload,
            )

        pins = self._resolve_current_pins()
        if pins is None or pins["revoked"] or pins["resolution_status"] in ("INVALID", "QUARANTINED", "REVOKED"):
            if pins is None:
                reason = "PINNED_PACKS_UNAVAILABLE"
            elif pins["revoked"]:
                reason = "PACK_REVOKED"
            elif pins["resolution_status"] == "QUARANTINED":
                reason = "QUARANTINED_KNOWLEDGE_PACK"
            else:
                reason = "INVALID_KNOWLEDGE_PACK"
            msg = f"Knowledge pack pins unavailable, invalid, quarantined, or revoked: {reason}"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="BLOCKED",
                    next_action="REFRESH_KNOWLEDGE_PACK_PINS",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH6-012", reason, payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.STALE_BINDING if reason == "PACK_REVOKED" else WireErrorCode.ADAPTER_UNAVAILABLE,
                    error_message=msg,
                    retryable=False,
                )
            )
        # A4: refuse to compile a StepPack if the session's pinned digest is stale vs current resolution
        if session_ref and session_ref in self.sessions._sessions:
            live_sess = self.sessions._sessions[session_ref]
            if (
                tuple(live_sess.pinned_skill_digests) != tuple(pins["skill_digests"])
                or tuple(live_sess.pinned_pack_digests) != tuple(pins["pack_digests"])
            ):
                msg = "Session pinned knowledge pack digests differ from currently resolved digests (STALE_PACK_PIN)"
                return self._finalize(
                    _make_envelope(
                        protocol_version=protocol_version,
                        request_id=request_id,
                        result="BLOCKED",
                        next_action="REFRESH_KNOWLEDGE_PACK_PINS",
                        resource_refs=[],
                        gate_state="MISSING",
                        failures=[_failure_entry("PD-CH6-012", "STALE_PACK_PIN", payload)],
                        blocked_reasons=[msg],
                        error_code=WireErrorCode.STALE_BINDING,
                        error_message=msg,
                        retryable=False,
                    )
                )
        phase = str(payload["phase"])
        task_ref = str(payload["task_ref"])
        if self._step_pack_compiler is not None:
            compiled = self._step_pack_compiler(
                phase=phase,
                task_ref=task_ref,
                provenance=prov,
                state=state,
                pinned_skills=pins["skill_digests"],
            )
            if compiled.get("gate_output") != "SATISFIED":
                reason_code = str(compiled.get("reason_code") or "STEPPACK_BUDGET_OR_ANCHOR_MISSING")
                res_code = WireErrorCode.RESOURCE_LIMIT if "BUDGET_OVERFLOW" in reason_code else WireErrorCode.STALE_BINDING
                return self._finalize(
                    _make_envelope(
                        protocol_version=protocol_version,
                        request_id=request_id,
                        result="BLOCKED",
                        next_action="RESOLVE_STEPPACK_MISSING",
                        resource_refs=[],
                        gate_state="MISSING",
                        failures=[_failure_entry("PD-F8-001", reason_code, payload)],
                        blocked_reasons=[reason_code],
                        error_code=res_code,
                        error_message=str(compiled.get("detail") or reason_code),
                        retryable=False,
                    ),
                    resource_data=compiled,
                )
            dig = str(compiled["step_pack_digest"])
            res_ref = f"sclass://steppack/{dig}"
            res_data = {
                **compiled,
                "pack_resolution_status": pins["resolution_status"],
                "pack_trusted": pins["trusted"],
            }
            self._resources[res_ref] = res_data
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="OK",
                    next_action=f"EXECUTE_{phase}",
                    resource_refs=[res_ref],
                    gate_state="SATISFIED",
                    authority_class="GUIDANCE",
                ),
                resource_data=res_data,
            )

        # Canonical anchor projection prior to WI-122 compiler attachment
        pack_proj = {
            "anchors": {
                "last_gate_digest": str(payload["last_gate_digest"]),
                "objective_revision": prov.binding.objective_revision,
                "state_binding_digest": str(prov.binding_digest),
                "target_snapshot_digest": str(prov.binding.target_snapshot_digest),
                "task_ref": task_ref,
                "workgraph_revision": prov.binding.workgraph_revision,
            },
            "phase": phase,
            "pinned_skills": list(pins["skill_digests"]),
            "task_ref": task_ref,
        }
        pack_dig = f"sha256:{hashlib.sha256(canonical_json_bytes(pack_proj)).hexdigest()}"
        res_ref = f"sclass://steppack/{pack_dig}"
        res_data = {
            **pack_proj,
            "pack_resolution_status": pins["resolution_status"],
            "pack_trusted": pins["trusted"],
        }
        self._resources[res_ref] = res_data
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="OK",
                next_action=f"EXECUTE_{phase}",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="GUIDANCE",
            ),
            resource_data=res_data,
        )

    def _handle_artifact_submit(
        self,
        *,
        protocol_version: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> WireCallOutcome:
        art_dig = str(payload["artifact_digest"])
        if not is_nonzero_canonical_digest(art_dig):
            msg = f"Proposal artifact_digest invalid or all-zero: {art_dig!r}"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="REJECTED",
                    next_action="PROVIDE_CANONICAL_DIGEST",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-016", "INVALID_ARTIFACT_DIGEST", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.INVALID_REQUEST,
                    error_message=msg,
                    retryable=False,
                )
            )
        receipt = {
            "artifact_digest": art_dig,
            "artifact_type": str(payload["artifact_type"]),
            "authority_class": str(payload["authority_class"]),
            "canonical_write_performed": False,
            "proposal_receipt": "ACCEPTED_PROPOSAL",
            "task_ref": str(payload["task_ref"]),
        }
        rec_dig = f"sha256:{hashlib.sha256(canonical_json_bytes(receipt)).hexdigest()}"
        res_ref = f"sclass://artifact-receipt/{rec_dig}"
        self._resources[res_ref] = receipt
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="ACCEPTED",
                next_action="SUBMIT_TO_KERNEL_CONTROL_PLANE_FOR_PROMOTION",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="PROCESS_ARTIFACT",
            ),
            resource_data=receipt,
        )

    def _handle_patch_validate(
        self,
        *,
        protocol_version: str,
        request_id: str,
        payload: Mapping[str, Any],
        state: Optional[S.EngineeringState],
        prov: StateBindingProvenance,
    ) -> WireCallOutcome:
        if prov.status != "SOURCED" or prov.binding is None:
            return self._blocked_provenance_outcome(
                protocol_version=protocol_version,
                request_id=request_id,
                prov=prov,
                must_id="PD-CH7-016",
                payload=payload,
            )

        delta_ref = str(payload["delta_ref"])
        snap_ref = str(payload["target_snapshot_ref"])
        if pathlib.PurePosixPath(delta_ref).is_absolute() or ".." in pathlib.PurePosixPath(delta_ref).parts:
            msg = f"delta_ref escapes workspace boundary: {delta_ref!r}"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="REJECTED",
                    next_action="RESTRICT_DELTA_TO_WORKSPACE",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH4-014", "DELTA_SCOPE_VIOLATION", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.NOT_AUTHORIZED,
                    error_message=msg,
                    retryable=False,
                )
            )
        if snap_ref != prov.binding.workspace_snapshot_id and snap_ref != str(prov.binding.target_snapshot_digest):
            msg = f"patch_validate target_snapshot_ref {snap_ref!r} does not match canonical snapshot"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="BLOCKED",
                    next_action="REFRESH_TARGET_SNAPSHOT",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-012", "STALE_BINDING", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.STALE_BINDING,
                    error_message=msg,
                    retryable=False,
                )
            )

        check_proj = {
            "authorization_granted": False,
            "delta_ref": delta_ref,
            "scope_check": "IN_SCOPE",
            "scope_digest": str(payload["scope_digest"]),
            "state_binding_digest": str(prov.binding_digest),
            "target_snapshot_ref": snap_ref,
            "test_input_set_digest": str(payload["test_input_set_digest"]),
        }
        chk_dig = f"sha256:{hashlib.sha256(canonical_json_bytes(check_proj)).hexdigest()}"
        res_ref = f"sclass://patch-check/{chk_dig}"
        self._resources[res_ref] = check_proj
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="OK",
                next_action="REQUEST_EXECUTION_AUTHORIZATION",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="PROJECTION",
            ),
            resource_data=check_proj,
        )

    def _handle_failure_report(
        self,
        *,
        protocol_version: str,
        request_id: str,
        payload: Mapping[str, Any],
        canonical_state: Optional[S.EngineeringState],
    ) -> WireCallOutcome:
        fp_inputs = tuple(str(x) for x in payload["failure_fingerprint_inputs"])
        fp_dig = S.digest("sclass/failure-fingerprint/v1", fp_inputs)

        store = SQLiteEventStore(self.db_path)
        try:
            state = store._load_canonical_state(self.workspace_id)
            budget_id: Optional[str] = None
            if hasattr(state, "retry_budgets") and state.retry_budgets:
                # Resolve canonical RetryBudget directly (never synthesize a second ledger)
                keys = sorted(str(k) for k in state.retry_budgets.keys() if "@" not in str(k))
                if keys:
                    budget_id = keys[0]
            if budget_id is None:
                msg = f"No canonical RetryBudget present in store for workspace {self.workspace_id!r}"
                return self._finalize(
                    _make_envelope(
                        protocol_version=protocol_version,
                        request_id=request_id,
                        result="NOT_FOUND",
                        next_action="INITIALIZE_CANONICAL_RETRY_BUDGET",
                        resource_refs=[],
                        gate_state="MISSING",
                        failures=[_failure_entry("PD-CH7-016", "RETRY_BUDGET_NOT_FOUND", payload)],
                        blocked_reasons=[msg],
                        error_code=WireErrorCode.NOT_FOUND,
                        error_message=msg,
                        retryable=False,
                    )
                )
            cp = SClassControlPlane(store)
            try:
                updated_budget = cp.consume_retry_canonical(self.workspace_id, budget_id, fp_dig)
            except ValueError as exc:
                return self._finalize(
                    _make_envelope(
                        protocol_version=protocol_version,
                        request_id=request_id,
                        result="BLOCKED",
                        next_action="ESCALATE_RETRY_EXHAUSTED",
                        resource_refs=[],
                        gate_state="BLOCKED_ON_HUMAN",
                        failures=[_failure_entry("PD-CH7-016", "RETRY_BUDGET_EXHAUSTED", payload)],
                        blocked_reasons=[str(exc)],
                        error_code=WireErrorCode.RESOURCE_LIMIT,
                        error_message=str(exc),
                        retryable=False,
                    )
                )
        finally:
            store.close()

        retry_proj = {
            "adapter_result_ref": str(payload["adapter_result_ref"]),
            "budget_id": updated_budget.budget_id,
            "consumed": updated_budget.consumed,
            "failure_fingerprint": str(fp_dig),
            "max_retries": updated_budget.max_retries,
            "version": updated_budget.version,
        }
        res_ref = f"sclass://retry-receipt/{updated_budget.budget_id}@v{updated_budget.version}"
        self._resources[res_ref] = retry_proj
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="ACCEPTED",
                next_action="RETRY_PERMITTED" if updated_budget.consumed < updated_budget.max_retries else "FINAL_ATTEMPT",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="PROJECTION",
            ),
            resource_data=retry_proj,
        )

    def _handle_developer_question(
        self,
        *,
        protocol_version: str,
        request_id: str,
        principal_ref: str,
        payload: Mapping[str, Any],
    ) -> WireCallOutcome:
        ans = payload["answer_payload"]
        q_refs = tuple(str(q) for q in payload["question_refs"])
        if not q_refs or not ans:
            msg = "developer_question requires non-empty question_refs and answer_payload"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="BLOCKED",
                    next_action="AWAIT_HUMAN_DECISION",
                    resource_refs=[],
                    gate_state="BLOCKED_ON_HUMAN",
                    failures=[_failure_entry("PD-CH3-018", "EMPTY_ANSWER_PAYLOAD", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.BLOCKED_ON_HUMAN,
                    error_message=msg,
                    retryable=True,
                )
            )
        if principal_ref.lower().startswith("agent") or ans.get("is_model_inference") is True:
            msg = "Agent/model inference cannot supply canonical developer_question answer"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="REJECTED",
                    next_action="REQUIRE_NON_AGENT_HUMAN_DECISION",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH3-018", "AGENT_ANSWER_REJECTED", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.NOT_AUTHORIZED,
                    error_message=msg,
                    retryable=False,
                )
            )
        ans_dig = f"sha256:{hashlib.sha256(canonical_json_bytes(ans)).hexdigest()}"
        q_proj = {
            "answer_digest": ans_dig,
            "canonical_decision_route": "ControlPlane.submit(DECISION_OUTCOME_RECORDED)",
            "question_batch_digest": str(payload["question_batch_digest"]),
            "question_refs": list(q_refs),
            "resolver_principal": principal_ref,
        }
        res_ref = f"sclass://developer-question/{ans_dig}"
        self._resources[res_ref] = q_proj
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="PENDING",
                next_action="SUBMIT_CANONICAL_DECISION_OUTCOME",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="PROCESS_ARTIFACT",
            ),
            resource_data=q_proj,
        )

    def _handle_status(
        self,
        *,
        protocol_version: str,
        request_id: str,
        principal_ref: str,
        payload: Mapping[str, Any],
        state: Optional[S.EngineeringState],
        prov: StateBindingProvenance,
    ) -> WireCallOutcome:
        page_size = int(payload.get("page_size", DEFAULT_PAGE_SIZE))
        if page_size < 1 or page_size > MAX_PAGE_SIZE:
            msg = f"page_size={page_size} out of allowed bounds [1, {MAX_PAGE_SIZE}]"
            return self._finalize(
                _make_envelope(
                    protocol_version=protocol_version,
                    request_id=request_id,
                    result="REJECTED",
                    next_action="FIX_PAGE_SIZE",
                    resource_refs=[],
                    gate_state="MISSING",
                    failures=[_failure_entry("PD-CH7-016", "PAGE_SIZE_OUT_OF_BOUNDS", payload)],
                    blocked_reasons=[msg],
                    error_code=WireErrorCode.INVALID_REQUEST,
                    error_message=msg,
                    retryable=False,
                )
            )
        cursor = payload.get("cursor")
        task_ref = str(payload["task_ref"])
        query_digest = f"sha256:{hashlib.sha256(canonical_json_bytes({'task_ref': task_ref, 'principal_ref': principal_ref})).hexdigest()}"
        offset = 0
        if cursor is not None:
            # Cursor must be "<offset>:<query_digest>"
            parts = str(cursor).split(":", 1)
            if len(parts) != 2 or not parts[0].isdigit() or parts[1] != query_digest:
                msg = f"Cursor {cursor!r} not bound to query_digest {query_digest}"
                return self._finalize(
                    _make_envelope(
                        protocol_version=protocol_version,
                        request_id=request_id,
                        result="REJECTED",
                        next_action="RESET_CURSOR",
                        resource_refs=[],
                        gate_state="MISSING",
                        failures=[_failure_entry("PD-CH7-016", "INVALID_CURSOR_BINDING", payload)],
                        blocked_reasons=[msg],
                        error_code=WireErrorCode.INVALID_REQUEST,
                        error_message=msg,
                        retryable=False,
                    )
                )
            offset = int(parts[0])

        obls = []
        if state is not None and state.obligations and hasattr(state.obligations, "_obligations"):
            for obl_id in sorted(state.obligations._obligations.keys()):
                obl = state.obligations._obligations[obl_id]
                obls.append({"obligation_id": obl_id, "status": obl.status.value})
        page_items = obls[offset : offset + page_size]
        next_cursor = f"{offset + page_size}:{query_digest}" if offset + page_size < len(obls) else None
        status_proj = {
            "event_sequence": getattr(state, "event_sequence", 0) if state else 0,
            "items": page_items,
            "next_cursor": next_cursor,
            "page_size": page_size,
            "provenance_status": prov.status,
            "provenance_reason": prov.reason_code,
            "release_verdict": ProductReleaseVerdict.READY.value
            if prov.status == "SOURCED" and obls and all(o["status"] == "SATISFIED" for o in obls)
            else ProductReleaseVerdict.PARTIAL.value,
            "task_ref": task_ref,
        }
        st_dig = f"sha256:{hashlib.sha256(canonical_json_bytes(status_proj)).hexdigest()}"
        res_ref = f"sclass://status/{st_dig}"
        self._resources[res_ref] = status_proj
        return self._finalize(
            _make_envelope(
                protocol_version=protocol_version,
                request_id=request_id,
                result="OK",
                next_action="NONE",
                resource_refs=[res_ref],
                gate_state="SATISFIED",
                authority_class="PROJECTION",
            ),
            resource_data=status_proj,
        )
