"""Real canonical/domain producers for Block 2 CH2 MUSTs (14 MUSTs)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.config.canonical import STANDARD_LIFECYCLE_PHASES, canonical_json_bytes, sha256_prefixed
from sclass.product.artifacts import get_registry
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate

__all__ = [
    "ApplicabilityMatrixInput",
    "DefectRoutingObservation",
    "DependencyInvalidationCheck",
    "ExternalRunVerificationInput",
    "LifecycleWorkflowSpec",
    "MandatoryFloorWaiverInput",
    "ObligationClosureCheckInput",
    "PhaseDefinitionRecord",
    "PhaseProgressionState",
    "PhaseSkipRecord",
    "ReentryEventInput",
    "RepairRetryContext",
    "ReplayInvalidationInput",
    "StackPackTopologyInput",
    "produce_pd_ch2_001",
    "produce_pd_ch2_002",
    "produce_pd_ch2_003",
    "produce_pd_ch2_005",
    "produce_pd_ch2_006",
    "produce_pd_ch2_007",
    "produce_pd_ch2_008",
    "produce_pd_ch2_009",
    "produce_pd_ch2_010",
    "produce_pd_ch2_011",
    "produce_pd_ch2_012",
    "produce_pd_ch2_055",
    "produce_pd_ch2_058",
    "produce_pd_ch2_064",
]

_ELEVEN_DIMENSIONS = (
    "Purpose",
    "Entry Criteria",
    "Inputs",
    "Exit Criteria",
    "Outputs",
    "Authority",
    "Verification Gate",
    "Human Gate",
    "Backward Edges",
    "Failure Routes",
    "Applicability",
)


@dataclass(frozen=True)
class LifecycleWorkflowSpec:
    work_type: str
    declared_phases: Tuple[str, ...]
    task_gate_record: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class PhaseDefinitionRecord:
    phase: str
    dimension_sections: Mapping[str, str]


@dataclass(frozen=True)
class PhaseProgressionState:
    current_phase: str
    phase_statuses: Mapping[str, str]
    state: Optional[S.EngineeringState] = None


@dataclass(frozen=True)
class PhaseSkipRecord:
    skipped_phases: Tuple[str, ...]
    applicability_declarations: Mapping[str, Mapping[str, Any]]


@dataclass(frozen=True)
class DefectRoutingObservation:
    defect_found_in: str
    dependency_phases: Tuple[str, ...]
    routed_phase: str


@dataclass(frozen=True)
class RepairRetryContext:
    retry_budget: S.RetryBudget
    alternate_retry_path_refs: Tuple[str, ...]
    current_phase: str = "P8"


@dataclass(frozen=True)
class ReentryEventInput:
    trigger_type: str
    target_phase: str


@dataclass(frozen=True)
class ObligationClosureCheckInput:
    state: S.EngineeringState
    claim_actor_kind: str
    committed_event_types: Tuple[str, ...]


@dataclass(frozen=True)
class ExternalRunVerificationInput:
    state: S.EngineeringState
    exit_code: int
    bound_obligation_ids: Tuple[str, ...]
    observed_target_digest: str


@dataclass(frozen=True)
class StackPackTopologyInput:
    stack_pack_phases: Tuple[str, ...]
    standard_phases: Tuple[str, ...] = STANDARD_LIFECYCLE_PHASES


@dataclass(frozen=True)
class MandatoryFloorWaiverInput:
    requested_waiver_ids: Tuple[str, ...]
    authorized_waiver_ids: Tuple[str, ...]


@dataclass(frozen=True)
class DependencyInvalidationCheck:
    authoritative_dependency_digest: str
    recomputation_key: Mapping[str, Any]
    active_stale_entries: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ApplicabilityMatrixInput:
    must_id: str
    work_type: str
    phase_applicability: Mapping[str, str]
    evaluator_record_ref: str
    skip_reason: str = "none"


@dataclass(frozen=True)
class ReplayInvalidationInput:
    must_id: str
    dependency_set: Tuple[str, ...]
    affected_phases: Tuple[str, ...]
    replay_start_phase: str


def produce_pd_ch2_001(
    spec: LifecycleWorkflowSpec,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Validate optional task_gate_result schema and derive PD-CH2-001 lifecycle evidence."""
    if spec.task_gate_record is not None:
        vres = get_registry().validate(dict(spec.task_gate_record), "urn:sclass:v6.0.2:task-gate-result")
        if not vres.is_valid:
            return GateOutput(
                state=GateState.MISSING,
                failures=("INVALID_TASK_GATE_RESULT_SCHEMA",),
                explain="; ".join(vres.errors),
            )
    evidence = {
        "work_type": spec.work_type,
        "phase_sequence": list(spec.declared_phases),
    }
    return evaluate("PD-CH2-001", evidence, authority=authority)


