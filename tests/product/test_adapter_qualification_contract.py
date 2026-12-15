"""Tests for Block 4 Lane A (F10 Adapter Qualification Contract & Verification).

Test matrix: MUST x {gaming, happy, no-authority, malformed/None fail-closed, mutation per decision branch}.
MUSTs covered:
- PD-F10-001: Executable-spec tooling MUST be invoked only through declared F10 adapter contract and category.
- PD-F10-002: A usable adapter MUST bind immutable identity, schemas, qualification and frozen evidence-binding fields.
- PD-F10-003: Only authorized non-agent authority may register/change adapters; changed digest stales evidence.
- PD-F10-004: Adapter execution MUST pass through ExecutionGate with lease, budget, and fence.
- PD-F10-005: Qualification MUST pass all 14 frozen adapter tests, A1, A2, and A3.
- PD-F10-006: CRITICAL-lane independent verification MUST use qualified independent verifier.
"""
from __future__ import annotations

import pytest
from sclass.product.gate import GateOutput, GateState
from sclass.qualification.f10_validation import (
    DEFAULT_RESOURCE_LIMITS,
    build_approval_context_payload,
)
from sclass.product.adapter_qualification_contract import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    FROZEN_EVIDENCE_BINDING_FIELDS,
    FROZEN_ADAPTER_TESTS,
    ADDITIONAL_PRODUCT_TESTS,
    DECLARED_ADAPTER_CATEGORIES,
    UNMAPPED_IN_MASTER,
    CAPABILITY_FAMILY_TO_CATEGORY,
    EXTENSION_CATEGORIES,
    evaluate_pd_f10_001_contract_invocation,
    evaluate_pd_f10_002_usable_adapter_binding,
    evaluate_pd_f10_003_adapter_registration_authority,
    evaluate_pd_f10_004_execution_gate_enforcement,
    evaluate_pd_f10_005_qualification_matrix,
    evaluate_pd_f10_006_independent_verification,
    evaluate_b4_a_gate,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


# -----------------------------------------------------------------------------
# PD-F10-001
# -----------------------------------------------------------------------------
def test_f10_001_happy_path():
    out = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "validator-x", "version": "1.2.3"},
        adapter_record={"declared_contract": True, "category": "schema validators"},
        category="schema validators",
        authority=AUTH,
    )
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-F10-001"


def test_f10_001_gaming_undeclared_direct_call():
    out = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "validator-x", "version": "1.2.3"},
        adapter_record=None,
        category="schema validators",
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F10-001"


def test_f10_001_no_authority_fails_closed():
    out = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "validator-x"},
        adapter_record={"declared_contract": True},
        category="schema validators",
        authority=None,
    )
    assert out.state == GateState.MISSING
    assert "Caller lacks qualified evaluator authority" in out.detail


def test_f10_001_malformed_and_unknown_category():
    out_none = evaluate_pd_f10_001_contract_invocation(None, None, authority=AUTH)
    assert out_none.state == GateState.MISSING

    out_cat = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "x"},
        adapter_record={"declared": True},
        category="unregistered-hack-category",
        authority=AUTH,
    )
    assert out_cat.state == GateState.MISSING
    assert "Undeclared adapter category" in out_cat.detail


