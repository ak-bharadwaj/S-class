"""Deterministic, UTF-8 byte-budgeted StepPack compiler & WI-122 guidance projections."""
from __future__ import annotations

import hashlib
import pathlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.guidance.provenance import StateBindingProvenance
from sclass.product.f4_lane_selection import Lane, compute_lane
from sclass.product.f8_step_pack import DEFAULT_COMPILER_VERSION
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry import RegistryAuthority, evaluate

__all__ = [
    "ALL_PHASES_ORDERED",
    "DEFAULT_QUESTION_BATCH_CAP",
    "LANE_STEPS",
    "LANE_TO_CANONICAL_LANE_NAME",
    "MAX_GUIDANCE_RESOURCE_BYTES",
    "MAX_GUIDANCE_RESOURCE_REFS",
    "MAX_OPEN_BLOCKERS",
    "CompiledStepPackResult",
    "GuidanceResource",
    "GuidanceResourceRegistry",
    "QuestionBatchTracker",
    "compile_canonical_step_pack",
    "compile_step_pack_for_mcp",
    "evaluate_clarification_authorized_outcome_from_state",
    "evaluate_clarification_scope_from_state",
    "evaluate_work_type_projection_from_state",
    "project_proportional_ceremony",
    "resume_canonical_step_pack",
]

from sclass.config.canonical import (
    DEFAULT_QUESTION_BATCH_CAP,
    STANDARD_LIFECYCLE_PHASES,
    canonical_json_bytes as _canonical_utf8,
)

ALL_PHASES_ORDERED: Tuple[str, ...] = STANDARD_LIFECYCLE_PHASES

LANE_STEPS: Mapping[Lane, Tuple[str, ...]] = {
    Lane.MICRO: ("P0", "P2", "P5", "P7", "P11"),
    Lane.STANDARD: ("P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P9", "P10", "P11"),
    Lane.CRITICAL: ALL_PHASES_ORDERED,
}

LANE_TO_CANONICAL_LANE_NAME: Mapping[Lane, str] = {
    Lane.MICRO: "FAST_LANE",
    Lane.STANDARD: "STANDARD_LANE",
    Lane.CRITICAL: "CRITICAL_LANE",
}

MAX_OPEN_BLOCKERS = 64
MAX_GUIDANCE_RESOURCE_BYTES = 2 * 1024 * 1024
MAX_GUIDANCE_RESOURCE_REFS = 10_000


def compute_compiler_digest(compiler_version: str = DEFAULT_COMPILER_VERSION) -> str:
    """Compute canonical SHA-256 digest of StepPack compiler version and source bytes (7b-10, 7e-2)."""
    src_sha = "sha256:" + hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()
    payload = _canonical_utf8({"compiler_version": compiler_version, "source_sha256": src_sha})
    return "sha256:" + hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class CompiledStepPackResult:
    """Result of compiling a deterministic canonical StepPack (WI-122)."""

    gate_output: str  # "SATISFIED" | "MISSING"
    reason_code: str
    detail: str
    step_pack_digest: Optional[str] = None
    canonical_bytes: Optional[bytes] = None
    anchors: Tuple[Tuple[str, Any], ...] = ()
    mandatory_bytes: int = 0
    overflowed_anchor: Optional[str] = None
    computed_lane: Optional[str] = None
    required_phases: Tuple[str, ...] = ()
    selected_context_items: Tuple[str, ...] = ()
    dropped_context_items: Tuple[str, ...] = ()
    truncation_marker: Optional[Dict[str, Any]] = None
    agent_lane_ignored: bool = False
    compiler_digest: str = ""


