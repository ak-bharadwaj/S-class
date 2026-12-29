"""P4 Decomposition & Work Graph phase pack (WI-210: PD-CH2-029, 031, 032)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput


def run_p4(
    *,
    lane_type: str,
    task_units: int,
    task_count: int,
    graph_edges: Mapping[str, Sequence[str]],
    tasks: Sequence[Mapping[str, Any]],
    total_units: int | None = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 3 P4 MUSTs strictly through registry.evaluate."""
    cap_ev: dict[str, Any] = {"lane_type": lane_type, "task_units": task_units, "task_count": task_count}
    if total_units is not None:
        cap_ev["total_units"] = total_units
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-029", cap_ev),
        ("PD-CH2-031", {"graph_edges": graph_edges}),
        ("PD-CH2-032", {"tasks": tasks}),
    ]
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ev, authority=authority)) for mid, ev in checks
    ]
    return PhaseResult(
        phase="P4",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts={"lane_type": lane_type, "task_count": task_count},
    )
