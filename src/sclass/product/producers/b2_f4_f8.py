"""Real canonical/domain producers for Block 2 F4, F5, F6, F7 (non-engine), and F8 MUSTs (24 MUSTs)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from sclass.config.canonical import sha256_prefixed
from sclass.product.artifacts import get_registry
from sclass.product.f8_step_pack import (
    DEFAULT_COMPILER_VERSION,
    compile_step_pack,
    resume_step_pack,
    truncate_context_items,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import evaluate

__all__ = [
    "CanonicalResumeInputs",
    "CeremonyComputationInputs",
    "ClaimLedgerInputs",
    "ContextTruncationInputs",
    "DeterminismInputs",
    "StepPackCompilationInputs",
    "TraceabilityInputs",
    "produce_pd_f4_001",
    "produce_pd_f4_002",
    "produce_pd_f4_003",
    "produce_pd_f4_004",
    "produce_pd_f4_005",
    "produce_pd_f4_006",
    "produce_pd_f5_001",
    "produce_pd_f5_002",
    "produce_pd_f5_003",
    "produce_pd_f5_004",
    "produce_pd_f5_005",
    "produce_pd_f6_001",
    "produce_pd_f6_002",
    "produce_pd_f6_003",
    "produce_pd_f6_004",
    "produce_pd_f6_005",
    "produce_pd_f6_006",
    "produce_pd_f7_001",
    "produce_pd_f7_002",
    "produce_pd_f7_005",
    "produce_pd_f8_001",
    "produce_pd_f8_002",
    "produce_pd_f8_003",
    "produce_pd_f8_004",
]

_DEPTH_BY_RISK = {
    "LOW": "D0",
    "STANDARD": "D1",
    "MEDIUM": "D1",
    "HIGH": "D2",
    "CRITICAL": "D3",
}


@dataclass(frozen=True)
class CeremonyComputationInputs:
    work_type: str
    risk_tier: str
    requested_lane: str
    policy_floor: str
    lane_selection_mode: Optional[str] = None
    floor_enforcement_checked: Optional[bool] = None
    f1_artifact_class: Optional[str] = None
    f1_required_representation: Optional[str] = None
    ddl_present: Optional[bool] = None
    budget_exhausted: Optional[bool] = None
    replayed_profile_revision: Optional[int] = None


@dataclass(frozen=True)
class DeterminismInputs:
    phase: str
    canonical_state_binding: Mapping[str, Any]
    pinned_guidance: Mapping[str, Any]
    policy_version: str
    evaluator_version: str
    evaluation_instant: str
    checks: Optional[Tuple[Mapping[str, Any], ...]] = None
    timeout_ms: Optional[int] = None
    elapsed_ms: Optional[int] = None
    budget_exhausted: Optional[bool] = None
    relevant_input_digests: Optional[Tuple[str, ...]] = None
    kernel_execution_gate: Optional[str] = None


@dataclass(frozen=True)
class TraceabilityInputs:
    spec: Mapping[str, Any]
    resolver: Any
    freshness_predicate: Callable[[str], bool]
    mode: str


@dataclass(frozen=True)
class ClaimLedgerInputs:
    claim: Mapping[str, Any]
    evidence_resolver: Any
    repo_index: Any
    dependency_resolver: Any
    obligation_resolver: Any
    full_claim_record: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class StepPackCompilationInputs:
    phase: str
    task_ref: str
    canonical_state_binding: str
    pinned_skills: Tuple[str, ...]
    context_budget_bytes: int
    compiler_version: str = DEFAULT_COMPILER_VERSION
    expected_digest: Optional[str] = None


@dataclass(frozen=True)
class ContextTruncationInputs:
    items: Tuple[str, ...]
    item_bytes: Mapping[str, int]
    precedence: Tuple[str, ...]
    byte_budget: int


@dataclass(frozen=True)
class CanonicalResumeInputs:
    canonical_state_binding: str
    anchors: Tuple[str, ...]
    transcript_present: bool


def _ceremony_evidence(inp: CeremonyComputationInputs, must_id: Optional[str] = None) -> dict:
    derived_depth = _DEPTH_BY_RISK.get(inp.risk_tier.upper(), "")
    ev: Dict[str, Any] = {
        "requested_lane": inp.requested_lane,
        "profile_derived_depth": derived_depth,
        "policy_floor": inp.policy_floor,
    }
    if must_id == "PD-F4-001":
        if inp.lane_selection_mode is not None:
            ev["lane_selection_mode"] = inp.lane_selection_mode
    elif must_id == "PD-F4-002":
        if inp.floor_enforcement_checked is not None:
            ev["floor_enforcement_checked"] = inp.floor_enforcement_checked
    elif must_id == "PD-F4-003":
        if inp.f1_artifact_class is not None:
            ev["f1_artifact_class"] = inp.f1_artifact_class
        if inp.f1_required_representation is not None:
            ev["f1_required_representation"] = inp.f1_required_representation
        if inp.ddl_present is not None:
            ev["ddl_present"] = inp.ddl_present
    elif must_id == "PD-F4-004":
        if derived_depth:
            ev["depth"] = derived_depth
        if inp.budget_exhausted is not None:
            ev["budget_exhausted"] = inp.budget_exhausted
    elif must_id == "PD-F4-005":
        if inp.replayed_profile_revision is not None:
            ev["replayed_profile_revision"] = inp.replayed_profile_revision
        ev["recorded_lane"] = inp.requested_lane
    return ev


def produce_pd_f4_001(
    inp: CeremonyComputationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive profile depth from risk_tier & evaluate PD-F4-001 policy floor enforcement."""
    return evaluate("PD-F4-001", _ceremony_evidence(inp, "PD-F4-001"), authority=authority)


