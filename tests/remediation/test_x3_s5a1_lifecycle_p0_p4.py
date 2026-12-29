"""X3 Session S5a-1 behavioral kill tests for lifecycle_p0a, lifecycle_p0b, lifecycle_p1_p4, lifecycle_phase_admission."""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, REGISTERED_WORK_TYPES, STANDARD_LIFECYCLE_PHASES
from sclass.product.gate import GateState
from sclass.product.lifecycle_p0a import (
    ELEVEN_DIMENSIONS,
    evaluate_p0a_gate,
    evaluate_pd_ch2_001_single_lifecycle,
    evaluate_pd_ch2_002_eleven_dimensions,
    evaluate_pd_ch2_003_earlier_phase_validity,
    evaluate_pd_ch2_005_skipped_phase_applicability,
    evaluate_pd_ch2_006_earliest_defect_routing,
    evaluate_pd_ch2_055_downstream_invalidation,
)
from sclass.product.lifecycle_p0b import (
    evaluate_p0b_gate,
    evaluate_pd_ch2_007_p8_retry_budget,
    evaluate_pd_ch2_008_p11_non_terminal_reentry,
    evaluate_pd_ch2_009_done_claim_evidence_closure,
    evaluate_pd_ch2_010_green_external_run_evidence,
    evaluate_pd_ch2_011_stack_pack_phase_topology,
    evaluate_pd_ch2_012_mandatory_floor_human_waiver,
)
from sclass.product.lifecycle_p1_p4 import (
    DEFAULT_POLICY_CAPS,
    PINNED_MIN_INDEX_COVERAGE,
    evaluate_p1_p4_gate,
    evaluate_pd_ch2_029_task_caps,
    evaluate_pd_ch2_031_work_graph_acyclic,
    evaluate_pd_ch2_032_write_set_overlap,
    evaluate_pd_ch2_056_discovery_completeness,
    evaluate_pd_ch2_057_skill_depth_precedence,
)
from sclass.product.lifecycle_phase_admission import (
    CANONICAL_LANES,
    VALID_WORK_TYPES,
    evaluate_b4_c_gate,
    evaluate_pd_ch3_001_phase_artifact_anchors,
    evaluate_pd_ch3_002_normative_requirements_completeness,
    evaluate_pd_ch3_003_clarification_scope_entry,
    evaluate_pd_ch3_006_external_tool_candidate_trust,
    evaluate_pd_ch3_007_work_type_decision_projection,
    evaluate_pd_ch3_009_flow_gates_and_lane_computation,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY
WT = sorted(REGISTERED_WORK_TYPES)[0]


def _assert_fail(res, must_id: str, detail: str, state: GateState = GateState.MISSING, failures=None) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail
    if failures is not None:
        assert res.failures == failures


# =============================================================================
# lifecycle_p0a
# =============================================================================


def test_p0a_constants() -> None:
    assert ELEVEN_DIMENSIONS == (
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


def test_p0a_001_all_branches_and_messages() -> None:
    _assert_fail(
        evaluate_pd_ch2_001_single_lifecycle({}, caller_authority=None),
        "PD-CH2-001",
        "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-CH2-001]"],
    )
    _assert_fail(
        evaluate_pd_ch2_001_single_lifecycle("bad", caller_authority=AUTH),  # type: ignore[arg-type]
        "PD-CH2-001",
        "Payload must be a mapping",
        failures=["MISSING[PD-CH2-001]"],
    )
    _assert_fail(
        evaluate_pd_ch2_001_single_lifecycle({"work_type": "BOGUS"}, caller_authority=AUTH),
        "PD-CH2-001",
        "Unregistered work type: BOGUS",
        failures=["MISSING[PD-CH2-001]"],
    )
    _assert_fail(
        evaluate_pd_ch2_001_single_lifecycle(
            {"work_type": WT, "alternate_phase": "X9", "phase_sequence": ["P0"]},
            caller_authority=AUTH,
        ),
        "PD-CH2-001",
        "Alternate lifecycle token or phase detected: X9",
        failures=["MISSING[PD-CH2-001]"],
    )
    for bad_seq in (None, [], "P0"):
        _assert_fail(
            evaluate_pd_ch2_001_single_lifecycle(
                {"work_type": WT, "phase_sequence": bad_seq},
                caller_authority=AUTH,
            ),
            "PD-CH2-001",
            "phase_sequence must be explicitly provided as a non-empty sequence",
            failures=["MISSING[PD-CH2-001]"],
        )
    _assert_fail(
        evaluate_pd_ch2_001_single_lifecycle(
            {"work_type": WT, "phase_sequence": ["P0", "P99"]},
            caller_authority=AUTH,
        ),
        "PD-CH2-001",
        "Invalid phase token outside P0..P11: P99",
        failures=["MISSING[PD-CH2-001]"],
    )
    ok = evaluate_pd_ch2_001_single_lifecycle(
        {"work_type": WT, "phase_sequence": ("P0", "P1")},
        caller_authority=AUTH,
    )
    assert ok.state == GateState.SATISFIED
    assert ok.must_id == "PD-CH2-001"


def test_p0a_002_all_branches_and_messages() -> None:
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions({}, caller_authority="bad"),
        "PD-CH2-002",
        "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-CH2-002]"],
    )
    for bad in ("nope", {}, {"unrelated": 1}):
        _assert_fail(
            evaluate_pd_ch2_002_eleven_dimensions(bad, caller_authority=AUTH),  # type: ignore[arg-type]
            "PD-CH2-002",
            "Payload must be a non-empty mapping with dimension evidence",
            failures=["MISSING[PD-CH2-002]"],
        )
    # Individual key presence checks (kills str_empty on "phase", "defined_dimensions", "missing_dimension")
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions({"phase": "P0"}, caller_authority=AUTH),
        "PD-CH2-002",
        "missing_dimension must be explicitly False",
        failures=["MISSING[PD-CH2-002]"],
    )
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions({"defined_dimensions": []}, caller_authority=AUTH),
        "PD-CH2-002",
        "phase must be in STANDARD_PHASES: None",
        failures=["MISSING[PD-CH2-002]"],
    )
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions({"missing_dimension": False}, caller_authority=AUTH),
        "PD-CH2-002",
        "phase must be in STANDARD_PHASES: None",
        failures=["MISSING[PD-CH2-002]"],
    )
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions(
            {"phase": "PX", "missing_dimension": False, "defined_dimensions": ELEVEN_DIMENSIONS},
            caller_authority=AUTH,
        ),
        "PD-CH2-002",
        "phase must be in STANDARD_PHASES: PX",
        failures=["MISSING[PD-CH2-002]"],
    )
    for bad_flag in (None, True, 0):
        _assert_fail(
            evaluate_pd_ch2_002_eleven_dimensions(
                {"phase": "P0", "missing_dimension": bad_flag, "defined_dimensions": ELEVEN_DIMENSIONS},
                caller_authority=AUTH,
            ),
            "PD-CH2-002",
            "missing_dimension must be explicitly False",
            failures=["MISSING[PD-CH2-002]"],
        )
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions(
            {"phase": "P0", "missing_dimension": False, "defined_dimensions": []},
            caller_authority=AUTH,
        ),
        "PD-CH2-002",
        "defined_dimensions must be provided",
        failures=["MISSING[PD-CH2-002]"],
    )
    _assert_fail(
        evaluate_pd_ch2_002_eleven_dimensions(
            {"phase": "P0", "missing_dimension": False, "defined_dimensions": ["Purpose"]},
            caller_authority=AUTH,
        ),
        "PD-CH2-002",
        f"Missing required dimensions: {list(ELEVEN_DIMENSIONS[1:])}",
        failures=["MISSING[PD-CH2-002]"],
    )
    ok = evaluate_pd_ch2_002_eleven_dimensions(
        {"phase": "P0", "missing_dimension": False, "defined_dimensions": list(ELEVEN_DIMENSIONS)},
        caller_authority=AUTH,
    )
    assert ok.state == GateState.SATISFIED
    assert ok.must_id == "PD-CH2-002"


