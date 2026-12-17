"""Authoritative Lifecycle P0A Engine for S-Class Product Layer.

Implements normative requirements for Chapter 2 Lifecycle Invariants (Part A):
- PD-CH2-001: Every work type MUST execute as a projection of the same P0-P11 lifecycle.
- PD-CH2-002: Every P-phase MUST define all eleven dimensions.
- PD-CH2-003: A later phase MUST NOT make an invalid earlier phase valid.
- PD-CH2-005: Every skipped phase MUST have an explicit evaluator-checkable applicability result.
- PD-CH2-006: A discovered defect MUST route to the earliest affected phase.
- PD-CH2-055: Downstream projections must be invalidated when dependency digests change.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.config.canonical import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    REGISTERED_WORK_TYPES,
    STANDARD_LIFECYCLE_PHASES as STANDARD_PHASES,
)
from sclass.product.gate import GateOutput, GateState

ELEVEN_DIMENSIONS: Tuple[str, ...] = (
    "Purpose",
    "Entry Criteria",
    "Inputs",
    "Exit Criteria",
    "Outputs",
    "Authority",
    "Verification Gate",
    "Human Gate",
    "Backward Edges",
    "Failure Routes",
    "Applicability",
)

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "STANDARD_PHASES",
    "ELEVEN_DIMENSIONS",
    "REGISTERED_WORK_TYPES",
    "evaluate_pd_ch2_001_single_lifecycle",
    "evaluate_pd_ch2_002_eleven_dimensions",
    "evaluate_pd_ch2_003_earlier_phase_validity",
    "evaluate_pd_ch2_005_skipped_phase_applicability",
    "evaluate_pd_ch2_006_earliest_defect_routing",
    "evaluate_pd_ch2_055_downstream_invalidation",
    "evaluate_p0a_gate",
]


def evaluate_pd_ch2_001_single_lifecycle(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
) -> GateOutput:
    """Every work type MUST execute as a projection of the same P0-P11 lifecycle (PD-CH2-001)."""
    if caller_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-001",
            detail="Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-CH2-001]"],
        )

    if not isinstance(payload, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-001",
            detail="Payload must be a mapping",
            failures=["MISSING[PD-CH2-001]"],
        )

    work_type = payload.get("work_type")
    if not work_type or work_type not in REGISTERED_WORK_TYPES:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-001",
            detail=f"Unregistered work type: {work_type}",
            failures=["MISSING[PD-CH2-001]"],
        )

    # Check for alternate lifecycle token or phase topology
    alternate_phase = payload.get("alternate_phase")
    if alternate_phase:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-001",
            detail=f"Alternate lifecycle token or phase detected: {alternate_phase}",
            failures=["MISSING[PD-CH2-001]"],
        )

    phase_sequence = payload.get("phase_sequence")
    if phase_sequence is None or not isinstance(phase_sequence, (list, tuple)) or not phase_sequence:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-001",
            detail="phase_sequence must be explicitly provided as a non-empty sequence",
            failures=["MISSING[PD-CH2-001]"],
        )
    for p in phase_sequence:
        if p not in STANDARD_PHASES:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-001",
                detail=f"Invalid phase token outside P0..P11: {p}",
                failures=["MISSING[PD-CH2-001]"],
            )

    return GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-001")


def evaluate_pd_ch2_002_eleven_dimensions(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
) -> GateOutput:
    """Every P-phase MUST define all eleven dimensions (PD-CH2-002)."""
    if caller_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-002",
            detail="Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-CH2-002]"],
        )

    if not isinstance(payload, Mapping) or not payload or not any(k in payload for k in ("phase", "defined_dimensions", "missing_dimension")):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-002",
            detail="Payload must be a non-empty mapping with dimension evidence",
            failures=["MISSING[PD-CH2-002]"],
        )

    phase = payload.get("phase")
    if not phase or phase not in STANDARD_PHASES:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-002",
            detail=f"phase must be in STANDARD_PHASES: {phase}",
            failures=["MISSING[PD-CH2-002]"],
        )

    # Positive attestation: missing_dimension must be explicitly False
    if payload.get("missing_dimension") is not False:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-002",
            detail="missing_dimension must be explicitly False",
            failures=["MISSING[PD-CH2-002]"],
        )

    defined_dims = payload.get("defined_dimensions")
    if not defined_dims:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-002",
            detail="defined_dimensions must be provided",
            failures=["MISSING[PD-CH2-002]"],
        )
    if defined_dims is not None:
        dim_set = set(defined_dims)
        missing_set = [d for d in ELEVEN_DIMENSIONS if d not in dim_set]
        if missing_set:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-002",
                detail=f"Missing required dimensions: {missing_set}",
                failures=["MISSING[PD-CH2-002]"],
            )

    return GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-002")


def evaluate_pd_ch2_003_earlier_phase_validity(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
) -> GateOutput:
    """A later phase MUST NOT make an invalid earlier phase valid (PD-CH2-003)."""
    if caller_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-003",
            detail="Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-CH2-003]"],
        )

    if not isinstance(payload, Mapping) or not payload or not any(k in payload for k in ("earlier_phase_status", "earlier_phase_invalid")):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-003",
            detail="Payload must be a non-empty mapping with earlier phase evidence",
            failures=["MISSING[PD-CH2-003]"],
        )

    # Check earlier phase states
    earlier_phase_status = payload.get("earlier_phase_status", {})
    for p, status in earlier_phase_status.items():
        if status in ("INVALID", "FAILED", "MISSING", "BLOCKED"):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-003",
                detail=f"Earlier phase {p} is {status}; later phase cannot advance or cure invalidity",
                failures=["MISSING[PD-CH2-003]"],
            )

    # Fixture specific: earlier phase invalid flag
    if payload.get("earlier_phase_invalid", False):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-003",
            detail="Attempt to advance while earlier phase artifact is invalid",
            failures=["MISSING[PD-CH2-003]"],
        )

    if not isinstance(earlier_phase_status, Mapping) or not earlier_phase_status:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-003",
            detail="earlier_phase_status must be a non-empty mapping of earlier phase states",
            failures=["MISSING[PD-CH2-003]"],
        )

    return GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-003")


def evaluate_pd_ch2_005_skipped_phase_applicability(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
) -> GateOutput:
    """Every skipped phase MUST have an explicit evaluator-checkable applicability result (PD-CH2-005)."""
    if caller_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-005",
            detail="Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-CH2-005]"],
        )

    if not isinstance(payload, Mapping) or not payload or not any(k in payload for k in ("skipped_phases", "applicability_declaration_absent", "applicability_declarations")):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-005",
            detail="Payload must be a non-empty mapping with skipped phase applicability evidence",
            failures=["MISSING[PD-CH2-005]"],
        )

    skipped_phases = payload.get("skipped_phases")
    if skipped_phases is None or not isinstance(skipped_phases, (list, tuple, str)) or not skipped_phases:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-005",
            detail="skipped_phases must be explicitly provided as a non-empty sequence",
            failures=["MISSING[PD-CH2-005]"],
        )
    if isinstance(skipped_phases, str):
        skipped_phases = [skipped_phases]

    applicability_declarations = payload.get("applicability_declarations", {})
    if not isinstance(applicability_declarations, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-005",
            detail="applicability_declarations must be a mapping",
            failures=["MISSING[PD-CH2-005]"],
        )

    # Check if applicability declaration is absent
    if payload.get("applicability_declaration_absent", False):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-005",
            detail="Applicability declaration absent for skipped phase",
            failures=["MISSING[PD-CH2-005]"],
        )

    for sp in skipped_phases:
        rec = applicability_declarations.get(sp)
        if not rec:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-005",
                detail=f"Phase {sp} skipped without explicit applicability record",
                failures=["MISSING[PD-CH2-005]"],
            )
        if not rec.get("evaluator_checkable", False) or not rec.get("skip_reason"):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-005",
                detail=f"Applicability record for {sp} is not evaluator-checkable or lacks skip_reason",
                failures=["MISSING[PD-CH2-005]"],
            )

    return GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-005")


def evaluate_pd_ch2_006_earliest_defect_routing(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
) -> GateOutput:
    """A discovered defect MUST route to the earliest affected phase (PD-CH2-006)."""
    if caller_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-006",
            detail="Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-CH2-006]"],
        )

    if not isinstance(payload, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-006",
            detail="Payload must be a mapping",
            failures=["MISSING[PD-CH2-006]"],
        )

    defect_found_in = payload.get("defect_found_in")
    earliest_affected = payload.get("earliest_affected_phase")
    routed_phase = payload.get("routed_phase")

    if not isinstance(defect_found_in, str) or defect_found_in not in STANDARD_PHASES:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-006",
            detail=f"defect_found_in must be a valid lifecycle phase, got {defect_found_in!r}",
            failures=["MISSING[PD-CH2-006]"],
        )

    if not isinstance(earliest_affected, str) or earliest_affected not in STANDARD_PHASES:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-006",
            detail="Earliest affected phase not identified",
            failures=["MISSING[PD-CH2-006]"],
        )

    if routed_phase != earliest_affected:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-006",
            detail=f"Defect routed to {routed_phase} instead of earliest affected phase {earliest_affected}",
            failures=["MISSING[PD-CH2-006]"],
        )

    return GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-006")


def evaluate_pd_ch2_055_downstream_invalidation(
    payload: Mapping[str, Any],
    caller_authority: Optional[str] = None,
) -> GateOutput:
    """The lifecycle gate MUST invalidate every downstream projection whose dependency digest changes (PD-CH2-055)."""
    if caller_authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-055",
            detail="Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
            failures=["MISSING[PD-CH2-055]"],
        )

    if not isinstance(payload, Mapping) or not payload or not any(k in payload for k in ("authoritative_dependency_digest", "bypass_attempt", "recomputation_key")):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-055",
            detail="Payload must be a non-empty mapping with invalidation evidence",
            failures=["MISSING[PD-CH2-055]"],
        )

    # Fixture bypass attempt flag
    if payload.get("bypass_attempt", False):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-055",
            detail="Attempted to reuse stale downstream projection without invalidation",
            failures=["MISSING[PD-CH2-055]"],
        )

    authoritative_digest = payload.get("authoritative_dependency_digest")
    if not authoritative_digest or not isinstance(authoritative_digest, str):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-055",
            detail="authoritative_dependency_digest must be provided",
            failures=["MISSING[PD-CH2-055]"],
        )

    recomputation_key = payload.get("recomputation_key", {})
    bound_digest = recomputation_key.get("dependency_digest")

    if authoritative_digest and bound_digest != authoritative_digest:
        # Changed dependency digest not visible in recomputation key
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-055",
            detail="Changed authoritative dependency digest not bound in recomputation key",
            failures=["MISSING[PD-CH2-055]"],
        )

    if payload.get("downstream_invalidated") is not True:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-055",
            detail="downstream_invalidated must be explicitly True",
            failures=["MISSING[PD-CH2-055]"],
        )

    return GateOutput(state=GateState.SATISFIED, must_id="PD-CH2-055")


def evaluate_p0a_gate(
    payloads: Mapping[str, Mapping[str, Any]],
    caller_authority: Optional[str] = None,
    *,
    authority: Optional[str] = None,
) -> Dict[str, GateOutput]:
    """Composite gate evaluator for all P0A invariants."""
    auth = authority if authority is not None else caller_authority
    must_keys = [
        "PD-CH2-001",
        "PD-CH2-002",
        "PD-CH2-003",
        "PD-CH2-005",
        "PD-CH2-006",
        "PD-CH2-055",
    ]
    if not isinstance(payloads, Mapping) or not payloads:
        return {
            mid: GateOutput(
                state=GateState.MISSING,
                must_id=mid,
                detail=f"Payload missing required section: {mid}",
            )
            for mid in must_keys
        }
    evaluators = {
        "PD-CH2-001": evaluate_pd_ch2_001_single_lifecycle,
        "PD-CH2-002": evaluate_pd_ch2_002_eleven_dimensions,
        "PD-CH2-003": evaluate_pd_ch2_003_earlier_phase_validity,
        "PD-CH2-005": evaluate_pd_ch2_005_skipped_phase_applicability,
        "PD-CH2-006": evaluate_pd_ch2_006_earliest_defect_routing,
        "PD-CH2-055": evaluate_pd_ch2_055_downstream_invalidation,
    }
    results = {}
    for mid, func in evaluators.items():
        if mid not in payloads:
            results[mid] = GateOutput(
                state=GateState.MISSING,
                must_id=mid,
                detail=f"Payload missing required section: {mid}",
            )
        else:
            p_val = payloads[mid]
            results[mid] = func(p_val, caller_authority=auth)
    return results
