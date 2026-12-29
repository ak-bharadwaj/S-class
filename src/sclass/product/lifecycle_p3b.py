"""Authoritative Lifecycle P3B Engine for S-Class Product Layer.

Implements normative requirements for Chapter 2 Phase P3 Architecture & Domain Modeling (Part 2):
- PD-CH2-020: Invariants use F2's decidable fragment; unsupported/undecidable cases route J and cannot PASS.
- PD-CH2-021: Cross-entity constraints include explicit relationships and cardinalities.
- PD-CH2-022: Architecture dependency edges cover ChangeSurfaceAnalysis boundary closure.
- PD-CH2-023: Each boundary-crossing data flow binds source, destination, contract and transformation.
- PD-CH2-024: Interface signatures agree with typed domain contracts and requirement predicates.
- PD-CH2-025: Every unknown/undecidable contradiction returns MISSING; human review cannot waive absent analysis.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.product.gate import GateOutput, GateState, require_sequence_field

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY

DECIDABLE_FRAGMENTS: Set[str] = {
    "FIRST_ORDER_MONADIC", "EQUATIONAL_EQUALITY", "BOUNDED_ARITHMETIC",
    "STRUCTURAL_TYPING", "SUBTYPING_FINITE", "CARDINALITY_BOUNDS"
}

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "DECIDABLE_FRAGMENTS",
    "evaluate_pd_ch2_020_decidable_invariants",
    "evaluate_pd_ch2_021_cross_entity_constraints",
    "evaluate_pd_ch2_022_change_surface_boundary_closure",
    "evaluate_pd_ch2_023_boundary_data_flow_contracts",
    "evaluate_pd_ch2_024_interface_signatures_typed_contracts",
    "evaluate_pd_ch2_025_unknown_contradiction_handling",
    "evaluate_p3b_gate",
]


def _is_nonempty_str(val: Any) -> bool:
    return type(val) is str and bool(val.strip())


def evaluate_pd_ch2_020_decidable_invariants(
    invariants: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-020 (Master L1826, L9142, L9300): Invariants use F2's decidable fragment; undecidable routes J."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-020",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-020", "invariants", invariants, allow_empty=False):
        return err

    for inv in invariants:
        if not isinstance(inv, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-020",
                detail="Each invariant entry must be a mapping",
            )
        name = inv.get("name", "unknown")
        frag = inv.get("fragment")
        is_supported = inv.get("supported", False)
        self_claimed_pass = inv.get("claimed_pass", False)
        if not _is_nonempty_str(frag) or type(is_supported) is not bool or type(self_claimed_pass) is not bool:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-020",
                detail=f"Invariant {name} must specify exact str fragment and exact bool supported/claimed_pass",
            )

        if not is_supported or frag not in DECIDABLE_FRAGMENTS:
            if self_claimed_pass:
                return GateOutput(
                    state=GateState.MISSING,
                    must_id="PD-CH2-020",
                    detail=f"Unsupported/undecidable invariant {name} attempted self-asserted PASS",
                )
            return GateOutput(
                state=GateState.BLOCKED_ON_HUMAN,
                must_id="PD-CH2-020",
                detail=f"Unsupported/undecidable invariant {name} routes to human judgment (J) and cannot PASS",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All invariants conform to decidable fragments without illegal PASS self-assertion",
    )


def evaluate_pd_ch2_021_cross_entity_constraints(
    constraints: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-021 (Master L1827): Cross-entity constraints include explicit relationships and cardinalities."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-021",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-021", "constraints", constraints, allow_empty=False):
        return err

    for c in constraints:
        if not isinstance(c, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-021",
                detail="Each cross-entity constraint must be a mapping",
            )
        cid = c.get("id", "unknown")
        rel = c.get("relationship")
        card = c.get("cardinality")
        if not _is_nonempty_str(rel) or not _is_nonempty_str(card):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-021",
                detail=f"Cross-entity constraint {cid} lacks explicit non-empty str relationship or cardinality",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All cross-entity constraints declare explicit relationships and cardinalities",
    )


def evaluate_pd_ch2_022_change_surface_boundary_closure(
    change_surface_boundaries: Sequence[str],
    dependency_edges: Sequence[Tuple[str, str]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-022 (Master L1828): Architecture dependency edges cover ChangeSurfaceAnalysis boundary closure."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-022",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := (
        require_sequence_field("PD-CH2-022", "change_surface_boundaries", change_surface_boundaries, allow_empty=False)
        or require_sequence_field("PD-CH2-022", "dependency_edges", dependency_edges, allow_empty=False)
    ):
        return err

    covered_nodes: Set[str] = set()
    for edge in dependency_edges:
        if (
            not isinstance(edge, (list, tuple))
            or len(edge) != 2
            or not _is_nonempty_str(edge[0])
            or not _is_nonempty_str(edge[1])
        ):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-022",
                detail="Each dependency edge must be a 2-element (source, destination) pair of non-empty strings",
            )
        covered_nodes.add(edge[0])
        covered_nodes.add(edge[1])

    for boundary in change_surface_boundaries:
        if not _is_nonempty_str(boundary):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-022",
                detail="Each change_surface_boundaries item must be a non-empty string",
            )
        if boundary not in covered_nodes:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-022",
                detail=f"ChangeSurface boundary {boundary} absent from dependency edge closure",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Architecture dependency edges cover complete ChangeSurfaceAnalysis boundary closure",
    )


def evaluate_pd_ch2_023_boundary_data_flow_contracts(
    data_flows: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-023 (Master L1829): Each boundary-crossing data flow binds source, destination, contract and transformation."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-023",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-023", "data_flows", data_flows, allow_empty=False):
        return err

    for flow in data_flows:
        if not isinstance(flow, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-023",
                detail="Each data flow entry must be a mapping",
            )
        fid = flow.get("id", "unknown")
        src = flow.get("source")
        dst = flow.get("destination")
        contract = flow.get("contract")
        transform = flow.get("transformation")

        if not (
            _is_nonempty_str(src)
            and _is_nonempty_str(dst)
            and _is_nonempty_str(contract)
            and _is_nonempty_str(transform)
        ):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-023",
                detail=f"Data flow {fid} lacks complete non-empty str binding of source, destination, contract, or transformation",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All boundary-crossing data flows bind source, destination, contract and transformation",
    )


def evaluate_pd_ch2_024_interface_signatures_typed_contracts(
    interfaces: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-024 (Master L1830): Interface signatures agree with typed domain contracts and requirement predicates."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-024",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-024", "interfaces", interfaces, allow_empty=False):
        return err

    for iface in interfaces:
        if not isinstance(iface, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-024",
                detail="Each interface entry must be a mapping",
            )
        name = iface.get("name", "unknown")
        sig_type = iface.get("signature_type")
        contract_type = iface.get("domain_contract_type")
        predicate_type = iface.get("requirement_predicate_type")

        if (
            not _is_nonempty_str(sig_type)
            or not _is_nonempty_str(contract_type)
            or not _is_nonempty_str(predicate_type)
            or sig_type != contract_type
            or sig_type != predicate_type
        ):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-024",
                detail=(
                    f"Interface {name} signature_type ({sig_type!r}), domain_contract_type ({contract_type!r}), "
                    f"and requirement_predicate_type ({predicate_type!r}) must be explicit matching non-empty strings"
                ),
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Interface signatures strictly agree with typed domain contracts and predicates",
    )


def evaluate_pd_ch2_025_unknown_contradiction_handling(
    has_unknown_contradiction: bool,
    human_waiver_attempted: bool = False,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-025: Every unknown/undecidable contradiction returns MISSING; waivers cannot bypass absent analysis."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-025",
            detail="Caller lacks qualified evaluator authority",
        )

    if type(has_unknown_contradiction) is not bool or type(human_waiver_attempted) is not bool:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-025",
            detail="Arguments must be exact booleans",
        )

    if has_unknown_contradiction:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-025",
            detail="Unknown or undecidable contradiction returns MISSING; absent analysis cannot be waived",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="No undecidable contradictions present; analysis complete",
    )


def evaluate_p3b_gate(
    manifest: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Composite gate evaluator for Lifecycle P3B obligations (PD-CH2-020..025)."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-020",
            detail="Caller lacks qualified evaluator authority",
            failures=[
                "MISSING[PD-CH2-020]", "MISSING[PD-CH2-021]", "MISSING[PD-CH2-022]",
                "MISSING[PD-CH2-023]", "MISSING[PD-CH2-024]", "MISSING[PD-CH2-025]",
            ],
        )

    if not isinstance(manifest, Mapping) or not manifest:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-020",
            detail="Manifest is empty or missing required fields",
        )

    # 1. PD-CH2-020
    r020 = evaluate_pd_ch2_020_decidable_invariants(
        invariants=manifest.get("invariants"),
        authority=authority,
    )
    if r020.state != GateState.SATISFIED:
        return r020

    # 2. PD-CH2-021
    r021 = evaluate_pd_ch2_021_cross_entity_constraints(
        constraints=manifest.get("constraints"),
        authority=authority,
    )
    if r021.state != GateState.SATISFIED:
        return r021

    # 3. PD-CH2-022
    r022 = evaluate_pd_ch2_022_change_surface_boundary_closure(
        change_surface_boundaries=manifest.get("change_surface_boundaries"),
        dependency_edges=manifest.get("dependency_edges"),
        authority=authority,
    )
    if r022.state != GateState.SATISFIED:
        return r022

    # 4. PD-CH2-023
    r023 = evaluate_pd_ch2_023_boundary_data_flow_contracts(
        data_flows=manifest.get("data_flows"),
        authority=authority,
    )
    if r023.state != GateState.SATISFIED:
        return r023

    # 5. PD-CH2-024
    r024 = evaluate_pd_ch2_024_interface_signatures_typed_contracts(
        interfaces=manifest.get("interfaces"),
        authority=authority,
    )
    if r024.state != GateState.SATISFIED:
        return r024

    # 6. PD-CH2-025
    r025 = evaluate_pd_ch2_025_unknown_contradiction_handling(
        has_unknown_contradiction=manifest.get("has_unknown_contradiction"),
        human_waiver_attempted=manifest.get("human_waiver_attempted", False),
        authority=authority,
    )
    if r025.state != GateState.SATISFIED:
        return r025

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All P3B architecture constraints and interface invariants satisfied",
    )
