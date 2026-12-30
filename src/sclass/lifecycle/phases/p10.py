"""P10 Delivery & Release phase pack (WI-250: PD-CH2-053, R34-05/06, DEBT-15).

Derives the release verdict strictly from canonical state.release_evaluations[release_id].verdict
(READY -> ALLOW; BLOCKED / NOT_EVALUABLE / missing -> DENIED) and verifies release policy_version
and target_snapshot bindings against current canonical state (SD-12).
"""
from __future__ import annotations

from typing import Any, Mapping, Tuple

import sclass_semantics_v6_0_1 as S

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


from sclass.lifecycle.kernel_view import (
    _digest_str,
    derive_release_bindings as _derive_release_bindings,
    derive_release_verdict as _derive_release_verdict,
)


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

    Enforces SD-12 (policy_version & target_snapshot binding check), DEBT-15 (non-empty provenance
    fails closed), and R34-05/06 (combined DENIED maps to GateState.MISSING with explain.combined="DENIED").
    """
    registry_verdict, raw_verdict = _derive_release_verdict(state, release_id)
    bindings = _derive_release_bindings(state, release_id)
    ev: dict[str, Any] = {
        "kernel_release_evaluation": registry_verdict,
        "product_checks_pass": product_checks_pass,
        "detail": detail,
        **bindings,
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
            "bindings": bindings,
            "explain": explain,
            "provenance_empty": len(provenance) == 0,
        },
    )
