"""P10 Delivery & Release phase pack (WI-250: PD-CH2-053, R34-05/06, DEBT-15).

Derives the release verdict strictly from canonical state.release_evaluations[release_id].verdict
(READY -> ALLOW; BLOCKED / NOT_EVALUABLE / missing -> DENIED). Never accepts a free-string verdict.
"""
from __future__ import annotations

from typing import Any, Mapping, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


def _derive_release_verdict(state: Any, release_id: str) -> Tuple[str, str]:
    """Map canonical state.release_evaluations[release_id].verdict to (registry_verdict, raw_verdict)."""
    if state is None or type(release_id) is not str or not release_id:
        return "DENIED", "MISSING"
    evals = state.release_evaluations
    rel_eval = evals.get(release_id) if hasattr(evals, "get") else None
    if rel_eval is None:
        return "DENIED", "MISSING"
    verdict = getattr(rel_eval, "verdict", None)
    verdict_val = verdict.value if hasattr(verdict, "value") else str(verdict)
    if verdict_val == "READY":
        return "ALLOW", "READY"
    if verdict_val in ("BLOCKED", "NOT_EVALUABLE"):
        return "DENIED", verdict_val
    return "DENIED", f"UNKNOWN:{verdict_val}"


def run_p10(
    *,
    state: Any,
    release_id: str,
    product_checks_pass: bool = True,
    detail: str = "",
    provenance: Tuple[Any, ...] = (),
    authority: object | None,
) -> PhaseResult:
    """Evaluate PD-CH2-053 strictly through registry.evaluate using canonical release evaluation state.

    Enforces DEBT-15 (non-empty provenance fails closed) and R34-05/06
    (combined DENIED maps to GateState.MISSING with explain.combined="DENIED").
    """
    registry_verdict, raw_verdict = _derive_release_verdict(state, release_id)
    ev: Mapping[str, Any] = {
        "kernel_release_evaluation": registry_verdict,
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
    if raw_verdict == "MISSING":
        explain["reason"] = "MISSING_RELEASE_EVALUATION"
    if provenance:
        agg = GateState.MISSING
        explain["debt_15_provenance"] = "NON_EMPTY_PROVENANCE_DENIED"
    return PhaseResult(
        phase="P10",
        state=agg,
        gate_outputs=outputs,
        artifacts={
            "release_id": release_id,
            "kernel_verdict": raw_verdict,
            "explain": explain,
            "provenance_empty": len(provenance) == 0,
        },
    )
