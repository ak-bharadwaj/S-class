"""Deterministic StepPack compiler wrapper for Block 6 phases (P0-P11)."""
from __future__ import annotations

from typing import Any, Dict, Sequence

from sclass.guidance.provenance import StateBindingProvenance
from sclass.guidance.steppack import CompiledStepPackResult, compile_canonical_step_pack
from sclass.lifecycle.collectors.digests import digest_canonical_json, is_canonical_digest

PHASE_PACK_IDS: Dict[str, str] = {
    "P0": "python-v1-p0-intake",
    "P1": "python-v1-p1-discovery",
    "P2": "python-v1-p2-requirements",
    "P3": "python-v1-p3-architecture",
    "P4": "python-v1-p4-decomposition",
    "P5": "python-v1-p5-tests",
    "P6": "python-v1-p6-implementation",
    "P7": "python-v1-p7-verification",
    "P8": "python-v1-p8-diagnosis",
    "P9": "python-v1-p9-review",
    "P10": "python-v1-p10-delivery",
    "P11": "python-v1-p11-continuous",
}


def build_phase_step_pack(
    *,
    phase: str,
    task_ref: str,
    provenance: StateBindingProvenance,
    pinned_skill_digests: Sequence[str],
    context_budget_bytes: int = 8192,
    requirement_refs: Sequence[str] = (),
    obligation_refs: Sequence[str] = (),
    verification_step_refs: Sequence[str] = (),
    decision_approval_refs: Sequence[str] = (),
    policy_floor: str | None = None,
) -> CompiledStepPackResult:
    """Compile a deterministic phase StepPack bound to pinned skills and canonical provenance."""
    if type(phase) is not str or phase not in PHASE_PACK_IDS:
        raise ValueError(f"invalid phase for StepPack: {phase!r}")
    if type(context_budget_bytes) is not int or context_budget_bytes <= 0:
        raise ValueError("context_budget_bytes must be a positive int")
    for dig in pinned_skill_digests:
        if type(dig) is not str or not is_canonical_digest(dig):
            raise ValueError(f"invalid pinned skill digest: {dig!r}")
    spec_anchor = digest_canonical_json(
        {"pack_id": PHASE_PACK_IDS[phase], "phase": phase, "skills": list(pinned_skill_digests)}
    )
    return compile_canonical_step_pack(
        phase=phase,
        task_ref=task_ref,
        provenance=provenance,
        pinned_skills=tuple(pinned_skill_digests),
        context_budget_bytes=context_budget_bytes,
        requirement_refs=tuple(requirement_refs),
        obligation_refs=tuple(obligation_refs),
        verification_step_refs=tuple(verification_step_refs),
        decision_approval_refs=tuple(decision_approval_refs),
        spec_anchor_digest=spec_anchor,
        policy_floor=policy_floor,
    )