def compile_canonical_step_pack(
    *,
    phase: str,
    task_ref: str,
    provenance: StateBindingProvenance,
    pinned_skills: Sequence[str],
    context_budget_bytes: int,
    compiler_version: str = DEFAULT_COMPILER_VERSION,
    requirement_refs: Sequence[str] = (),
    obligation_refs: Sequence[str] = (),
    verification_step_refs: Sequence[str] = (),
    decision_approval_refs: Sequence[str] = (),
    spec_anchor_digest: str = "",
    lane_inputs: Optional[Mapping[str, Any]] = None,
    policy_floor: Optional[str] = None,
    optional_context_items: Optional[Sequence[Tuple[str, str]]] = None,
    optional_precedence: Sequence[str] = (),
) -> CompiledStepPackResult:
    """Compile a purely canonical, UTF-8 byte-budgeted StepPack without truncation of mandatory anchors."""
    if provenance.status != "SOURCED" or provenance.binding is None or provenance.binding_digest is None:
        return CompiledStepPackResult(
            gate_output="MISSING",
            reason_code=provenance.reason_code or "MISSING_CANONICAL_STATE_BINDING",
            detail=provenance.detail or "Cannot compile StepPack with BLOCKED StateBindingProvenance",
        )
    if type(context_budget_bytes) is not int or context_budget_bytes <= 0:
        return CompiledStepPackResult(
            gate_output="MISSING",
            reason_code="INVALID_CONTEXT_BUDGET_BYTES",
            detail=f"context_budget_bytes must be a positive int, got {context_budget_bytes!r}",
        )
    if not compiler_version or type(compiler_version) is not str:
        return CompiledStepPackResult(
            gate_output="MISSING",
            reason_code="MISSING_COMPILER_VERSION",
            detail="Pinned compiler_version string is required",
        )
    if phase not in ALL_PHASES_ORDERED or not task_ref:
        return CompiledStepPackResult(
            gate_output="MISSING",
            reason_code="INVALID_PHASE_OR_TASK_REF",
            detail=f"Invalid phase={phase!r} or task_ref={task_ref!r}",
        )
    if not spec_anchor_digest:
        return CompiledStepPackResult(
            gate_output="MISSING",
            reason_code="MISSING_MANDATORY_ANCHOR:spec_anchor_digest",
            detail="Mandatory anchor 'spec_anchor_digest' is required",
        )

    # Lane is derived exclusively via F4 compute_lane; any agent_selected_lane input is ignored
    l_in = dict(lane_inputs or {})
    agent_ignored = "agent_selected_lane" in l_in
    l_in.pop("agent_selected_lane", None)
    computed_lane = compute_lane(l_in, policy_floor=policy_floor)
    req_phases = LANE_STEPS[computed_lane]

    norm_skills = tuple(sorted(str(s) for s in pinned_skills))
    mandatory_items: Tuple[Tuple[str, Any], ...] = (
        ("compiler_version", compiler_version),
        ("task_ref", task_ref),
        ("objective_revision", provenance.binding.objective_revision),
        ("state_binding_digest", str(provenance.binding_digest)),
        ("spec_anchor_digest", spec_anchor_digest),
        ("requirement_refs", sorted(str(x) for x in requirement_refs)),
        ("obligation_refs", sorted(str(x) for x in obligation_refs)),
        ("verification_step_refs", sorted(str(x) for x in verification_step_refs)),
        ("decision_approval_refs", sorted(str(x) for x in decision_approval_refs)),
        ("selected_skill_pack_digests", list(norm_skills)),
    )

    base_doc: Dict[str, Any] = {
        "anchors": {},
        "compiler_version": compiler_version,
        "computed_lane": computed_lane.value,
        "optional_context": {},
        "phase": phase,
        "required_phases": list(req_phases),
        "task_ref": task_ref,
        "truncation_marker": {"dropped_item_ids": [], "kept_item_ids": [], "truncated": False},
    }

    # Incremental UTF-8 byte accounting for mandatory anchors: overflow => MISSING, never truncate
    running_doc = {**base_doc, "anchors": {}}
    for anchor_key, anchor_val in mandatory_items:
        running_doc["anchors"][anchor_key] = anchor_val
        used_bytes = len(_canonical_utf8(running_doc))
        if used_bytes > context_budget_bytes:
            return CompiledStepPackResult(
                gate_output="MISSING",
                reason_code=f"MANDATORY_ANCHOR_BUDGET_OVERFLOW:{anchor_key}",
                detail=(
                    f"Mandatory anchor '{anchor_key}' caused StepPack size ({used_bytes} bytes) "
                    f"to exceed context_budget_bytes ({context_budget_bytes})"
                ),
                mandatory_bytes=used_bytes,
                overflowed_anchor=anchor_key,
                computed_lane=computed_lane.value,
                required_phases=req_phases,
                agent_lane_ignored=agent_ignored,
            )

    mandatory_exact_bytes = len(_canonical_utf8(running_doc))

    # Deterministically pack optional context items within remaining budget using frozen precedence
    opt_pairs = list(optional_context_items or ())
    rank_map = {item_id: idx for idx, item_id in enumerate(optional_precedence)}
    sorted_opt = sorted(opt_pairs, key=lambda kv: (rank_map.get(kv[0], 999_999), str(kv[0])))

    kept_ids: List[str] = []
    dropped_ids: List[str] = []
    packed_opt: Dict[str, str] = {}
    budget_exhausted = False
    for idx, (item_id, item_text) in enumerate(sorted_opt):
        if budget_exhausted:
            dropped_ids.append(item_id)
            continue
        candidate_opt = dict(packed_opt)
        candidate_opt[item_id] = item_text
        candidate_kept = kept_ids + [item_id]
        remaining_ids = [kv[0] for kv in sorted_opt[idx + 1 :]]
        candidate_marker = {
            "dropped_item_ids": remaining_ids,
            "kept_item_ids": candidate_kept,
            "truncated": len(remaining_ids) > 0,
        }
        candidate_doc = {
            **running_doc,
            "optional_context": candidate_opt,
            "truncation_marker": candidate_marker,
        }
        if len(_canonical_utf8(candidate_doc)) <= context_budget_bytes:
            packed_opt = candidate_opt
            kept_ids = candidate_kept
        else:
            budget_exhausted = True
            dropped_ids.append(item_id)

    final_marker = {
        "dropped_item_ids": dropped_ids,
        "kept_item_ids": kept_ids,
        "truncated": len(dropped_ids) > 0,
    }
    final_doc = {
        **running_doc,
        "optional_context": packed_opt,
        "truncation_marker": final_marker,
    }
    raw_bytes = _canonical_utf8(final_doc)
    pack_dig = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
    return CompiledStepPackResult(
        gate_output="SATISFIED",
        reason_code="OK",
        detail="Canonical StepPack compiled deterministically within UTF-8 byte budget",
        step_pack_digest=pack_dig,
        compiler_digest=compute_compiler_digest(compiler_version),
        canonical_bytes=raw_bytes,
        anchors=mandatory_items,
        mandatory_bytes=mandatory_exact_bytes,
        computed_lane=computed_lane.value,
        required_phases=req_phases,
        selected_context_items=tuple(kept_ids),
        dropped_context_items=tuple(dropped_ids),
        truncation_marker=final_marker,
        agent_lane_ignored=agent_ignored,
    )