def test_p0a_003_all_branches_and_messages() -> None:
    _assert_fail(
        evaluate_pd_ch2_003_earlier_phase_validity({}, caller_authority=None),
        "PD-CH2-003",
        "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-CH2-003]"],
    )
    for bad in ([], {}, {"other": 1}):
        _assert_fail(
            evaluate_pd_ch2_003_earlier_phase_validity(bad, caller_authority=AUTH),  # type: ignore[arg-type]
            "PD-CH2-003",
            "Payload must be a non-empty mapping with earlier phase evidence",
            failures=["MISSING[PD-CH2-003]"],
        )
    _assert_fail(
        evaluate_pd_ch2_003_earlier_phase_validity({"earlier_phase_invalid": True}, caller_authority=AUTH),
        "PD-CH2-003",
        "Attempt to advance while earlier phase artifact is invalid",
        failures=["MISSING[PD-CH2-003]"],
    )
    for st in ("INVALID", "FAILED", "MISSING", "BLOCKED"):
        _assert_fail(
            evaluate_pd_ch2_003_earlier_phase_validity(
                {"earlier_phase_status": {"P1": st}},
                caller_authority=AUTH,
            ),
            "PD-CH2-003",
            f"Earlier phase P1 is {st}; later phase cannot advance or cure invalidity",
            failures=["MISSING[PD-CH2-003]"],
        )
    _assert_fail(
        evaluate_pd_ch2_003_earlier_phase_validity(
            {"earlier_phase_status": {"P1": "VALID"}, "earlier_phase_invalid": True},
            caller_authority=AUTH,
        ),
        "PD-CH2-003",
        "Attempt to advance while earlier phase artifact is invalid",
        failures=["MISSING[PD-CH2-003]"],
    )
    _assert_fail(
        evaluate_pd_ch2_003_earlier_phase_validity(
            {"earlier_phase_status": {}, "earlier_phase_invalid": False},
            caller_authority=AUTH,
        ),
        "PD-CH2-003",
        "earlier_phase_status must be a non-empty mapping of earlier phase states",
        failures=["MISSING[PD-CH2-003]"],
    )
    ok = evaluate_pd_ch2_003_earlier_phase_validity(
        {"earlier_phase_status": {"P0": "VALID"}, "earlier_phase_invalid": False},
        caller_authority=AUTH,
    )
    assert ok.state == GateState.SATISFIED
    assert ok.must_id == "PD-CH2-003"


def test_p0a_005_all_branches_and_messages() -> None:
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability({}, caller_authority=None),
        "PD-CH2-005",
        "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-CH2-005]"],
    )
    for bad in (None, {}, {"x": 1}):
        _assert_fail(
            evaluate_pd_ch2_005_skipped_phase_applicability(bad, caller_authority=AUTH),  # type: ignore[arg-type]
            "PD-CH2-005",
            "Payload must be a non-empty mapping with skipped phase applicability evidence",
            failures=["MISSING[PD-CH2-005]"],
        )
    for key_only in ({"applicability_declaration_absent": True}, {"applicability_declarations": {}}):
        _assert_fail(
            evaluate_pd_ch2_005_skipped_phase_applicability(key_only, caller_authority=AUTH),
            "PD-CH2-005",
            "skipped_phases must be explicitly provided as a non-empty sequence",
            failures=["MISSING[PD-CH2-005]"],
        )
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability(
            {"skipped_phases": ["P2"], "applicability_declarations": {"P2": {"skip_reason": "n/a"}}},
            caller_authority=AUTH,
        ),
        "PD-CH2-005",
        "Applicability record for P2 is not evaluator-checkable or lacks skip_reason",
        failures=["MISSING[PD-CH2-005]"],
    )
    for bad_sp in (None, [], 123):
        _assert_fail(
            evaluate_pd_ch2_005_skipped_phase_applicability(
                {"skipped_phases": bad_sp},
                caller_authority=AUTH,
            ),
            "PD-CH2-005",
            "skipped_phases must be explicitly provided as a non-empty sequence",
            failures=["MISSING[PD-CH2-005]"],
        )
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability(
            {"skipped_phases": ["P2"], "applicability_declarations": ["bad"]},
            caller_authority=AUTH,
        ),
        "PD-CH2-005",
        "applicability_declarations must be a mapping",
        failures=["MISSING[PD-CH2-005]"],
    )
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability(
            {"skipped_phases": ["P2"], "applicability_declaration_absent": True, "applicability_declarations": {}},
            caller_authority=AUTH,
        ),
        "PD-CH2-005",
        "Applicability declaration absent for skipped phase",
        failures=["MISSING[PD-CH2-005]"],
    )
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability(
            {"skipped_phases": ["P2"], "applicability_declarations": {}},
            caller_authority=AUTH,
        ),
        "PD-CH2-005",
        "Phase P2 skipped without explicit applicability record",
        failures=["MISSING[PD-CH2-005]"],
    )
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability(
            {"skipped_phases": "P2", "applicability_declarations": {"P2": {"evaluator_checkable": False, "skip_reason": "n/a"}}},
            caller_authority=AUTH,
        ),
        "PD-CH2-005",
        "Applicability record for P2 is not evaluator-checkable or lacks skip_reason",
        failures=["MISSING[PD-CH2-005]"],
    )
    _assert_fail(
        evaluate_pd_ch2_005_skipped_phase_applicability(
            {"skipped_phases": "P2", "applicability_declarations": {"P2": {"evaluator_checkable": True, "skip_reason": ""}}},
            caller_authority=AUTH,
        ),
        "PD-CH2-005",
        "Applicability record for P2 is not evaluator-checkable or lacks skip_reason",
        failures=["MISSING[PD-CH2-005]"],
    )
    ok = evaluate_pd_ch2_005_skipped_phase_applicability(
        {"skipped_phases": "P2", "applicability_declarations": {"P2": {"evaluator_checkable": True, "skip_reason": "not applicable"}}},
        caller_authority=AUTH,
    )
    assert ok.state == GateState.SATISFIED
    assert ok.must_id == "PD-CH2-005"


