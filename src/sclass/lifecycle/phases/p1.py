"""P1 Discovery & Change Surface phase pack (WI-200: PD-CH2-056/057, PD-F7-003/004/006)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence, Tuple

from sclass.lifecycle.collectors.digests import is_canonical_digest
from sclass.lifecycle.phases.base import PhaseResult, aggregate_phase_state, evaluate_must
from sclass.lifecycle.schemas_b6 import validate_discovery_bundle
from sclass.product.gate import GateOutput, GateState


def run_p1(
    *,
    discovery: Mapping[str, Any],
    target_snapshot_resolved: bool,
    skills_resolved: bool,
    pinned_skill_digests: Sequence[str],
    target_snapshot_digest: str | None = None,
    policy_digest: str | None = None,
    evaluator_record_ref: str | None = None,
    profile_digest: str | None = None,
    policy_floor_digest: str | None = None,
    f7_003_evidence: Mapping[str, Any] | None = None,
    f7_004_evidence: Mapping[str, Any] | None = None,
    f7_006_evidence: Mapping[str, Any] | None = None,
    authority: object | None,
) -> PhaseResult:
    """Evaluate all P1 MUSTs strictly through registry.evaluate with zero silent skips."""
    if (
        isinstance(discovery, Mapping)
        and (
            discovery.get("high_impact_unknowns_resolved") is None
            or discovery.get("policy_floor_respected") is None
        )
    ):
        bundle = dict(discovery)
    else:
        bundle = validate_discovery_bundle(discovery)

    out_056 = evaluate_must(
        "PD-CH2-056",
        {
            "target_snapshot_resolved": target_snapshot_resolved,
            "index_coverage_ratio": bundle.get("index_coverage_ratio"),
            "high_impact_unknowns_resolved": bundle.get("high_impact_unknowns_resolved"),
            "min_index_coverage": 1.0,
            "target_snapshot_digest": target_snapshot_digest,
            "policy_digest": policy_digest,
            "evaluator_record_ref": evaluator_record_ref,
        },
        authority=authority,
    )
    if out_056.state is GateState.SATISFIED and not (
        is_canonical_digest(target_snapshot_digest) and is_canonical_digest(policy_digest)
    ):
        out_056 = GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-056",
            detail="P1 boundary requires canonical non-zero target_snapshot_digest and policy_digest",
            failures=["MISSING[PD-CH2-056]"],
        )

    out_057 = evaluate_must(
        "PD-CH2-057",
        {
            "skills_resolved": skills_resolved,
            "pinned_skill_digests": list(pinned_skill_digests),
            "policy_floor_respected": bundle.get("policy_floor_respected"),
            "profile_digest": profile_digest,
            "policy_floor_digest": policy_floor_digest,
        },
        authority=authority,
    )
    skill_digests_ok = (
        isinstance(pinned_skill_digests, Sequence)
        and not isinstance(pinned_skill_digests, (str, bytes))
        and len(pinned_skill_digests) > 0
        and all(is_canonical_digest(d) for d in pinned_skill_digests)
    )
    if out_057.state is GateState.SATISFIED and not (
        skill_digests_ok
        and is_canonical_digest(profile_digest)
        and is_canonical_digest(policy_floor_digest)
    ):
        out_057 = GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-057",
            detail="P1 boundary requires canonical non-zero profile_digest, policy_floor_digest, and pinned_skill_digests",
            failures=["MISSING[PD-CH2-057]"],
        )

    outputs: list[Tuple[str, GateOutput]] = [
        ("PD-CH2-056", out_056),
        ("PD-CH2-057", out_057),
    ]
    # SD-15 & SD-16: no silent skips — absent F7 evidence yields MISSING[must_id]
    for must_id, ev in (
        ("PD-F7-003", f7_003_evidence),
        ("PD-F7-004", f7_004_evidence),
        ("PD-F7-006", f7_006_evidence),
    ):
        outputs.append((must_id, evaluate_must(must_id, {} if ev is None else ev, authority=authority)))

    artifacts: Dict[str, Any] = {
        "discovery": bundle,
        "pinned_skill_digests": list(pinned_skill_digests),
        "target_snapshot_digest": target_snapshot_digest,
        "policy_digest": policy_digest,
        "profile_digest": profile_digest,
        "policy_floor_digest": policy_floor_digest,
        "evaluator_record_ref": evaluator_record_ref,
    }
    return PhaseResult(
        phase="P1",
        state=aggregate_phase_state(outputs),
        gate_outputs=tuple(outputs),
        artifacts=artifacts,
    )
