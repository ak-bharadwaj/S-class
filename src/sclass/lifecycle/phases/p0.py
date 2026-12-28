"""P0 Intake & Profile phase pack (WI-200)."""
from __future__ import annotations

from typing import Any, Mapping

from sclass.lifecycle.collectors.digests import digest_canonical_json
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.schemas_b6 import validate_intake_profile
from sclass.product.gate import GateState


def run_p0(
    *,
    workspace_id: str,
    work_type: str,
    lane: str,
    risk_tier: str,
    target_snapshot_digest: str,
    human_gate_required: bool,
    human_approved: bool = False,
) -> PhaseResult:
    """Validate P0 profile and enforce the human profile gate fail-closed."""
    profile: Mapping[str, Any] = validate_intake_profile(
        {
            "workspace_id": workspace_id,
            "work_type": work_type,
            "lane": lane,
            "risk_tier": risk_tier,
            "target_snapshot_digest": target_snapshot_digest,
            "human_gate_required": human_gate_required,
        }
    )
    if type(human_approved) is not bool:
        raise ValueError("human_approved must be an exact bool")
    state = (
        GateState.BLOCKED_ON_HUMAN
        if profile["human_gate_required"] and not human_approved
        else GateState.SATISFIED
    )
    artifacts = {
        "profile": dict(profile),
        "profile_digest": digest_canonical_json(dict(profile)),
    }
    return PhaseResult(phase="P0", state=state, gate_outputs=(), artifacts=artifacts)