def resume_canonical_step_pack(
    *,
    phase: str,
    task_ref: str,
    provenance: StateBindingProvenance,
    pinned_skills: Sequence[str],
    context_budget_bytes: int,
    spec_anchor_digest: str,
    requirement_refs: Sequence[str] = (),
    obligation_refs: Sequence[str] = (),
    verification_step_refs: Sequence[str] = (),
    decision_approval_refs: Sequence[str] = (),
    transcript_only_authority: bool = False,
    expected_objective_revision: Optional[str] = None,
    compiler_version: str = DEFAULT_COMPILER_VERSION,
) -> Tuple[CompiledStepPackResult, bool]:
    """Recompute StepPack strictly from canonical state/provenance ignoring any deleted transcript."""
    if transcript_only_authority:
        res = CompiledStepPackResult(
            gate_output="MISSING",
            reason_code="TRANSCRIPT_ONLY_AUTHORITY_REJECTED",
            detail="Transcript cannot supply canonical resume authority (PD-CH4-007)",
        )
        return res, False
    if (
        provenance.status == "SOURCED"
        and provenance.binding is not None
        and expected_objective_revision is not None
        and provenance.binding.objective_revision != expected_objective_revision
    ):
        res = CompiledStepPackResult(
            gate_output="MISSING",
            reason_code="STALE_MANDATORY_OBJECTIVE_ANCHOR",
            detail=(
                f"Expected objective_revision={expected_objective_revision!r}, "
                f"got {provenance.binding.objective_revision!r}"
            ),
        )
        return res, False
    res = compile_canonical_step_pack(
        phase=phase,
        task_ref=task_ref,
        provenance=provenance,
        pinned_skills=pinned_skills,
        context_budget_bytes=context_budget_bytes,
        compiler_version=compiler_version,
        requirement_refs=requirement_refs,
        obligation_refs=obligation_refs,
        verification_step_refs=verification_step_refs,
        decision_approval_refs=decision_approval_refs,
        spec_anchor_digest=spec_anchor_digest,
    )
    return res, res.gate_output == "SATISFIED"