def produce_pd_ch2_002(
    record: PhaseDefinitionRecord,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-002 eleven-dimension completeness from phase definition sections."""
    present = [dim for dim in _ELEVEN_DIMENSIONS if record.dimension_sections.get(dim)]
    missing = len(present) != len(_ELEVEN_DIMENSIONS)
    evidence = {
        "phase": record.phase,
        "defined_dimensions": present,
        "missing_dimension": missing,
    }
    return evaluate("PD-CH2-002", evidence, authority=authority)


def produce_pd_ch2_003(
    progression: PhaseProgressionState,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-003 earlier-phase validity from recorded phase statuses."""
    if progression.state is not None and not progression.state.workspace_id:
        return GateOutput(
            state=GateState.MISSING,
            failures=("MISSING_WORKSPACE_ID",),
            explain="PD-CH2-003: state missing workspace_id",
        )
    evidence = {
        "current_phase": progression.current_phase,
        "earlier_phase_status": dict(progression.phase_statuses),
    }
    return evaluate("PD-CH2-003", evidence, authority=authority)


def produce_pd_ch2_005(
    skip_rec: PhaseSkipRecord,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-005 skipped-phase applicability evidence."""
    evidence = {
        "skipped_phases": list(skip_rec.skipped_phases),
        "applicability_declarations": {k: dict(v) for k, v in skip_rec.applicability_declarations.items()},
    }
    return evaluate("PD-CH2-005", evidence, authority=authority)


def produce_pd_ch2_006(
    obs: DefectRoutingObservation,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute earliest affected phase over dependency phases and evaluate PD-CH2-006."""
    phase_index = {p: i for i, p in enumerate(STANDARD_LIFECYCLE_PHASES)}
    valid_deps = [p for p in obs.dependency_phases if p in phase_index]
    if not valid_deps:
        return GateOutput(
            state=GateState.MISSING,
            failures=("MISSING_DEPENDENCY_PHASES",),
            explain="PD-CH2-006: no valid dependency phases to route from",
        )
    earliest = min(valid_deps, key=lambda p: phase_index[p])
    evidence = {
        "defect_found_in": obs.defect_found_in,
        "earliest_affected_phase": earliest,
        "routed_phase": obs.routed_phase,
    }
    return evaluate("PD-CH2-006", evidence, authority=authority)


def produce_pd_ch2_007(
    ctx: RepairRetryContext,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-007 P8 retry-budget evidence from frozen S.RetryBudget."""
    evidence = {
        "retry_budget_allocated": ctx.retry_budget.max_retries,
        "retry_budget_consumed": ctx.retry_budget.consumed,
        "alternate_retry_path_active": bool(ctx.alternate_retry_path_refs),
        "is_p8_repair": ctx.current_phase == "P8",
    }
    return evaluate("PD-CH2-007", evidence, authority=authority)


def produce_pd_ch2_008(
    reentry: ReentryEventInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-CH2-008 non-terminal re-entry trigger and target phase."""
    evidence = {
        "trigger_type": reentry.trigger_type,
        "target_phase": reentry.target_phase,
    }
    return evaluate("PD-CH2-008", evidence, authority=authority)


def produce_pd_ch2_009(
    closure_in: ObligationClosureCheckInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-009 done-claim closure from canonical obligations and event log."""
    model_done = closure_in.claim_actor_kind.upper() == "AGENT"
    obs_map = getattr(closure_in.state.obligations, "_obligations", closure_in.state.obligations)
    all_satisfied = bool(obs_map) and all(
        ob.status == S.ObligationStatus.SATISFIED
        for ob in obs_map.values()
    )
    admissible = bool(closure_in.state.evidence) and "OBLIGATION_EVALUATED" in closure_in.committed_event_types
    evidence = {
        "model_done_claimed": model_done,
        "admissible_evidence_present": admissible,
        "kernel_evaluated_closure": all_satisfied,
    }
    return evaluate("PD-CH2-009", evidence, authority=authority)


def produce_pd_ch2_010(
    run_in: ExternalRunVerificationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-010 green-external-run binding from target snapshot and obligations."""
    green = run_in.exit_code == 0
    snap = run_in.state.target_snapshot
    snap_dig = getattr(snap.workspace_state_digest, "value", snap.workspace_state_digest) if snap is not None else None
    target_ok = snap is not None and snap_dig == run_in.observed_target_digest
    obs_map = getattr(run_in.state.obligations, "_obligations", run_in.state.obligations)
    obs_ok = bool(run_in.bound_obligation_ids) and all(
        oid in obs_map for oid in run_in.bound_obligation_ids
    )
    evidence = {
        "external_run_green": green,
        "bound_to_obligation_inputs": bool(target_ok and obs_ok),
    }
    return evaluate("PD-CH2-010", evidence, authority=authority)


def produce_pd_ch2_011(
    topo: StackPackTopologyInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-CH2-011 stack-pack phase topology against canonical P0..P11."""
    evidence = {
        "stack_pack_topology": list(topo.stack_pack_phases),
        "standard_phases": list(topo.standard_phases),
    }
    return evaluate("PD-CH2-011", evidence, authority=authority)


def produce_pd_ch2_012(
    waiver_in: MandatoryFloorWaiverInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-012 waiver-path check from requested vs authorized waiver IDs."""
    requested = bool(waiver_in.requested_waiver_ids)
    authorized = requested and set(waiver_in.requested_waiver_ids).issubset(set(waiver_in.authorized_waiver_ids))
    evidence = {
        "waiver_requested": requested,
        "has_authorized_waiver_path": authorized,
    }
    return evaluate("PD-CH2-012", evidence, authority=authority)


def produce_pd_ch2_055(
    check: DependencyInvalidationCheck,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-055 downstream invalidation from digest mismatch & stale entry cleanup."""
    recomp_digest = check.recomputation_key.get("dependency_digest")
    downstream_invalidated = (
        recomp_digest == check.authoritative_dependency_digest
        and not check.active_stale_entries
    )
    evidence = {
        "authoritative_dependency_digest": check.authoritative_dependency_digest,
        "downstream_invalidated": downstream_invalidated,
        "recomputation_key": dict(check.recomputation_key),
    }
    return evaluate("PD-CH2-055", evidence, authority=authority)


def produce_pd_ch2_058(
    mat_in: ApplicabilityMatrixInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive PD-CH2-058 P0..P11 applicability record matrix."""
    ordered = [p for p in STANDARD_LIFECYCLE_PHASES if p in mat_in.phase_applicability]
    evidence = {
        "applicability_records[P0..P11]": ordered,
        "evaluator_record_ref": mat_in.evaluator_record_ref,
        "must_id": mat_in.must_id,
        "skip_reason": mat_in.skip_reason,
        "work_type": mat_in.work_type,
    }
    return evaluate("PD-CH2-058", evidence, authority=authority)


def produce_pd_ch2_064(
    rep_in: ReplayInvalidationInput,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compute dependency-set digest and earliest affected phase for PD-CH2-064."""
    phase_index = {p: i for i, p in enumerate(STANDARD_LIFECYCLE_PHASES)}
    valid_affected = [p for p in rep_in.affected_phases if p in phase_index]
    if not valid_affected:
        return GateOutput(
            state=GateState.MISSING,
            failures=("MISSING_AFFECTED_PHASES",),
            explain="PD-CH2-064: no valid affected phases",
        )
    earliest = min(valid_affected, key=lambda p: phase_index[p])
    dep_digest = sha256_prefixed(canonical_json_bytes(list(rep_in.dependency_set)))
    evidence = {
        "dependency_set_digest": dep_digest,
        "earliest_affected_phase": earliest,
        "must_id": rep_in.must_id,
        "replay_start_phase": rep_in.replay_start_phase,
    }
    return evaluate("PD-CH2-064", evidence, authority=authority)
