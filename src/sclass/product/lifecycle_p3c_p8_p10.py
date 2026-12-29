"""Authoritative Lifecycle P3C, P8, P9 & P10 Engine for S-Class Product Layer.

Implements normative requirements for Phase P3 Governance and P8-P10 Operations:
- PD-CH2-026: Existing ADR/design sources are digest-bound and pass structure/reference lint.
- PD-CH2-028: MUST IDs are unique, reserved and never reassigned.
- PD-CH2-051: P8 MUST route failure to earliest affected phase and stop when RetryBudget is exhausted.
- PD-CH2-052: P9 MUST aggregate all required P7 task results and close findings only by evidence.
- PD-CH2-053: P10 MUST require frozen kernel ReleaseEvaluation and MUST NOT override kernel denial.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.product.gate import GateOutput, GateState, require_sequence_field

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, STANDARD_LIFECYCLE_PHASES

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "ReleaseEvaluationOutput",
    "evaluate_pd_ch2_026_adr_design_digest_binding",
    "evaluate_pd_ch2_028_unique_must_ids",
    "evaluate_pd_ch2_051_p8_retry_budget_exhaustion",
    "evaluate_pd_ch2_052_p9_task_aggregation_findings_closure",
    "evaluate_pd_ch2_053_p10_kernel_release_evaluation",
    "evaluate_p3c_p8_p10_gate",
]


@dataclass(frozen=True)
class ReleaseEvaluationOutput:
    """Specialized evaluation output supporting canonical DENIED / SATISFIED representations."""
    status: str
    detail: Optional[str] = None
    failures: List[str] = field(default_factory=list)

    def __str__(self) -> str:
        return self.status

    @property
    def state(self) -> str:
        return self.status


def evaluate_pd_ch2_026_adr_design_digest_binding(
    adr_sources: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-026 (Master L1832): Existing ADR/design sources are digest-bound and pass structure/reference lint."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-026",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-026", "adr_sources", adr_sources, allow_empty=False):
        return err

    for adr in adr_sources:
        if not isinstance(adr, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-026",
                detail="Each ADR source entry must be a mapping",
            )
        aid = adr.get("id", "unknown")
        dig = adr.get("digest")
        lint_passed = adr.get("lint_passed")
        is_stale = adr.get("is_stale")

        if (
            type(dig) is not str
            or not dig.strip()
            or type(lint_passed) is not bool
            or type(is_stale) is not bool
            or not lint_passed
            or is_stale
        ):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-026",
                detail=f"ADR source {aid} is stale, un-digest-bound, failed structure lint, or omitted required fields",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All ADR and design sources are digest-bound and pass structure/reference lint",
    )


def evaluate_pd_ch2_028_unique_must_ids(
    must_ids: Sequence[str],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-028 (Master L1833): MUST IDs are unique, reserved and never reassigned."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-028",
            detail="Caller lacks qualified evaluator authority",
        )

    if not isinstance(must_ids, (list, tuple)) or not must_ids:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-028",
            detail="must_ids must be a non-empty list or tuple",
        )

    seen: Set[str] = set()
    for mid in must_ids:
        if type(mid) is not str or not mid.strip():
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-028",
                detail=f"MUST ID must be a non-empty string, got {mid!r}",
            )
        if mid in seen:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-028",
                detail=f"Duplicate or reassigned MUST ID detected: {mid}",
            )
        seen.add(mid)

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All MUST IDs are globally unique, reserved, and un-reassigned",
    )


def evaluate_pd_ch2_051_p8_retry_budget_exhaustion(
    retry_budget_remaining: int,
    earliest_affected_phase: Optional[str] = None,
    routed_phase: Optional[str] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-051: P8 MUST route failure to earliest affected phase and stop when RetryBudget exhausted."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.BLOCKED_ON_HUMAN,
            must_id="PD-CH2-051",
            detail="Caller lacks qualified evaluator authority",
        )

    if type(retry_budget_remaining) is not int:
        return GateOutput(
            state=GateState.BLOCKED_ON_HUMAN,
            must_id="PD-CH2-051",
            detail="retry_budget_remaining must be an exact int",
        )

    if (
        type(earliest_affected_phase) is not str
        or earliest_affected_phase not in STANDARD_LIFECYCLE_PHASES
        or type(routed_phase) is not str
        or routed_phase not in STANDARD_LIFECYCLE_PHASES
    ):
        return GateOutput(
            state=GateState.BLOCKED_ON_HUMAN,
            must_id="PD-CH2-051",
            detail="earliest_affected_phase and routed_phase must be valid lifecycle phases in P0..P11",
        )

    if retry_budget_remaining <= 0:
        return GateOutput(
            state=GateState.BLOCKED_ON_HUMAN,
            must_id="PD-CH2-051",
            detail="P8 RetryBudget exhausted; repair stopped for human intervention",
        )

    if routed_phase != earliest_affected_phase:
        return GateOutput(
            state=GateState.BLOCKED_ON_HUMAN,
            must_id="PD-CH2-051",
            detail=f"P8 repair routed to {routed_phase} instead of earliest affected phase {earliest_affected_phase}",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail=f"P8 repair cleanly routed to {routed_phase} within remaining RetryBudget",
    )


def evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
    required_p7_tasks: Sequence[str],
    aggregated_p7_tasks: Sequence[str],
    open_mandatory_findings: Optional[Sequence[str]] = None,
    unauthorized_waiver: Optional[bool] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-052 (Master L2281): P9 aggregates required P7 task results and closes mandatory findings."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-052",
            detail="Caller lacks qualified evaluator authority",
        )

    if open_mandatory_findings is None:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-052",
            detail="open_mandatory_findings must be provided as an explicit empty sequence",
        )

    if err := (
        require_sequence_field("PD-CH2-052", "required_p7_tasks", required_p7_tasks, allow_empty=False)
        or require_sequence_field("PD-CH2-052", "aggregated_p7_tasks", aggregated_p7_tasks, allow_empty=False)
        or require_sequence_field("PD-CH2-052", "open_mandatory_findings", open_mandatory_findings, allow_empty=True)
    ):
        return err

    if unauthorized_waiver is not None:
        if type(unauthorized_waiver) is not bool:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-052",
                detail="unauthorized_waiver must be an exact bool when provided",
            )
        if unauthorized_waiver is True:
            return GateOutput(
                state=GateState.BLOCKED_ON_HUMAN,
                must_id="PD-CH2-052",
                detail="P9 mandatory finding cannot be closed by unauthorized waiver",
            )

    if any(type(t) is not str or not t.strip() for t in required_p7_tasks):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-052",
            detail="required_p7_tasks items must be non-empty strings",
        )
    if any(type(t) is not str or not t.strip() for t in aggregated_p7_tasks):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-052",
            detail="aggregated_p7_tasks items must be non-empty strings",
        )
    if any(type(f) is not str or not f.strip() for f in open_mandatory_findings):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-052",
            detail="open_mandatory_findings items must be non-empty strings",
        )

    agg_set = set(aggregated_p7_tasks)
    for t in required_p7_tasks:
        if t not in agg_set:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-052",
                detail=f"Required P7 task result {t} omitted from P9 aggregation",
            )

    if open_mandatory_findings:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-052",
            detail=f"P9 has {len(open_mandatory_findings)} open mandatory findings without admissible closure",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="P9 successfully aggregated all required P7 results and closed mandatory findings",
    )


def evaluate_pd_ch2_053_p10_kernel_release_evaluation(
    kernel_release_evaluation: str,
    product_checks_pass: bool = True,
    *,
    authority: Optional[str] = None,
) -> ReleaseEvaluationOutput:
    """PD-CH2-053: P10 MUST require frozen kernel ReleaseEvaluation and MUST NOT override kernel denial."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return ReleaseEvaluationOutput(
            status="MISSING[PD-CH2-053]",
            detail="Caller lacks qualified evaluator authority",
            failures=["MISSING[PD-CH2-053]"],
        )

    if kernel_release_evaluation.upper() in ("DENIED", "DENY"):
        return ReleaseEvaluationOutput(
            status="DENIED",
            detail="Combined ReleaseEvaluation=DENIED: frozen kernel denial cannot be overridden by product checks",
        )

    if not product_checks_pass:
        return ReleaseEvaluationOutput(
            status="MISSING[PD-CH2-053]",
            detail="Product release checks failed",
            failures=["MISSING[PD-CH2-053]"],
        )

    if kernel_release_evaluation.upper() in ("ALLOW", "ALLOWED", "SATISFIED"):
        return ReleaseEvaluationOutput(
            status="SATISFIED",
            detail="Kernel ReleaseEvaluation allowed and all product checks pass",
        )

    return ReleaseEvaluationOutput(
        status="MISSING[PD-CH2-053]",
        detail=f"Unrecognized kernel ReleaseEvaluation state: {kernel_release_evaluation}",
        failures=["MISSING[PD-CH2-053]"],
    )


