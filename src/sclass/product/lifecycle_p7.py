"""Authoritative Lifecycle P7 Verification Engine for S-Class Product Layer.

Implements normative requirements for Chapter 2 Phase P7 Verification & Evidence Governance:
- PD-CH2-041: Verification evidence MUST bind frozen evidence identity and current target/step.
- PD-CH2-042: Required adapter results MUST come from qualified F10 adapters.
- PD-CH2-043: Independence MUST meet F4 depth-derived floor.
- PD-CH2-044: Freshness MUST use frozen predicate at recorded evaluation instant.
- PD-CH2-045: Closure MUST be kernel-owned; per-task results use F5 schema and feed P9/P10.
- PD-CH2-050: P7 MUST reject nondeterministic test reruns; same inputs with [PASS, FAIL] -> non-SATISFIED.
"""
from __future__ import annotations

from typing import Any, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.product.gate import GateOutput, GateState, require_bool_field, require_sequence_field

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "evaluate_pd_ch2_041_evidence_binding",
    "evaluate_pd_ch2_042_adapter_qualification",
    "evaluate_pd_ch2_043_independence_floor",
    "evaluate_pd_ch2_044_freshness_predicate",
    "evaluate_pd_ch2_045_closure_ownership",
    "evaluate_pd_ch2_050_deterministic_rerun",
    "evaluate_p7_gate",
]


def evaluate_pd_ch2_041_evidence_binding(
    evidence_identity_bound: bool,
    current_target_bound: bool,
    current_step_bound: bool,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-041: Verification evidence MUST bind frozen evidence identity and current target/step."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-041",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := (
        require_bool_field("PD-CH2-041", "evidence_identity_bound", evidence_identity_bound)
        or require_bool_field("PD-CH2-041", "current_target_bound", current_target_bound)
        or require_bool_field("PD-CH2-041", "current_step_bound", current_step_bound)
    ):
        return err

    if not (evidence_identity_bound and current_target_bound and current_step_bound):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-041",
            detail="Missing frozen evidence identity, current target, or current step binding",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Verification evidence cleanly bound to frozen identity, target, and step",
    )


def evaluate_pd_ch2_042_adapter_qualification(
    adapter_name: str,
    is_f10_qualified: bool,
    *,
    qualified_adapters: Optional[Collection[str]] = None,
    adapter_digest: Optional[str] = None,
    category: Optional[str] = None,
    phase: Optional[str] = None,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-042: Required adapter results MUST come from qualified F10 adapters."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-042",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_bool_field("PD-CH2-042", "is_f10_qualified", is_f10_qualified):
        return err

    if phase != "P7":
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-042",
            detail=f"PD-CH2-042 requires phase='P7', got {phase!r}",
        )

    if qualified_adapters is not None:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-042",
            detail="Caller override of qualified_adapters is forbidden; authority must come from qualified registry",
        )

    from sclass.qualification.adapter_registry import is_adapter_qualified

    in_registry = is_adapter_qualified(
        adapter_name,
        adapter_digest=adapter_digest,
        category=category,
    )

    if not is_f10_qualified or not in_registry:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-042",
            detail=f"Verification adapter {adapter_name} is unqualified under F10",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail=f"Verification adapter {adapter_name} qualified under F10",
    )


def evaluate_pd_ch2_043_independence_floor(
    independence_level: int,
    required_floor: int,
    *,
    depth: Optional[str] = None,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-043: Independence MUST meet F4 depth-derived floor."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-043",
            detail="Caller lacks qualified evaluator authority",
        )

    if type(independence_level) is not int or type(required_floor) is not int:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-043",
            detail="Arguments must be exact ints",
        )

    if required_floor < 0 or independence_level < 0:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-043",
            detail="independence_level and required_floor must be non-negative integers (>= 0)",
        )

    if depth is not None:
        from sclass.product.f4_lane_selection import INDEPENDENCE_FLOOR_DIMENSIONS, required_independence_dimensions

        if type(depth) is not str or depth not in INDEPENDENCE_FLOOR_DIMENSIONS:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-043",
                detail=f"depth must be an exact str in D0..D5, got {depth!r}",
            )
        min_floor = required_independence_dimensions(depth)
        if required_floor < min_floor:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-043",
                detail=f"required_floor ({required_floor}) weakens B7-R7 floor ({min_floor}) for depth {depth}",
            )

    if required_floor == 0 and depth not in ("D0", "D1"):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-043",
            detail="required_floor=0 is only valid for depth D0/D1 (B7-R7)",
        )

    if independence_level < required_floor:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-043",
            detail=f"Independence floor not met: level {independence_level} < required floor {required_floor}",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail=f"Independence level ({independence_level}) meets depth-derived floor ({required_floor})",
    )


