"""P9 Review & Hardening phase pack (WI-240: PD-CH2-052)."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput, GateState


def run_p9(
    *,
    required_p7_tasks: Sequence[str],
    aggregated_p7_tasks: Sequence[str],
    open_mandatory_findings: Optional[Sequence[str]] = None,
    category7_adapter_available: bool = True,
    advisory_notes: Sequence[str] = (),
    authority: object | None,
) -> PhaseResult:
    """Evaluate PD-CH2-052 strictly through registry.evaluate.

    When category 7 hardening adapter (e.g., Bandit) is unavailable, P9-HARDENING
    is MISSING (never SATISFIED). Elephant/goldfish notes are advisory only.
    """
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-052", {
            "required_p7_tasks": required_p7_tasks,
            "aggregated_p7_tasks": aggregated_p7_tasks,
            "open_mandatory_findings": open_mandatory_findings,
        }),
    ]
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ev, authority=authority)) for mid, ev in checks
    ]
    agg = aggregate_phase_state(outputs)
    hardening_ok = category7_adapter_available is True
    if not hardening_ok and agg is GateState.SATISFIED:
        agg = GateState.MISSING
    return PhaseResult(
        phase="P9",
        state=agg,
        gate_outputs=tuple(outputs),
        artifacts={
            "hardening_ok": hardening_ok,
            "advisory_only": True,
            "advisory_notes": tuple(advisory_notes),
        },
    )