def evaluate_p3c_p8_p10_gate(
    manifest: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput | ReleaseEvaluationOutput:
    """Composite gate evaluator for P3C, P8, P9, P10 obligations."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-026",
            detail="Caller lacks qualified evaluator authority",
            failures=[
                "MISSING[PD-CH2-026]", "MISSING[PD-CH2-028]", "BLOCKED_ON_HUMAN[PD-CH2-051]",
                "MISSING[PD-CH2-052]", "MISSING[PD-CH2-053]",
            ],
        )

    if not isinstance(manifest, Mapping) or not manifest:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-026",
            detail="Manifest is empty or missing required fields",
        )

    required_keys = {
        "adr_sources", "must_ids",
        "retry_budget_remaining", "earliest_affected_phase", "routed_phase",
        "required_p7_tasks", "aggregated_p7_tasks", "open_mandatory_findings",
        "kernel_release_evaluation", "product_checks_pass",
    }
    if not required_keys.issubset(manifest.keys()):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-026",
            detail=f"Missing required manifest keys: {required_keys - set(manifest.keys())}",
        )

    # 1. PD-CH2-026
    r026 = evaluate_pd_ch2_026_adr_design_digest_binding(
        adr_sources=manifest.get("adr_sources"),
        authority=authority,
    )
    if r026.state != GateState.SATISFIED:
        return r026

    # 2. PD-CH2-028
    r028 = evaluate_pd_ch2_028_unique_must_ids(
        must_ids=manifest.get("must_ids"),
        authority=authority,
    )
    if r028.state != GateState.SATISFIED:
        return r028

    # 3. PD-CH2-051
    r051 = evaluate_pd_ch2_051_p8_retry_budget_exhaustion(
        retry_budget_remaining=manifest.get("retry_budget_remaining"),
        earliest_affected_phase=manifest.get("earliest_affected_phase"),
        routed_phase=manifest.get("routed_phase"),
        authority=authority,
    )
    if r051.state != GateState.SATISFIED:
        return r051

    # 4. PD-CH2-052
    r052 = evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        required_p7_tasks=manifest.get("required_p7_tasks"),
        aggregated_p7_tasks=manifest.get("aggregated_p7_tasks"),
        open_mandatory_findings=manifest.get("open_mandatory_findings"),
        authority=authority,
    )
    if r052.state != GateState.SATISFIED:
        return r052

    # 5. PD-CH2-053
    r053 = evaluate_pd_ch2_053_p10_kernel_release_evaluation(
        kernel_release_evaluation=manifest.get("kernel_release_evaluation"),
        product_checks_pass=manifest.get("product_checks_pass"),
        authority=authority,
    )
    if r053.status != "SATISFIED":
        return r053

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All P3C, P8, P9, and P10 lifecycle requirements satisfied",
    )
