"""Authoritative Lifecycle P3A Engine for S-Class Product Layer.

Implements normative requirements for Chapter 2 Phase P3 Architecture & Domain Modeling (Part 1):
- PD-CH2-013: Every applicable requirement has semantic coverage or explicit applicability.
- PD-CH2-014: Required domain/data invariants are represented.
- PD-CH2-015: Every required architecture element has attributable requirement, Decision or source-digest provenance.
- PD-CH2-016: Materially affected dependency relationships are represented.
- PD-CH2-017: DomainModel satisfies the measurable substance predicate.
- PD-CH2-018: ArchitectureRecord satisfies the measurable substance predicate.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from sclass.product.gate import GateOutput, GateState, require_sequence_field

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY

__all__ = [
    "QUALIFIED_EVALUATOR_BOUNDARY",
    "evaluate_pd_ch2_013_requirement_coverage",
    "evaluate_pd_ch2_014_domain_invariants",
    "evaluate_pd_ch2_015_architecture_provenance",
    "evaluate_pd_ch2_016_dependency_relationships",
    "evaluate_pd_ch2_017_domain_model_substance",
    "evaluate_pd_ch2_018_architecture_record_substance",
    "evaluate_p3a_gate",
]


def _is_nonempty_str(val: Any) -> bool:
    return type(val) is str and bool(val.strip())


def _is_nonempty_seq(val: Any) -> bool:
    return isinstance(val, Sequence) and not isinstance(val, (str, bytes)) and len(val) > 0


def _is_valid_substance_seq(val: Any) -> bool:
    if not _is_nonempty_seq(val):
        return False
    return all(
        _is_nonempty_str(item)
        or (isinstance(item, Mapping) and len(item) > 0)
        or (isinstance(item, (list, tuple)) and len(item) == 2 and _is_nonempty_str(item[0]) and _is_nonempty_str(item[1]))
        for item in val
    )


def evaluate_pd_ch2_013_requirement_coverage(
    requirements: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-013 (Master L1820): Every applicable requirement has semantic coverage or explicit applicability."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-013",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-013", "requirements", requirements, allow_empty=False):
        return err

    for req in requirements:
        if not isinstance(req, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-013",
                detail="Each requirement entry must be a mapping",
            )
        req_id = req.get("id", "unknown")
        has_cov = req.get("semantic_coverage", False)
        has_app = req.get("explicit_applicability", False)
        if type(has_cov) is not bool or type(has_app) is not bool:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-013",
                detail=f"Requirement {req_id} semantic_coverage and explicit_applicability must be exact bool",
            )
        if not (has_cov or has_app):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-013",
                detail=f"Requirement {req_id} is unmapped without semantic coverage or explicit applicability",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All applicable requirements have verified semantic coverage or explicit applicability",
    )


def evaluate_pd_ch2_014_domain_invariants(
    domain_entities: Sequence[Mapping[str, Any]],
    required_invariants: Optional[Sequence[str]] = None,
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-014 (Master L1821): Required domain/data invariants are represented."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-014",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-014", "domain_entities", domain_entities, allow_empty=False):
        return err

    represented: set[str] = set()
    for entity in domain_entities:
        if not isinstance(entity, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-014",
                detail="Each domain entity entry must be a mapping",
            )
        name = entity.get("name", "unknown")
        invs = entity.get("invariants", [])
        if not _is_valid_substance_seq(invs):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-014",
                detail=f"Domain entity {name} has no valid invariants sequence represented",
            )
        for item in invs:
            if type(item) is str and item.strip():
                represented.add(item.strip())

    if required_invariants is not None:
        if (
            not isinstance(required_invariants, Sequence)
            or isinstance(required_invariants, (str, bytes))
            or len(required_invariants) == 0
            or any(type(r) is not str or not r.strip() for r in required_invariants)
        ):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-014",
                detail="required_invariants must be a non-empty sequence of non-empty exact strings",
            )
        req_set = {r.strip() for r in required_invariants}
        missing_invs = sorted(req_set - represented)
        if missing_invs:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-014",
                detail=f"Required invariants not represented on domain entities: {missing_invs}",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="Required domain and data invariants are fully represented",
    )


def evaluate_pd_ch2_015_architecture_provenance(
    architecture_elements: Sequence[Mapping[str, Any]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-015 (Master L1822): Every required architecture element has attributable provenance."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-015",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := require_sequence_field("PD-CH2-015", "architecture_elements", architecture_elements, allow_empty=False):
        return err

    for elem in architecture_elements:
        if not isinstance(elem, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-015",
                detail="Each architecture element must be a mapping",
            )
        name = elem.get("name", "unknown")
        prov = elem.get("provenance")
        if not isinstance(prov, Mapping) or not prov:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-015",
                detail=f"Architecture element {name} provenance absent or not a mapping",
            )
        has_req = _is_nonempty_str(prov.get("requirement_id"))
        has_dec = _is_nonempty_str(prov.get("decision_id"))
        has_dig = _is_nonempty_str(prov.get("source_digest"))
        if not (has_req or has_dec or has_dig):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-015",
                detail=f"Architecture element {name} lacks attributable requirement, Decision or source-digest",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All architecture elements have attributable requirement, Decision or source-digest provenance",
    )


def evaluate_pd_ch2_016_dependency_relationships(
    material_dependencies: Sequence[Mapping[str, Any]],
    represented_edges: Sequence[Tuple[str, str]],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-016 (Master L1823): Materially affected dependency relationships are represented."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-016",
            detail="Caller lacks qualified evaluator authority",
        )

    if err := (
        require_sequence_field("PD-CH2-016", "material_dependencies", material_dependencies, allow_empty=False)
        or require_sequence_field("PD-CH2-016", "represented_edges", represented_edges, allow_empty=False)
    ):
        return err

    represented_set: Set[Tuple[str, str]] = set()
    for edge in represented_edges:
        if (
            not isinstance(edge, (list, tuple))
            or len(edge) != 2
            or not _is_nonempty_str(edge[0])
            or not _is_nonempty_str(edge[1])
        ):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-016",
                detail="Each represented edge must be a 2-element (source, destination) pair of non-empty strings",
            )
        represented_set.add((edge[0], edge[1]))

    for dep in material_dependencies:
        if not isinstance(dep, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-016",
                detail="Each material dependency entry must be a mapping",
            )
        src = dep.get("source")
        dst = dep.get("destination")
        if not _is_nonempty_str(src) or not _is_nonempty_str(dst) or (src, dst) not in represented_set:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-016",
                detail=f"Material dependency edge ({src} -> {dst}) absent from represented relationships",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All materially affected dependency relationships are represented",
    )


def evaluate_pd_ch2_017_domain_model_substance(
    domain_model: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-017 (Master L1795, L1824, L10080): DomainModel satisfies the measurable substance predicate."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-017",
            detail="Caller lacks qualified evaluator authority",
        )

    if not isinstance(domain_model, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-017",
            detail="DomainModel must be a mapping",
        )

    entities = domain_model.get("entities")
    if not _is_nonempty_seq(entities):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-017",
            detail="DomainModel has no entities declared",
        )

    for ent in entities:
        if not isinstance(ent, Mapping):
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-017",
                detail="Each DomainModel entity must be a mapping",
            )
        name = ent.get("name", "unknown")
        # Master CH2-FT17 L10080: {name, attributes, invariants, contracts}
        substance_fields = ("attributes", "invariants", "contracts")
        has_bad_type = any(
            k in ent and ent[k] is not None and (not isinstance(ent[k], Sequence) or isinstance(ent[k], (str, bytes)))
            for k in substance_fields
        )
        if has_bad_type:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-017",
                detail=f"Domain entity {name} substance fields (attributes/invariants/contracts) must be sequences",
            )
        has_substance = any(_is_valid_substance_seq(ent.get(k)) for k in substance_fields)
        if not has_substance:
            return GateOutput(
                state=GateState.MISSING,
                must_id="PD-CH2-017",
                detail=f"Domain entity {name} contains names only without attributes, invariants, or contracts",
            )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="DomainModel satisfies measurable substance predicate with attributes, invariants, or contracts",
    )


def evaluate_pd_ch2_018_architecture_record_substance(
    architecture_record: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """PD-CH2-018 (Master L1795, L1825, AppA L4972-5054, AppF L10090): ArchitectureRecord substance."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-018",
            detail="Caller lacks qualified evaluator authority",
        )

    if not isinstance(architecture_record, Mapping):
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-018",
            detail="ArchitectureRecord must be a mapping",
        )

    components = architecture_record.get("components")
    interfaces = architecture_record.get("interfaces")
    dep_edges = architecture_record.get("dependency_edges")
    if dep_edges is None:
        dep_edges = architecture_record.get("dependencies")
    data_flows = architecture_record.get("data_flows")
    if data_flows is None:
        data_flows = architecture_record.get("data_flow")
    source_refs = architecture_record.get("source_refs")

    missing_or_invalid = []
    for label, val in (
        ("components", components),
        ("interfaces", interfaces),
        ("dependency_edges", dep_edges),
        ("data_flows", data_flows),
        ("source_refs", source_refs),
    ):
        if not _is_valid_substance_seq(val):
            missing_or_invalid.append(label)

    if missing_or_invalid:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-018",
            detail=f"ArchitectureRecord missing required Master fields: {', '.join(missing_or_invalid)}",
        )

    return GateOutput(
        state=GateState.SATISFIED,
        detail="ArchitectureRecord satisfies Master measurable substance predicate",
    )