def evaluate_pd_ch2_044_freshness_predicate(
    evidence_digest: str,
    current_code_digest: str,
    recorded_evaluation_instant: Optional[int] = None,
    *,
    evidence_recorded_at: Optional[int] = None,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-044 (Master L2147): Freshness MUST use frozen predicate at recorded evaluation instant."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-044",
            detail="Caller lacks qualified evaluator authority",
        )

    if (
        type(evidence_digest) is not str or not evidence_digest.strip()
        or type(current_code_digest) is not str or not current_code_digest.strip()
        or type(recorded_evaluation_instant) is not int or recorded_evaluation_instant < 0
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-044",
            detail="Arguments require non-empty exact str digests and non-negative exact int recorded_evaluation_instant",
        )

    if evidence_recorded_at is not None and (
        type(evidence_recorded_at) is not int or evidence_recorded_at < 0
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-044",
            detail="evidence_recorded_at must be a non-negative exact int when provided",
        )

    if evidence_recorded_at is not None and evidence_recorded_at > recorded_evaluation_instant:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-044",
            detail="Evidence recorded_at postdates recorded evaluation instant",
        )

    if evidence_digest != current_code_digest:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-044",
            detail="Stale evidence digest: verification evidence does not match current code digest",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Verification evidence freshness verified at recorded evaluation instant",
    )


def evaluate_pd_ch2_045_closure_ownership(
    kernel_closure_result: Optional[str],
    agent_asserts_closure: Optional[bool] = None,
    task_gate_output: Optional[Mapping[str, Any]] = None,
    aggregation_destinations: Optional[Sequence[str]] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-045 (Master L2148, L641, L5858-5895, AppF L10290-10296): kernel closure + F5 schema + P9/P10 feeds."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-045",
            detail="Caller lacks qualified evaluator authority",
        )

    if agent_asserts_closure is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-045",
            detail="agent_asserts_closure must be explicitly False",
        )

    if type(kernel_closure_result) is not str or kernel_closure_result.upper() != "CLOSED":
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-045",
            detail="Agent asserts closure without authoritative kernel result",
        )

    # Validate Master F5 GateOutput schema (L641, L5858-5895)
    f5_allowed_keys = {"state", "failures", "explain"}
    f5_valid_states = {"SATISFIED", "MISSING", "BLOCKED_ON_HUMAN"}
    if (
        not isinstance(task_gate_output, Mapping)
        or set(task_gate_output.keys()) != f5_allowed_keys
        or type(task_gate_output.get("state")) is not str
        or task_gate_output["state"] not in f5_valid_states
        or not isinstance(task_gate_output.get("failures"), (list, tuple))
        or not isinstance(task_gate_output.get("explain"), Mapping)
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-045",
            detail="task_gate_output missing or does not conform to Master F5 GateOutput schema",
        )

    # Validate P9 and P10 aggregation destinations (Master L2148, AppF L10295)
    if (
        not isinstance(aggregation_destinations, Sequence)
        or isinstance(aggregation_destinations, (str, bytes))
        or any(type(d) is not str for d in aggregation_destinations)
        or not {"P9", "P10"}.issubset(set(aggregation_destinations))
    ):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-045",
            detail="aggregation_destinations must include both P9 and P10",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Closure verified under kernel ownership with F5 schema and P9/P10 feeds",
    )


