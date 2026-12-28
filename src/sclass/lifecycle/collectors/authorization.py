"""Canonical AuthorizationDecision collector wrapping authorize_work_node (6a-3 / L3)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any, Optional

import sclass_runtime_v6_0_1 as R
import sclass_semantics_v6_0_1 as S

from sclass.lifecycle.collectors.digests import require_canonical_digest


class AuthorizationCollectorError(ValueError):
    """Raised when an authorization collector input violates canonical invariants."""


def _require_str(value: object, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise AuthorizationCollectorError(f"{field}: expected non-empty exact str, got {value!r}")
    return value


def build_authorization_decision(
    state: S.EngineeringState,
    *,
    decision_id: str,
    work_node_id: str,
    request_content_digest: str,
    principal: str,
    worker_identity: str,
    capability_attestation_digest: str,
    rationale: str,
    issued_at: S.UtcInstant,
    expires_at: S.UtcInstant,
    rule_ids: tuple[str, ...] = ("rule-canonical",),
    authority_class: S.Authority = S.Authority.USER,
    approval_set_id: Optional[str] = None,
    execution_generation: int = 1,
    governing_budget_lineage_id: Optional[str] = None,
) -> S.AuthorizationDecision:
    """Build an ALLOW AuthorizationDecision strictly from canonical EngineeringState."""
    if not isinstance(state, S.EngineeringState):
        raise AuthorizationCollectorError(f"state: expected EngineeringState, got {type(state).__name__}")
    did = _require_str(decision_id, "decision_id")
    nid = _require_str(work_node_id, "work_node_id")
    princ = _require_str(principal, "principal")
    worker = _require_str(worker_identity, "worker_identity")
    rat = _require_str(rationale, "rationale")
    req_dig = require_canonical_digest(request_content_digest, field="request_content_digest")
    cap_dig = require_canonical_digest(capability_attestation_digest, field="capability_attestation_digest")
    if state.active_policy is None or state.work_graph is None or state.objective is None or state.target_snapshot is None:
        raise AuthorizationCollectorError("complete canonical state required (policy/work_graph/objective/target_snapshot)")
    if not state.workspace_snapshot_id:
        raise AuthorizationCollectorError("canonical workspace_snapshot_id is empty")
    if nid not in state.work_graph._nodes:
        raise AuthorizationCollectorError(f"unknown work_node_id: {nid!r}")

    node = state.work_graph._nodes[nid]
    prof = state.active_policy.risk_mapping.control_profiles[node.effective_risk_tier]
    cp_dig = S.digest("sclass/control-profile/v1", prof)
    obj_rev = state.objective.revisions[-1].revision_id

    if state.causal_frontier is not None and governing_budget_lineage_id is not None:
        binding = S.canonical_current_state_binding(state, execution_generation, governing_budget_lineage_id)
        sb_dig = S.state_binding_digest(binding)
    else:
        sb_dig = S.digest(
            "sclass/bootstrap-state-binding/v1",
            (
                state.workspace_id,
                obj_rev,
                state.work_graph.revision_id,
                state.policy_version,
                state.workspace_snapshot_id,
                S.target_snapshot_digest(state.target_snapshot),
                state.event_head_hash,
            ),
        )

    return S.AuthorizationDecision(
        decision_id=did,
        proposal_id=nid,
        request_content_digest=S.Digest(req_dig),
        state_binding_digest=sb_dig,
        decision=S.AuthorizationState.ALLOW,
        authority=authority_class,
        principal=princ,
        decision_basis=tuple(rule_ids),
        rationale=rat,
        decided_at=issued_at,
        expires_at=expires_at,
        objective_revision=obj_rev,
        worker_identity=worker,
        capability_attestation_digest=S.Digest(cap_dig),
        policy_version=state.policy_version,
        effect_scope=node.effect_scope,
        workspace_snapshot_id=state.workspace_snapshot_id,
        risk_tier=node.effective_risk_tier,
        control_profile_digest=cp_dig,
        work_node_id=nid,
        approval_set_id=approval_set_id,
    )


def submit_authorization(
    cp: R.SClassControlPlane,
    workspace_id: str,
    *,
    command_id: str,
    actor_id: str,
    sign_command: Callable[[R.Command], S.SignatureBlock],
    decision: S.AuthorizationDecision,
    expected_head: Optional[S.Digest] = None,
    causal_frontier: Any = None,
    governing_budget_lineage: Any = None,
) -> R.CommandResult:
    """Submit HUMAN-signed AUTHORIZATION_GRANTED via public authorize_work_node()."""
    if causal_frontier is not None or governing_budget_lineage is not None:
        raise AuthorizationCollectorError(
            "caller-supplied causal_frontier/governing_budget_lineage is prohibited"
        )
    ws = _require_str(workspace_id, "workspace_id")
    cid = _require_str(command_id, "command_id")
    aid = _require_str(actor_id, "actor_id")
    if not callable(sign_command):
        raise AuthorizationCollectorError("sign_command must be callable")
    if not isinstance(decision, S.AuthorizationDecision):
        raise AuthorizationCollectorError(f"decision: expected AuthorizationDecision, got {type(decision).__name__}")
    head = cp.store.head(ws).hash if expected_head is None else expected_head
    unsigned = R.Command(
        command_id=cid,
        workspace_id=ws,
        actor=R.ActorIdentity(aid, R.ActorKind.HUMAN, None),
        event_type=R.EventType.AUTHORIZATION_GRANTED,
        aggregate_id=decision.work_node_id,
        expected_head=head,
        payload=R.FrozenMap.from_items(
            (
                ("authorization_decision", decision),
                ("decision_id", decision.decision_id),
            )
        ),
        actor_signature=None,
    )
    sig = sign_command(unsigned)
    return cp.authorize_work_node(replace(unsigned, actor_signature=sig))