def evaluate_p3a_gate(
    manifest: Mapping[str, Any],
    *,
    authority: Optional[str] = None,
) -> GateOutput:
    """Composite gate evaluator for Lifecycle P3A obligations (PD-CH2-013..018)."""
    if authority != QUALIFIED_EVALUATOR_BOUNDARY:
        return GateOutput(
            state=GateState.MISSING,
            must_id="PD-CH2-013",
            detail="Caller lacks qualified evaluator authority",
            failures=[
                "MISSING[PD-CH2-013]", "MISSING[PD-CH2-014]", "MISSING[PD-CH2-015]",
                "MISSING[PD-CH2-016]", "MISSING[PD-CH2-017]", "MISSING[PD-CH2-018]",
            ],
        )

    # 1. PD-CH2-013
    r013 = evaluate_pd_ch2_013_requirement_coverage(
        requirements=manifest.get("requirements", []),
        authority=authority,
    )
    if r013.state != GateState.SATISFIED:
        return r013

    # 2. PD-CH2-014
    r014 = evaluate_pd_ch2_014_domain_invariants(
        domain_entities=manifest.get("domain_entities", []),
        authority=authority,
    )
    if r014.state != GateState.SATISFIED:
        return r014

    # 3. PD-CH2-015
    r015 = evaluate_pd_ch2_015_architecture_provenance(
        architecture_elements=manifest.get("architecture_elements", []),
        authority=authority,
    )
    if r015.state != GateState.SATISFIED:
        return r015

    # 4. PD-CH2-016
    r016 = evaluate_pd_ch2_016_dependency_relationships(
        material_dependencies=manifest.get("material_dependencies", []),
        represented_edges=manifest.get("represented_edges", []),
        authority=authority,
    )
    if r016.state != GateState.SATISFIED:
        return r016

    # 5. PD-CH2-017
    r017 = evaluate_pd_ch2_017_domain_model_substance(
        domain_model=manifest.get("domain_model", {}),
        authority=authority,
    )
    if r017.state != GateState.SATISFIED:
        return r017

    # 6. PD-CH2-018
    r018 = evaluate_pd_ch2_018_architecture_record_substance(
        architecture_record=manifest.get("architecture_record", {}),
        authority=authority,
    )
    if r018.state != GateState.SATISFIED:
        return r018

    return GateOutput(
        state=GateState.SATISFIED,
        detail="All P3A architecture and domain modeling invariants satisfied",
    )
