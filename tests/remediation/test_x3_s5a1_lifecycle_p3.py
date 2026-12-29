"""X3 Session S5a-1 behavioral kill tests for lifecycle_p3a, lifecycle_p3b, lifecycle_p3c_p8_p10."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.gate import GateState
from sclass.product.lifecycle_p3a import (
    evaluate_p3a_gate,
    evaluate_pd_ch2_013_requirement_coverage,
    evaluate_pd_ch2_014_domain_invariants,
    evaluate_pd_ch2_015_architecture_provenance,
    evaluate_pd_ch2_016_dependency_relationships,
    evaluate_pd_ch2_017_domain_model_substance,
    evaluate_pd_ch2_018_architecture_record_substance,
)
from sclass.product.lifecycle_p3b import (
    DECIDABLE_FRAGMENTS,
    evaluate_p3b_gate,
    evaluate_pd_ch2_020_decidable_invariants,
    evaluate_pd_ch2_021_cross_entity_constraints,
    evaluate_pd_ch2_022_change_surface_boundary_closure,
    evaluate_pd_ch2_023_boundary_data_flow_contracts,
    evaluate_pd_ch2_024_interface_signatures_typed_contracts,
    evaluate_pd_ch2_025_unknown_contradiction_handling,
)
from sclass.product.lifecycle_p3c_p8_p10 import (
    ReleaseEvaluationOutput,
    evaluate_p3c_p8_p10_gate,
    evaluate_pd_ch2_026_adr_design_digest_binding,
    evaluate_pd_ch2_028_unique_must_ids,
    evaluate_pd_ch2_051_p8_retry_budget_exhaustion,
    evaluate_pd_ch2_052_p9_task_aggregation_findings_closure,
    evaluate_pd_ch2_053_p10_kernel_release_evaluation,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


def _assert_fail(res, must_id: str, detail: str, state: GateState = GateState.MISSING, failures=None) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail
    if failures is not None:
        assert res.failures == failures


# =============================================================================
# lifecycle_p3a
# =============================================================================


def _valid_p3a_manifest() -> dict:
    return {
        "requirements": [{"id": "R1", "semantic_coverage": True}],
        "domain_entities": [{"name": "Order", "invariants": ["amount >= 0"]}],
        "architecture_elements": [{"name": "API", "provenance": {"requirement_id": "R1"}}],
        "material_dependencies": [{"source": "A", "destination": "B"}],
        "represented_edges": [("A", "B")],
        "domain_model": {"entities": [{"name": "Order", "attributes": ["id:str"], "invariants": ["amount >= 0"], "contracts": ["c1"]}]},
        "architecture_record": {"components": ["API"], "interfaces": ["I1"], "dependency_edges": [("A", "B")], "data_flows": [{"id": "F1", "source": "A", "destination": "B"}], "source_refs": ["R1"]},
    }


def test_p3a_all_functions_and_composite_short_circuits() -> None:
    _assert_fail(evaluate_pd_ch2_013_requirement_coverage([{"id": "R1", "semantic_coverage": True}], authority=None), "PD-CH2-013", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_013_requirement_coverage([], authority=AUTH), "PD-CH2-013", "Empty sequence not allowed for key 'requirements'", failures=[])
    _assert_fail(evaluate_pd_ch2_013_requirement_coverage([{}], authority=AUTH), "PD-CH2-013", "Requirement unknown is unmapped without semantic coverage or explicit applicability")
    _assert_fail(evaluate_pd_ch2_013_requirement_coverage([{"id": "R9"}], authority=AUTH), "PD-CH2-013", "Requirement R9 is unmapped without semantic coverage or explicit applicability")
    ok13 = evaluate_pd_ch2_013_requirement_coverage([{"id": "R1", "explicit_applicability": True}], authority=AUTH)
    assert ok13.state == GateState.SATISFIED
    assert ok13.detail == "All applicable requirements have verified semantic coverage or explicit applicability"

    _assert_fail(evaluate_pd_ch2_014_domain_invariants([{"name": "E", "invariants": ["x"]}], authority=None), "PD-CH2-014", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_014_domain_invariants([], authority=AUTH), "PD-CH2-014", "Empty sequence not allowed for key 'domain_entities'", failures=[])
    _assert_fail(evaluate_pd_ch2_014_domain_invariants([{}], authority=AUTH), "PD-CH2-014", "Domain entity unknown has no valid invariants sequence represented")
    _assert_fail(evaluate_pd_ch2_014_domain_invariants([{"name": "Ord"}], authority=AUTH), "PD-CH2-014", "Domain entity Ord has no valid invariants sequence represented")
    ok14 = evaluate_pd_ch2_014_domain_invariants([{"name": "E", "invariants": ["x"]}], authority=AUTH)
    assert ok14.state == GateState.SATISFIED
    assert ok14.detail == "Required domain and data invariants are fully represented"

    _assert_fail(evaluate_pd_ch2_015_architecture_provenance([{"name": "A", "provenance": {"decision_id": "D1"}}], authority=None), "PD-CH2-015", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_015_architecture_provenance([], authority=AUTH), "PD-CH2-015", "Empty sequence not allowed for key 'architecture_elements'", failures=[])
    _assert_fail(evaluate_pd_ch2_015_architecture_provenance([{}], authority=AUTH), "PD-CH2-015", "Architecture element unknown provenance absent or not a mapping")
    _assert_fail(evaluate_pd_ch2_015_architecture_provenance([{"name": "Svc"}], authority=AUTH), "PD-CH2-015", "Architecture element Svc provenance absent or not a mapping")
    _assert_fail(evaluate_pd_ch2_015_architecture_provenance([{"provenance": {"other": "x"}}], authority=AUTH), "PD-CH2-015", "Architecture element unknown lacks attributable requirement, Decision or source-digest")
    ok15_dec = evaluate_pd_ch2_015_architecture_provenance([{"name": "A", "provenance": {"decision_id": "D1"}}], authority=AUTH)
    assert ok15_dec.state == GateState.SATISFIED
    ok15 = evaluate_pd_ch2_015_architecture_provenance([{"name": "A", "provenance": {"source_digest": "sha256:1"}}], authority=AUTH)
    assert ok15.state == GateState.SATISFIED
    assert ok15.detail == "All architecture elements have attributable requirement, Decision or source-digest provenance"

    _assert_fail(evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "B"}], [("A", "B")], authority=None), "PD-CH2-016", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_016_dependency_relationships([], [("A", "B")], authority=AUTH), "PD-CH2-016", "Empty sequence not allowed for key 'material_dependencies'", failures=[])
    _assert_fail(evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "B"}], [], authority=AUTH), "PD-CH2-016", "Empty sequence not allowed for key 'represented_edges'", failures=[])
    _assert_fail(evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "C"}], [("A", "B")], authority=AUTH), "PD-CH2-016", "Material dependency edge (A -> C) absent from represented relationships")
    ok16 = evaluate_pd_ch2_016_dependency_relationships([{"source": "A", "destination": "B"}], [("A", "B")], authority=AUTH)
    assert ok16.state == GateState.SATISFIED
    assert ok16.detail == "All materially affected dependency relationships are represented"

    _assert_fail(evaluate_pd_ch2_017_domain_model_substance({"entities": [{"fields": ["id"]}]}, authority=None), "PD-CH2-017", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_017_domain_model_substance({}, authority=AUTH), "PD-CH2-017", "DomainModel has no entities declared")
    _assert_fail(evaluate_pd_ch2_017_domain_model_substance({"entities": [{}]}, authority=AUTH), "PD-CH2-017", "Domain entity unknown contains names only without attributes, invariants, or contracts")
    _assert_fail(evaluate_pd_ch2_017_domain_model_substance({"entities": [{"name": "Ent"}]}, authority=AUTH), "PD-CH2-017", "Domain entity Ent contains names only without attributes, invariants, or contracts")
    ok17 = evaluate_pd_ch2_017_domain_model_substance({"entities": [{"name": "E", "attributes": ["id:str"], "invariants": ["c1"], "contracts": ["k1"]}]}, authority=AUTH)
    assert ok17.state == GateState.SATISFIED
    assert ok17.detail == "DomainModel satisfies measurable substance predicate with attributes, invariants, or contracts"

    _assert_fail(evaluate_pd_ch2_018_architecture_record_substance({"components": ["C"], "contracts": ["K"]}, authority=None), "PD-CH2-018", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_018_architecture_record_substance({}, authority=AUTH), "PD-CH2-018", "ArchitectureRecord missing required Master fields: components, interfaces, dependency_edges, data_flows, source_refs")
    _assert_fail(evaluate_pd_ch2_018_architecture_record_substance({"components": ["C"]}, authority=AUTH), "PD-CH2-018", "ArchitectureRecord missing required Master fields: interfaces, dependency_edges, data_flows, source_refs")
    ok18 = evaluate_pd_ch2_018_architecture_record_substance({"components": ["C"], "interfaces": ["I1"], "dependency_edges": [("C", "D")], "data_flows": [{"id": "F1", "source": "C", "destination": "D"}], "source_refs": ["R1"]}, authority=AUTH)
    assert ok18.state == GateState.SATISFIED
    assert ok18.detail == "ArchitectureRecord satisfies Master measurable substance predicate"

    _assert_fail(
        evaluate_p3a_gate({}, authority=None),
        "PD-CH2-013",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-013]", "MISSING[PD-CH2-014]", "MISSING[PD-CH2-015]",
            "MISSING[PD-CH2-016]", "MISSING[PD-CH2-017]", "MISSING[PD-CH2-018]",
        ],
    )
    for key, val, mid in (
        ("requirements", [], "PD-CH2-013"),
        ("domain_entities", [], "PD-CH2-014"),
        ("architecture_elements", [], "PD-CH2-015"),
        ("material_dependencies", [], "PD-CH2-016"),
        ("domain_model", {}, "PD-CH2-017"),
        ("architecture_record", {}, "PD-CH2-018"),
    ):
        m = _valid_p3a_manifest()
        m[key] = val
        r = evaluate_p3a_gate(m, authority=AUTH)
        assert r.state == GateState.MISSING
        assert r.must_id == mid
    ok_all = evaluate_p3a_gate(_valid_p3a_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P3A architecture and domain modeling invariants satisfied"


# =============================================================================
# lifecycle_p3b
# =============================================================================


def _valid_p3b_manifest() -> dict:
    return {
        "invariants": [{"name": "I1", "fragment": "FIRST_ORDER_MONADIC", "supported": True, "claimed_pass": False}],
        "constraints": [{"id": "C1", "relationship": "owns", "cardinality": "1:N"}],
        "change_surface_boundaries": ["B1"],
        "dependency_edges": [("B1", "B2")],
        "data_flows": [{"id": "F1", "source": "A", "destination": "B", "contract": "C", "transformation": "T"}],
        "interfaces": [{"name": "IF1", "signature_type": "int", "domain_contract_type": "int", "requirement_predicate_type": "int"}],
        "has_unknown_contradiction": False,
        "human_waiver_attempted": False,
    }


def test_p3b_all_functions_and_composite_short_circuits() -> None:
    assert DECIDABLE_FRAGMENTS == {
        "FIRST_ORDER_MONADIC", "EQUATIONAL_EQUALITY", "BOUNDED_ARITHMETIC",
        "STRUCTURAL_TYPING", "SUBTYPING_FINITE", "CARDINALITY_BOUNDS",
    }

    _assert_fail(evaluate_pd_ch2_020_decidable_invariants([], authority=None), "PD-CH2-020", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_020_decidable_invariants([], authority=AUTH), "PD-CH2-020", "Empty sequence not allowed for key 'invariants'", failures=[])
    _assert_fail(evaluate_pd_ch2_020_decidable_invariants([{"fragment": "UNDECIDABLE", "supported": False, "claimed_pass": True}], authority=AUTH), "PD-CH2-020", "Unsupported/undecidable invariant unknown attempted self-asserted PASS")
    _assert_fail(evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "FIRST_ORDER_MONADIC", "supported": False, "claimed_pass": True}], authority=AUTH), "PD-CH2-020", "Unsupported/undecidable invariant I attempted self-asserted PASS")
    _assert_fail(evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "HIGHER_ORDER", "supported": True, "claimed_pass": True}], authority=AUTH), "PD-CH2-020", "Unsupported/undecidable invariant I attempted self-asserted PASS")
    _assert_fail(evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "FIRST_ORDER_MONADIC", "claimed_pass": True}], authority=AUTH), "PD-CH2-020", "Unsupported/undecidable invariant I attempted self-asserted PASS")
    assert evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "FIRST_ORDER_MONADIC", "supported": True}], authority=AUTH).state == GateState.SATISFIED
    assert evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "FIRST_ORDER_MONADIC", "supported": True, "claimed_pass": True}], authority=AUTH).state == GateState.SATISFIED
    ok20_unclaimed = evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "HIGHER_ORDER", "supported": False, "claimed_pass": False}], authority=AUTH)
    assert ok20_unclaimed.state == GateState.BLOCKED_ON_HUMAN
    assert evaluate_pd_ch2_020_decidable_invariants([{"name": "I", "fragment": "HIGHER_ORDER", "supported": False}], authority=AUTH).state == GateState.BLOCKED_ON_HUMAN

    _assert_fail(evaluate_pd_ch2_021_cross_entity_constraints([], authority=None), "PD-CH2-021", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_021_cross_entity_constraints([], authority=AUTH), "PD-CH2-021", "Empty sequence not allowed for key 'constraints'", failures=[])
    _assert_fail(evaluate_pd_ch2_021_cross_entity_constraints([{"relationship": "owns"}], authority=AUTH), "PD-CH2-021", "Cross-entity constraint unknown lacks explicit non-empty str relationship or cardinality")
    _assert_fail(evaluate_pd_ch2_021_cross_entity_constraints([{"id": "C9", "relationship": "owns"}], authority=AUTH), "PD-CH2-021", "Cross-entity constraint C9 lacks explicit non-empty str relationship or cardinality")
    ok21 = evaluate_pd_ch2_021_cross_entity_constraints([{"id": "C1", "relationship": "owns", "cardinality": "1:N"}], authority=AUTH)
    assert ok21.state == GateState.SATISFIED
    assert ok21.detail == "All cross-entity constraints declare explicit relationships and cardinalities"

    _assert_fail(evaluate_pd_ch2_022_change_surface_boundary_closure(["B1"], [("B1", "B2")], authority=None), "PD-CH2-022", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_022_change_surface_boundary_closure([], [("B1", "B2")], authority=AUTH), "PD-CH2-022", "Empty sequence not allowed for key 'change_surface_boundaries'", failures=[])
    _assert_fail(evaluate_pd_ch2_022_change_surface_boundary_closure(["B1"], [], authority=AUTH), "PD-CH2-022", "Empty sequence not allowed for key 'dependency_edges'", failures=[])
    _assert_fail(evaluate_pd_ch2_022_change_surface_boundary_closure(["B3"], [("B1", "B2")], authority=AUTH), "PD-CH2-022", "ChangeSurface boundary B3 absent from dependency edge closure")
    ok22 = evaluate_pd_ch2_022_change_surface_boundary_closure(["B2"], [("B1", "B2")], authority=AUTH)
    assert ok22.state == GateState.SATISFIED
    assert ok22.detail == "Architecture dependency edges cover complete ChangeSurfaceAnalysis boundary closure"

    _assert_fail(evaluate_pd_ch2_023_boundary_data_flow_contracts([], authority=None), "PD-CH2-023", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_023_boundary_data_flow_contracts([], authority=AUTH), "PD-CH2-023", "Empty sequence not allowed for key 'data_flows'", failures=[])
    _assert_fail(evaluate_pd_ch2_023_boundary_data_flow_contracts([{"source": "A", "destination": "B", "contract": "C"}], authority=AUTH), "PD-CH2-023", "Data flow unknown lacks complete non-empty str binding of source, destination, contract, or transformation")
    _assert_fail(evaluate_pd_ch2_023_boundary_data_flow_contracts([{"id": "F9", "source": "A", "destination": "B", "contract": "C"}], authority=AUTH), "PD-CH2-023", "Data flow F9 lacks complete non-empty str binding of source, destination, contract, or transformation")
    ok23 = evaluate_pd_ch2_023_boundary_data_flow_contracts([{"id": "F1", "source": "A", "destination": "B", "contract": "C", "transformation": "T"}], authority=AUTH)
    assert ok23.state == GateState.SATISFIED
    assert ok23.detail == "All boundary-crossing data flows bind source, destination, contract and transformation"

    _assert_fail(evaluate_pd_ch2_024_interface_signatures_typed_contracts([], authority=None), "PD-CH2-024", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_024_interface_signatures_typed_contracts([], authority=AUTH), "PD-CH2-024", "Empty sequence not allowed for key 'interfaces'", failures=[])
    _assert_fail(evaluate_pd_ch2_024_interface_signatures_typed_contracts([{"signature_type": "int", "domain_contract_type": "str", "requirement_predicate_type": "int"}], authority=AUTH), "PD-CH2-024", "Interface unknown signature_type ('int'), domain_contract_type ('str'), and requirement_predicate_type ('int') must be explicit matching non-empty strings")
    _assert_fail(evaluate_pd_ch2_024_interface_signatures_typed_contracts([{"name": "IF1", "signature_type": "int", "domain_contract_type": "int", "requirement_predicate_type": "str"}], authority=AUTH), "PD-CH2-024", "Interface IF1 signature_type ('int'), domain_contract_type ('int'), and requirement_predicate_type ('str') must be explicit matching non-empty strings")
    ok24 = evaluate_pd_ch2_024_interface_signatures_typed_contracts([{"name": "IF1", "signature_type": "int", "domain_contract_type": "int", "requirement_predicate_type": "int"}], authority=AUTH)
    assert ok24.state == GateState.SATISFIED
    assert ok24.detail == "Interface signatures strictly agree with typed domain contracts and predicates"

    _assert_fail(evaluate_pd_ch2_025_unknown_contradiction_handling(False, authority=None), "PD-CH2-025", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_025_unknown_contradiction_handling("no", authority=AUTH), "PD-CH2-025", "Arguments must be exact booleans")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_025_unknown_contradiction_handling(False, "no", authority=AUTH), "PD-CH2-025", "Arguments must be exact booleans")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_025_unknown_contradiction_handling(True, True, authority=AUTH), "PD-CH2-025", "Unknown or undecidable contradiction returns MISSING; absent analysis cannot be waived")
    ok25 = evaluate_pd_ch2_025_unknown_contradiction_handling(False, False, authority=AUTH)
    assert ok25.state == GateState.SATISFIED
    assert ok25.detail == "No undecidable contradictions present; analysis complete"

    _assert_fail(
        evaluate_p3b_gate({}, authority=None),
        "PD-CH2-020",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-020]", "MISSING[PD-CH2-021]", "MISSING[PD-CH2-022]",
            "MISSING[PD-CH2-023]", "MISSING[PD-CH2-024]", "MISSING[PD-CH2-025]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p3b_gate(bad, authority=AUTH), "PD-CH2-020", "Manifest is empty or missing required fields")  # type: ignore[arg-type]
    for key, val, mid in (
        ("invariants", [], "PD-CH2-020"),
        ("constraints", [], "PD-CH2-021"),
        ("change_surface_boundaries", [], "PD-CH2-022"),
        ("data_flows", [], "PD-CH2-023"),
        ("interfaces", [], "PD-CH2-024"),
        ("has_unknown_contradiction", True, "PD-CH2-025"),
    ):
        m = _valid_p3b_manifest()
        m[key] = val
        r = evaluate_p3b_gate(m, authority=AUTH)
        assert r.state == GateState.MISSING
        assert r.must_id == mid
    ok_all = evaluate_p3b_gate(_valid_p3b_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P3B architecture constraints and interface invariants satisfied"
    m_bad_waiver = _valid_p3b_manifest()
    m_bad_waiver["human_waiver_attempted"] = "not-a-bool"
    _assert_fail(evaluate_p3b_gate(m_bad_waiver, authority=AUTH), "PD-CH2-025", "Arguments must be exact booleans")


# =============================================================================
# lifecycle_p3c_p8_p10
# =============================================================================


def _valid_p3c_manifest() -> dict:
    return {
        "adr_sources": [{"id": "ADR-1", "digest": "sha256:1", "lint_passed": True, "is_stale": False}],
        "must_ids": ["PD-1", "PD-2"],
        "retry_budget_remaining": 2,
        "earliest_affected_phase": "P3",
        "routed_phase": "P3",
        "required_p7_tasks": ["T1"],
        "aggregated_p7_tasks": ["T1"],
        "open_mandatory_findings": [],
        "kernel_release_evaluation": "ALLOW",
        "product_checks_pass": True,
    }


def test_p3c_p8_p10_all_functions_and_composite_short_circuits() -> None:
    out = ReleaseEvaluationOutput(status="DENIED", detail="d", failures=["f"])
    assert str(out) == "DENIED"
    assert out.state == "DENIED"
    with pytest.raises(FrozenInstanceError):
        out.status = "SATISFIED"  # type: ignore[misc]

    _assert_fail(evaluate_pd_ch2_026_adr_design_digest_binding([], authority=None), "PD-CH2-026", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_026_adr_design_digest_binding([], authority=AUTH), "PD-CH2-026", "Empty sequence not allowed for key 'adr_sources'", failures=[])
    _assert_fail(evaluate_pd_ch2_026_adr_design_digest_binding([{"digest": "", "lint_passed": True, "is_stale": False}], authority=AUTH), "PD-CH2-026", "ADR source unknown is stale, un-digest-bound, failed structure lint, or omitted required fields")
    _assert_fail(evaluate_pd_ch2_026_adr_design_digest_binding([{"id": "A", "digest": "d", "lint_passed": False, "is_stale": False}], authority=AUTH), "PD-CH2-026", "ADR source A is stale, un-digest-bound, failed structure lint, or omitted required fields")
    _assert_fail(evaluate_pd_ch2_026_adr_design_digest_binding([{"id": "A", "digest": "d", "lint_passed": True, "is_stale": True}], authority=AUTH), "PD-CH2-026", "ADR source A is stale, un-digest-bound, failed structure lint, or omitted required fields")
    _assert_fail(evaluate_pd_ch2_026_adr_design_digest_binding([{"id": "A", "digest": "d", "is_stale": False}], authority=AUTH), "PD-CH2-026", "ADR source A is stale, un-digest-bound, failed structure lint, or omitted required fields")
    ok26_def = evaluate_pd_ch2_026_adr_design_digest_binding([{"id": "A", "digest": "d", "lint_passed": True}], authority=AUTH)
    assert ok26_def.state == GateState.MISSING
    ok26 = evaluate_pd_ch2_026_adr_design_digest_binding([{"id": "A", "digest": "d", "lint_passed": True, "is_stale": False}], authority=AUTH)
    assert ok26.state == GateState.SATISFIED
    assert ok26.detail == "All ADR and design sources are digest-bound and pass structure/reference lint"

    _assert_fail(evaluate_pd_ch2_028_unique_must_ids(["A"], authority=None), "PD-CH2-028", "Caller lacks qualified evaluator authority")
    for bad in ([], "AB"):
        _assert_fail(evaluate_pd_ch2_028_unique_must_ids(bad, authority=AUTH), "PD-CH2-028", "must_ids must be a non-empty list or tuple")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_028_unique_must_ids(["M1", "M1"], authority=AUTH), "PD-CH2-028", "Duplicate or reassigned MUST ID detected: M1")
    ok28 = evaluate_pd_ch2_028_unique_must_ids(["M1", "M2"], authority=AUTH)
    assert ok28.state == GateState.SATISFIED
    assert ok28.detail == "All MUST IDs are globally unique, reserved, and un-reassigned"

    _assert_fail(evaluate_pd_ch2_051_p8_retry_budget_exhaustion(1, "P3", "P3", authority=None), "PD-CH2-051", "Caller lacks qualified evaluator authority", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_051_p8_retry_budget_exhaustion(True, "P3", "P3", authority=AUTH), "PD-CH2-051", "retry_budget_remaining must be an exact int", state=GateState.BLOCKED_ON_HUMAN)  # type: ignore[arg-type]
    for eap, rp in ((None, "P3"), ("PX", "P3"), ("P3", None), ("P3", "PX")):
        _assert_fail(evaluate_pd_ch2_051_p8_retry_budget_exhaustion(1, eap, rp, authority=AUTH), "PD-CH2-051", "earliest_affected_phase and routed_phase must be valid lifecycle phases in P0..P11", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_051_p8_retry_budget_exhaustion(0, "P3", "P3", authority=AUTH), "PD-CH2-051", "P8 RetryBudget exhausted; repair stopped for human intervention", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_051_p8_retry_budget_exhaustion(1, "P3", "P6", authority=AUTH), "PD-CH2-051", "P8 repair routed to P6 instead of earliest affected phase P3", state=GateState.BLOCKED_ON_HUMAN)
    ok51 = evaluate_pd_ch2_051_p8_retry_budget_exhaustion(1, "P3", "P3", authority=AUTH)
    assert ok51.state == GateState.SATISFIED
    assert ok51.detail == "P8 repair cleanly routed to P3 within remaining RetryBudget"

    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], [], authority=None), "PD-CH2-052", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], None, authority=AUTH), "PD-CH2-052", "open_mandatory_findings must be provided as an explicit empty sequence")
    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure([], ["T1"], [], authority=AUTH), "PD-CH2-052", "Empty sequence not allowed for key 'required_p7_tasks'", failures=[])
    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], [], [], authority=AUTH), "PD-CH2-052", "Empty sequence not allowed for key 'aggregated_p7_tasks'", failures=[])
    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], "bad", authority=AUTH), "PD-CH2-052", "Invalid type for sequence key 'open_mandatory_findings': expected Sequence, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1", "T2"], ["T1"], [], authority=AUTH), "PD-CH2-052", "Required P7 task result T2 omitted from P9 aggregation")
    _assert_fail(evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], ["F1"], authority=AUTH), "PD-CH2-052", "P9 has 1 open mandatory findings without admissible closure")
    ok52 = evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["T1"], ["T1"], [], authority=AUTH)
    assert ok52.state == GateState.SATISFIED
    assert ok52.detail == "P9 successfully aggregated all required P7 results and closed mandatory findings"

    r53_noauth = evaluate_pd_ch2_053_p10_kernel_release_evaluation("ALLOW", True, authority=None)
    assert r53_noauth.status == "MISSING[PD-CH2-053]"
    assert r53_noauth.detail == "Caller lacks qualified evaluator authority"
    assert r53_noauth.failures == ["MISSING[PD-CH2-053]"]
    for denied in ("DENIED", "deny"):
        r53_d = evaluate_pd_ch2_053_p10_kernel_release_evaluation(denied, True, authority=AUTH)
        assert r53_d.status == "DENIED"
        assert r53_d.detail == "Combined ReleaseEvaluation=DENIED: frozen kernel denial cannot be overridden by product checks"
    r53_fail = evaluate_pd_ch2_053_p10_kernel_release_evaluation("ALLOW", False, authority=AUTH)
    assert r53_fail.status == "MISSING[PD-CH2-053]"
    assert r53_fail.detail == "Product release checks failed"
    assert r53_fail.failures == ["MISSING[PD-CH2-053]"]
    r53_unk = evaluate_pd_ch2_053_p10_kernel_release_evaluation("MAYBE", True, authority=AUTH)
    assert r53_unk.status == "MISSING[PD-CH2-053]"
    assert r53_unk.detail == "Unrecognized kernel ReleaseEvaluation state: MAYBE"
    assert r53_unk.failures == ["MISSING[PD-CH2-053]"]
    for allow in ("ALLOW", "ALLOWED", "SATISFIED"):
        r53_ok = evaluate_pd_ch2_053_p10_kernel_release_evaluation(allow, True, authority=AUTH)
        assert r53_ok.status == "SATISFIED"
        assert r53_ok.detail == "Kernel ReleaseEvaluation allowed and all product checks pass"
    r53_def = evaluate_pd_ch2_053_p10_kernel_release_evaluation("ALLOW", authority=AUTH)
    assert r53_def.status == "SATISFIED"
    assert r53_def.detail == "Kernel ReleaseEvaluation allowed and all product checks pass"

    _assert_fail(
        evaluate_p3c_p8_p10_gate({}, authority=None),
        "PD-CH2-026",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-026]", "MISSING[PD-CH2-028]", "BLOCKED_ON_HUMAN[PD-CH2-051]",
            "MISSING[PD-CH2-052]", "MISSING[PD-CH2-053]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p3c_p8_p10_gate(bad, authority=AUTH), "PD-CH2-026", "Manifest is empty or missing required fields")  # type: ignore[arg-type]
    missing_k = _valid_p3c_manifest()
    missing_k.pop("must_ids")
    r_mk = evaluate_p3c_p8_p10_gate(missing_k, authority=AUTH)
    assert r_mk.state == GateState.MISSING
    assert r_mk.must_id == "PD-CH2-026"
    assert r_mk.detail == "Missing required manifest keys: {'must_ids'}"

    for key, val, expected_state in (
        ("adr_sources", [], GateState.MISSING),
        ("must_ids", ["X", "X"], GateState.MISSING),
        ("retry_budget_remaining", 0, GateState.BLOCKED_ON_HUMAN),
        ("required_p7_tasks", [], GateState.MISSING),
        ("kernel_release_evaluation", "DENIED", "DENIED"),
    ):
        m = _valid_p3c_manifest()
        m[key] = val
        assert evaluate_p3c_p8_p10_gate(m, authority=AUTH).state == expected_state

    ok_all = evaluate_p3c_p8_p10_gate(_valid_p3c_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P3C, P8, P9, and P10 lifecycle requirements satisfied"