def evaluate_pd_ch2_050_deterministic_rerun(
    rerun_results: Sequence[str],
    rerun_cap: Optional[int] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-050 (Master L2149, L4363, R34-09): P7 rejects nondeterministic reruns; >=2 unless rerun_cap==0."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-050",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-050", "rerun_results", rerun_results, allow_empty=False):
        return err

    if rerun_cap is not None and (type(rerun_cap) is not int or rerun_cap < 0):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-050",
            detail="rerun_cap must be a non-negative exact int when provided",
        )

    if any(type(r) is not str or r.strip().upper() not in ("PASS", "FAIL", "SATISFIED") for r in rerun_results):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-050",
            detail="rerun_results items must be exact strings in {'PASS', 'FAIL', 'SATISFIED'}",
        )

    min_required = 1 if rerun_cap == 0 else 2
    if len(rerun_results) < min_required:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-050",
            detail=f"At least {min_required} rerun results required, got {len(rerun_results)}",
        )

    normalized = [r.strip().upper() for r in rerun_results]
    if len(set(normalized)) > 1:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-050",
            detail=f"Nondeterministic rerun results across identical inputs: {list(rerun_results)}",
        )

    if any(r not in ("PASS", "SATISFIED") for r in normalized):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-050",
            detail=f"Test reruns did not pass: {list(rerun_results)}",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Test execution determinism confirmed across all reruns",
    )


def evaluate_p7_gate(
    manifest: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Composite gate evaluator for Lifecycle P7 verification obligations."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-041",
            detail="Caller lacks qualified evaluator authority",
            failures=[
                "MISSING[PD-CH2-041]", "MISSING[PD-CH2-042]", "MISSING[PD-CH2-043]",
                "MISSING[PD-CH2-044]", "MISSING[PD-CH2-045]", "MISSING[PD-CH2-050]",
            ],
        )

    if not isinstance(manifest, Mapping) or not manifest:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-041",
            detail="Manifest is empty or missing required fields",
        )

    required_keys = {
        "evidence_identity_bound", "current_target_bound", "current_step_bound",
        "adapter_name", "is_f10_qualified",
        "independence_level", "required_floor",
        "evidence_digest", "current_code_digest", "recorded_evaluation_instant",
        "kernel_closure_result", "agent_asserts_closure",
        "rerun_results",
    }
    if not required_keys.issubset(manifest.keys()):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-041",
            detail=f"Missing required manifest keys: {required_keys - set(manifest.keys())}",
        )

    # 1. PD-CH2-041
    r041 = evaluate_pd_ch2_041_evidence_binding(
        evidence_identity_bound=manifest.get("evidence_identity_bound"),
        current_target_bound=manifest.get("current_target_bound"),
        current_step_bound=manifest.get("current_step_bound"),
        authority=authority,
    )
    if r041.state != GateState.SATISFIED:
        return r041

    # 2. PD-CH2-042
    r042 = evaluate_pd_ch2_042_adapter_qualification(
        adapter_name=manifest.get("adapter_name"),
        is_f10_qualified=manifest.get("is_f10_qualified"),
        phase="P7",
        authority=authority,
    )
    if r042.state != GateState.SATISFIED:
        return r042

    # 3. PD-CH2-043
    r043 = evaluate_pd_ch2_043_independence_floor(
        independence_level=manifest.get("independence_level"),
        required_floor=manifest.get("required_floor"),
        authority=authority,
    )
    if r043.state != GateState.SATISFIED:
        return r043

    # 4. PD-CH2-044
    r044 = evaluate_pd_ch2_044_freshness_predicate(
        evidence_digest=manifest.get("evidence_digest"),
        current_code_digest=manifest.get("current_code_digest"),
        recorded_evaluation_instant=manifest.get("recorded_evaluation_instant"),
        evidence_recorded_at=manifest.get("evidence_recorded_at"),
        authority=authority,
    )
    if r044.state != GateState.SATISFIED:
        return r044

    # 5. PD-CH2-045
    r045 = evaluate_pd_ch2_045_closure_ownership(
        kernel_closure_result=manifest.get("kernel_closure_result"),
        agent_asserts_closure=manifest.get("agent_asserts_closure"),
        task_gate_output=manifest.get("task_gate_output"),
        aggregation_destinations=manifest.get("aggregation_destinations"),
        authority=authority,
    )
    if r045.state != GateState.SATISFIED:
        return r045

    # 6. PD-CH2-050
    r050 = evaluate_pd_ch2_050_deterministic_rerun(
        rerun_results=manifest.get("rerun_results"),
        authority=authority,
    )
    if r050.state != GateState.SATISFIED:
        return r050

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All P7 verification evidence and rerun invariants satisfied",
    )