def test_f10_master_six_categories_and_extension_rejection():
    assert DECLARED_ADAPTER_CATEGORIES == frozenset({
        "schema validators",
        "contract testers",
        "type checkers",
        "property-test adapters",
        "mutation adapters",
        "repository-intelligence / symbol resolution",
    })
    assert "security/supply-chain" in EXTENSION_CATEGORIES
    assert "security/supply-chain" not in DECLARED_ADAPTER_CATEGORIES
    expected_families = {
        "security-scanner",
        "test-runner",
        "verifier",
        "bounded-predicate-evaluator",
        "pack-qualification",
        "conformance-evaluator",
        "syntax-validator",
        "linter",
        "UNSPECIFIED_IN_MASTER",
    }
    assert set(CAPABILITY_FAMILY_TO_CATEGORY.keys()) == expected_families
    for fam in expected_families:
        mapped = CAPABILITY_FAMILY_TO_CATEGORY[fam]
        assert mapped in DECLARED_ADAPTER_CATEGORIES or mapped == UNMAPPED_IN_MASTER

    # Extension category must be rejected by F10 evaluator today
    out_ext = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "bandit", "version": "1.9.0"},
        adapter_record={"declared_contract": True, "category": "security/supply-chain"},
        category="security/supply-chain",
        authority=AUTH,
    )
    assert out_ext.state == GateState.MISSING
    assert out_ext.must_id == "PD-F10-001"
    assert "Extension category" in out_ext.detail

    # Adapter record declaring extension category while passing another category arg must also fail closed
    out_mismatch = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "bandit", "version": "1.9.0"},
        adapter_record={"declared_contract": True, "category": "security/supply-chain"},
        category="schema validators",
        authority=AUTH,
    )
    assert out_mismatch.state == GateState.MISSING
    assert out_mismatch.must_id == "PD-F10-001"

    # Legacy syntax-validator is not one of the 6 Master F10 categories
    out_legacy = evaluate_pd_f10_001_contract_invocation(
        tool_call={"tool_identity": "validator-x", "version": "1.2.3"},
        adapter_record={"declared_contract": True, "category": "syntax-validator"},
        category="syntax-validator",
        authority=AUTH,
    )
    assert out_legacy.state == GateState.MISSING


# -----------------------------------------------------------------------------
# PD-F10-002
# -----------------------------------------------------------------------------
def test_f10_002_happy_path():
    out = evaluate_pd_f10_002_usable_adapter_binding(
        {
            "adapter_id": "A-1",
            "tool_identity": "validator-x@1.2.3",
            "qualification_record_ref": "QR-99",
            "evidence_binding_fields": list(FROZEN_EVIDENCE_BINDING_FIELDS),
        },
        authority=AUTH,
    )
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-F10-002"


