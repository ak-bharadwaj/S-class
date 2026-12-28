"""P10 Delivery & Release phase pack (WI-250: PD-CH2-053, R34-05/06, DEBT-15)."""
from __future__ import annotations

from typing import Any, Mapping, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


def run_p10(
    *,
    kernel_release_evaluation: str,
    product_checks_pass: bool = True,
    detail: str = "",
    provenance: Tuple[Any, ...] = (),
    authority: object | None,
) -> PhaseResult:
    """Evaluate PD-CH2-053 strictly through registry.evaluate.

    Enforces DEBT-15 (non-empty provenance fails closed) and R34-05/06
    (combined DENIED maps to GateState.MISSING with explain.combined="DENIED").
    """
    ev: Mapping[str, Any] = {
        "kernel_release_evaluation": kernel_release_evaluation,
        "product_checks_pass": product_checks_pass,
        "detail": detail,
    }
    raw_out = evaluate_must("PD-CH2-053", ev, authority=authority)
    outputs: Tuple[Tuple[str, GateOutput], ...] = (("PD-CH2-053", raw_out),)
    agg = aggregate_phase_state(outputs)
    explain = dict(raw_out.explain)
    if agg is GateState.MISSING:
        explain.setdefault("combined", "DENIED")
        explain.setdefault("action_result", "BLOCKED")
    if provenance:
        agg = GateState.MISSING
        explain["debt_15_provenance"] = "NON_EMPTY_PROVENANCE_DENIED"
    return PhaseResult(
        phase="P10",
        state=agg,
        gate_outputs=outputs,
        artifacts={
            "explain": explain,
            "provenance_empty": len(provenance) == 0,
        },
    )
