"""P1 Discovery & Change Surface phase pack (WI-200: PD-CH2-056/057, PD-F7-003/004/006)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence, Tuple

from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.lifecycle.schemas_b6 import validate_discovery_bundle
from sclass.product.gate import GateOutput


def run_p1(
    *,
    discovery: Mapping[str, Any],
    target_snapshot_resolved: bool,
    skills_resolved: bool,
    pinned_skill_digests: Sequence[str],
    f7_003_evidence: Mapping[str, Any] | None = None,
    f7_004_evidence: Mapping[str, Any] | None = None,
    f7_006_evidence: Mapping[str, Any] | None = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all P1 MUSTs strictly through registry.evaluate."""
    bundle = validate_discovery_bundle(discovery)
    outputs: list[Tuple[str, GateOutput]] = [
        (
            "PD-CH2-056",
            evaluate_must(
                "PD-CH2-056",
                {
                    "target_snapshot_resolved": target_snapshot_resolved,
                    "index_coverage_ratio": bundle["index_coverage_ratio"],
                    "high_impact_unknowns_resolved": bundle["high_impact_unknowns_resolved"],
                    "min_index_coverage": 1.0,
                },
                authority=authority,
            ),
        ),
        (
            "PD-CH2-057",
            evaluate_must(
                "PD-CH2-057",
                {
                    "skills_resolved": skills_resolved,
                    "pinned_skill_digests": list(pinned_skill_digests),
                    "policy_floor_respected": bundle["policy_floor_respected"],
                },
                authority=authority,
            ),
        ),
    ]
    for must_id, ev in (
        ("PD-F7-003", f7_003_evidence),
        ("PD-F7-004", f7_004_evidence),
        ("PD-F7-006", f7_006_evidence),
    ):
        if ev is not None:
            outputs.append((must_id, evaluate_must(must_id, ev, authority=authority)))
    artifacts: Dict[str, Any] = {"discovery": bundle, "pinned_skill_digests": list(pinned_skill_digests)}
    return PhaseResult(
        phase="P1",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts=artifacts,
    )