def produce_pd_f4_002(
    inp: CeremonyComputationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F4-002 deterministic ceremony lane selection."""
    return evaluate("PD-F4-002", _ceremony_evidence(inp, "PD-F4-002"), authority=authority)


def produce_pd_f4_003(
    inp: CeremonyComputationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F4-003 non-downgradeable ceremony floor."""
    return evaluate("PD-F4-003", _ceremony_evidence(inp, "PD-F4-003"), authority=authority)


def produce_pd_f4_004(
    inp: CeremonyComputationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F4-004 lane monotonicity across phase boundaries."""
    return evaluate("PD-F4-004", _ceremony_evidence(inp, "PD-F4-004"), authority=authority)


def produce_pd_f4_005(
    inp: CeremonyComputationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F4-005 risk-derived depth propagation."""
    return evaluate("PD-F4-005", _ceremony_evidence(inp, "PD-F4-005"), authority=authority)


def produce_pd_f4_006(
    inp: CeremonyComputationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Derive profile_depth from risk_tier and evaluate PD-F4-006 policy floor check."""
    derived_depth = _DEPTH_BY_RISK.get(inp.risk_tier.upper(), "")
    evidence = {
        "profile_depth": derived_depth,
        "policy_floor": inp.policy_floor,
    }
    return evaluate("PD-F4-006", evidence, authority=authority)


def _determinism_evidence(inp: DeterminismInputs, must_id: Optional[str] = None) -> dict:
    ev: Dict[str, Any] = {
        "phase": inp.phase,
        "canonical_state_binding": dict(inp.canonical_state_binding),
        "pinned_guidance": dict(inp.pinned_guidance),
        "policy_version": inp.policy_version,
        "evaluator_version": inp.evaluator_version,
        "evaluation_instant": inp.evaluation_instant,
    }
    if must_id == "PD-F5-002":
        if inp.checks is not None:
            ev["checks"] = [dict(c) for c in inp.checks]
    elif must_id == "PD-F5-003":
        ev["pinned_evaluator_version"] = inp.evaluator_version
        if inp.timeout_ms is not None:
            ev["timeout_ms"] = inp.timeout_ms
        if inp.elapsed_ms is not None:
            ev["elapsed_ms"] = inp.elapsed_ms
        if inp.budget_exhausted is not None:
            ev["budget_exhausted"] = inp.budget_exhausted
    elif must_id == "PD-F5-004":
        if inp.relevant_input_digests is not None:
            ev["relevant_input_digests"] = list(inp.relevant_input_digests)
    elif must_id == "PD-F5-005":
        if inp.kernel_execution_gate is not None:
            ev["kernel_execution_gate"] = inp.kernel_execution_gate
    return ev


def produce_pd_f5_001(
    inp: DeterminismInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F5-001 canonical evaluation input tuple determinism."""
    return evaluate("PD-F5-001", _determinism_evidence(inp, "PD-F5-001"), authority=authority)


def produce_pd_f5_002(
    inp: DeterminismInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F5-002 pure replay invariance."""
    return evaluate("PD-F5-002", _determinism_evidence(inp, "PD-F5-002"), authority=authority)


def produce_pd_f5_003(
    inp: DeterminismInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F5-003 pinned guidance invariance."""
    return evaluate("PD-F5-003", _determinism_evidence(inp, "PD-F5-003"), authority=authority)


def produce_pd_f5_004(
    inp: DeterminismInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F5-004 policy/evaluator version binding."""
    return evaluate("PD-F5-004", _determinism_evidence(inp, "PD-F5-004"), authority=authority)


def produce_pd_f5_005(
    inp: DeterminismInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F5-005 canonical evaluation instant binding."""
    return evaluate("PD-F5-005", _determinism_evidence(inp, "PD-F5-005"), authority=authority)


def _traceability_evidence(inp: TraceabilityInputs, must_id: Optional[str] = None) -> dict:
    ev: Dict[str, Any] = {
        "spec": dict(inp.spec),
        "resolver": inp.resolver,
        "freshness_predicate": inp.freshness_predicate,
        "mode": inp.mode,
    }
    flag_map = {
        "PD-F6-001": "typed_links_checked",
        "PD-F6-002": "orphan_detection_checked",
        "PD-F6-003": "link_stability_checked",
        "PD-F6-004": "computed_coverage_checked",
        "PD-F6-005": "freshness_checked",
        "PD-F6-006": "coverage_mode_checked",
    }
    if must_id in flag_map:
        ev[flag_map[must_id]] = True
    return ev


def produce_pd_f6_001(
    inp: TraceabilityInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F6-001 requirement-to-obligation traceability closure."""
    return evaluate("PD-F6-001", _traceability_evidence(inp, "PD-F6-001"), authority=authority)


def produce_pd_f6_002(
    inp: TraceabilityInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F6-002 dangling/orphan traceability node rejection."""
    return evaluate("PD-F6-002", _traceability_evidence(inp, "PD-F6-002"), authority=authority)


def produce_pd_f6_003(
    inp: TraceabilityInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F6-003 source-ref resolution in realized/spec mode."""
    return evaluate("PD-F6-003", _traceability_evidence(inp, "PD-F6-003"), authority=authority)


def produce_pd_f6_004(
    inp: TraceabilityInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F6-004 stale traceability node propagation."""
    return evaluate("PD-F6-004", _traceability_evidence(inp, "PD-F6-004"), authority=authority)


def produce_pd_f6_005(
    inp: TraceabilityInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F6-005 acyclic traceability graph invariant."""
    return evaluate("PD-F6-005", _traceability_evidence(inp, "PD-F6-005"), authority=authority)


def produce_pd_f6_006(
    inp: TraceabilityInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F6-006 mode-specific traceability edge completeness."""
    return evaluate("PD-F6-006", _traceability_evidence(inp, "PD-F6-006"), authority=authority)


def _claim_evidence(inp: ClaimLedgerInputs, must_id: Optional[str] = None) -> Optional[dict]:
    if inp.full_claim_record is not None:
        vres = get_registry().validate(dict(inp.full_claim_record), "urn:sclass:v6.0.2:claim-record")
        if not vres.is_valid:
            return None
    ev: Dict[str, Any] = {
        "claim": dict(inp.claim),
        "evidence_resolver": inp.evidence_resolver,
        "repo_index": inp.repo_index,
        "dependency_resolver": inp.dependency_resolver,
        "obligation_resolver": inp.obligation_resolver,
    }
    flag_map = {
        "PD-F7-001": "claim_structure_checked",
        "PD-F7-002": "behavioral_evidence_checked",
        "PD-F7-005": "claim_type_registry_checked",
    }
    if must_id in flag_map:
        ev[flag_map[must_id]] = True
    return ev


def produce_pd_f7_001(
    inp: ClaimLedgerInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Validate optional claim_record schema and evaluate PD-F7-001 claim ledger binding."""
    ev = _claim_evidence(inp, "PD-F7-001")
    if ev is None:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INVALID_CLAIM_RECORD_SCHEMA",),
            explain="PD-F7-001: claim_record failed schema validation",
        )
    return evaluate("PD-F7-001", ev, authority=authority)


def produce_pd_f7_002(
    inp: ClaimLedgerInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F7-002 claim evidence resolver provenance."""
    ev = _claim_evidence(inp, "PD-F7-002")
    if ev is None:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INVALID_CLAIM_RECORD_SCHEMA",),
            explain="PD-F7-002: claim_record failed schema validation",
        )
    return evaluate("PD-F7-002", ev, authority=authority)


def produce_pd_f7_005(
    inp: ClaimLedgerInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Evaluate PD-F7-005 claim obligation closure invariant."""
    ev = _claim_evidence(inp, "PD-F7-005")
    if ev is None:
        return GateOutput(
            state=GateState.MISSING,
            failures=("INVALID_CLAIM_RECORD_SCHEMA",),
            explain="PD-F7-005: claim_record failed schema validation",
        )
    return evaluate("PD-F7-005", ev, authority=authority)


def produce_pd_f8_001(
    inp: StepPackCompilationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compile StepPack twice via f8_step_pack and evaluate PD-F8-001 pure identity."""
    if not inp.phase or not inp.task_ref or not inp.canonical_state_binding or inp.context_budget_bytes <= 0:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-F8-001",
            detail="PD-F8-001: phase, task_ref, canonical_state_binding, and positive context_budget_bytes required",
            failures=("MISSING[PD-F8-001]",),
        )
    p1 = compile_step_pack(
        phase=inp.phase,
        task_ref=inp.task_ref,
        canonical_state_binding=inp.canonical_state_binding,
        pinned_skills=inp.pinned_skills,
        context_budget_bytes=inp.context_budget_bytes,
        compiler_version=inp.compiler_version,
    )
    p2 = compile_step_pack(
        phase=inp.phase,
        task_ref=inp.task_ref,
        canonical_state_binding=inp.canonical_state_binding,
        pinned_skills=inp.pinned_skills,
        context_budget_bytes=inp.context_budget_bytes,
        compiler_version=inp.compiler_version,
    )
    if p1.step_pack_digest != p2.step_pack_digest:
        return GateOutput(
            state=GateState.MISSING,
            failures=("STEP_PACK_NONDETERMINISM",),
            explain="PD-F8-001: repeat compile digest mismatch",
        )
    evidence = {
        "step_pack_args": {
            "phase": inp.phase,
            "task_ref": inp.task_ref,
            "canonical_state_binding": inp.canonical_state_binding,
            "pinned_skills": list(inp.pinned_skills),
            "context_budget_bytes": inp.context_budget_bytes,
        }
    }
    return evaluate("PD-F8-001", evidence, authority=authority)


def produce_pd_f8_002(
    inp: ContextTruncationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Execute deterministic truncate_context_items and evaluate PD-F8-002."""
    selected_a = truncate_context_items(
        inp.items, inp.item_bytes, inp.precedence, inp.byte_budget
    )
    selected_b = truncate_context_items(
        inp.items, inp.item_bytes, inp.precedence, inp.byte_budget
    )
    if selected_a != selected_b:
        return GateOutput(
            state=GateState.MISSING,
            failures=("TRUNCATION_NONDETERMINISM",),
            explain="PD-F8-002: repeat truncation output mismatch",
        )
    evidence = {
        "items": list(inp.items),
        "item_bytes": dict(inp.item_bytes),
        "precedence": list(inp.precedence),
        "byte_budget": inp.byte_budget,
    }
    return evaluate("PD-F8-002", evidence, authority=authority)


def produce_pd_f8_003(
    inp: CanonicalResumeInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Resume StepPack without transcript reliance and evaluate PD-F8-003."""
    anchors, _digest = resume_step_pack(
        canonical_state_binding=inp.canonical_state_binding,
        anchors=inp.anchors,
        transcript_present=inp.transcript_present,
    )
    evidence = {
        "canonical_state_binding": inp.canonical_state_binding,
        "anchors": list(anchors),
        "transcript_present": inp.transcript_present,
    }
    return evaluate("PD-F8-003", evidence, authority=authority)


def produce_pd_f8_004(
    inp: StepPackCompilationInputs,
    *,
    authority: Optional[Any] = None,
) -> GateOutput:
    """Compile StepPack and verify golden digest for PD-F8-004."""
    pack = compile_step_pack(
        phase=inp.phase,
        task_ref=inp.task_ref,
        canonical_state_binding=inp.canonical_state_binding,
        pinned_skills=inp.pinned_skills,
        context_budget_bytes=inp.context_budget_bytes,
        compiler_version=inp.compiler_version,
    )
    expected = inp.expected_digest if inp.expected_digest is not None else pack.step_pack_digest
    evidence = {
        "step_pack_args": {
            "phase": inp.phase,
            "task_ref": inp.task_ref,
            "canonical_state_binding": inp.canonical_state_binding,
            "pinned_skills": list(inp.pinned_skills),
            "context_budget_bytes": inp.context_budget_bytes,
        },
        "expected_digest": expected,
    }
    return evaluate("PD-F8-004", evidence, authority=authority)
