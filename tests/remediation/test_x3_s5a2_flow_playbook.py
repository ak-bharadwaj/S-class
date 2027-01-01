"""X3 Session S5a-2 behavioral kill tests for execution_flow_testinput, oss_qualification_playbook."""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, REQUIRED_PLAYBOOK_PHASES
from sclass.product.execution_flow_testinput import (
    FLOWS_REQUIRING_BASELINE,
    REQUIRED_TEST_INPUT_KEYS,
    evaluate_b4_d_gate,
    evaluate_pd_ch3_010_flow_baseline_binding,
    evaluate_pd_ch3_011_adapter_qualification_disclosure,
    evaluate_pd_ch3_012_ux_interruption_budget_authority,
    evaluate_pd_ch3_014_lifecycle_example_adversarial_failure,
    evaluate_pd_ch4_009_test_input_set_binding,
    evaluate_pd_ch4_012_reference_exact_resolution,
)
from sclass.product.gate import GateState
from sclass.product.oss_qualification_playbook import (
    OSS_QUALIFICATION_FIELDS,
    evaluate_b6_b_gate,
    evaluate_pd_ch6_003_pack_activation,
    evaluate_pd_ch6_006_playbook_content,
    evaluate_pd_ch6_013_stack_pack_adapters,
    evaluate_pd_ch6_014_oss_qualification_record,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


def _assert_fail(res, must_id: str, detail: str, state=GateState.MISSING) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail


# =============================================================================
# execution_flow_testinput
# =============================================================================


def test_execution_flow_testinput_all_functions_and_aggregate() -> None:
    assert FLOWS_REQUIRING_BASELINE == frozenset({"UPGRADE", "MIGRATION", "PERFORMANCE", "CI", "PR_REVIEW"})
    assert REQUIRED_TEST_INPUT_KEYS == frozenset({
        "tests", "conftest", "fixtures", "test_data", "runner_configuration",
        "markers", "plugins", "discovery_inputs", "environment_identity",
    })

    # PD-CH3-010 (covers cov exc L90)
    _assert_fail(evaluate_pd_ch3_010_flow_baseline_binding("STANDARD", rollback_inputs_bound=True, verification_inputs_bound=True, authority=None), "PD-CH3-010", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_010_flow_baseline_binding("", rollback_inputs_bound=True, verification_inputs_bound=True, authority=AUTH), "PD-CH3-010", "flow_type must be a non-empty string")
    _assert_fail(evaluate_pd_ch3_010_flow_baseline_binding("STANDARD", rollback_inputs_bound=1, verification_inputs_bound=True, authority=AUTH), "PD-CH3-010", "rollback_inputs_bound and verification_inputs_bound must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_010_flow_baseline_binding("STANDARD", rollback_inputs_bound=True, verification_inputs_bound=1, authority=AUTH), "PD-CH3-010", "rollback_inputs_bound and verification_inputs_bound must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_010_flow_baseline_binding("UNKNOWN_FLOW", rollback_inputs_bound=True, verification_inputs_bound=True, authority=AUTH), "PD-CH3-010", "Unrecognized flow type: UNKNOWN_FLOW")
    for ft in ("STANDARD", "DEFAULT", "NORMAL"):
        ok_std = evaluate_pd_ch3_010_flow_baseline_binding(ft.lower(), None, rollback_inputs_bound=False, verification_inputs_bound=False, authority=AUTH)
        assert ok_std.state == GateState.SATISFIED
        assert ok_std.detail == f"{ft} flow baseline and rollback/verification inputs bound"
    for bd, rb, vb in [(None, True, True), (123, True, True), ("d", False, True), ("d", True, False)]:
        _assert_fail(
            evaluate_pd_ch3_010_flow_baseline_binding("upgrade", bd, rollback_inputs_bound=rb, verification_inputs_bound=vb, authority=AUTH),  # type: ignore[arg-type]
            "PD-CH3-010",
            "UPGRADE flow missing baseline binding or rollback/verification inputs",
        )
    ok10 = evaluate_pd_ch3_010_flow_baseline_binding("upgrade", "sha256:base", rollback_inputs_bound=True, verification_inputs_bound=True, authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.must_id == "PD-CH3-010"
    assert ok10.detail == "UPGRADE flow baseline and rollback/verification inputs bound"

    # PD-CH3-011
    _assert_fail(evaluate_pd_ch3_011_adapter_qualification_disclosure("ad1", True, True, authority=None), "PD-CH3-011", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_011_adapter_qualification_disclosure("", True, True, authority=AUTH), "PD-CH3-011", "adapter_identity must be a non-empty string")
    _assert_fail(evaluate_pd_ch3_011_adapter_qualification_disclosure("ad1", 1, True, authority=AUTH), "PD-CH3-011", "is_qualified and marked_supported must be boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_011_adapter_qualification_disclosure("ad1", True, 1, authority=AUTH), "PD-CH3-011", "is_qualified and marked_supported must be boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_011_adapter_qualification_disclosure("ad1", False, True, authority=AUTH), "PD-CH3-011", "Unqualified adapter 'ad1' presented as supported rather than open qualification")
    ok11 = evaluate_pd_ch3_011_adapter_qualification_disclosure("ad1", False, False, authority=AUTH)
    assert ok11.state == GateState.SATISFIED
    assert ok11.must_id == "PD-CH3-011"
    assert ok11.detail == "Adapter 'ad1' qualification status correctly disclosed"
    assert evaluate_pd_ch3_011_adapter_qualification_disclosure("ad1", True, True, authority=AUTH).state == GateState.SATISFIED

    # PD-CH3-012 (omit decision_suppressed_by_cap to kill default False->True M0094!)
    _assert_fail(evaluate_pd_ch3_012_ux_interruption_budget_authority(False, False, interruption_budget_exceeded=False, authority=None), "PD-CH3-012", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_012_ux_interruption_budget_authority(1, False, interruption_budget_exceeded=False, authority=AUTH), "PD-CH3-012", "Arguments must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_012_ux_interruption_budget_authority(False, 1, interruption_budget_exceeded=False, authority=AUTH), "PD-CH3-012", "Arguments must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_012_ux_interruption_budget_authority(False, False, interruption_budget_exceeded=True, authority=AUTH), "PD-CH3-012", "Human decision was suppressed by turn/token budget cap; human authority cannot be silently bypassed", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch3_012_ux_interruption_budget_authority(True, True, interruption_budget_exceeded=False, authority=AUTH), "PD-CH3-012", "Human decision was suppressed by turn/token budget cap; human authority cannot be silently bypassed", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch3_012_ux_interruption_budget_authority(True, False, interruption_budget_exceeded=None, authority=AUTH), "PD-CH3-012", "interruption_budget_exceeded must be explicitly False")
    ok12 = evaluate_pd_ch3_012_ux_interruption_budget_authority(True, interruption_budget_exceeded=False, authority=AUTH)
    assert ok12.state == GateState.SATISFIED
    assert ok12.must_id == "PD-CH3-012"
    assert ok12.detail == "Human-decision authority preserved without silent cap suppression"

    # PD-CH3-014
    _assert_fail(evaluate_pd_ch3_014_lifecycle_example_adversarial_failure(True, True, True, authority=None), "PD-CH3-014", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_014_lifecycle_example_adversarial_failure(1, True, True, authority=AUTH), "PD-CH3-014", "Invalid type for boolean key 'exercises_real_gate_outputs': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_014_lifecycle_example_adversarial_failure(True, 1, True, authority=AUTH), "PD-CH3-014", "Invalid type for boolean key 'has_adversarial_claim_failure': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_014_lifecycle_example_adversarial_failure(True, True, 1, authority=AUTH), "PD-CH3-014", "Invalid type for boolean key 'has_test_integrity_failure': expected bool, got int")  # type: ignore[arg-type]
    for a, b, c in [(False, True, True), (True, False, True), (True, True, False)]:
        _assert_fail(evaluate_pd_ch3_014_lifecycle_example_adversarial_failure(a, b, c, authority=AUTH), "PD-CH3-014", "Lifecycle example omits real gate outputs, adversarial claim, or test-integrity failure")
    ok14 = evaluate_pd_ch3_014_lifecycle_example_adversarial_failure(True, True, True, authority=AUTH)
    assert ok14.state == GateState.SATISFIED
    assert ok14.must_id == "PD-CH3-014"
    assert ok14.detail == "Canonical lifecycle examples exercise real gates, adversarial claim, and test-integrity failure"

    # PD-CH4-012
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, authority=None), "PD-CH4-012", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("", "s", True, authority=AUTH), "PD-CH4-012", "Invalid type or empty value for key 'path_reference': expected str, got str")
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "", True, authority=AUTH), "PD-CH4-012", "Invalid type or empty value for key 'symbol_reference': expected str, got str")
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", 1, authority=AUTH), "PD-CH4-012", "Invalid type for boolean key 'target_snapshot_pinned': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, is_unresolved=1, authority=AUTH), "PD-CH4-012", "Invalid type for boolean key 'is_unresolved': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, is_ambiguous=1, authority=AUTH), "PD-CH4-012", "Invalid type for boolean key 'is_ambiguous': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, is_fuzzy_match=1, authority=AUTH), "PD-CH4-012", "Invalid type for boolean key 'is_fuzzy_match': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", False, authority=AUTH), "PD-CH4-012", "Unresolved reference or unpinned target snapshot")
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, is_unresolved=True, authority=AUTH), "PD-CH4-012", "Unresolved reference or unpinned target snapshot")
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, is_ambiguous=True, authority=AUTH), "PD-CH4-012", "Ambiguous reference cannot resolve to single exact target")
    _assert_fail(evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, is_fuzzy_match=True, authority=AUTH), "PD-CH4-012", "Fuzzy-match reference resolution prohibited; exact match required")
    ok_r12 = evaluate_pd_ch4_012_reference_exact_resolution("p", "s", True, authority=AUTH)
    assert ok_r12.state == GateState.SATISFIED
    assert ok_r12.must_id == "PD-CH4-012"
    assert ok_r12.detail == "Reference resolved exactly against pinned target snapshot"

    # PD-CH4-009 (covers CF M0188 L294)
    tis = {k: ["ok"] for k in REQUIRED_TEST_INPUT_KEYS}
    _assert_fail(evaluate_pd_ch4_009_test_input_set_binding(tis, is_before_red=True, authority=None), "PD-CH4-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch4_009_test_input_set_binding({}, is_before_red=True, authority=AUTH), "PD-CH4-009", "TestInputSet omitted or not bound before red phase")
    _assert_fail(evaluate_pd_ch4_009_test_input_set_binding(tis, is_before_red=False, authority=AUTH), "PD-CH4-009", "TestInputSet omitted or not bound before red phase")
    _assert_fail(evaluate_pd_ch4_009_test_input_set_binding(tis, is_before_red=None, authority=AUTH), "PD-CH4-009", "TestInputSet omitted or not bound before red phase")
    partial_tis = {k: v for k, v in tis.items() if k != "markers"}
    _assert_fail(evaluate_pd_ch4_009_test_input_set_binding(partial_tis, is_before_red=True, authority=AUTH), "PD-CH4-009", "TestInputSet omits declared complete inputs: ['markers']")
    ok09 = evaluate_pd_ch4_009_test_input_set_binding(tis, is_before_red=True, authority=AUTH)
    assert ok09.state == GateState.SATISFIED
    assert ok09.must_id == "PD-CH4-009"
    assert ok09.detail == "Complete TestInputSet bound before red phase with all declared components"

    # Aggregate evaluate_b4_d_gate (covers cov exc L329; key names in string kill if-not-isinstance->if-False!)
    non_map = evaluate_b4_d_gate("flow_type adapter_identity human_decision_required exercises_real_gate_outputs path_reference test_input_set", authority=AUTH)  # type: ignore[arg-type]
    assert non_map["PD-CH3-010"].detail == "Payload missing required key: flow_type"
    empty = evaluate_b4_d_gate({}, authority=AUTH)
    assert set(empty.keys()) == {"PD-CH3-010", "PD-CH3-011", "PD-CH3-012", "PD-CH3-014", "PD-CH4-012", "PD-CH4-009"}
    _assert_fail(empty["PD-CH3-010"], "PD-CH3-010", "Payload missing required key: flow_type")
    _assert_fail(empty["PD-CH3-011"], "PD-CH3-011", "Payload missing required key: adapter_identity")
    _assert_fail(empty["PD-CH3-012"], "PD-CH3-012", "Payload missing required key: human_decision_required")
    _assert_fail(empty["PD-CH3-014"], "PD-CH3-014", "Payload missing required key: exercises_real_gate_outputs")
    _assert_fail(empty["PD-CH4-012"], "PD-CH4-012", "Payload missing reference resolution keys")
    _assert_fail(empty["PD-CH4-009"], "PD-CH4-009", "Payload missing required key: test_input_set")

    for k in ("path_reference", "symbol_reference"):
        out = evaluate_b4_d_gate({k: "x"}, authority=AUTH)
        assert out["PD-CH4-012"].detail != empty["PD-CH4-012"].detail
    # Defaults False & explicit True forwarding in aggregate for PD-CH3-012, PD-CH3-014, PD-CH4-012
    assert evaluate_b4_d_gate({"human_decision_required": True}, authority=AUTH)["PD-CH3-012"].state == GateState.SATISFIED
    assert evaluate_b4_d_gate({"human_decision_required": True, "decision_suppressed_by_cap": True}, authority=AUTH)["PD-CH3-012"].state == GateState.BLOCKED_ON_HUMAN
    assert evaluate_b4_d_gate({"human_decision_required": False, "interruption_budget_exceeded": True}, authority=AUTH)["PD-CH3-012"].state == GateState.BLOCKED_ON_HUMAN
    assert evaluate_b4_d_gate({"exercises_real_gate_outputs": True}, authority=AUTH)["PD-CH3-014"].state == GateState.MISSING
    assert evaluate_b4_d_gate({"exercises_real_gate_outputs": True, "has_adversarial_claim_failure": True}, authority=AUTH)["PD-CH3-014"].state == GateState.MISSING
    assert evaluate_b4_d_gate({"exercises_real_gate_outputs": True, "has_test_integrity_failure": True}, authority=AUTH)["PD-CH3-014"].state == GateState.MISSING
    assert evaluate_b4_d_gate({"path_reference": "a", "symbol_reference": "b"}, authority=AUTH)["PD-CH4-012"].state == GateState.MISSING
    assert evaluate_b4_d_gate({"path_reference": "a", "symbol_reference": "b", "target_snapshot_pinned": True}, authority=AUTH)["PD-CH4-012"].state == GateState.SATISFIED
    assert evaluate_b4_d_gate({"path_reference": "a", "symbol_reference": "b", "target_snapshot_pinned": True, "is_unresolved": True}, authority=AUTH)["PD-CH4-012"].state == GateState.MISSING
    assert evaluate_b4_d_gate({"path_reference": "a", "symbol_reference": "b", "target_snapshot_pinned": True, "is_ambiguous": True}, authority=AUTH)["PD-CH4-012"].state == GateState.MISSING
    assert evaluate_b4_d_gate({"path_reference": "a", "symbol_reference": "b", "target_snapshot_pinned": True, "is_fuzzy_match": True}, authority=AUTH)["PD-CH4-012"].state == GateState.MISSING

    full = evaluate_b4_d_gate(
        {
            "flow_type": "CI",
            "baseline_digest": "sha256:base",
            "rollback_inputs_bound": True,
            "verification_inputs_bound": True,
            "adapter_identity": "ad1",
            "is_qualified": True,
            "marked_supported": True,
            "human_decision_required": True,
            "decision_suppressed_by_cap": False,
            "interruption_budget_exceeded": False,
            "exercises_real_gate_outputs": True,
            "has_adversarial_claim_failure": True,
            "has_test_integrity_failure": True,
            "path_reference": "src/a.py",
            "symbol_reference": "fn",
            "target_snapshot_pinned": True,
            "test_input_set": tis,
            "is_before_red": True,
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH3-010", "PD-CH3-011", "PD-CH3-012", "PD-CH3-014", "PD-CH4-012", "PD-CH4-009"}
    assert all(v.state == GateState.SATISFIED for v in full.values())


# =============================================================================
# oss_qualification_playbook
# =============================================================================


def test_oss_qualification_playbook_all_functions_and_aggregate() -> None:
    # PD-CH6-013 (covers CF M0002 L40, cov exc L57, CF M0022 L66)
    _assert_fail(evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {"f": {"qualified": True}}}, authority=None), "PD-CH6-013", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_013_stack_pack_adapters(None, authority=AUTH), "PD-CH6-013", "Stack pack definition missing entirely")
    _assert_fail(evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {}, "explicitly_blocked_checks": []}, authority=AUTH), "PD-CH6-013", "Stack pack neither references qualified adapter capability families nor blocks checks")
    # Only blocked checks (adapter_refs empty) satisfies PD-CH6-013
    assert evaluate_pd_ch6_013_stack_pack_adapters({"explicitly_blocked_checks": ["chk1"]}, authority=AUTH).state == GateState.SATISFIED
    # Non-dict info defaults qualified=False and applicable_checks=[family]
    _assert_fail(evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {"famA": "unqualified"}}, authority=AUTH), "PD-CH6-013", "Unqualified adapter family famA has unblocked applicable checks")
    assert evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {"famA": "unqualified"}, "explicitly_blocked_checks": ["famA"]}, authority=AUTH).state == GateState.SATISFIED
    _assert_fail(evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {"famB": {"applicable_checks": ["c1"]}}}, authority=AUTH), "PD-CH6-013", "Unqualified adapter family famB has unblocked applicable checks")
    ok13 = evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {"famB": {"qualified": False, "applicable_checks": ["c1"]}}, "explicitly_blocked_checks": ["c1"]}, authority=AUTH)
    assert ok13.state == GateState.SATISFIED
    assert ok13.must_id == "PD-CH6-013"
    assert ok13.detail == "Stack pack references qualified adapter capability families or explicitly blocks applicable checks"
    assert evaluate_pd_ch6_013_stack_pack_adapters({"adapter_capability_families": {"famC": {"qualified": True}}}, authority=AUTH).state == GateState.SATISFIED

    # PD-CH6-014
    rec = {f: "verified" for f in OSS_QUALIFICATION_FIELDS}
    rec["install_digest"] = "sha256:111111111111111111111111111111111111111111111111111111111111111a"
    rec["record_digest"] = "sha256:222222222222222222222222222222222222222222222222222222222222222b"
    _assert_fail(evaluate_pd_ch6_014_oss_qualification_record(rec, authority=None), "PD-CH6-014", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_014_oss_qualification_record(None, authority=AUTH), "PD-CH6-014", "OSS qualification record missing")
    missing_f = sorted(OSS_QUALIFICATION_FIELDS)[0]
    _assert_fail(evaluate_pd_ch6_014_oss_qualification_record({k: v for k, v in rec.items() if k != missing_f}, authority=AUTH), "PD-CH6-014", f"OSS qualification record missing required field: {missing_f}")
    _assert_fail(evaluate_pd_ch6_014_oss_qualification_record({**rec, missing_f: "   "}, authority=AUTH), "PD-CH6-014", f"OSS qualification record field {missing_f} is empty or null")
    _assert_fail(evaluate_pd_ch6_014_oss_qualification_record({**rec, missing_f: None}, authority=AUTH), "PD-CH6-014", f"OSS qualification record field {missing_f} is empty or null")
    _assert_fail(evaluate_pd_ch6_014_oss_qualification_record({**rec, "unsupported_verified_claims": True}, authority=AUTH), "PD-CH6-014", "Fields claimed verified without independent supporting evidence")
    ok14 = evaluate_pd_ch6_014_oss_qualification_record(rec, authority=AUTH)
    assert ok14.state == GateState.SATISFIED
    assert ok14.must_id == "PD-CH6-014"
    assert ok14.detail == "OSS qualification record contains all 16 required fields with verified evidence envelope"

    # PD-CH6-003 (omit effective_revocation_present to kill default False->True M0069!)
    _assert_fail(evaluate_pd_ch6_003_pack_activation(True, False, authority=None), "PD-CH6-003", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_003_pack_activation(1, False, authority=AUTH), "PD-CH6-003", "Arguments must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch6_003_pack_activation(True, 1, authority=AUTH), "PD-CH6-003", "Arguments must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch6_003_pack_activation(False, False, authority=AUTH), "PD-CH6-003", "Pack activation requires scope-specific qualification and absence of effective revocation")
    _assert_fail(evaluate_pd_ch6_003_pack_activation(True, True, authority=AUTH), "PD-CH6-003", "Pack activation requires scope-specific qualification and absence of effective revocation")
    ok03 = evaluate_pd_ch6_003_pack_activation(True, authority=AUTH)
    assert ok03.state == GateState.SATISFIED
    assert ok03.must_id == "PD-CH6-003"
    assert ok03.detail == "Pack activation permitted with scope-specific qualification and zero effective revocation"

    # PD-CH6-006
    pb = {"phases": sorted(REQUIRED_PLAYBOOK_PHASES)}
    _assert_fail(evaluate_pd_ch6_006_playbook_content(pb, authority=None), "PD-CH6-006", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_006_playbook_content(None, authority=AUTH), "PD-CH6-006", "Playbook content missing entirely")
    first_phase = sorted(REQUIRED_PLAYBOOK_PHASES)[0]
    _assert_fail(evaluate_pd_ch6_006_playbook_content({"phases": [p for p in REQUIRED_PLAYBOOK_PHASES if p != first_phase]}, authority=AUTH), "PD-CH6-006", f"Playbook content missing phase checklists: ['{first_phase}']")
    _assert_fail(evaluate_pd_ch6_006_playbook_content({**pb, "unqualified_adapter_claimed_usable": True}, authority=AUTH), "PD-CH6-006", "Unqualified adapter family claimed usable in playbook")
    ok06 = evaluate_pd_ch6_006_playbook_content(pb, authority=AUTH)
    assert ok06.state == GateState.SATISFIED
    assert ok06.must_id == "PD-CH6-006"
    assert ok06.detail == "Playbook content contains all phase checklists (P0..P11) and references qualified adapter families"

    # Aggregate evaluate_b6_b_gate: empty (defaults), omitted revocation default, and full
    empty = evaluate_b6_b_gate({}, authority=AUTH)
    assert set(empty.keys()) == {"PD-CH6-013", "PD-CH6-014", "PD-CH6-003", "PD-CH6-006"}
    assert all(v.state == GateState.MISSING for v in empty.values())
    assert empty["PD-CH6-003"].detail == "Pack activation requires scope-specific qualification and absence of effective revocation"
    assert evaluate_b6_b_gate({"scope_specific_qualification": True}, authority=AUTH)["PD-CH6-003"].state == GateState.SATISFIED
    assert evaluate_b6_b_gate({"scope_specific_qualification": True, "effective_revocation_present": True}, authority=AUTH)["PD-CH6-003"].state == GateState.MISSING
    full = evaluate_b6_b_gate(
        {
            "stack_pack": {"adapter_capability_families": {"fam": {"qualified": True}}},
            "oss_qualification_record": rec,
            "scope_specific_qualification": True,
            "effective_revocation_present": False,
            "playbook_content": pb,
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH6-013", "PD-CH6-014", "PD-CH6-003", "PD-CH6-006"}
    assert all(v.state == GateState.SATISFIED for v in full.values())
