"""Canonical StateBinding and CausalFrontier provenance resolver (WI-120 / C0).

Authoritative provenance rule:
- EngineeringWorldModelBuilder supplies ONLY target_snapshot_digest and workspace_snapshot_id
  (via TargetSnapshot).
- All remaining StateBinding fields originate from canonical EngineeringState loaded from the
  authoritative SQLiteEventStore / control plane and assembled exclusively by frozen
  sclass_semantics_v6_0_1.canonical_current_state_binding().
- causal_frontier comes strictly from frozen canonical_causal_frontier() persisted via
  AUTHORIZATION_GRANTED and reduced into EngineeringState.causal_frontier.
- No zero-digest or synthetic placeholder is ever constructed when canonical state is absent.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

import sclass_semantics_v6_0_1 as S
from sclass.client import SClassClient

__all__ = [
    "StateBindingProvenance",
    "is_nonzero_canonical_digest",
    "load_state_binding_provenance",
    "resolve_state_binding_provenance",
]


@dataclass(frozen=True)
class StateBindingProvenance:
    """Typed result of resolving canonical StateBinding & CausalFrontier provenance."""

    status: str  # "SOURCED" | "BLOCKED"
    workspace_id: str
    binding: Optional[S.StateBinding] = None
    binding_digest: Optional[S.Digest] = None
    causal_frontier: Optional[S.CausalFrontier] = None
    causal_frontier_digest: Optional[S.Digest] = None
    reason_code: str = ""
    missing_fields: Tuple[str, ...] = ()
    detail: str = ""


def is_nonzero_canonical_digest(value: Any) -> bool:
    """Return True iff value is a valid canonical digest and not all-zero."""
    if not isinstance(value, str) or not S._is_digest_value(value):
        return False
    hex_part = value.split(":", 1)[1] if ":" in value else value
    return any(ch != "0" for ch in hex_part)


def _resolve_budget_lineage_id(
    state: S.EngineeringState,
    explicit_lineage_id: Optional[str],
) -> Optional[str]:
    if explicit_lineage_id is not None:
        if type(explicit_lineage_id) is str and explicit_lineage_id.strip():
            return explicit_lineage_id.strip()
        return None
    lineages = getattr(state, "governing_budget_lineages", None)
    if lineages and hasattr(lineages, "keys"):
        keys = sorted(str(k) for k in lineages.keys())
        if len(keys) == 1 and keys[0].strip():
            return keys[0].strip()
    if state.causal_frontier is not None:
        # budget_lineages maps node/lineage ids; only unambiguous match counts
        work_graph = getattr(state, "work_graph", None)
        if work_graph is not None and hasattr(work_graph, "_nodes"):
            lineage_ids = sorted(
                {
                    str(n.governing_budget_lineage_id).strip()
                    for n in work_graph._nodes.values()
                    if getattr(n, "governing_budget_lineage_id", None)
                }
            )
            if len(lineage_ids) == 1 and lineage_ids[0]:
                return lineage_ids[0]
    return None


def resolve_state_binding_provenance(
    state: Optional[S.EngineeringState],
    *,
    execution_generation: int = 1,
    governing_budget_lineage_id: Optional[str] = None,
) -> StateBindingProvenance:
    """Resolve canonical StateBinding and CausalFrontier from EngineeringState without fabrication."""
    if not isinstance(state, S.EngineeringState):
        return StateBindingProvenance(
            status="BLOCKED",
            workspace_id="",
            reason_code="MISSING_CANONICAL_ENGINEERING_STATE",
            missing_fields=("engineering_state",),
            detail="Canonical EngineeringState instance is required",
        )

    ws_id = getattr(state, "workspace_id", "") or ""
    if type(execution_generation) is not int or execution_generation < 1:
        return StateBindingProvenance(
            status="BLOCKED",
            workspace_id=ws_id,
            reason_code="INVALID_EXECUTION_GENERATION",
            missing_fields=("execution_generation",),
            detail=f"execution_generation must be positive int, got {execution_generation!r}",
        )

    missing: list[str] = []
    if state.objective is None or not getattr(state.objective, "revisions", None):
        missing.append("objective_revision")
    if state.work_graph is None or not getattr(state.work_graph, "revision_id", None):
        missing.append("workgraph_revision")
    if not getattr(state, "workspace_snapshot_id", None):
        missing.append("workspace_snapshot_id")
    if state.target_snapshot is None:
        missing.append("target_snapshot_digest")
    if state.causal_frontier is None:
        missing.append("causal_frontier_digest")
    if not is_nonzero_canonical_digest(getattr(state, "event_head_hash", None)):
        missing.append("event_head_hash")

    lineage_id = _resolve_budget_lineage_id(state, governing_budget_lineage_id)
    if not lineage_id:
        missing.append("governing_budget_lineage_id")

    if missing:
        if "causal_frontier_digest" in missing and len(missing) <= 2:
            reason = "MISSING_CANONICAL_CAUSAL_FRONTIER"
        elif "objective_revision" in missing:
            reason = "MISSING_CANONICAL_OBJECTIVE"
        elif "workgraph_revision" in missing:
            reason = "MISSING_CANONICAL_WORKGRAPH"
        elif "target_snapshot_digest" in missing or "workspace_snapshot_id" in missing:
            reason = "MISSING_CANONICAL_TARGET_SNAPSHOT"
        elif "governing_budget_lineage_id" in missing:
            reason = "MISSING_GOVERNING_BUDGET_LINEAGE"
        else:
            reason = "INVALID_EVENT_HEAD_HASH"
        return StateBindingProvenance(
            status="BLOCKED",
            workspace_id=ws_id,
            reason_code=reason,
            missing_fields=tuple(missing),
            detail=f"Canonical StateBinding blocked; missing or unverified fields: {', '.join(missing)}",
        )

    binding = S.canonical_current_state_binding(state, execution_generation, lineage_id)
    for field_name in ("target_snapshot_digest", "causal_frontier_digest", "event_head_hash"):
        if not is_nonzero_canonical_digest(getattr(binding, field_name, None)):
            return StateBindingProvenance(
                status="BLOCKED",
                workspace_id=ws_id,
                reason_code="ZERO_OR_INVALID_CANONICAL_DIGEST",
                missing_fields=(field_name,),
                detail=f"Canonical StateBinding field '{field_name}' failed non-zero digest check",
            )

    sb_digest = S.state_binding_digest(binding)
    cf_digest = binding.causal_frontier_digest
    return StateBindingProvenance(
        status="SOURCED",
        workspace_id=ws_id,
        binding=binding,
        binding_digest=sb_digest,
        causal_frontier=state.causal_frontier,
        causal_frontier_digest=cf_digest,
        reason_code="OK",
        missing_fields=(),
        detail="Sourced from canonical EngineeringState via frozen canonical_current_state_binding",
    )


def load_state_binding_provenance(
    db_path: str,
    workspace_id: str,
    *,
    execution_generation: int = 1,
    governing_budget_lineage_id: Optional[str] = None,
) -> StateBindingProvenance:
    """Load canonical EngineeringState from SQLiteEventStore and resolve StateBinding provenance."""
    try:
        client = SClassClient.connect(db_path)
    except Exception as exc:
        return StateBindingProvenance(
            status="BLOCKED",
            workspace_id=workspace_id,
            reason_code="STORE_UNAVAILABLE",
            missing_fields=("sqlite_store",),
            detail=f"Failed to open authoritative SQLiteEventStore: {exc}",
        )
    try:
        state = client.get_state(workspace_id)
    finally:
        client.close()

    return resolve_state_binding_provenance(
        state,
        execution_generation=execution_generation,
        governing_budget_lineage_id=governing_budget_lineage_id,
    )
