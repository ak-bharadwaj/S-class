"""P8 Diagnosis & Bounded Repair phase pack (WI-230: PD-CH2-051)."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput


def latest_retry_budget(state: Any, budget_id: str) -> Any | None:
    """Return the highest-version RetryBudget slot for budget_id (handles @vN slots)."""
    prefix = f"{budget_id}@v"
    matches = [
        rb for key, rb in state.retry_budgets.items()
        if key == budget_id or (type(key) is str and key.startswith(prefix))
    ]
    if not matches:
        return None
    return max(matches, key=lambda rb: rb.version)


def run_p8(
    *,
    retry_budget_remaining: Optional[int],
    earliest_affected_phase: Optional[str] = None,
    routed_phase: Optional[str] = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate PD-CH2-051 strictly through registry.evaluate."""
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-051", {
            "retry_budget_remaining": retry_budget_remaining,
            "earliest_affected_phase": earliest_affected_phase,
            "routed_phase": routed_phase,
        }),
    ]
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ev, authority=authority)) for mid, ev in checks
    ]
    return PhaseResult(
        phase="P8",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts={
            "retry_budget_remaining": retry_budget_remaining,
            "earliest_affected_phase": earliest_affected_phase,
            "routed_phase": routed_phase,
        },
    )
