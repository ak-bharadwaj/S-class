"""Developer consequential actions, notification projections, and IDE fallback matrix (WI-123)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import sclass_semantics_v6_0_1 as S
from sclass_runtime_v6_0_1 import RuntimeDisposition, SClassControlPlane

from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import RegistryAuthority, evaluate
from sclass.product.wire_session_consequential_gate import IDE_CAPABILITY_TIERS

__all__ = [
    "CONSEQUENTIAL_ACTION_KINDS",
    "IDE_FALLBACK_MATRIX_SPEC",
    "DeveloperActionOutcome",
    "DeveloperActionService",
    "IDEFallbackMatrix",
    "IDEFallbackResolution",
    "IDEHostCapabilityDeclaration",
    "NotificationProjector",
    "PrincipalDirectory",
    "PrincipalRecord",
]

CONSEQUENTIAL_ACTION_KINDS: Tuple[str, ...] = ("approve", "reject", "waive", "escalate")
_AGENT_ACTOR_KINDS = frozenset({S.ActorKind.WORKER, S.ActorKind.SYSTEM})
_AGENT_NAME_PREFIXES = ("agent", "worker", "bot", "subagent")

IDE_FALLBACK_MATRIX_SPEC: Mapping[str, Mapping[str, Any]] = {
    "E0": {
        "effective_mode": "ADVISORY_READ_ONLY",
        "can_intercept_writes": False,
        "claims_host_prevention": False,
        "supported_actions": ("next_step", "status", "guidance.read"),
    },
    "E1": {
        "effective_mode": "GUARDED_PATCH_VALIDATION",
        "can_intercept_writes": False,
        "claims_host_prevention": False,
        "supported_actions": ("session_open", "next_step", "patch_validate", "artifact_submit", "failure_report", "developer_question", "status"),
    },
    "E2": {
        "effective_mode": "QUALIFIED_HOST_ENFORCED",
        "can_intercept_writes": True,
        "claims_host_prevention": True,
        "supported_actions": ("session_open", "next_step", "patch_validate", "artifact_submit", "failure_report", "developer_question", "status", "host.write_gate"),
    },
}


def _canonical_utf8(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


@dataclass(frozen=True)
class PrincipalRecord:
    """Registered identity in PrincipalDirectory separating human principals from agents."""

    principal_id: str
    kind: S.ActorKind
    authority_id: str
    key_id: str
    is_agent: bool = False


class PrincipalDirectory:
    """Non-agent principal registry used before submitting consequential actions to ControlPlane."""

    def __init__(self, principals: Sequence[PrincipalRecord] = ()) -> None:
        self._records: Dict[str, PrincipalRecord] = {}
        for rec in principals:
            self.register(rec)

    def register(self, record: PrincipalRecord) -> None:
        if not record.principal_id:
            raise ValueError("principal_id must be non-empty")
        self._records[record.principal_id] = record

    def is_authorized_non_agent(
        self,
        principal_id: str,
        actor: S.ActorIdentity,
        signature_key_id: Optional[str] = None,
    ) -> Tuple[bool, str]:
        if actor.kind in _AGENT_ACTOR_KINDS:
            return False, f"Principal '{principal_id}' has forbidden actor kind {actor.kind.value}"
        lowered = principal_id.strip().lower()
        if not lowered or any(lowered.startswith(pfx) for pfx in _AGENT_NAME_PREFIXES):
            return False, f"Principal '{principal_id}' uses agent-reserved identity"
        rec = self._records.get(principal_id)
        if rec is None:
            return False, f"Principal '{principal_id}' is not registered in PrincipalDirectory"
        if rec.is_agent or rec.kind in _AGENT_ACTOR_KINDS:
            return False, f"Principal '{principal_id}' is marked as agent/non-human"
        if actor.actor_id != principal_id or actor.kind is not rec.kind:
            return False, f"Actor identity mismatch for principal '{principal_id}'"
        if signature_key_id is not None and signature_key_id != rec.key_id:
            return False, f"Signing key_id mismatch for principal '{principal_id}'"
        return True, "OK"


@dataclass(frozen=True)
class DeveloperActionOutcome:
    """Typed outcome of a consequential developer action routed through frozen ControlPlane."""

    action: str
    authorized: bool
    reason_code: str
    detail: str
    disposition: Optional[str] = None
    event_head_sequence: int = 0
    event_head_hash: Optional[str] = None
    replay_verified: bool = False
    pd_ch7_013: Optional[GateOutput] = None


class DeveloperActionService:
    """Routes human approve/reject/waive/escalate strictly through frozen ControlPlane.submit."""

    def __init__(
        self,
        control_plane: SClassControlPlane,
        principal_directory: PrincipalDirectory,
    ) -> None:
        self._cp = control_plane
        self._principals = principal_directory

    def _dispatch_command(
        self,
        *,
        action: str,
        expected_event_type: S.EventType,
        principal_id: str,
        command: S.Command,
        registry_authority: Optional[RegistryAuthority] = None,
    ) -> DeveloperActionOutcome:
        if action not in CONSEQUENTIAL_ACTION_KINDS or command.event_type is not expected_event_type:
            err_detail = f"Action {action!r} expected event type {expected_event_type.name}, got {command.event_type.name}"
            g = (
                evaluate("PD-CH7-013", {"authorization_scope_gate_passed": False, "admissible_observation_emitted": False}, authority=registry_authority)
                if registry_authority is not None
                else None
            )
            if g is not None and g.state != GateState.SATISFIED:
                g = GateOutput(state=g.state, must_id=g.must_id, detail=f"INVALID_ACTION_EVENT_TYPE: {err_detail} ({g.detail})")
            return DeveloperActionOutcome(
                action=action,
                authorized=False,
                reason_code="INVALID_ACTION_EVENT_TYPE",
                detail=err_detail,
                pd_ch7_013=g,
            )

        pre_state = self._cp.store._load_canonical_state(command.workspace_id)
        pre_seq = pre_state.event_sequence

        sig_key_id = command.actor_signature.key_id if command.actor_signature is not None else None
        ok_principal, principal_msg = self._principals.is_authorized_non_agent(principal_id, command.actor, sig_key_id)
        if not ok_principal:
            g = (
                evaluate("PD-CH7-013", {"authorization_scope_gate_passed": False, "admissible_observation_emitted": False}, authority=registry_authority)
                if registry_authority is not None
                else None
            )
            if g is not None and g.state != GateState.SATISFIED:
                g = GateOutput(state=g.state, must_id=g.must_id, detail=f"NOT_AUTHORIZED: {principal_msg} ({g.detail})")
            return DeveloperActionOutcome(
                action=action,
                authorized=False,
                reason_code="NOT_AUTHORIZED",
                detail=principal_msg,
                event_head_sequence=pre_seq,
                event_head_hash=str(pre_state.event_head_hash),
                pd_ch7_013=g,
            )

        try:
            res = self._cp.submit(command)
        except ValueError as exc:
            g = (
                evaluate("PD-CH7-013", {"authorization_scope_gate_passed": False, "admissible_observation_emitted": False}, authority=registry_authority)
                if registry_authority is not None
                else None
            )
            if g is not None and g.state != GateState.SATISFIED:
                g = GateOutput(state=g.state, must_id=g.must_id, detail=f"FROZEN_REDUCER_REJECTED: {exc} ({g.detail})")
            return DeveloperActionOutcome(
                action=action,
                authorized=False,
                reason_code="FROZEN_REDUCER_REJECTED",
                detail=str(exc),
                event_head_sequence=pre_seq,
                event_head_hash=str(pre_state.event_head_hash),
                pd_ch7_013=g,
            )
        post_state = self._cp.store._load_canonical_state(command.workspace_id)
        if res.disposition not in (RuntimeDisposition.APPLIED, RuntimeDisposition.IDEMPOTENT_REPLAY):
            disp_code = f"CONTROL_PLANE_{res.disposition.name}"
            g = (
                evaluate("PD-CH7-013", {"authorization_scope_gate_passed": False, "admissible_observation_emitted": False}, authority=registry_authority)
                if registry_authority is not None
                else None
            )
            if g is not None and g.state != GateState.SATISFIED:
                g = GateOutput(state=g.state, must_id=g.must_id, detail=f"{disp_code}: {res.detail} ({g.detail})")
            return DeveloperActionOutcome(
                action=action,
                authorized=False,
                reason_code=disp_code,
                detail=res.detail,
                disposition=res.disposition.name,
                event_head_sequence=post_state.event_sequence,
                event_head_hash=str(post_state.event_head_hash),
                pd_ch7_013=g,
            )

        # Replay from genesis + hash chain verification using frozen store.replay()
        chain_ok = (
            post_state.event_sequence >= 1
            and self._cp.store.verify_chain(command.workspace_id, 1, post_state.event_sequence) is S.ChainStatus.VALID
        )
        replayed_state = self._cp.store.replay(command.workspace_id)
        replay_ok = (
            chain_ok
            and replayed_state.event_sequence == post_state.event_sequence
            and replayed_state.event_head_hash == post_state.event_head_hash
            and post_state.event_sequence >= pre_seq + (1 if res.disposition is RuntimeDisposition.APPLIED else 0)
        )
        g = (
            evaluate(
                "PD-CH7-013",
                {
                    "authorization_scope_gate_passed": True,
                    "admissible_observation_emitted": bool(replay_ok),
                },
                authority=registry_authority,
            )
            if registry_authority is not None
            else None
        )
        return DeveloperActionOutcome(
            action=action,
            authorized=bool(replay_ok),
            reason_code="OK" if replay_ok else "REPLAY_MISMATCH",
            detail=f"Action '{action}' committed via ControlPlane ({res.disposition.name}) and verified from genesis",
            disposition=res.disposition.name,
            event_head_sequence=replayed_state.event_sequence,
            event_head_hash=str(replayed_state.event_head_hash),
            replay_verified=replay_ok,
            pd_ch7_013=g,
        )

    def approve(
        self,
        *,
        principal_id: str,
        command: S.Command,
        registry_authority: Optional[RegistryAuthority] = None,
    ) -> DeveloperActionOutcome:
        return self._dispatch_command(
            action="approve",
            expected_event_type=S.EventType.APPROVAL_RECORDED,
            principal_id=principal_id,
            command=command,
            registry_authority=registry_authority,
        )

    def waive(
        self,
        *,
        principal_id: str,
        command: S.Command,
        registry_authority: Optional[RegistryAuthority] = None,
    ) -> DeveloperActionOutcome:
        return self._dispatch_command(
            action="waive",
            expected_event_type=S.EventType.WAIVER_GRANTED,
            principal_id=principal_id,
            command=command,
            registry_authority=registry_authority,
        )

    def reject(
        self,
        *,
        principal_id: str,
        command: S.Command,
        registry_authority: Optional[RegistryAuthority] = None,
    ) -> DeveloperActionOutcome:
        outcome_obj = command.payload.get("outcome") if hasattr(command.payload, "get") else None
        if not isinstance(outcome_obj, S.DecisionOutcome) or outcome_obj.outcome_status != "REJECTED":
            rej_detail = "reject requires DecisionOutcome with outcome_status='REJECTED'"
            g = (
                evaluate("PD-CH7-013", {"authorization_scope_gate_passed": False, "admissible_observation_emitted": False}, authority=registry_authority)
                if registry_authority is not None
                else None
            )
            if g is not None and g.state != GateState.SATISFIED:
                g = GateOutput(state=g.state, must_id=g.must_id, detail=f"INVALID_REJECTION_OUTCOME: {rej_detail} ({g.detail})")
            return DeveloperActionOutcome(
                action="reject",
                authorized=False,
                reason_code="INVALID_REJECTION_OUTCOME",
                detail=rej_detail,
                pd_ch7_013=g,
            )
        return self._dispatch_command(
            action="reject",
            expected_event_type=S.EventType.DECISION_OUTCOME_RECORDED,
            principal_id=principal_id,
            command=command,
            registry_authority=registry_authority,
        )

    def escalate(
        self,
        *,
        principal_id: str,
        command: S.Command,
        registry_authority: Optional[RegistryAuthority] = None,
    ) -> DeveloperActionOutcome:
        return self._dispatch_command(
            action="escalate",
            expected_event_type=S.EventType.DECISION_CREATED,
            principal_id=principal_id,
            command=command,
            registry_authority=registry_authority,
        )


class NotificationProjector:
    """Produces deterministic canonical UTF-8 notifications strictly from verified GateOutputs (PD-CH7-014)."""

    @staticmethod
    def project(
        gate_projections: Sequence[Tuple[str, str, GateOutput]],
        *,
        binding_digest: str,
        model_text_source: bool = False,
        implies_approval_on_model_message: bool = False,
        registry_authority: RegistryAuthority,
    ) -> Tuple[Optional[bytes], Optional[str], GateOutput]:
        verdict = evaluate(
            "PD-CH7-014",
            {
                "derived_from_gate_projection": not model_text_source and len(gate_projections) > 0,
                "implies_approval_on_model_message": bool(implies_approval_on_model_message),
            },
            authority=registry_authority,
        )
        if verdict.state != GateState.SATISFIED:
            return None, None, verdict

        dedup: Dict[Tuple[str, str, str], Dict[str, str]] = {}
        for must_id, check_id, gout in gate_projections:
            if not isinstance(gout, GateOutput):
                fail_v = evaluate(
                    "PD-CH7-014",
                    {"derived_from_gate_projection": False, "implies_approval_on_model_message": False},
                    authority=registry_authority,
                )
                return None, None, fail_v
            key = (binding_digest, str(check_id), gout.state.value)
            if key not in dedup:
                dedup[key] = {
                    "binding_digest": binding_digest,
                    "check_id": str(check_id),
                    "detail": gout.detail,
                    "must_id": str(must_id),
                    "state": gout.state.value,
                }

        items = [dedup[k] for k in sorted(dedup.keys())]
        doc = {
            "binding_digest": binding_digest,
            "dedup_count": len(items),
            "notifications": items,
            "schema": "sclass/notification-projection/v1",
        }
        raw = _canonical_utf8(doc)
        dig = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        return raw, dig, verdict


@dataclass(frozen=True)
class IDEHostCapabilityDeclaration:
    """Host capability declaration evaluated by IDE fallback matrix (PD-CH7-011 / §7.4)."""

    host_id: str
    host_version: str
    declared_tier: str
    host_qualified: bool
    qualified_methods: Tuple[str, ...] = ()


@dataclass(frozen=True)
class IDEFallbackResolution:
    """Resolved IDE capability mode + PD-CH7-011 gate output (degrades fail-closed on unqualified)."""

    host_id: str
    host_version: str
    declared_tier: str
    host_qualified: bool
    verification_status: str  # "VERIFIED" | "UNVERIFIED"
    effective_mode: str       # "ADVISORY_READ_ONLY" | "GUARDED_PATCH_VALIDATION" | "QUALIFIED_HOST_ENFORCED"
    can_intercept_writes: bool
    claims_host_prevention: bool
    supported_actions: Tuple[str, ...]
    verdict: GateOutput


class IDEFallbackMatrix:
    """Evaluates E0/E1/E2 IDE host declarations per Master §7.4 and PD-CH7-011."""

    @staticmethod
    def resolve(
        decl: IDEHostCapabilityDeclaration,
        *,
        registry_authority: RegistryAuthority,
    ) -> IDEFallbackResolution:
        verdict = evaluate(
            "PD-CH7-011",
            {
                "host_qualified": bool(decl.host_qualified),
                "declared_tier": decl.declared_tier,
            },
            authority=registry_authority,
        )
        if verdict.state != GateState.SATISFIED or decl.declared_tier not in IDE_CAPABILITY_TIERS:
            if not decl.host_qualified:
                verdict = GateOutput(
                    state=verdict.state,
                    must_id=verdict.must_id,
                    detail=f"HOST_NOT_QUALIFIED: IDE host '{decl.host_id}' is not qualified ({verdict.detail})",
                )
            elif decl.declared_tier not in IDE_CAPABILITY_TIERS:
                verdict = GateOutput(
                    state=verdict.state,
                    must_id=verdict.must_id,
                    detail=f"INVALID_CAPABILITY_TIER: declared_tier={decl.declared_tier!r} must be E0, E1, or E2 ({verdict.detail})",
                )
            e0 = IDE_FALLBACK_MATRIX_SPEC["E0"]
            return IDEFallbackResolution(
                host_id=decl.host_id,
                host_version=decl.host_version,
                declared_tier=decl.declared_tier,
                host_qualified=bool(decl.host_qualified),
                verification_status="UNVERIFIED",
                effective_mode=e0["effective_mode"],
                can_intercept_writes=False,
                claims_host_prevention=False,
                supported_actions=e0["supported_actions"],
                verdict=verdict,
            )

        spec = IDE_FALLBACK_MATRIX_SPEC[decl.declared_tier]
        return IDEFallbackResolution(
            host_id=decl.host_id,
            host_version=decl.host_version,
            declared_tier=decl.declared_tier,
            host_qualified=True,
            verification_status="QUALIFIED_HOST",
            effective_mode=spec["effective_mode"],
            can_intercept_writes=bool(spec["can_intercept_writes"]),
            claims_host_prevention=bool(spec["claims_host_prevention"]),
            supported_actions=spec["supported_actions"],
            verdict=verdict,
        )