def test_p0a_006_and_055_and_composite_gate() -> None:
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing({}, caller_authority=None),
        "PD-CH2-006",
        "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-CH2-006]"],
    )
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing([], caller_authority=AUTH),  # type: ignore[arg-type]
        "PD-CH2-006",
        "Payload must be a mapping",
        failures=["MISSING[PD-CH2-006]"],
    )
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing({"defect_found_in": 9, "earliest_affected_phase": "P1", "routed_phase": "P1"}, caller_authority=AUTH),
        "PD-CH2-006",
        "defect_found_in must be a valid lifecycle phase, got 9",
        failures=["MISSING[PD-CH2-006]"],
    )
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing({"defect_found_in": "BAD", "earliest_affected_phase": "P1", "routed_phase": "P1"}, caller_authority=AUTH),
        "PD-CH2-006",
        "defect_found_in must be a valid lifecycle phase, got 'BAD'",
        failures=["MISSING[PD-CH2-006]"],
    )
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing({"defect_found_in": "P7", "earliest_affected_phase": 9, "routed_phase": "P1"}, caller_authority=AUTH),
        "PD-CH2-006",
        "Earliest affected phase not identified",
        failures=["MISSING[PD-CH2-006]"],
    )
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing({"defect_found_in": "P7", "earliest_affected_phase": "PX", "routed_phase": "P1"}, caller_authority=AUTH),
        "PD-CH2-006",
        "Earliest affected phase not identified",
        failures=["MISSING[PD-CH2-006]"],
    )
    _assert_fail(
        evaluate_pd_ch2_006_earliest_defect_routing({"defect_found_in": "P7", "earliest_affected_phase": "P1", "routed_phase": "P5"}, caller_authority=AUTH),
        "PD-CH2-006",
        "Defect routed to P5 instead of earliest affected phase P1",
        failures=["MISSING[PD-CH2-006]"],
    )
    ok6 = evaluate_pd_ch2_006_earliest_defect_routing({"defect_found_in": "P7", "earliest_affected_phase": "P1", "routed_phase": "P1"}, caller_authority=AUTH)
    assert ok6.state == GateState.SATISFIED
    assert ok6.must_id == "PD-CH2-006"

    _assert_fail(
        evaluate_pd_ch2_055_downstream_invalidation({}, caller_authority=None),
        "PD-CH2-055",
        "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR",
        failures=["MISSING[PD-CH2-055]"],
    )
    for bad in ("x", {}, {"k": 1}):
        _assert_fail(
            evaluate_pd_ch2_055_downstream_invalidation(bad, caller_authority=AUTH),  # type: ignore[arg-type]
            "PD-CH2-055",
            "Payload must be a non-empty mapping with invalidation evidence",
            failures=["MISSING[PD-CH2-055]"],
        )
    _assert_fail(
        evaluate_pd_ch2_055_downstream_invalidation({"recomputation_key": {}}, caller_authority=AUTH),
        "PD-CH2-055",
        "authoritative_dependency_digest must be provided",
        failures=["MISSING[PD-CH2-055]"],
    )
    _assert_fail(
        evaluate_pd_ch2_055_downstream_invalidation({"bypass_attempt": True}, caller_authority=AUTH),
        "PD-CH2-055",
        "Attempted to reuse stale downstream projection without invalidation",
        failures=["MISSING[PD-CH2-055]"],
    )
    _assert_fail(
        evaluate_pd_ch2_055_downstream_invalidation({"authoritative_dependency_digest": 123}, caller_authority=AUTH),
        "PD-CH2-055",
        "authoritative_dependency_digest must be provided",
        failures=["MISSING[PD-CH2-055]"],
    )
    _assert_fail(
        evaluate_pd_ch2_055_downstream_invalidation({"authoritative_dependency_digest": "d1", "recomputation_key": {"dependency_digest": "d2"}}, caller_authority=AUTH),
        "PD-CH2-055",
        "Changed authoritative dependency digest not bound in recomputation key",
        failures=["MISSING[PD-CH2-055]"],
    )
    _assert_fail(
        evaluate_pd_ch2_055_downstream_invalidation({"authoritative_dependency_digest": "d1", "recomputation_key": {"dependency_digest": "d1"}, "downstream_invalidated": False}, caller_authority=AUTH),
        "PD-CH2-055",
        "downstream_invalidated must be explicitly True",
        failures=["MISSING[PD-CH2-055]"],
    )
    ok55 = evaluate_pd_ch2_055_downstream_invalidation(
        {"authoritative_dependency_digest": "d1", "recomputation_key": {"dependency_digest": "d1"}, "downstream_invalidated": True},
        caller_authority=AUTH,
    )
    assert ok55.state == GateState.SATISFIED
    assert ok55.must_id == "PD-CH2-055"

    expected_keys = ["PD-CH2-001", "PD-CH2-002", "PD-CH2-003", "PD-CH2-005", "PD-CH2-006", "PD-CH2-055"]
    for bad in ("bad", "PD-CH2-001", {}):
        res_empty = evaluate_p0a_gate(bad, authority=AUTH)  # type: ignore[arg-type]
        assert list(res_empty.keys()) == expected_keys
        for k in expected_keys:
            _assert_fail(res_empty[k], k, f"Payload missing required section: {k}")

    valid_payloads = {
        "PD-CH2-001": {"work_type": WT, "phase_sequence": ["P0"]},
        "PD-CH2-002": {"phase": "P0", "missing_dimension": False, "defined_dimensions": list(ELEVEN_DIMENSIONS)},
        "PD-CH2-003": {"earlier_phase_status": {"P0": "VALID"}},
        "PD-CH2-005": {"skipped_phases": ["P2"], "applicability_declarations": {"P2": {"evaluator_checkable": True, "skip_reason": "r"}}},
        "PD-CH2-006": {"defect_found_in": "P7", "earliest_affected_phase": "P1", "routed_phase": "P1"},
        "PD-CH2-055": {"authoritative_dependency_digest": "d1", "recomputation_key": {"dependency_digest": "d1"}, "downstream_invalidated": True},
    }
    missing_one = dict(valid_payloads)
    missing_one.pop("PD-CH2-005")
    res_m = evaluate_p0a_gate(missing_one, authority=AUTH)
    _assert_fail(res_m["PD-CH2-005"], "PD-CH2-005", "Payload missing required section: PD-CH2-005")
    assert res_m["PD-CH2-001"].state == GateState.SATISFIED
    res_ok = evaluate_p0a_gate(valid_payloads, caller_authority=AUTH)
    assert all(v.state == GateState.SATISFIED for v in res_ok.values())


# =============================================================================
# lifecycle_p0b
# =============================================================================


def _valid_p0b_manifest() -> dict:
    return {
        "retry_budget_allocated": 3,
        "retry_budget_consumed": 1,
        "alternate_retry_path_active": False,
        "is_p8_repair": True,
        "trigger_type": "new_work",
        "target_phase": "P0",
        "model_done_claimed": True,
        "admissible_evidence_present": True,
        "kernel_evaluated_closure": True,
        "external_run_green": True,
        "bound_to_obligation_inputs": True,
        "stack_pack_topology": list(STANDARD_LIFECYCLE_PHASES),
        "waiver_requested": True,
        "has_authorized_waiver_path": True,
    }


