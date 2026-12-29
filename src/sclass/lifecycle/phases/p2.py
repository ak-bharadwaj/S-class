"""P2 Requirements & Acceptance phase pack (WI-200: PD-F1-004)."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


def run_p2(
    *,
    requirements: Sequence[Mapping[str, Any]],
    f1_004_evidence: Mapping[str, Any],
    question_budget_remaining: Optional[int] = None,
    open_high_impact_questions: Optional[int] = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate P2 executable spec adequacy (PD-F1-004) and question-budget gating."""
    if question_budget_remaining is not None and (
        type(question_budget_remaining) is not int or question_budget_remaining < 0
    ):
        raise ValueError("question_budget_remaining must be a non-negative int")
    if open_high_impact_questions is not None and (
        type(open_high_impact_questions) is not int or open_high_impact_questions < 0
    ):
        raise ValueError("open_high_impact_questions must be a non-negative int")
    outputs: list[Tuple[str, GateOutput]] = [
        ("PD-F1-004", evaluate_must("PD-F1-004", f1_004_evidence, authority=authority)),
    ]
    state = aggregate_phase_state(outputs)
    if question_budget_remaining is None or open_high_impact_questions is None:
        state = GateState.MISSING
    else:
        if state is GateState.SATISFIED and open_high_impact_questions > 0:
            state = GateState.BLOCKED_ON_HUMAN
        if open_high_impact_questions > question_budget_remaining:
            state = GateState.MISSING
    return PhaseResult(
        phase="P2",
        state=state,
        gate_outputs=tuple(outputs),
        artifacts={
            "requirements": [dict(r) for r in requirements],
            "question_budget_remaining": question_budget_remaining,
            "open_high_impact_questions": open_high_impact_questions,
        },
    )
