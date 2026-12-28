"""P3 Domain & Architecture phase pack (WI-210: PD-CH2-013..018, 020..026, 028)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.product.gate import GateOutput


def run_p3(
    *,
    requirements: Sequence[Mapping[str, Any]],
    domain_entities: Sequence[Mapping[str, Any]],
    architecture_elements: Sequence[Mapping[str, Any]],
    material_dependencies: Sequence[Mapping[str, Any]],
    represented_edges: Sequence[Tuple[str, str]],
    domain_model: Mapping[str, Any],
    architecture_record: Mapping[str, Any],
    invariants: Sequence[Mapping[str, Any]],
    constraints: Sequence[Mapping[str, Any]],
    change_surface_boundaries: Sequence[str],
    dependency_edges: Sequence[Tuple[str, str]],
    data_flows: Sequence[Mapping[str, Any]],
    interfaces: Sequence[Mapping[str, Any]],
    has_unknown_contradiction: bool,
    human_waiver_attempted: bool = False,
    adr_sources: Sequence[Mapping[str, Any]],
    must_ids: Sequence[str],
    authority: object | None,
) -> PhaseResult:
    """Evaluate all 14 P3 MUSTs strictly through registry.evaluate."""
    checks: list[Tuple[str, Mapping[str, Any]]] = [
        ("PD-CH2-013", {"requirements": requirements}),
        ("PD-CH2-014", {"domain_entities": domain_entities}),
        ("PD-CH2-015", {"architecture_elements": architecture_elements}),
        ("PD-CH2-016", {"material_dependencies": material_dependencies, "represented_edges": represented_edges}),
        ("PD-CH2-017", {"domain_model": domain_model}),
        ("PD-CH2-018", {"architecture_record": architecture_record}),
        ("PD-CH2-020", {"invariants": invariants}),
        ("PD-CH2-021", {"constraints": constraints}),
        (
            "PD-CH2-022",
            {"change_surface_boundaries": change_surface_boundaries, "dependency_edges": dependency_edges},
        ),
        ("PD-CH2-023", {"data_flows": data_flows}),
        ("PD-CH2-024", {"interfaces": interfaces}),
        (
            "PD-CH2-025",
            {
                "has_unknown_contradiction": has_unknown_contradiction,
                "human_waiver_attempted": human_waiver_attempted,
            },
        ),
        ("PD-CH2-026", {"adr_sources": adr_sources}),
        ("PD-CH2-028", {"must_ids": must_ids}),
    ]
    outputs: list[Tuple[str, GateOutput]] = [
        (mid, evaluate_must(mid, ev, authority=authority)) for mid, ev in checks
    ]
    return PhaseResult(
        phase="P3",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts={"must_count": len(outputs)},
    )