def test_p0b_all_functions_and_composite_short_circuits() -> None:
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(3, 1, is_p8_repair=True, authority=None), "PD-CH2-007", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(True, 1, is_p8_repair=True, authority=AUTH), "PD-CH2-007", "Arguments must be exact int/bool types")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(3, 1, alternate_retry_path_active=True, is_p8_repair=True, authority=AUTH), "PD-CH2-007", "Alternate retry path active in violation of frozen RetryBudget")
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(3, 1, is_p8_repair=False, authority=AUTH), "PD-CH2-007", "PD-CH2-007 requires active P8 repair context (is_p8_repair=True); bypass rejected")
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(0, 1, is_p8_repair=True, authority=AUTH), "PD-CH2-007", "P8 repair must consume frozen RetryBudget")
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(3, 0, is_p8_repair=True, authority=AUTH), "PD-CH2-007", "P8 repair must consume frozen RetryBudget")
    _assert_fail(evaluate_pd_ch2_007_p8_retry_budget(3, 4, is_p8_repair=True, authority=AUTH), "PD-CH2-007", "P8 repair consumed exceeds allocated RetryBudget")
    ok7 = evaluate_pd_ch2_007_p8_retry_budget(1, 1, is_p8_repair=True, authority=AUTH)
    assert ok7.state == GateState.SATISFIED
    assert ok7.detail == "P8 repair conforms to frozen RetryBudget without alternate retry paths"

    _assert_fail(evaluate_pd_ch2_008_p11_non_terminal_reentry("new_work", "P0", authority=None), "PD-CH2-008", "Caller lacks qualified evaluator authority")
    for tt, tp in (("", "P0"), ("new_work", ""), (123, "P0"), ("new_work", 123)):
        _assert_fail(evaluate_pd_ch2_008_p11_non_terminal_reentry(tt, tp, authority=AUTH), "PD-CH2-008", "trigger_type and target_phase must be non-empty strings")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_008_p11_non_terminal_reentry("mystery", "P0", authority=AUTH), "PD-CH2-008", "Unknown trigger_type for lifecycle reentry: 'mystery'")
    _assert_fail(evaluate_pd_ch2_008_p11_non_terminal_reentry("new_work", "P99", authority=AUTH), "PD-CH2-008", "Invalid target_phase outside P0..P11: 'P99'")
    for nw in ("new_work", "post_release_regression", "enhancement", "incident_remediation", "maintenance_cycle"):
        _assert_fail(evaluate_pd_ch2_008_p11_non_terminal_reentry(nw, "P6", authority=AUTH), "PD-CH2-008", f"Post-release work trigger {nw} re-enters at P6 instead of P0")
    for vt in ("non_terminal", "regression", "standard_progress", "defect_fix", "p8_repair"):
        ok8 = evaluate_pd_ch2_008_p11_non_terminal_reentry(vt, "P6", authority=AUTH)
        assert ok8.state == GateState.SATISFIED
        assert ok8.detail == f"Work trigger {vt} cleanly re-enters lifecycle at P6"

    _assert_fail(evaluate_pd_ch2_009_done_claim_evidence_closure(True, True, True, authority=None), "PD-CH2-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_009_done_claim_evidence_closure(1, True, True, authority=AUTH), "PD-CH2-009", "All arguments must be exact booleans")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_009_done_claim_evidence_closure(True, False, True, authority=AUTH), "PD-CH2-009", "Model DONE claim lacks admissible evidence")
    _assert_fail(evaluate_pd_ch2_009_done_claim_evidence_closure(True, True, False, authority=AUTH), "PD-CH2-009", "Model DONE claim lacks kernel-evaluated closure")
    ok9_false = evaluate_pd_ch2_009_done_claim_evidence_closure(False, False, False, authority=AUTH)
    assert ok9_false.state == GateState.SATISFIED
    assert ok9_false.detail == "Model DONE claim backed by admissible evidence and kernel-evaluated closure"

    _assert_fail(evaluate_pd_ch2_010_green_external_run_evidence(True, True, authority=None), "PD-CH2-010", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_010_green_external_run_evidence("yes", True, authority=AUTH), "PD-CH2-010", "Invalid type for boolean key 'external_run_green': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_010_green_external_run_evidence(True, "yes", authority=AUTH), "PD-CH2-010", "Invalid type for boolean key 'bound_to_obligation_inputs': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_010_green_external_run_evidence(True, False, authority=AUTH), "PD-CH2-010", "External run evidence is not bound to authoritative obligation inputs")
    _assert_fail(evaluate_pd_ch2_010_green_external_run_evidence(False, True, authority=AUTH), "PD-CH2-010", "External run did not succeed")
    ok10 = evaluate_pd_ch2_010_green_external_run_evidence(True, True, authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.detail == "Green external run is bound to obligation inputs as admissible evidence"

    _assert_fail(evaluate_pd_ch2_011_stack_pack_phase_topology(STANDARD_LIFECYCLE_PHASES, authority=None), "PD-CH2-011", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_011_stack_pack_phase_topology(STANDARD_LIFECYCLE_PHASES, standard_phases=("P0",), authority=AUTH), "PD-CH2-011", "Stack pack introduces alternate phase topology or alters core phases")
    _assert_fail(evaluate_pd_ch2_011_stack_pack_phase_topology("P0P1", authority=AUTH), "PD-CH2-011", "Stack pack introduces alternate phase topology or alters core phases")
    _assert_fail(evaluate_pd_ch2_011_stack_pack_phase_topology([], authority=AUTH), "PD-CH2-011", "Stack pack introduces alternate phase topology or alters core phases")
    _assert_fail(evaluate_pd_ch2_011_stack_pack_phase_topology(list(STANDARD_LIFECYCLE_PHASES), authority=AUTH).state == GateState.SATISFIED and evaluate_pd_ch2_011_stack_pack_phase_topology(["P0"], authority=AUTH), "PD-CH2-011", "Stack pack introduces alternate phase topology or alters core phases")
    ok11 = evaluate_pd_ch2_011_stack_pack_phase_topology(list(STANDARD_LIFECYCLE_PHASES), authority=AUTH)
    assert ok11.state == GateState.SATISFIED
    assert ok11.must_id == "PD-CH2-011"
    assert ok11.detail == "Stack pack preserves authoritative lifecycle topology P0..P11"

    _assert_fail(evaluate_pd_ch2_012_mandatory_floor_human_waiver(True, True, authority=None), "PD-CH2-012", "Caller lacks qualified evaluator authority", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_012_mandatory_floor_human_waiver(True, authority=AUTH), "PD-CH2-012", "Unsupported override or unrequested waiver with no frozen authorization", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_012_mandatory_floor_human_waiver(1, True, authority=AUTH), "PD-CH2-012", "Arguments must be exact booleans", state=GateState.BLOCKED_ON_HUMAN)  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_012_mandatory_floor_human_waiver(True, False, authority=AUTH), "PD-CH2-012", "Unsupported override or unrequested waiver with no frozen authorization", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_012_mandatory_floor_human_waiver(False, True, authority=AUTH), "PD-CH2-012", "Unsupported override or unrequested waiver with no frozen authorization", state=GateState.BLOCKED_ON_HUMAN)
    ok12 = evaluate_pd_ch2_012_mandatory_floor_human_waiver(True, True, authority=AUTH)
    assert ok12.state == GateState.SATISFIED
    assert ok12.detail == "Mechanical floors preserved; waivers conform to authorized paths"

    # Composite gate unauthorized, empty/non-mapping, and each failing sub-rule
    _assert_fail(
        evaluate_p0b_gate({}, authority=None),
        "PD-CH2-007",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-007]", "MISSING[PD-CH2-008]", "MISSING[PD-CH2-009]",
            "MISSING[PD-CH2-010]", "MISSING[PD-CH2-011]", "BLOCKED_ON_HUMAN[PD-CH2-012]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p0b_gate(bad, authority=AUTH), "PD-CH2-007", "Manifest is empty or missing required fields")  # type: ignore[arg-type]

    for key, val, mid, state in (
        ("retry_budget_consumed", 99, "PD-CH2-007", GateState.MISSING),
        ("target_phase", "P5", "PD-CH2-008", GateState.MISSING),
        ("kernel_evaluated_closure", False, "PD-CH2-009", GateState.MISSING),
        ("external_run_green", False, "PD-CH2-010", GateState.MISSING),
        ("stack_pack_topology", ["P0"], "PD-CH2-011", GateState.MISSING),
        ("has_authorized_waiver_path", False, "PD-CH2-012", GateState.BLOCKED_ON_HUMAN),
    ):
        m = _valid_p0b_manifest()
        m[key] = val
        r = evaluate_p0b_gate(m, authority=AUTH)
        assert r.state == state
        assert r.must_id == mid

    ok_all = evaluate_p0b_gate(_valid_p0b_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P0B lifecycle execution invariants satisfied"
    # Omit optional default keys to kill manifest.get(..., False) mutants
    m_alt_true = _valid_p0b_manifest()
    m_alt_true["alternate_retry_path_active"] = True
    _assert_fail(evaluate_p0b_gate(m_alt_true, authority=AUTH), "PD-CH2-007", "Alternate retry path active in violation of frozen RetryBudget")
    m_no_alt = _valid_p0b_manifest()
    m_no_alt.pop("alternate_retry_path_active")
    assert evaluate_p0b_gate(m_no_alt, authority=AUTH).state == GateState.SATISFIED
    m_no_p8 = _valid_p0b_manifest()
    m_no_p8.pop("is_p8_repair")
    _assert_fail(evaluate_p0b_gate(m_no_p8, authority=AUTH), "PD-CH2-007", "PD-CH2-007 requires active P8 repair context (is_p8_repair=True); bypass rejected")
    m_no_w = _valid_p0b_manifest()
    m_no_w.pop("has_authorized_waiver_path")
    _assert_fail(evaluate_p0b_gate(m_no_w, authority=AUTH), "PD-CH2-012", "Unsupported override or unrequested waiver with no frozen authorization", state=GateState.BLOCKED_ON_HUMAN)


# =============================================================================
# lifecycle_p1_p4 (includes carry-forward M0074)
# =============================================================================


def _valid_p1_p4_manifest() -> dict:
    return {
        "target_snapshot_resolved": True,
        "index_coverage_ratio": 1.0,
        "high_impact_unknowns_resolved": True,
        "target_snapshot_digest": "sha256:" + "a" * 64,
        "policy_digest": "sha256:" + "b" * 64,
        "evaluator_record_ref": "rec-056",
        "skills_resolved": True,
        "pinned_skill_digests": ["sha256:" + "a" * 64],
        "policy_floor_respected": True,
        "profile_digest": "sha256:" + "b" * 64,
        "policy_floor_digest": "sha256:" + "c" * 64,
        "lane_type": "MICRO",
        "task_units": 4,
        "task_count": 2,
        "graph_edges": {"A": ["B"], "B": []},
        "tasks": [{"task_id": "t1", "declared_write_set": ["a.py"]}],
    }


def test_p1_p4_constants_and_all_functions() -> None:
    assert DEFAULT_POLICY_CAPS == {
        "MICRO": {"max_task_count": 4, "max_task_units": 4, "max_total_units": 8},
        "STANDARD": {"max_task_count": 16, "max_task_units": 12, "max_total_units": 64},
        "CRITICAL": {"max_task_count": 64, "max_task_units": 32, "max_total_units": 512},
    }
    assert PINNED_MIN_INDEX_COVERAGE == 1.0

    _b56 = dict(target_snapshot_digest="sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", policy_digest="sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", evaluator_record_ref="rec-056")
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, **_b56, authority=None), "PD-CH2-056", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(1, 1.0, True, **_b56, authority=AUTH), "PD-CH2-056", "Arguments must be exact bool/float types")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(False, 1.0, True, **_b56, authority=AUTH), "PD-CH2-056", "Unresolvable target snapshot classified as MISSING")
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, min_index_coverage=0.99, **_b56, authority=AUTH), "PD-CH2-056", "Caller min_index_coverage 0.99 violates pinned policy floor 1.0")
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, min_index_coverage=1.01, **_b56, authority=AUTH), "PD-CH2-056", "Caller min_index_coverage 1.01 violates pinned policy floor 1.0")
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(True, 0.99, True, min_index_coverage=1.0, **_b56, authority=AUTH), "PD-CH2-056", "Incomplete index coverage (0.99 < 1.0) classified as MISSING")
    _assert_fail(evaluate_pd_ch2_056_discovery_completeness(True, 1.0, False, min_index_coverage=1.0, **_b56, authority=AUTH), "PD-CH2-056", "Missing high-impact unknown outcome classified as MISSING")
    ok56 = evaluate_pd_ch2_056_discovery_completeness(True, 1.0, True, min_index_coverage=1.0, **_b56, authority=AUTH)
    assert ok56.state == GateState.SATISFIED
    assert ok56.detail == "P1 target snapshot, index coverage, and unknowns completely resolved"

    _b57 = dict(profile_digest="sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", policy_floor_digest="sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc")
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence(True, ["d"], True, **_b57, authority=None), "PD-CH2-057", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence("yes", ["d"], True, **_b57, authority=AUTH), "PD-CH2-057", "Invalid type for boolean key 'skills_resolved': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence(True, ["d"], "yes", **_b57, authority=AUTH), "PD-CH2-057", "Invalid type for boolean key 'policy_floor_respected': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence(True, "sha256:bad", True, **_b57, authority=AUTH), "PD-CH2-057", "Invalid type for key 'pinned_skill_digests': expected Sequence/Mapping, got str")
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence(False, ["d"], True, **_b57, authority=AUTH), "PD-CH2-057", "Required skills, pinned digests, or policy depth floors missing")
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence(True, [], True, **_b57, authority=AUTH), "PD-CH2-057", "Required skills, pinned digests, or policy depth floors missing")
    _assert_fail(evaluate_pd_ch2_057_skill_depth_precedence(True, ["d"], False, **_b57, authority=AUTH), "PD-CH2-057", "Required skills, pinned digests, or policy depth floors missing")
    ok57 = evaluate_pd_ch2_057_skill_depth_precedence(True, {"s1": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}, True, **_b57, authority=AUTH)
    assert ok57.state == GateState.SATISFIED
    assert ok57.detail == "Skills resolved against policy precedence and pinned into context/step-pack"

    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", 1, 1, authority=None), "PD-CH2-029", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_029_task_caps(123, 1, 1, authority=AUTH), "PD-CH2-029", "lane_type must be str and task_units/task_count must be exact ints")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", True, 1, authority=AUTH), "PD-CH2-029", "lane_type must be str and task_units/task_count must be exact ints")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", 1, 1, custom_caps={}, authority=AUTH), "PD-CH2-029", "Caller custom_caps override is forbidden; caps must come from pinned DEFAULT_POLICY_CAPS")
    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", 0, 1, authority=AUTH), "PD-CH2-029", "task_units (0) and task_count (1) must be positive integers")
    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", 1, 0, authority=AUTH), "PD-CH2-029", "task_units (1) and task_count (0) must be positive integers")
    _assert_fail(evaluate_pd_ch2_029_task_caps("UNKNOWN", 1, 1, authority=AUTH), "PD-CH2-029", "Unknown lane type: UNKNOWN")
    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", 5, 1, authority=AUTH), "PD-CH2-029", "MICRO task of 5 units exceeds 4-unit cap")
    _assert_fail(evaluate_pd_ch2_029_task_caps("MICRO", 4, 5, authority=AUTH), "PD-CH2-029", "MICRO task count of 5 exceeds 4 cap")
    ok29 = evaluate_pd_ch2_029_task_caps("MICRO", 4, 2, authority=AUTH)
    assert ok29.state == GateState.SATISFIED
    assert ok29.detail == "MICRO tasks within policy caps (4<=4, 2<=4, 8<=8)"
    ok29_def = evaluate_pd_ch2_029_task_caps("MICRO", 4, authority=AUTH)
    assert ok29_def.state == GateState.SATISFIED
    assert ok29_def.detail == "MICRO tasks within policy caps (4<=4, 1<=4, 4<=8)"
    ok29_std = evaluate_pd_ch2_029_task_caps("STANDARD", 5, 9, authority=AUTH)
    assert ok29_std.state == GateState.SATISFIED
    assert ok29_std.detail == "STANDARD tasks within policy caps (5<=12, 9<=16, 45<=64)"

    _assert_fail(evaluate_pd_ch2_031_work_graph_acyclic({"A": ["B"]}, authority=None), "PD-CH2-031", "Caller lacks qualified evaluator authority")
    cyc_graph = {"A": ["B"], "B": ["A"]}
    cyc = evaluate_pd_ch2_031_work_graph_acyclic(cyc_graph, authority=AUTH)
    assert cyc.state == GateState.MISSING
    assert cyc.must_id == "PD-CH2-031"
    # DFS starts from the first node in sorted iteration order (`sorted(all_nodes)`).
    expected_first = sorted(cyc_graph.keys())[0]
    assert cyc.detail == f"WorkGraph dependency cycle detected involving {expected_first}"
    ok31 = evaluate_pd_ch2_031_work_graph_acyclic({"A": ["B", "C"], "B": ["C"], "C": []}, authority=AUTH)
    assert ok31.state == GateState.SATISFIED
    assert ok31.detail == "WorkGraph dependency graph is strictly acyclic"
    # Long acyclic chain deterministically kills visited.get(neighbor, 0->1) and `and -> or` regardless of set order.
    chain = {f"N{i}": [f"N{i + 1}"] for i in range(20)}
    chain["N20"] = []
    ok31_chain = evaluate_pd_ch2_031_work_graph_acyclic(chain, authority=AUTH)
    assert ok31_chain.state == GateState.SATISFIED
    assert ok31_chain.detail == "WorkGraph dependency graph is strictly acyclic"

    _assert_fail(evaluate_pd_ch2_032_write_set_overlap([{"declared_write_set": ["a"]}], authority=None), "PD-CH2-032", "Caller lacks qualified evaluator authority", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_032_write_set_overlap([], authority=AUTH), "PD-CH2-032", "Empty sequence not allowed for key 'tasks'", failures=[])
    _assert_fail(evaluate_pd_ch2_032_write_set_overlap([{"declared_write_set": None}], authority=AUTH), "PD-CH2-032", "Task unknown has unknown/undeclared write set", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch2_032_write_set_overlap([{"task_id": "t9", "declared_write_set": None}], authority=AUTH), "PD-CH2-032", "Task t9 has unknown/undeclared write set", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(
        evaluate_pd_ch2_032_write_set_overlap(
            [{"task_id": "t1", "declared_write_set": ["x"], "serialized": True}, {"task_id": "t2", "declared_write_set": ["x"]}],
            authority=AUTH,
        ),
        "PD-CH2-032",
        "Known write-set overlap detected but tasks are not mechanically serialized",
    )
    ok32_ov = evaluate_pd_ch2_032_write_set_overlap(
        [{"task_id": "t1", "declared_write_set": ["x"], "serialized": True}, {"task_id": "t2", "declared_write_set": ["x"], "serialized": True}],
        authority=AUTH,
    )
    assert ok32_ov.state == GateState.SATISFIED
    assert ok32_ov.must_id == "PD-CH2-032"
    assert ok32_ov.detail == "Known overlap detected and mechanically serialized"
    ok32_clean = evaluate_pd_ch2_032_write_set_overlap(
        [{"task_id": "t1", "declared_write_set": ["x"]}, {"task_id": "t2", "declared_write_set": ["y"]}],
        authority=AUTH,
    )
    assert ok32_clean.state == GateState.SATISFIED
    assert ok32_clean.detail == "Write sets inspected: no unhandled overlaps or unknown write sets"

    _assert_fail(
        evaluate_p1_p4_gate({}, authority=None),
        "PD-CH2-056",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-056]", "MISSING[PD-CH2-057]", "MISSING[PD-CH2-029]",
            "MISSING[PD-CH2-031]", "BLOCKED_ON_HUMAN[PD-CH2-032]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p1_p4_gate(bad, authority=AUTH), "PD-CH2-056", "Manifest is empty or missing required fields")  # type: ignore[arg-type]
    for key, val, mid, st in (
        ("target_snapshot_resolved", False, "PD-CH2-056", GateState.MISSING),
        ("skills_resolved", False, "PD-CH2-057", GateState.MISSING),
        ("task_units", 99, "PD-CH2-029", GateState.MISSING),
        ("graph_edges", {"A": ["A"]}, "PD-CH2-031", GateState.MISSING),
        ("tasks", [{"declared_write_set": None}], "PD-CH2-032", GateState.BLOCKED_ON_HUMAN),
    ):
        m = _valid_p1_p4_manifest()
        m[key] = val
        r = evaluate_p1_p4_gate(m, authority=AUTH)
        assert r.state == st
        assert r.must_id == mid
    ok_all = evaluate_p1_p4_gate(_valid_p1_p4_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P1 and P4 lifecycle obligations satisfied"


# =============================================================================
# lifecycle_phase_admission
# =============================================================================


def test_phase_admission_all_functions_and_aggregate() -> None:
    assert VALID_WORK_TYPES == frozenset({"FEATURE", "BUGFIX", "REFACTOR", "MIGRATION", "INVESTIGATION"})
    assert CANONICAL_LANES == frozenset({"FAST_LANE", "STANDARD_LANE", "CRITICAL_LANE", "REPLAY_LANE", "MIGRATION_LANE"})

    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors("r1", ["a1"], expected_objective_revision="r1", expected_anchor_digests=["a1"], authority=None), "PD-CH3-001", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors(None, ["a1"], expected_objective_revision="r1", expected_anchor_digests=["a1"], authority=AUTH), "PD-CH3-001", "Missing objective revision or canonical spec anchor digests")
    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors("r1", [], expected_objective_revision="r1", expected_anchor_digests=["a1"], authority=AUTH), "PD-CH3-001", "Missing objective revision or canonical spec anchor digests")
    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors("r1", ["a1"], expected_objective_revision=None, expected_anchor_digests=["a1"], authority=AUTH), "PD-CH3-001", "expected_objective_revision must be provided")
    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors("r1", ["a1"], expected_objective_revision="r2", expected_anchor_digests=["a1"], authority=AUTH), "PD-CH3-001", "Mismatched objective revision: r1 != r2")
    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors("r1", ["a1"], expected_objective_revision="r1", expected_anchor_digests=None, authority=AUTH), "PD-CH3-001", "expected_anchor_digests must be provided")
    _assert_fail(evaluate_pd_ch3_001_phase_artifact_anchors("r1", ["a1"], expected_objective_revision="r1", expected_anchor_digests=["a2"], authority=AUTH), "PD-CH3-001", "Mismatched spec anchor digests")
    ok1 = evaluate_pd_ch3_001_phase_artifact_anchors("r1", ["a1"], expected_objective_revision="r1", expected_anchor_digests=["a1"], authority=AUTH)
    assert ok1.state == GateState.SATISFIED
    assert ok1.must_id == "PD-CH3-001"
    assert ok1.detail == "Phase artifact bound to valid objective revision and canonical SpecAnchor digests"

    _assert_fail(evaluate_pd_ch3_002_normative_requirements_completeness([], [], authority=None), "PD-CH3-002", "Caller lacks qualified evaluator authority")
    for reqs, ng in (
        ("bad", ["ng"]),
        ([], ["ng"]),
        ([{"id": "R1", "acceptance_links": ["T1"]}], "bad"),
        ([{"id": "R1", "acceptance_links": ["T1"]}], []),
    ):
        _assert_fail(evaluate_pd_ch3_002_normative_requirements_completeness(reqs, ng, authority=AUTH), "PD-CH3-002", "Missing or invalid requirements or explicit non-goals list")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_002_normative_requirements_completeness([{"text": "ok"}], ["ng"], authority=AUTH), "PD-CH3-002", "Requirement UNKNOWN missing testable acceptance links")
    _assert_fail(evaluate_pd_ch3_002_normative_requirements_completeness([{"id": "R9", "text": "ok"}], ["ng"], authority=AUTH), "PD-CH3-002", "Requirement R9 missing testable acceptance links")
    for ph in ("TODO", "TBD", "PLACEHOLDER", "UNRESOLVED"):
        _assert_fail(
            evaluate_pd_ch3_002_normative_requirements_completeness([{"id": "R7", "acceptance_links": ["T1"], "text": f"must do {ph}"}], ["ng"], authority=AUTH),
            "PD-CH3-002",
            "Requirement R7 contains unresolved normative placeholder",
        )
    _assert_fail(
        evaluate_pd_ch3_002_normative_requirements_completeness([{"acceptance_links": ["T1"], "text": "TODO"}], ["ng"], authority=AUTH),
        "PD-CH3-002",
        "Requirement UNKNOWN contains unresolved normative placeholder",
    )
    ok2 = evaluate_pd_ch3_002_normative_requirements_completeness([{"id": "R1", "acceptance_links": ["T1"], "text": "clean"}], ["ng"], authority=AUTH)
    assert ok2.state == GateState.SATISFIED
    assert ok2.must_id == "PD-CH3-002"
    assert ok2.detail == "Normative requirements complete with testable acceptance links and explicit non-goals"

    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, True, True, authority=None), "PD-CH3-003", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry("yes", True, True, authority=AUTH), "PD-CH3-003", "Invalid type for boolean key 'scope_changed': expected bool, got str")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, True, "yes", authority=AUTH), "PD-CH3-003", "Invalid type for boolean key 'human_confirmed': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, "yes", True, authority=AUTH), "PD-CH3-003", "Invalid type for boolean key 'canonical_decision_recorded': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(False, True, True, authority=AUTH), "PD-CH3-003", "PD-CH3-003 requires active clarification scope change (scope_changed=True); bypass rejected")
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, True, False, authority=AUTH), "PD-CH3-003", "Absent human confirmation blocks scope change during clarification", state=GateState.BLOCKED_ON_HUMAN)
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, False, True, authority=AUTH), "PD-CH3-003", "Scope change during clarification not entered in canonical Decision")
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, None, True, authority=AUTH), "PD-CH3-003", "Scope change during clarification not entered in canonical Decision")
    _assert_fail(evaluate_pd_ch3_003_clarification_scope_entry(True, True, None, authority=AUTH), "PD-CH3-003", "Absent human confirmation blocks scope change during clarification", state=GateState.BLOCKED_ON_HUMAN)
    ok3 = evaluate_pd_ch3_003_clarification_scope_entry(True, True, True, authority=AUTH)
    assert ok3.state == GateState.SATISFIED
    assert ok3.must_id == "PD-CH3-003"
    assert ok3.detail == "Clarification scope boundaries verified"

    _assert_fail(evaluate_pd_ch3_006_external_tool_candidate_trust("t", True, True, authority=None), "PD-CH3-006", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_006_external_tool_candidate_trust("", True, True, authority=AUTH), "PD-CH3-006", "tool_identity must be a non-empty string")
    _assert_fail(evaluate_pd_ch3_006_external_tool_candidate_trust("t", "y", True, authority=AUTH), "PD-CH3-006", "qualification_recorded and claimed_authoritative must be boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_006_external_tool_candidate_trust("t", False, True, authority=AUTH), "PD-CH3-006", "External candidate tool 't' claimed authoritative without recorded qualification")
    ok6 = evaluate_pd_ch3_006_external_tool_candidate_trust("t", True, True, authority=AUTH)
    assert ok6.state == GateState.SATISFIED
    assert ok6.must_id == "PD-CH3-006"
    assert ok6.detail == "External candidate tool 't' trust boundaries respected"

    _assert_fail(evaluate_pd_ch3_007_work_type_decision_projection("d", "FEATURE", False, authority=None), "PD-CH3-007", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_007_work_type_decision_projection("d", "FEATURE", True, authority=AUTH), "PD-CH3-007", "agent_override_attempted must be explicitly False (Agent-only work-type label change rejected)")
    _assert_fail(evaluate_pd_ch3_007_work_type_decision_projection("", "FEATURE", False, authority=AUTH), "PD-CH3-007", "Invalid type or empty value for key 'canonical_decision_outcome': expected str, got str", failures=[])
    _assert_fail(evaluate_pd_ch3_007_work_type_decision_projection("d", "", False, authority=AUTH), "PD-CH3-007", "Invalid type or empty value for key 'projected_work_type': expected str, got str", failures=[])
    _assert_fail(evaluate_pd_ch3_007_work_type_decision_projection("d", "OTHER", False, authority=AUTH), "PD-CH3-007", "Invalid projected work type: OTHER")
    ok7 = evaluate_pd_ch3_007_work_type_decision_projection("dec-1", "FEATURE", False, authority=AUTH)
    assert ok7.state == GateState.SATISFIED
    assert ok7.must_id == "PD-CH3-007"
    assert ok7.detail == "Work type 'FEATURE' projected from canonical Decision outcome 'dec-1'"

    _assert_fail(evaluate_pd_ch3_009_flow_gates_and_lane_computation("f", True, "FAST_LANE", False, authority=None), "PD-CH3-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch3_009_flow_gates_and_lane_computation("f", "y", "FAST_LANE", False, authority=AUTH), "PD-CH3-009", "Invalid type for boolean key 'contract_tests_present': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch3_009_flow_gates_and_lane_computation("f", False, "FAST_LANE", False, authority=AUTH), "PD-CH3-009", "User-facing flow 'f' omits required contract test")
    _assert_fail(evaluate_pd_ch3_009_flow_gates_and_lane_computation("f", True, "FAST_LANE", True, authority=AUTH), "PD-CH3-009", "agent_selected_lane must be explicitly False; Policy-computed lane bypassed by agent-selected lane")
    _assert_fail(evaluate_pd_ch3_009_flow_gates_and_lane_computation("f", True, "BAD_LANE", False, authority=AUTH), "PD-CH3-009", "Invalid or uncomputed execution lane: BAD_LANE")
    ok9 = evaluate_pd_ch3_009_flow_gates_and_lane_computation("f", True, "FAST_LANE", False, authority=AUTH)
    assert ok9.state == GateState.SATISFIED
    assert ok9.must_id == "PD-CH3-009"
    assert ok9.detail == "User-facing flow 'f' preserves gates with computed lane 'FAST_LANE'"

    # Aggregate b4_c_gate: non-mapping (int kills if-False), missing keys, partial keys, default omissions, full happy
    empty_res = evaluate_b4_c_gate(123, authority=AUTH)  # type: ignore[arg-type]
    _assert_fail(empty_res["PD-CH3-001"], "PD-CH3-001", "Payload missing phase artifact anchors keys")
    _assert_fail(empty_res["PD-CH3-002"], "PD-CH3-002", "Payload missing required key: requirements")
    _assert_fail(empty_res["PD-CH3-003"], "PD-CH3-003", "Payload missing required key: scope_changed")
    _assert_fail(empty_res["PD-CH3-006"], "PD-CH3-006", "Payload missing required key: tool_identity")
    _assert_fail(empty_res["PD-CH3-007"], "PD-CH3-007", "Payload missing work type decision keys")
    _assert_fail(empty_res["PD-CH3-009"], "PD-CH3-009", "Payload missing flow gates and lane computation keys")

    # Exercise first/second key in each `or` condition individually + omitted defaults
    res_alt = evaluate_b4_c_gate(
        {
            "spec_anchor_digests": ["a1"],
            "requirements": [{"id": "R1", "acceptance_links": ["T1"], "text": "clean"}],
            "scope_changed": True,
            "tool_identity": "t1",
            "projected_work_type": "FEATURE",
            "computed_lane": "FAST_LANE",
        },
        authority=AUTH,
    )
    assert res_alt["PD-CH3-001"].detail == "Missing objective revision or canonical spec anchor digests"
    assert res_alt["PD-CH3-002"].detail == "Missing or invalid requirements or explicit non-goals list"
    _assert_fail(res_alt["PD-CH3-003"], "PD-CH3-003", "Absent human confirmation blocks scope change during clarification", state=GateState.BLOCKED_ON_HUMAN)
    assert res_alt["PD-CH3-006"].state == GateState.SATISFIED
    assert res_alt["PD-CH3-006"].detail == "External candidate tool 't1' trust boundaries respected"
    assert res_alt["PD-CH3-007"].detail == "Invalid type or empty value for key 'canonical_decision_outcome': expected str, got NoneType"
    assert res_alt["PD-CH3-009"].detail == "User-facing flow '' omits required contract test"

    res_alt2 = evaluate_b4_c_gate(
        {
            "objective_revision": "r1",
            "scope_changed": True,
            "human_confirmed": True,
            "tool_identity": "t2",
            "canonical_decision_outcome": "d1",
            "flow_identity": "f1",
            "contract_tests_present": True,
        },
        authority=AUTH,
    )
    assert res_alt2["PD-CH3-001"].detail == "Missing objective revision or canonical spec anchor digests"
    assert res_alt2["PD-CH3-003"].detail == "Scope change during clarification not entered in canonical Decision"
    assert res_alt2["PD-CH3-007"].detail == "Invalid type or empty value for key 'projected_work_type': expected str, got NoneType"
    assert res_alt2["PD-CH3-009"].detail == "Invalid or uncomputed execution lane: None"

    res_alt3 = evaluate_b4_c_gate(
        {
            "canonical_decision_outcome": "d1",
            "projected_work_type": "FEATURE",
            "flow_identity": "f9",
            "contract_tests_present": True,
            "computed_lane": "FAST_LANE",
            "tool_identity": "t3",
            "claimed_authoritative": True,
        },
        authority=AUTH,
    )
    assert res_alt3["PD-CH3-006"].detail == "External candidate tool 't3' claimed authoritative without recorded qualification"
    assert res_alt3["PD-CH3-007"].detail == "Work type 'FEATURE' projected from canonical Decision outcome 'd1'"
    assert res_alt3["PD-CH3-009"].detail == "User-facing flow 'f9' preserves gates with computed lane 'FAST_LANE'"
    res_alt4 = evaluate_b4_c_gate(
        {"tool_identity": "t4", "qualification_recorded": True, "claimed_authoritative": True},
        authority=AUTH,
    )
    assert res_alt4["PD-CH3-006"].state == GateState.SATISFIED
    res_alt5 = evaluate_b4_c_gate(
        {"tool_identity": "t5", "qualification_recorded": False, "claimed_authoritative": True},
        authority=AUTH,
    )
    assert res_alt5["PD-CH3-006"].detail == "External candidate tool 't5' claimed authoritative without recorded qualification"
    res_alt6 = evaluate_b4_c_gate(
        {
            "canonical_decision_outcome": "d1",
            "projected_work_type": "FEATURE",
            "agent_override_attempted": True,
            "flow_identity": "f9",
            "contract_tests_present": True,
            "computed_lane": "FAST_LANE",
            "agent_selected_lane": True,
        },
        authority=AUTH,
    )
    assert res_alt6["PD-CH3-007"].detail == "agent_override_attempted must be explicitly False (Agent-only work-type label change rejected)"
    assert res_alt6["PD-CH3-009"].detail == "agent_selected_lane must be explicitly False; Policy-computed lane bypassed by agent-selected lane"

    res_ok = evaluate_b4_c_gate(
        {
            "objective_revision": "r1",
            "spec_anchor_digests": ["a1"],
            "expected_objective_revision": "r1",
            "expected_anchor_digests": ["a1"],
            "requirements": [{"id": "R1", "acceptance_links": ["T1"], "text": "clean"}],
            "non_goals": ["ng"],
            "scope_changed": True,
            "canonical_decision_recorded": True,
            "human_confirmed": True,
            "tool_identity": "t",
            "qualification_recorded": True,
            "claimed_authoritative": False,
            "canonical_decision_outcome": "d1",
            "projected_work_type": "FEATURE",
            "agent_override_attempted": False,
            "flow_identity": "f",
            "contract_tests_present": True,
            "computed_lane": "FAST_LANE",
            "agent_selected_lane": False,
        },
        authority=AUTH,
    )
    assert all(v.state == GateState.SATISFIED for v in res_ok.values())
