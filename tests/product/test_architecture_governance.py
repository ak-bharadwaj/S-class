"""Unit tests for Chapter 1 Architecture Governance & Subordination Evaluators (F4).

Covers:
- PD-CH1-001: Control-plane thesis
- PD-CH1-002: Subordination to frozen v6.0.1 package
- PD-CH1-004: Concept classification & kernel type exclusion
- PD-CH1-005: Artifact authority class declaration
- PD-CH1-006: Namespace authority isolation
- PD-CH1-007: v1 authority floor preservation
- Public gate path: evaluate_architecture_governance_gate / evaluate_ch1_gate
"""
import pytest

from sclass.product.gate import GateState
from sclass.product.architecture_governance import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    evaluate_pd_ch1_001_control_plane_thesis,
    evaluate_pd_ch1_002_frozen_package_subordination,
    evaluate_pd_ch1_004_concept_classification,
    evaluate_pd_ch1_005_authority_class_declaration,
    evaluate_pd_ch1_006_namespace_authority_isolation,
    evaluate_pd_ch1_007_v1_authority_floor_preservation,
    evaluate_architecture_governance_gate,
    evaluate_ch1_gate,
)


# =============================================================================
# PD-CH1-001: Control-plane thesis
# =============================================================================

def test_ch1_001_valid_evidence_accepted():
    valid = {
        "must_id": "PD-CH1-001",
        "component_role": "control_plane",
        "responsibilities": ["engineering_gates", "authorization", "evidence_admissibility"],
        "owns_ide_semantics": False,
        "owns_model_semantics": False,
        "owns_worker_semantics": False,
    }
    out = evaluate_pd_ch1_001_control_plane_thesis(valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-CH1-001"


def test_ch1_001_unauthorized_caller_rejected():
    valid = {"must_id": "PD-CH1-001", "component_role": "control_plane"}
    out = evaluate_pd_ch1_001_control_plane_thesis(valid, authority="UNAUTHORIZED")
    assert out.state == GateState.MISSING
    out_none = evaluate_pd_ch1_001_control_plane_thesis(valid, authority=None)
    assert out_none.state == GateState.MISSING


def test_ch1_001_forbidden_roles_rejected():
    for forbidden in ["ide", "model", "agent_loop", "workflow_engine", "replacement_parser"]:
        bad = {"must_id": "PD-CH1-001", "component_role": forbidden}
        out = evaluate_pd_ch1_001_control_plane_thesis(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert out.state == GateState.MISSING, f"Role {forbidden} should be rejected"


def test_ch1_001_forbidden_ide_semantics_rejected():
    bad = {"must_id": "PD-CH1-001", "owns_ide_semantics": True}
    out = evaluate_pd_ch1_001_control_plane_thesis(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


def test_ch1_001_missing_evidence_rejected():
    assert evaluate_pd_ch1_001_control_plane_thesis(None, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING
    assert evaluate_pd_ch1_001_control_plane_thesis({}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


def test_ch1_001_invalid_input_safe():
    assert evaluate_pd_ch1_001_control_plane_thesis("bad-input", authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


# =============================================================================
# PD-CH1-002: Subordination to frozen v6.0.1 package
# =============================================================================

def test_ch1_002_valid_evidence_accepted():
    valid = {
        "must_id": "PD-CH1-002",
        "subordinate_to_frozen_package": True,
        "conflicts_with_kernel": False,
        "overrides_kernel_predicate": False,
    }
    out = evaluate_pd_ch1_002_frozen_package_subordination(valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.SATISFIED


def test_ch1_002_unauthorized_caller_rejected():
    valid = {"must_id": "PD-CH1-002", "subordinate_to_frozen_package": True}
    assert evaluate_pd_ch1_002_frozen_package_subordination(valid, authority=None).state == GateState.MISSING


def test_ch1_002_contradictory_kernel_predicate_rejected():
    conflicting = {
        "must_id": "PD-CH1-002",
        "subordinate_to_frozen_package": True,
        "conflicts_with_kernel": True,  # Overrides/conflicts!
    }
    out = evaluate_pd_ch1_002_frozen_package_subordination(conflicting, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


def test_ch1_002_missing_subordination_rejected():
    missing = {"must_id": "PD-CH1-002"}
    assert evaluate_pd_ch1_002_frozen_package_subordination(missing, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


# =============================================================================
# PD-CH1-004: Concept classification & kernel type exclusion
# =============================================================================

def test_ch1_004_valid_evidence_accepted():
    valid = {
        "must_id": "PD-CH1-004",
        "concept_name": "WorkType",
        "classifications": ["PROCESS_ARTIFACT"],
        "presented_as_kernel_type": False,
    }
    out = evaluate_pd_ch1_004_concept_classification(valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.SATISFIED


def test_ch1_004_unauthorized_caller_rejected():
    valid = {"must_id": "PD-CH1-004", "concept_name": "WorkType", "classifications": ["PROCESS_ARTIFACT"]}
    assert evaluate_pd_ch1_004_concept_classification(valid, authority=None).state == GateState.MISSING


def test_ch1_004_presented_as_kernel_type_rejected():
    bad = {
        "must_id": "PD-CH1-004",
        "concept_name": "Playbook",
        "classifications": ["GUIDANCE"],
        "presented_as_kernel_type": True,  # Forbidden presentation as kernel type
    }
    out = evaluate_pd_ch1_004_concept_classification(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


def test_ch1_004_multiple_classifications_rejected():
    bad = {
        "must_id": "PD-CH1-004",
        "concept_name": "MultiConcept",
        "classifications": ["PROCESS_ARTIFACT", "GUIDANCE"],  # Must belong to exactly one
    }
    out = evaluate_pd_ch1_004_concept_classification(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


def test_ch1_004_unregistered_classification_rejected():
    bad = {
        "must_id": "PD-CH1-004",
        "concept_name": "Custom",
        "classifications": ["UNKNOWN_CLASS"],
    }
    out = evaluate_pd_ch1_004_concept_classification(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


# =============================================================================
# PD-CH1-005: Artifact authority class declaration
# =============================================================================

def test_ch1_005_valid_evidence_accepted():
    for auth_class in ["PROCESS_ARTIFACT", "DOCUMENTATION", "PROJECTION", "GUIDANCE", "IMPLEMENTATION_METADATA"]:
        valid = {"must_id": "PD-CH1-005", "authority_class": auth_class}
        out = evaluate_pd_ch1_005_authority_class_declaration(valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
        assert out.state == GateState.SATISFIED


def test_ch1_005_unauthorized_caller_rejected():
    valid = {"must_id": "PD-CH1-005", "authority_class": "GUIDANCE"}
    assert evaluate_pd_ch1_005_authority_class_declaration(valid, authority=None).state == GateState.MISSING


def test_ch1_005_omitted_authority_class_rejected():
    bad = {"must_id": "PD-CH1-005"}
    assert evaluate_pd_ch1_005_authority_class_declaration(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


def test_ch1_005_unregistered_authority_class_rejected():
    bad = {"must_id": "PD-CH1-005", "authority_class": "KERNEL_AUTHORITY"}
    assert evaluate_pd_ch1_005_authority_class_declaration(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


def test_ch1_005_self_asserted_trust_verdict_rejected():
    bad = {"must_id": "PD-CH1-005", "authority_class": "GUIDANCE", "self_asserted_trust": True}
    assert evaluate_pd_ch1_005_authority_class_declaration(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


# =============================================================================
# PD-CH1-006: Namespace authority isolation
# =============================================================================

def test_ch1_006_valid_evidence_accepted():
    valid = {
        "must_id": "PD-CH1-006",
        "source_namespace": "sclass.product",
        "target_namespace": "sclass.product",
        "defines_cross_namespace_authority": False,
        "isolation_enforced": True,
    }
    out = evaluate_pd_ch1_006_namespace_authority_isolation(valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.SATISFIED


def test_ch1_006_unauthorized_caller_rejected():
    valid = {"must_id": "PD-CH1-006", "isolation_enforced": True}
    assert evaluate_pd_ch1_006_namespace_authority_isolation(valid, authority=None).state == GateState.MISSING


def test_ch1_006_cross_namespace_authority_rejected():
    bad = {
        "must_id": "PD-CH1-006",
        "source_namespace": "sclass.product",
        "target_namespace": "sclass_semantics_v6_0_1",
        "defines_cross_namespace_authority": True,
    }
    out = evaluate_pd_ch1_006_namespace_authority_isolation(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


# =============================================================================
# PD-CH1-007: v1 authority floor preservation
# =============================================================================

def test_ch1_007_valid_evidence_accepted():
    valid = {
        "must_id": "PD-CH1-007",
        "work_type": "FEATURE",
        "domain": "Backend",
        "mandatory_controls_preserved": True,
        "removes_mandatory_control": False,
    }
    out = evaluate_pd_ch1_007_v1_authority_floor_preservation(valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.SATISFIED


def test_ch1_007_unauthorized_caller_rejected():
    valid = {"must_id": "PD-CH1-007", "mandatory_controls_preserved": True}
    assert evaluate_pd_ch1_007_v1_authority_floor_preservation(valid, authority=None).state == GateState.MISSING


def test_ch1_007_relaxed_security_or_evidence_floor_rejected():
    bad = {
        "must_id": "PD-CH1-007",
        "work_type": "FEATURE",
        "mandatory_controls_preserved": True,
        "lowers_security_floor": True,
    }
    out = evaluate_pd_ch1_007_v1_authority_floor_preservation(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out.state == GateState.MISSING


def test_ch1_007_unsupported_work_type_rejected():
    bad = {
        "must_id": "PD-CH1-007",
        "work_type": "REFACTOR_MASSIVE",
        "mandatory_controls_preserved": True,
    }
    assert evaluate_pd_ch1_007_v1_authority_floor_preservation(bad, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING


# =============================================================================
# Public Gate Path: evaluate_architecture_governance_gate
# =============================================================================

def test_architecture_governance_public_gate_path():
    all_valid = [
        {
            "must_id": "PD-CH1-001",
            "component_role": "control_plane",
            "responsibilities": ["engineering_gates"],
            "owns_ide_semantics": False,
            "owns_model_semantics": False,
            "owns_worker_semantics": False,
        },
        {
            "must_id": "PD-CH1-002",
            "subordinate_to_frozen_package": True,
            "conflicts_with_kernel": False,
            "overrides_kernel_predicate": False,
        },
        {
            "must_id": "PD-CH1-004",
            "concept_name": "WorkType",
            "classifications": ["PROCESS_ARTIFACT"],
            "presented_as_kernel_type": False,
        },
        {"must_id": "PD-CH1-005", "authority_class": "PROCESS_ARTIFACT"},
        {
            "must_id": "PD-CH1-006",
            "isolation_enforced": True,
            "defines_cross_namespace_authority": False,
        },
        {
            "must_id": "PD-CH1-007",
            "mandatory_controls_preserved": True,
            "removes_mandatory_control": False,
            "work_type": "FEATURE",
            "domain": "Backend",
        },
    ]
    gate_out = evaluate_architecture_governance_gate(all_valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert gate_out.state == GateState.SATISFIED

    # Alias check
    alias_out = evaluate_ch1_gate(all_valid, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert alias_out.state == GateState.SATISFIED


def test_architecture_governance_public_gate_unauthorized_fails():
    gate_out = evaluate_architecture_governance_gate([{"must_id": "PD-CH1-001"}], authority=None)
    assert gate_out.state == GateState.MISSING


def test_architecture_governance_public_gate_rejects_on_single_violation():
    items = [
        {
            "must_id": "PD-CH1-001",
            "component_role": "control_plane",
            "responsibilities": ["engineering_gates"],
            "owns_ide_semantics": False,
            "owns_model_semantics": False,
            "owns_worker_semantics": False,
        },
        {
            "must_id": "PD-CH1-002",
            "subordinate_to_frozen_package": False,
            "conflicts_with_kernel": False,
            "overrides_kernel_predicate": False,
        },  # Violation!
    ]
    gate_out = evaluate_architecture_governance_gate(items, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert gate_out.state == GateState.MISSING
    assert gate_out.must_id == "PD-CH1-002"


def test_architecture_governance_all_defensive_and_branch_paths():
    """Cover remaining forbidden role/responsibility, non-mapping evidence, and dispatch checks."""
    # L117, L129: forbidden role & forbidden responsibility
    assert (
        evaluate_pd_ch1_001_control_plane_thesis(
            {
                "component_role": "ide",
                "responsibilities": [],
                "owns_ide_semantics": False,
                "owns_model_semantics": False,
                "owns_worker_semantics": False,
            },
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.MISSING
    )
    assert (
        evaluate_pd_ch1_001_control_plane_thesis(
            {
                "component_role": "control_plane",
                "responsibilities": ["ide"],
                "owns_ide_semantics": False,
                "owns_model_semantics": False,
                "owns_worker_semantics": False,
            },
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.MISSING
    )
    # L148, L179, L198, L206, L222-223, L237, L256, L291, L345, L359
    assert evaluate_pd_ch1_002_frozen_package_subordination("bad", authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    assert (
        evaluate_pd_ch1_002_frozen_package_subordination(
            {
                "subordinate_to_frozen_package": True,
                "conflicts_with_kernel": False,
                "overrides_kernel_predicate": False,
                "shadows_canonical_semantics": True,
            },
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.MISSING
    )
    assert evaluate_pd_ch1_004_concept_classification("bad", authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    assert (
        evaluate_pd_ch1_004_concept_classification(
            {"concept_name": "C1", "is_kernel_canonical": True},
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.MISSING
    )
    assert (
        evaluate_pd_ch1_004_concept_classification(
            {
                "concept_name": "C1",
                "is_kernel_canonical": False,
                "presented_as_kernel_type": False,
                "classification": "INVALID_CLASS",
            },
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.MISSING
    )
    assert evaluate_pd_ch1_005_authority_class_declaration("bad", authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    assert evaluate_pd_ch1_006_namespace_authority_isolation("bad", authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    assert evaluate_pd_ch1_007_v1_authority_floor_preservation("bad", authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.MISSING  # type: ignore[arg-type]
    assert (
        evaluate_pd_ch1_007_v1_authority_floor_preservation(
            {"removes_mandatory_control": False, "relaxes_evidence_floor": True},
            authority=QUALIFIED_EVALUATOR_BOUNDARY,
        ).state
        == GateState.MISSING
    )
    # L402, L415, L418
    r_empty = evaluate_architecture_governance_gate([], authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_empty.state == GateState.MISSING and r_empty.must_id == "PD-CH1-001"
    assert r_empty.detail == "No architectural evidence provided"

    r_bad_item = evaluate_architecture_governance_gate(["bad"], authority=QUALIFIED_EVALUATOR_BOUNDARY)  # type: ignore[list-item]
    assert r_bad_item.state == GateState.MISSING and r_bad_item.must_id == "PD-CH1-001"
    assert r_bad_item.detail == "Invalid evidence item format"

    r_unk = evaluate_architecture_governance_gate([{"must_id": "UNKNOWN"}], authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert r_unk.state == GateState.MISSING and r_unk.must_id == "PD-CH1-001"
    assert r_unk.detail == "Unrecognized must_id: 'UNKNOWN'"


def test_architecture_governance_batch14a_survivor_killers():
    auth = QUALIFIED_EVALUATOR_BOUNDARY
    # Unauthorized calls with VALID evidence for every per-MUST evaluator + aggregate gate
    valid_1 = {
        "owns_ide_semantics": False,
        "owns_model_semantics": False,
        "owns_worker_semantics": False,
        "responsibilities": [],
    }
    valid_2 = {"subordinate_to_frozen_package": True, "conflicts_with_kernel": False, "overrides_kernel_predicate": False}
    valid_4 = {"concept_name": "PolicyRule", "presented_as_kernel_type": False, "classifications": ["ADVISORY"]}
    valid_5 = {"declared_authority_class": "NON_NORMATIVE", "is_authoritative": False}
    valid_6 = {
        "source_namespace": "product",
        "target_namespace": "product",
        "defines_cross_namespace_authority": False,
        "isolation_enforced": True,
    }
    valid_7 = {"removes_mandatory_control": False, "work_type": "BUG_FIX", "domain": "Backend", "mandatory_controls_preserved": True}

    assert evaluate_pd_ch1_001_control_plane_thesis(valid_1, authority="WRONG").must_id == "PD-CH1-001"
    assert evaluate_pd_ch1_001_control_plane_thesis(valid_1, authority="WRONG").detail == "Caller lacks qualified evaluator authority"
    assert evaluate_pd_ch1_001_control_plane_thesis(None, authority=auth).detail == "Omitted or invalid evidence mapping"

    assert evaluate_pd_ch1_002_frozen_package_subordination(valid_2, authority="WRONG").must_id == "PD-CH1-002"
    assert evaluate_pd_ch1_002_frozen_package_subordination(valid_2, authority="WRONG").detail == "Caller lacks qualified evaluator authority"
    assert evaluate_pd_ch1_002_frozen_package_subordination(None, authority=auth).detail == "Omitted or invalid evidence mapping"

    assert evaluate_pd_ch1_004_concept_classification(valid_4, authority="WRONG").must_id == "PD-CH1-004"
    assert evaluate_pd_ch1_004_concept_classification(valid_4, authority="WRONG").detail == "Caller lacks qualified evaluator authority"
    assert evaluate_pd_ch1_004_concept_classification(None, authority=auth).detail == "Omitted or invalid evidence mapping"

    assert evaluate_pd_ch1_005_authority_class_declaration(valid_5, authority="WRONG").must_id == "PD-CH1-005"
    assert evaluate_pd_ch1_005_authority_class_declaration(valid_5, authority="WRONG").detail == "Caller lacks qualified evaluator authority"
    assert evaluate_pd_ch1_005_authority_class_declaration(None, authority=auth).detail == "Omitted or invalid evidence mapping"

    assert evaluate_pd_ch1_006_namespace_authority_isolation(valid_6, authority="WRONG").must_id == "PD-CH1-006"
    assert evaluate_pd_ch1_006_namespace_authority_isolation(valid_6, authority="WRONG").detail == "Caller lacks qualified evaluator authority"
    assert evaluate_pd_ch1_006_namespace_authority_isolation(None, authority=auth).detail == "Omitted or invalid evidence mapping"

    assert evaluate_pd_ch1_007_v1_authority_floor_preservation(valid_7, authority="WRONG").must_id == "PD-CH1-007"
    assert evaluate_pd_ch1_007_v1_authority_floor_preservation(valid_7, authority="WRONG").detail == "Caller lacks qualified evaluator authority"
    assert evaluate_pd_ch1_007_v1_authority_floor_preservation(None, authority=auth).detail == "Omitted or invalid evidence mapping"

    agg_unauth = evaluate_architecture_governance_gate([{"must_id": "PD-CH1-001", **valid_1}], authority="WRONG")
    assert agg_unauth.state == GateState.MISSING and agg_unauth.must_id == "PD-CH1-001"
    assert agg_unauth.detail == "Caller lacks qualified evaluator authority"

    # Exact detail & must_id assertions on PD-CH1-001/004/006/007 branches
    r1_role = evaluate_pd_ch1_001_control_plane_thesis(
        {**valid_1, "role": "ide"}, authority=auth
    )
    assert r1_role.must_id == "PD-CH1-001" and r1_role.detail == "Component declared with forbidden role: 'ide'"

    r1_resp = evaluate_pd_ch1_001_control_plane_thesis(
        {**valid_1, "responsibilities": ["workflow_engine"]}, authority=auth
    )
    assert r1_resp.must_id == "PD-CH1-001" and r1_resp.detail == "Component declared with forbidden responsibility: 'workflow_engine'"

    r2_shadow = evaluate_pd_ch1_002_frozen_package_subordination({**valid_2, "shadows_canonical_semantics": True}, authority=auth)
    assert r2_shadow.must_id == "PD-CH1-002"

    r4_kcanon = evaluate_pd_ch1_004_concept_classification({**valid_4, "is_kernel_canonical": True}, authority=auth)
    assert r4_kcanon.must_id == "PD-CH1-004"

    r4_none_cls = evaluate_pd_ch1_004_concept_classification(
        {"concept_name": "C", "presented_as_kernel_type": False, "classification": None}, authority=auth
    )
    assert r4_none_cls.must_id == "PD-CH1-004"
    assert r4_none_cls.detail == "Concept must belong to exactly one classification, found 0"

    r4_bad_tax = evaluate_pd_ch1_004_concept_classification(
        {"concept_name": "C", "presented_as_kernel_type": False, "classification": "UNKNOWN_CLASS"}, authority=auth
    )
    assert r4_bad_tax.must_id == "PD-CH1-004"
    assert r4_bad_tax.detail == "Classification 'UNKNOWN_CLASS' not in closed product taxonomy"

    r5_unrec = evaluate_pd_ch1_005_authority_class_declaration(
        {"declared_authority_class": "BOGUS", "is_authoritative": False}, authority=auth
    )
    assert r5_unrec.must_id == "PD-CH1-005"

    r6_cross = evaluate_pd_ch1_006_namespace_authority_isolation(
        {
            "source_namespace": "product",
            "target_namespace": "kernel",
            "defines_cross_namespace_authority": False,
            "asserts_authority_over_target": True,
            "isolation_enforced": True,
        },
        authority=auth,
    )
    assert r6_cross.detail == "Namespace 'product' cannot assert authority over 'kernel'"

    r7_relax = evaluate_pd_ch1_007_v1_authority_floor_preservation({**valid_7, "relaxes_evidence_floor": True}, authority=auth)
    assert r7_relax.must_id == "PD-CH1-007"
    r7_dom = evaluate_pd_ch1_007_v1_authority_floor_preservation({**valid_7, "domain": "FINANCE"}, authority=auth)
    assert r7_dom.detail == "Domain 'FINANCE' outside declared v1 slice"
    r7_nomand = evaluate_pd_ch1_007_v1_authority_floor_preservation({**valid_7, "mandatory_controls_preserved": False}, authority=auth)
    assert r7_nomand.must_id == "PD-CH1-007"
    assert evaluate_pd_ch1_007_v1_authority_floor_preservation(valid_7, authority=auth).detail == "v1 authority floor preservation verified"

    agg_ok = evaluate_architecture_governance_gate([{"must_id": "PD-CH1-001", **valid_1}], authority=auth)
    assert agg_ok.state == GateState.SATISFIED and agg_ok.detail == "All architectural governance rules satisfied"