def test_f10_002_gaming_missing_qualification_and_fields():
    out = evaluate_pd_f10_002_usable_adapter_binding(
        {
            "adapter_id": "A-1",
            "tool_identity": "validator-x@1.2.3",
            "qualification_record_ref": None,
            "evidence_binding_fields": ["obligation_id", "target_snapshot"],
        },
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F10-002"


def test_f10_002_no_authority_fails_closed():
    out = evaluate_pd_f10_002_usable_adapter_binding(
        {"qualification_record_ref": "QR-1", "evidence_binding_fields": list(FROZEN_EVIDENCE_BINDING_FIELDS)},
        authority="INVALID",
    )
    assert out.state == GateState.MISSING
    assert "Caller lacks qualified evaluator authority" in out.detail


def test_f10_002_malformed_and_partial_fields():
    assert evaluate_pd_f10_002_usable_adapter_binding(None, authority=AUTH).state == GateState.MISSING
    out = evaluate_pd_f10_002_usable_adapter_binding(
        {"qualification_record_ref": "QR-1", "evidence_binding_fields": ["raw_result_digest"]},
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert "Adapter omits frozen evidence-binding fields" in out.detail


# -----------------------------------------------------------------------------
# PD-F10-003
# -----------------------------------------------------------------------------
def test_f10_003_happy_path():
    ctx = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="lead-architect",
        approver_role="security-reviewer",
        adapter_digest="sha256:" + "a" * 64,
    )
    out = evaluate_pd_f10_003_adapter_registration_authority(
        actor="lead-architect",
        operation="REGISTER_ADAPTER",
        approval_set=ctx["approval_set"],
        approval_context=ctx["approval_context"],
        authority=AUTH,
    )
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-F10-003"


def test_f10_003_gaming_agent_attempt():
    out = evaluate_pd_f10_003_adapter_registration_authority(
        actor="agent",
        operation="REGISTER_ADAPTER",
        canonical_write_authorized=False,
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F10-003"


def test_f10_003_gaming_changed_digest_stales_evidence():
    ctx = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="admin",
        approver_role="security-reviewer",
        adapter_digest="sha256:" + "2" * 64,
    )
    out = evaluate_pd_f10_003_adapter_registration_authority(
        actor="admin",
        operation="VERIFY_ADAPTER",
        approval_set=ctx["approval_set"],
        approval_context=ctx["approval_context"],
        evidence_adapter_digest="sha256:11111111",
        current_adapter_digest="sha256:22222222",
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert "Adapter digest changed after evidence receipt" in out.detail


def test_f10_003_no_authority_and_unauthorized_write():
    out_noauth = evaluate_pd_f10_003_adapter_registration_authority("admin", "REG", True, authority=None)
    assert out_noauth.state == GateState.MISSING
    assert "Caller lacks qualified evaluator authority" in out_noauth.detail

    out_unauth = evaluate_pd_f10_003_adapter_registration_authority("user", "REG", False, authority=AUTH)
    assert out_unauth.state == GateState.MISSING


# -----------------------------------------------------------------------------
# PD-F10-004
# -----------------------------------------------------------------------------
def test_f10_004_happy_path():
    out = evaluate_pd_f10_004_execution_gate_enforcement(
        authorized_request={"id": "REQ-1"},
        execution_lease={"lease_id": "L-1"},
        budget_reservation={"cost": 10},
        fence={"fence_id": "F-1"},
        resource_limits=dict(DEFAULT_RESOURCE_LIMITS),
        authority=AUTH,
    )
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-F10-004"


def test_f10_004_gaming_execution_gate_bypass():
    out = evaluate_pd_f10_004_execution_gate_enforcement(
        authorized_request=None,
        execution_lease=None,
        budget_reservation=None,
        fence=None,
        worker_execute_attempt=True,
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F10-004"


def test_f10_004_timeout_failure():
    out = evaluate_pd_f10_004_execution_gate_enforcement(
        authorized_request={"id": "REQ-1"},
        execution_lease={"lease_id": "L-1"},
        budget_reservation={"cost": 10},
        fence={"fence_id": "F-1"},
        resource_limits=dict(DEFAULT_RESOURCE_LIMITS),
        execution_timeout=True,
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert "Adapter execution timed out" in out.detail


def test_f10_004_no_authority():
    out = evaluate_pd_f10_004_execution_gate_enforcement({"id": "1"}, {"id": "1"}, {"id": "1"}, {"id": "1"}, authority=None)
    assert out.state == GateState.MISSING


# -----------------------------------------------------------------------------
# PD-F10-005
# -----------------------------------------------------------------------------
def _all_pass_tests():
    frozen = {t: {"result": "PASS"} for t in FROZEN_ADAPTER_TESTS}
    additional = {t: {"result": "PASS"} for t in ADDITIONAL_PRODUCT_TESTS}
    return frozen, additional


def test_f10_005_happy_path():
    frozen, additional = _all_pass_tests()
    out = evaluate_pd_f10_005_qualification_matrix(frozen, additional, authority=AUTH)
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-F10-005"


def test_f10_005_gaming_differential_detection_failure():
    frozen, additional = _all_pass_tests()
    additional["A2_differential_result_detection"] = {"result": "FAIL"}
    out = evaluate_pd_f10_005_qualification_matrix(frozen, additional, authority=AUTH)
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F10-005"
    assert "A2_differential_result_detection" in out.detail


def test_f10_005_frozen_test_missing_or_failed():
    frozen, additional = _all_pass_tests()
    frozen["timeout"] = {"result": "FAIL"}
    out = evaluate_pd_f10_005_qualification_matrix(frozen, additional, authority=AUTH)
    assert out.state == GateState.MISSING
    assert "timeout" in out.detail


def test_f10_005_no_authority_and_none_payload():
    assert evaluate_pd_f10_005_qualification_matrix(None, None, authority=None).state == GateState.MISSING
    assert evaluate_pd_f10_005_qualification_matrix(None, None, authority=AUTH).state == GateState.MISSING


# -----------------------------------------------------------------------------
# PD-F10-006
# -----------------------------------------------------------------------------
def test_f10_006_happy_path_critical():
    out = evaluate_pd_f10_006_independent_verification(
        is_critical_lane=True,
        qualified_independent_verifier="verifier-b@4.2",
        primary_result="PASS",
        independent_result="PASS",
        authority=AUTH,
    )
    assert out.state == GateState.SATISFIED
    assert out.must_id == "PD-F10-006"


def test_f10_006_gaming_no_verifier_blocks_on_human():
    out = evaluate_pd_f10_006_independent_verification(
        is_critical_lane=True,
        qualified_independent_verifier=None,
        primary_result="PASS",
        independent_result=None,
        authority=AUTH,
    )
    assert out.state == GateState.BLOCKED_ON_HUMAN
    assert out.must_id == "PD-F10-006"


def test_f10_006_gaming_contradiction_missing():
    out = evaluate_pd_f10_006_independent_verification(
        is_critical_lane=True,
        qualified_independent_verifier="verifier-b@4.2",
        primary_result="PASS",
        independent_result="FAIL",
        authority=AUTH,
    )
    assert out.state == GateState.MISSING
    assert out.must_id == "PD-F10-006"
    assert "Contradiction" in out.detail


def test_f10_006_non_critical_lane_satisfied():
    out = evaluate_pd_f10_006_independent_verification(
        is_critical_lane=False,
        qualified_independent_verifier=None,
        authority=AUTH,
    )
    assert out.state == GateState.SATISFIED


def test_f10_006_no_authority():
    out = evaluate_pd_f10_006_independent_verification(True, "verifier-b", "PASS", "PASS", authority=None)
    assert out.state == GateState.MISSING


# -----------------------------------------------------------------------------
# Aggregate Gate
# -----------------------------------------------------------------------------
def test_evaluate_b4_a_gate_aggregate():
    frozen, additional = _all_pass_tests()
    ctx = build_approval_context_payload(
        requester_principal_id="ci-bot",
        approver_principal_id="admin",
        approver_role="security-reviewer",
        adapter_digest="sha256:" + "a" * 64,
    )
    payload = {
        "tool_call": {"tool_identity": "val"},
        "adapter_record": {"declared_contract": True},
        "category": "schema validators",
        "adapter": {
            "tool_identity": "validator-x@1.2.3",
            "qualification_record_ref": "QR",
            "evidence_binding_fields": list(FROZEN_EVIDENCE_BINDING_FIELDS),
        },
        "actor": "admin",
        "operation": "REG",
        "approval_set": ctx["approval_set"],
        "approval_context": ctx["approval_context"],
        "authorized_request": {"id": 1},
        "execution_lease": {"id": 1},
        "budget_reservation": {"id": 1},
        "fence": {"id": 1},
        "resource_limits": dict(DEFAULT_RESOURCE_LIMITS),
        "frozen_required_tests": frozen,
        "additional_product_tests": additional,
        "is_critical_lane": True,
        "qualified_independent_verifier": "ver",
        "primary_result": "PASS",
        "independent_result": "PASS",
    }
    gate_out = evaluate_b4_a_gate(payload, authority=AUTH)
    assert len(gate_out) == 6
    for m_id, res in gate_out.items():
        assert res.state == GateState.SATISFIED


def test_b4_a_c11_validation_and_error_branches():
    """Cover remaining PD-F10-001..006 and aggregate non-mapping validation branches."""
    assert evaluate_pd_f10_001_contract_invocation(
        {"tool_identity": "t"}, {"category": "other", "declared_contract": True}, category="schema validators", authority=AUTH
    ).state == GateState.MISSING
    assert evaluate_pd_f10_001_contract_invocation(
        {"tool_identity": "t"}, {"category": "schema validators", "declared_contract": True, "self_attested": True}, category="schema validators", authority=AUTH
    ).state == GateState.MISSING

    good_ad = {"tool_identity": "v@1", "qualification_record_ref": "QR", "evidence_binding_fields": list(FROZEN_EVIDENCE_BINDING_FIELDS)}
    assert evaluate_pd_f10_002_usable_adapter_binding(None, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_002_usable_adapter_binding({}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_002_usable_adapter_binding({"self_attested": True}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_002_usable_adapter_binding({"qualification_record_ref": "QR", "evidence_binding_fields": "bad"}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_002_usable_adapter_binding({"qualification_record_ref": "QR", "evidence_binding_fields": list(FROZEN_EVIDENCE_BINDING_FIELDS), "adapter_digest": ""}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_002_usable_adapter_binding(dict(good_ad, schemas={}), authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_002_usable_adapter_binding(dict(good_ad, schemas={"input_schema": {"a": 1}, "output_schema": {"b": 2}}), conformance_report={"verdict": "QUALIFIED"}, authority=AUTH).state == GateState.SATISFIED
    assert evaluate_pd_f10_002_usable_adapter_binding(good_ad, conformance_report={"verdict": "UNVERIFIED"}, authority=AUTH).state == GateState.MISSING

    assert evaluate_pd_f10_003_adapter_registration_authority("", "REG", True, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_003_adapter_registration_authority("admin", "REG", "yes", authority=AUTH).state == GateState.MISSING  # type: ignore[arg-type]
    assert evaluate_pd_f10_004_execution_gate_enforcement({"id": 1}, {"id": 1}, {"id": 1}, {"id": 1}, resource_limits=DEFAULT_RESOURCE_LIMITS, resource_usage="bad", authority=AUTH).state == GateState.MISSING  # type: ignore[arg-type]
    assert evaluate_pd_f10_004_execution_gate_enforcement({"id": 1}, {"id": 1}, {"id": 1}, {"id": 1}, resource_limits=DEFAULT_RESOURCE_LIMITS, resource_usage={"cpu_s": 999999, "memory_bytes": 1, "tokens": 1}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_004_execution_gate_enforcement({"id": 1}, {"id": 1}, {"id": 1}, {"id": 1}, resource_limits=DEFAULT_RESOURCE_LIMITS, resource_usage={"cpu_s": 0.01, "memory_bytes": 1, "tokens": 1}, authority=AUTH).state == GateState.SATISFIED

    frozen_ok, add_ok = _all_pass_tests()
    assert evaluate_pd_f10_005_qualification_matrix(frozen_ok, add_ok, conformance_report={"verdict": "UNVERIFIED"}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_005_qualification_matrix(frozen_ok, add_ok, conformance_report={"verdict": "QUALIFIED", "report_digest": "0" * 64}, authority=AUTH).state == GateState.MISSING
    assert evaluate_pd_f10_006_independent_verification(True, "ver-a", "PASS", "PASS", primary_verifier="ver-a", authority=AUTH).state == GateState.MISSING
    assert len(evaluate_b4_a_gate("bad", authority=AUTH)) == 6  # type: ignore[arg-type]


def test_b4_a_c3_survivor_killers():
    """Kill C3 survivors on F10-001..006 early returns, details, and aggregate gate dispatch."""
    from sclass.product.adapter_qualification_contract import (
        DECLARED_ADAPTER_CATEGORIES,
        EXTENSION_CATEGORIES,
        evaluate_pd_f10_001_contract_invocation,
        evaluate_pd_f10_002_usable_adapter_binding,
        evaluate_pd_f10_003_adapter_registration_authority,
        evaluate_pd_f10_004_execution_gate_enforcement,
        evaluate_pd_f10_005_qualification_matrix,
    )

    frozen_ok, add_ok = _all_pass_tests()
    decl_cats = sorted(DECLARED_ADAPTER_CATEGORIES)

    # Unauthorized calls with VALID inputs
    assert evaluate_pd_f10_003_adapter_registration_authority("admin", "REGISTER", True, authority="WRONG").must_id == "PD-F10-003"
    assert evaluate_pd_f10_004_execution_gate_enforcement(
        {"id": 1}, {"id": 1}, {"id": 1}, {"id": 1}, resource_limits=DEFAULT_RESOURCE_LIMITS, authority="WRONG"
    ).must_id == "PD-F10-004"
    assert evaluate_pd_f10_005_qualification_matrix(frozen_ok, add_ok, authority="WRONG").must_id == "PD-F10-005"

    # PD-F10-001 category mismatch & extension category exact detail
    if EXTENSION_CATEGORIES:
        ext_cat = sorted(EXTENSION_CATEGORIES)[0]
        r01_ext = evaluate_pd_f10_001_contract_invocation(
            {"adapter_id": "A", "operation": "parse"},
            {"adapter_id": "A", "category": ext_cat},
            decl_cats[0],
            authority=AUTH,
        )
        assert r01_ext.must_id == "PD-F10-001"
        assert r01_ext.detail == f"Adapter record declares extension category '{ext_cat}', not accepted pending Master amendment (Item H)"
    r01_mis = evaluate_pd_f10_001_contract_invocation(
        {"adapter_id": "A", "operation": "parse"},
        {"adapter_id": "A", "category": decl_cats[1]},
        decl_cats[0],
        authority=AUTH,
    )
    assert r01_mis.must_id == "PD-F10-001"
    assert r01_mis.detail == f"Adapter record category '{decl_cats[1]}' does not match declared category '{decl_cats[0]}'"

    # PD-F10-005 missing frozen test detail & non-mapping conformance_report
    bad_frozen = dict(frozen_ok)
    first_frozen = next(iter(bad_frozen))
    bad_frozen[first_frozen] = {"result": "FAIL"}
    r05_f = evaluate_pd_f10_005_qualification_matrix(bad_frozen, add_ok, authority=AUTH)
    assert r05_f.must_id == "PD-F10-005" and r05_f.detail == f"Frozen adapter qualification test failed or missing: {first_frozen}"
    r05_rep = evaluate_pd_f10_005_qualification_matrix(frozen_ok, add_ok, conformance_report="not-mapping", authority=AUTH)  # type: ignore[arg-type]
    assert r05_rep.state == GateState.MISSING and r05_rep.must_id == "PD-F10-005"

    # Aggregate empty + single-key OR-groups + omitted bool defaults
    agg_empty = evaluate_b4_a_gate({}, authority=AUTH)
    assert [agg_empty[k].must_id for k in ("PD-F10-001", "PD-F10-002", "PD-F10-003", "PD-F10-004", "PD-F10-005", "PD-F10-006")] == [
        "PD-F10-001", "PD-F10-002", "PD-F10-003", "PD-F10-004", "PD-F10-005", "PD-F10-006"
    ]
    assert evaluate_b4_a_gate({"tool_call": {}}, authority=AUTH)["PD-F10-001"].detail != "Payload missing required key: tool_call or adapter_record"
    assert evaluate_b4_a_gate({"actor": "agent"}, authority=AUTH)["PD-F10-003"].detail != "Payload missing required key: actor or operation"
    r_f10_4 = evaluate_b4_a_gate(
        {"authorized_request": {"id": 1}, "execution_lease": {"id": 1}, "budget_reservation": {"id": 1}, "fence": {"id": 1}, "resource_limits": DEFAULT_RESOURCE_LIMITS},
        authority=AUTH,
    )["PD-F10-004"]
    assert r_f10_4.state == GateState.SATISFIED
    assert evaluate_b4_a_gate({"frozen_required_tests": {}}, authority=AUTH)["PD-F10-005"].detail != "Payload missing required qualification matrix keys"
    assert evaluate_b4_a_gate({"adapter": None}, authority=AUTH)["PD-F10-002"].detail != "Payload missing required key: adapter"
    assert evaluate_b4_a_gate({"is_critical_lane": True}, authority=AUTH)["PD-F10-006"].detail != "Payload missing required key: is_critical_lane"