def project_proportional_ceremony(
    *,
    lane_inputs: Mapping[str, Any],
    policy_floor: Optional[str] = None,
    defect_origin_phase: str = "P2",
    replay_start_phase: str = "P2",
    contract_tests_present: bool = True,
    registry_authority: Optional[RegistryAuthority] = None,
) -> Tuple[str, Tuple[str, ...], Optional[GateOutput], Optional[GateOutput]]:
    """Compute F4 lane, scale phases, and optionally produce PD-CH2-060 / PD-CH3-009 verdicts."""
    sanitized = {k: v for k, v in lane_inputs.items() if k != "agent_selected_lane"}
    computed = compute_lane(sanitized, policy_floor=policy_floor)
    phases = LANE_STEPS[computed]

    g_060: Optional[GateOutput] = None
    g_009: Optional[GateOutput] = None
    if registry_authority is not None:
        g_060 = evaluate(
            "PD-CH2-060",
            {
                "phase_order": list(phases),
                "defect_origin_phase": defect_origin_phase,
                "replay_start_phase": replay_start_phase,
            },
            authority=registry_authority,
        )
        g_009 = evaluate(
            "PD-CH3-009",
            {
                "flow_identity": f"steppack-lane-{computed.value}",
                "contract_tests_present": contract_tests_present,
                "computed_lane": LANE_TO_CANONICAL_LANE_NAME[computed],
                "agent_selected_lane": False,  # ignored if caller attempted override
            },
            authority=registry_authority,
        )
    return computed.value, phases, g_060, g_009


class QuestionBatchTracker:
    """Enforces integer question budget while never suppressing mandatory human blockers."""

    def __init__(
        self,
        *,
        question_budget: int = DEFAULT_QUESTION_BATCH_CAP,
        max_open_blockers: int = MAX_OPEN_BLOCKERS,
    ) -> None:
        if type(question_budget) is not int or question_budget < 0:
            raise ValueError("question_budget must be non-negative int")
        if type(max_open_blockers) is not int or max_open_blockers < 0:
            raise ValueError("max_open_blockers must be non-negative int")
        self.question_budget = question_budget
        self.max_open_blockers = max_open_blockers
        self.questions_asked = 0
        self.open_blockers: List[str] = []

    def submit_batch(
        self,
        *,
        non_blocking_count: int,
        blocking_question_ids: Sequence[str] = (),
        treated_as_complete: bool = False,
        registry_authority: Optional[RegistryAuthority] = None,
    ) -> Dict[str, Any]:
        """Record question batch against cap; blocking human decisions cannot be capped away."""
        self.questions_asked += max(0, int(non_blocking_count))
        for bq in blocking_question_ids:
            if bq not in self.open_blockers:
                self.open_blockers.append(bq)

        over_budget = self.questions_asked > self.question_budget
        has_open_blockers = len(self.open_blockers) > 0
        blockers_digest = (
            f"sha256:{hashlib.sha256(_canonical_utf8(sorted(self.open_blockers))).hexdigest()}"
            if has_open_blockers
            else None
        )
        # Mandatory blocking questions ALWAYS stay open; cap exhaustion does NOT waive them
        effective_status = "BLOCKED_ON_HUMAN" if has_open_blockers else ("OVER_BUDGET" if over_budget else "OK")

        g_063: Optional[GateOutput] = None
        g_012: Optional[GateOutput] = None
        if registry_authority is not None:
            g_063 = evaluate(
                "PD-CH2-063",
                {
                    "questions_asked": self.questions_asked,
                    "question_budget": self.question_budget,
                    "open_blockers_digest": blockers_digest or "",
                    "treated_as_complete": bool(treated_as_complete),
                },
                authority=registry_authority,
            )
            g_012 = evaluate(
                "PD-CH3-012",
                {
                    "human_decision_required": has_open_blockers,
                    "decision_suppressed_by_cap": False,
                    "interruption_budget_exceeded": bool(over_budget),
                },
                authority=registry_authority,
            )
        return {
            "effective_status": effective_status,
            "open_blockers": list(self.open_blockers),
            "open_blockers_digest": blockers_digest,
            "over_budget": over_budget,
            "pd_ch2_063": g_063,
            "pd_ch3_012": g_012,
            "question_budget": self.question_budget,
            "questions_asked": self.questions_asked,
        }


def evaluate_clarification_scope_from_state(
    state: S.EngineeringState,
    *,
    decision_id: str,
    scope_changed: bool,
    human_confirmed: bool,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    """Produce PD-CH3-003 verdict from real canonical Decision records in EngineeringState."""
    dec = state.decisions.get(decision_id) if hasattr(state, "decisions") and state.decisions else None
    recorded = dec is not None
    return evaluate(
        "PD-CH3-003",
        {
            "scope_changed": scope_changed,
            "canonical_decision_recorded": recorded,
            "human_confirmed": human_confirmed,
        },
        authority=registry_authority,
    )


def evaluate_work_type_projection_from_state(
    state: S.EngineeringState,
    *,
    decision_id: str,
    projected_work_type: str,
    agent_override_attempted: bool,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    """Produce PD-CH3-007 verdict from canonical Decision & DecisionOutcome in EngineeringState."""
    dec = state.decisions.get(decision_id) if hasattr(state, "decisions") and state.decisions else None
    outcome = (
        state.decision_outcomes.get(decision_id)
        if hasattr(state, "decision_outcomes") and state.decision_outcomes
        else None
    )
    if dec is not None and outcome is not None:
        outcome_str = f"{dec.selected_option_id}:{outcome.outcome_status}"
    else:
        outcome_str = ""
    return evaluate(
        "PD-CH3-007",
        {
            "canonical_decision_outcome": outcome_str,
            "projected_work_type": projected_work_type,
            "agent_override_attempted": agent_override_attempted,
        },
        authority=registry_authority,
    )


def evaluate_clarification_authorized_outcome_from_state(
    state: S.EngineeringState,
    *,
    decision_id: str,
    clarification_id: str,
    is_model_inference: bool,
    is_silent: bool,
    registry_authority: RegistryAuthority,
) -> GateOutput:
    """Produce PD-CH3-018 verdict from canonical Decision & DecisionOutcome in EngineeringState."""
    dec = state.decisions.get(decision_id) if hasattr(state, "decisions") and state.decisions else None
    outcome = (
        state.decision_outcomes.get(decision_id)
        if hasattr(state, "decision_outcomes") and state.decision_outcomes
        else None
    )
    if dec is not None and outcome is not None:
        auth_dig = str(S.digest("sclass/decision-outcome/v1", outcome))
        resolver = str(dec.created_by)
    else:
        auth_dig = ""
        resolver = ""
    return evaluate(
        "PD-CH3-018",
        {
            "clarification_id": clarification_id,
            "authorized_outcome_digest": auth_dig,
            "resolver_identity": resolver,
            "is_model_inference": is_model_inference,
            "is_silent": is_silent,
        },
        authority=registry_authority,
    )


@dataclass(frozen=True)
class GuidanceResource:
    """Bounded, versioned guidance projection subordinate to canonical policy/kernel."""

    resource_id: str
    version: str
    content: str
    ref_ids: Tuple[str, ...]
    conflicts_with_policy: bool = False


class GuidanceResourceRegistry:
    """Stores bounded versioned guidance resources and produces PD-CH7-008 gate verdicts."""

    def __init__(
        self,
        *,
        max_bytes: int = MAX_GUIDANCE_RESOURCE_BYTES,
        max_refs: int = MAX_GUIDANCE_RESOURCE_REFS,
    ) -> None:
        self.max_bytes = max_bytes
        self.max_refs = max_refs
        self._resources: Dict[str, GuidanceResource] = {}

    def register(
        self,
        res: GuidanceResource,
        *,
        registry_authority: RegistryAuthority,
    ) -> GateOutput:
        versioned = isinstance(res.version, str) and bool(res.version.strip())
        content_bytes = len(res.content.encode("utf-8"))
        bounded = content_bytes <= self.max_bytes and len(res.ref_ids) <= self.max_refs
        subordinate = not res.conflicts_with_policy
        verdict = evaluate(
            "PD-CH7-008",
            {
                "versioned": versioned,
                "bounded": bounded,
                "subordinate_to_policy_and_kernel": subordinate,
            },
            authority=registry_authority,
        )
        if verdict.state != GateState.SATISFIED:
            if not subordinate:
                verdict = GateOutput(
                    state=verdict.state,
                    must_id=verdict.must_id,
                    detail=f"POLICY_SUBORDINATION_CONFLICT: resource '{res.resource_id}' conflicts with frozen policy ({verdict.detail})",
                )
            elif not versioned:
                verdict = GateOutput(
                    state=verdict.state,
                    must_id=verdict.must_id,
                    detail=f"UNVERSIONED_GUIDANCE_RESOURCE: resource '{res.resource_id}' must declare a non-empty version ({verdict.detail})",
                )
            elif not bounded:
                verdict = GateOutput(
                    state=verdict.state,
                    must_id=verdict.must_id,
                    detail=f"RESOURCE_BOUND_EXCEEDED: resource '{res.resource_id}' exceeds byte/ref cap ({verdict.detail})",
                )
        if verdict.state == GateState.SATISFIED:
            self._resources[res.resource_id] = res
        return verdict


def compile_step_pack_for_mcp(
    *,
    phase: str,
    task_ref: str,
    provenance: StateBindingProvenance,
    state: Optional[S.EngineeringState],
    pinned_skills: Sequence[str],
    context_budget_bytes: int = 8192,
) -> Dict[str, Any]:
    """Adapter callback wired into MCPWireRouter.set_step_pack_compiler."""
    req_refs = sorted(state.requirements.keys()) if state and getattr(state, "requirements", None) else ["REQ-1"]
    obl_refs = (
        sorted(state.obligations._obligations.keys())
        if state and getattr(state, "obligations", None) and hasattr(state.obligations, "_obligations")
        else ["OBL-1"]
    )
    spec_anchor = str(provenance.binding.target_snapshot_digest) if provenance.binding else ""
    res = compile_canonical_step_pack(
        phase=phase,
        task_ref=task_ref,
        provenance=provenance,
        pinned_skills=pinned_skills,
        context_budget_bytes=context_budget_bytes,
        requirement_refs=req_refs,
        obligation_refs=obl_refs,
        verification_step_refs=("pytest",),
        decision_approval_refs=sorted(state.approval_records.keys()) if state and getattr(state, "approval_records", None) else (),
        spec_anchor_digest=spec_anchor,
    )
    return {
        "canonical_bytes_hex": res.canonical_bytes.hex() if res.canonical_bytes else None,
        "computed_lane": res.computed_lane,
        "detail": res.detail,
        "gate_output": res.gate_output,
        "mandatory_bytes": res.mandatory_bytes,
        "overflowed_anchor": res.overflowed_anchor,
        "reason_code": res.reason_code,
        "required_phases": list(res.required_phases),
        "step_pack_digest": res.step_pack_digest,
    }
