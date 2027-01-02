"""X3 Session S5a-1 behavioral kill tests for lifecycle_p5, lifecycle_p6, lifecycle_p7, lifecycle_p11."""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, REGISTERED_WORK_TYPES, STANDARD_LIFECYCLE_PHASES
from sclass.product.gate import GateState
from sclass.product.lifecycle_p5 import (
    evaluate_p5_gate,
    evaluate_pd_ch2_033_delta_sequence,
    evaluate_pd_ch2_034_red_run_validity,
    evaluate_pd_ch2_035_executable_spec_constraints,
    evaluate_pd_ch2_036_adapter_qualification,
    evaluate_pd_ch2_046_test_input_set_binding,
    evaluate_pd_ch2_047_red_classification_source,
)
from sclass.product.lifecycle_p6 import (
    evaluate_p6_gate,
    evaluate_pd_ch2_037_execution_gate_authorization,
    evaluate_pd_ch2_038_scope_growth_stop,
    evaluate_pd_ch2_039_implementation_claims,
    evaluate_pd_ch2_040_canonical_delta_kernel_receipt,
    evaluate_pd_ch2_048_test_input_set_exclusion_check,
)
from sclass.product.lifecycle_p7 import (
    evaluate_p7_gate,
    evaluate_pd_ch2_041_evidence_binding,
    evaluate_pd_ch2_042_adapter_qualification,
    evaluate_pd_ch2_043_independence_floor,
    evaluate_pd_ch2_044_freshness_predicate,
    evaluate_pd_ch2_045_closure_ownership,
    evaluate_pd_ch2_050_deterministic_rerun,
)
from sclass.product.lifecycle_p11 import (
    evaluate_p11_gate,
    evaluate_pd_ch2_054_signal,
    evaluate_pd_ch2_058_applicability,
    evaluate_pd_ch2_060_flow_order,
    evaluate_pd_ch2_061_delivery_flow,
    evaluate_pd_ch2_062_project_class,
    evaluate_pd_ch2_063_question_budget,
)
from tests.helpers.qualification_helpers import use_test_only_qualified_registry

AUTH = QUALIFIED_EVALUATOR_BOUNDARY
WT = sorted(REGISTERED_WORK_TYPES)[0]


def _assert_fail(res, must_id: str, detail: str, state: GateState = GateState.MISSING, failures=None) -> None:
    assert res.state == state
    assert res.must_id == must_id
    assert res.detail == detail
    if failures is not None:
        assert res.failures == failures


# =============================================================================
# lifecycle_p5
# =============================================================================


def _valid_p5_manifest() -> dict:
    return {
        "test_delta_seq": 1,
        "impl_delta_seq": 2,
        "adapter_qualified": True,
        "run_failed_designed_test": True,
        "failure_class": "AssertionError",
        "designed_class": "AssertionError",
        "is_executable_f1_f2": True,
        "finite_domain": True,
        "is_prose_only": False,
        "adapter_name": "pytest-sclass",
        "primary_test_digest": "sha256:t1",
        "bound_test_input_set": {"t1.py": "sha256:t1"},
        "adapter_structured_result": {"failed_test": "t", "failure_reason": "f"},
        "designed_test_tuple": ("t", "f"),
    }


def test_p5_all_functions_and_composite_short_circuits() -> None:
    _assert_fail(evaluate_pd_ch2_033_delta_sequence(1, 2, authority=None), "PD-CH2-033", "Caller lacks qualified evaluator authority")
    for ts, im in (([], [1]), ([1], []), ([1], 2), (1, [2])):
        _assert_fail(evaluate_pd_ch2_033_delta_sequence(ts, im, authority=AUTH), "PD-CH2-033", "test_delta_seq and impl_delta_seq must be exact ints")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_033_delta_sequence([1], [2], authority=AUTH), "PD-CH2-033", "test_delta_seq and impl_delta_seq must be exact ints")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_033_delta_sequence(2, 2, authority=AUTH), "PD-CH2-033", "Implementation delta seq (2) ordered before or at test delta seq (2)")
    ok33 = evaluate_pd_ch2_033_delta_sequence(1, 2, authority=AUTH)
    assert ok33.state == GateState.SATISFIED
    assert ok33.detail == "Test-first ordering preserved: test delta (1) strictly precedes impl delta (2)"

    _assert_fail(evaluate_pd_ch2_034_red_run_validity(True, True, "A", "A", False, False, False, False, authority=None), "PD-CH2-034", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_034_red_run_validity("y", True, "A", "A", False, False, False, False, authority=AUTH), "PD-CH2-034", "Invalid type for boolean key 'adapter_qualified': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_034_red_run_validity(True, "y", "A", "A", False, False, False, False, authority=AUTH), "PD-CH2-034", "Invalid type for boolean key 'run_failed_designed_test': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_034_red_run_validity(False, True, "A", "A", False, False, False, False, authority=AUTH), "PD-CH2-034", "Red run did not come from a qualified adapter")
    _assert_fail(evaluate_pd_ch2_034_red_run_validity(True, False, "A", "A", False, False, False, False, authority=AUTH), "PD-CH2-034", "Red run did not fail the designed test")
    _assert_fail(evaluate_pd_ch2_034_red_run_validity(True, True, "A", "B", False, False, False, False, authority=AUTH), "PD-CH2-034", "Failure class mismatch (A != B)")
    for kw, msg in (
        ({"harness_error": True}, "harness_error must be explicitly False"),
        ({"skipped_or_xfail": True}, "skipped_or_xfail must be explicitly False"),
        ({"timeout": True}, "timeout must be explicitly False"),
        ({"unstable_flaky": True}, "unstable_flaky must be explicitly False"),
    ):
        args = dict(harness_error=False, skipped_or_xfail=False, timeout=False, unstable_flaky=False)
        args.update(kw)
        _assert_fail(evaluate_pd_ch2_034_red_run_validity(True, True, "A", "A", authority=AUTH, **args), "PD-CH2-034", msg)
    ok34 = evaluate_pd_ch2_034_red_run_validity(True, True, "A", "A", False, False, False, False, authority=AUTH)
    assert ok34.state == GateState.SATISFIED
    assert ok34.detail == "Valid red run: qualified adapter failed designed test for designed assertion class"

    _assert_fail(evaluate_pd_ch2_035_executable_spec_constraints(True, True, False, authority=None), "PD-CH2-035", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_035_executable_spec_constraints(True, True, None, authority=AUTH), "PD-CH2-035", "is_prose_only must be explicitly provided as a bool")
    _assert_fail(evaluate_pd_ch2_035_executable_spec_constraints(True, True, 0, authority=AUTH), "PD-CH2-035", "is_prose_only must be explicitly provided as a bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_035_executable_spec_constraints("y", True, False, authority=AUTH), "PD-CH2-035", "Invalid type for boolean key 'is_executable_f1_f2': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_035_executable_spec_constraints(True, "y", False, authority=AUTH), "PD-CH2-035", "Invalid type for boolean key 'finite_domain': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_035_executable_spec_constraints(True, True, True, authority=AUTH), "PD-CH2-035", "Specification is prose-only, non-executable, or unbounded")
    ok35 = evaluate_pd_ch2_035_executable_spec_constraints(True, True, False, authority=AUTH)
    assert ok35.state == GateState.SATISFIED
    assert ok35.detail == "Executable specification satisfies F1/F2 finite-domain constraints"

    _assert_fail(evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", is_f10_qualified=True, phase="P5", authority=None), "PD-CH2-036", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", is_f10_qualified="y", phase="P5", authority=AUTH), "PD-CH2-036", "Invalid type for boolean key 'is_f10_qualified': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", is_f10_qualified=True, phase="P7", authority=AUTH), "PD-CH2-036", "PD-CH2-036 requires phase='P5', got 'P7'")
    _assert_fail(evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", qualified_adapters=["pytest-sclass"], is_f10_qualified=True, phase="P5", authority=AUTH), "PD-CH2-036", "Caller override of qualified_adapters is forbidden; authority must come from qualified registry")
    _assert_fail(evaluate_pd_ch2_036_adapter_qualification("unqualified-x", is_f10_qualified=False, phase="P5", authority=AUTH), "PD-CH2-036", "Test adapter unqualified-x is unqualified under F10")
    with use_test_only_qualified_registry():
        _assert_fail(evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", phase="P5", authority=AUTH), "PD-CH2-036", "Test adapter pytest-sclass is unqualified under F10")
        ok36 = evaluate_pd_ch2_036_adapter_qualification("pytest-sclass", is_f10_qualified=True, phase="P5", authority=AUTH)
    assert ok36.state == GateState.SATISFIED
    assert ok36.detail == "Test adapter pytest-sclass is fully qualified under F10"

    _assert_fail(evaluate_pd_ch2_046_test_input_set_binding("d", {"a": "d"}, authority=None), "PD-CH2-046", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_046_test_input_set_binding("d", {"a": "x"}, authority=AUTH), "PD-CH2-046", "Red run requested before primary test digest is bound in complete TestInputSet")
    ok46 = evaluate_pd_ch2_046_test_input_set_binding("d", {"a": "d"}, authority=AUTH)
    assert ok46.state == GateState.SATISFIED
    assert ok46.detail == "Primary test digest bound in complete TestInputSet under PD-CH4-009"

    _assert_fail(evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("t", "r"), False, authority=None), "PD-CH2-047", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("t", "r"), True, authority=AUTH), "PD-CH2-047", "agent_assertion_used must be explicitly False")
    _assert_fail(evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "bad"}, ("t", "r"), False, authority=AUTH), "PD-CH2-047", "Adapter result (t, bad) targets wrong behavior; expected ('t', 'r')")
    ok47 = evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("t", "r"), False, authority=AUTH)
    assert ok47.state == GateState.SATISFIED
    assert ok47.detail == "Red classification validated directly against adapter structured result"

    _assert_fail(
        evaluate_p5_gate({}, authority=None),
        "PD-CH2-033",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-033]", "MISSING[PD-CH2-034]", "MISSING[PD-CH2-035]",
            "MISSING[PD-CH2-036]", "MISSING[PD-CH2-046]", "MISSING[PD-CH2-047]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p5_gate(bad, authority=AUTH), "PD-CH2-033", "Manifest is empty or missing required fields")  # type: ignore[arg-type]
    missing_k = _valid_p5_manifest()
    missing_k.pop("adapter_name")
    _assert_fail(evaluate_p5_gate(missing_k, authority=AUTH), "PD-CH2-033", "Missing required manifest keys: {'adapter_name'}")

    with use_test_only_qualified_registry():
        for key, val, mid in (
            ("impl_delta_seq", 0, "PD-CH2-033"),
            ("failure_class", "Other", "PD-CH2-034"),
            ("is_prose_only", True, "PD-CH2-035"),
            ("adapter_name", "unknown-adapter", "PD-CH2-036"),
            ("primary_test_digest", "sha256:missing", "PD-CH2-046"),
            ("designed_test_tuple", ("x", "y"), "PD-CH2-047"),
        ):
            m = _valid_p5_manifest()
            m[key] = val
            r = evaluate_p5_gate(m, authority=AUTH)
            assert r.state == GateState.MISSING
            assert r.must_id == mid
        for flag_key, expected_msg in (
            ("harness_error", "harness_error must be explicitly False"),
            ("skipped_or_xfail", "skipped_or_xfail must be explicitly False"),
            ("timeout", "timeout must be explicitly False"),
            ("unstable_flaky", "unstable_flaky must be explicitly False"),
            ("agent_assertion_used", "agent_assertion_used must be explicitly False"),
        ):
            m = _valid_p5_manifest()
            m[flag_key] = True
            r = evaluate_p5_gate(m, authority=AUTH)
            assert r.state == GateState.MISSING
            assert r.detail == expected_msg
        ok_all = evaluate_p5_gate(_valid_p5_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P5 test construction and red run governance invariants satisfied"


# =============================================================================
# lifecycle_p6
# =============================================================================


def _valid_p6_manifest() -> dict:
    return {
        "has_execution_gate_auth": True,
        "task_id": "t1",
        "scope": "s1",
        "target": "a.py",
        "is_out_of_scope": False,
        "delta_files": ["a.py"],
        "declared_scope": {"a.py"},
        "claimed_symbols": ["fn"],
        "post_delta_symbols": {"fn"},
        "has_kernel_receipt": True,
        "kernel_receipt_digest": "sha256:1",
        "kernel_denied": False,
        "p6_tests_frozen_invoked": True,
        "p6_modifies_test_input_set": False,
    }


def test_p6_all_functions_and_composite_short_circuits() -> None:
    _assert_fail(evaluate_pd_ch2_037_execution_gate_authorization(True, "t", "s", "f", authority=None), "PD-CH2-037", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_037_execution_gate_authorization(1, "t", "s", "f", authority=AUTH), "PD-CH2-037", "Arguments must be exact bool and non-empty strings")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_037_execution_gate_authorization(False, "t", "s", "f", authority=AUTH), "PD-CH2-037", "Implementation write for task t on f (s) lacks ExecutionGate authorization")
    ok37 = evaluate_pd_ch2_037_execution_gate_authorization(True, "t", "s", "f", authority=AUTH)
    assert ok37.state == GateState.SATISFIED
    assert ok37.detail == "Implementation write for task t is ExecutionGate-authorized for exact scope/target"

    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(False, ["a"], {"a"}, authority=None), "PD-CH2-038", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(None, ["a"], {"a"}, authority=AUTH), "PD-CH2-038", "is_out_of_scope must be explicitly provided as a bool")
    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(0, ["a"], {"a"}, authority=AUTH), "PD-CH2-038", "is_out_of_scope must be explicitly provided as a bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(False, [], {"a"}, authority=AUTH), "PD-CH2-038", "Empty sequence not allowed for key 'delta_files'", failures=[])
    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(False, ["a"], set(), authority=AUTH), "PD-CH2-038", "declared_scope and delta_files must be non-empty collections of non-empty path strings")
    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(True, ["a"], {"a"}, authority=AUTH), "PD-CH2-038", "Out-of-scope delta detected; work stopped and routed to P4")
    _assert_fail(evaluate_pd_ch2_038_scope_growth_stop(False, ["b"], {"a"}, authority=AUTH), "PD-CH2-038", "File b exceeds declared scope boundary; work stopped and routed to P4")
    ok38 = evaluate_pd_ch2_038_scope_growth_stop(False, ["a"], {"a"}, authority=AUTH)
    assert ok38.state == GateState.SATISFIED
    assert ok38.detail == "Implementation delta strictly adheres to declared task scope"

    _assert_fail(evaluate_pd_ch2_039_implementation_claims(["x"], {"x"}, authority=None), "PD-F7-006", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_039_implementation_claims([], {"x"}, authority=AUTH), "PD-F7-006", "Empty sequence not allowed for key 'claimed_symbols'", failures=[])
    _assert_fail(evaluate_pd_ch2_039_implementation_claims(["y"], {"x"}, authority=AUTH), "PD-F7-006", "Claimed symbol y absent post-delta")
    ok39 = evaluate_pd_ch2_039_implementation_claims(["x"], {"x"}, authority=AUTH)
    assert ok39.state == GateState.SATISFIED
    assert ok39.detail == "All claimed symbols confirmed present post-delta under F7 rules"

    _assert_fail(evaluate_pd_ch2_040_canonical_delta_kernel_receipt(True, "d", False, authority=None), "PD-CH2-040", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_040_canonical_delta_kernel_receipt("y", "d", False, authority=AUTH), "PD-CH2-040", "Invalid type for boolean key 'has_kernel_receipt': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_040_canonical_delta_kernel_receipt(True, "", False, authority=AUTH), "PD-CH2-040", "Invalid type or empty value for key 'kernel_receipt_digest': expected str, got str", failures=[])
    _assert_fail(evaluate_pd_ch2_040_canonical_delta_kernel_receipt(True, "d", True, authority=AUTH), "PD-CH2-040", "kernel_denied must be explicitly False")
    _assert_fail(evaluate_pd_ch2_040_canonical_delta_kernel_receipt(False, "d", False, authority=AUTH), "PD-CH2-040", "No valid kernel receipt or kernel denial override attempt")
    _assert_fail(evaluate_pd_ch2_040_canonical_delta_kernel_receipt(True, None, False, authority=AUTH), "PD-CH2-040", "No valid kernel receipt or kernel denial override attempt")
    ok40 = evaluate_pd_ch2_040_canonical_delta_kernel_receipt(True, "d", False, authority=AUTH)
    assert ok40.state == GateState.SATISFIED
    assert ok40.detail == "Canonical delta backed by authoritative frozen kernel receipt"

    _assert_fail(evaluate_pd_ch2_048_test_input_set_exclusion_check(True, False, authority=None), "PD-CH2-048", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_048_test_input_set_exclusion_check(1, False, authority=AUTH), "PD-CH2-048", "Arguments must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_048_test_input_set_exclusion_check(False, False, authority=AUTH), "PD-CH2-048", "P6 composition omits P6-TESTS-FROZEN exclusion check")
    _assert_fail(evaluate_pd_ch2_048_test_input_set_exclusion_check(True, True, authority=AUTH), "PD-CH2-048", "P6 delta illegally modifies frozen TestInputSet")
    ok48_def = evaluate_pd_ch2_048_test_input_set_exclusion_check(True, authority=AUTH)
    assert ok48_def.state == GateState.SATISFIED
    ok48 = evaluate_pd_ch2_048_test_input_set_exclusion_check(True, False, authority=AUTH)
    assert ok48.state == GateState.SATISFIED
    assert ok48.detail == "P6-TESTS-FROZEN exclusion check invoked and passed: no test input mutations"

    _assert_fail(
        evaluate_p6_gate({}, authority=None),
        "PD-CH2-037",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-037]", "MISSING[PD-CH2-038]", "MISSING[PD-F7-006]",
            "MISSING[PD-CH2-040]", "MISSING[PD-CH2-048]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p6_gate(bad, authority=AUTH), "PD-CH2-037", "Manifest is empty or missing required fields")  # type: ignore[arg-type]
    missing_k = _valid_p6_manifest()
    missing_k.pop("task_id")
    _assert_fail(evaluate_p6_gate(missing_k, authority=AUTH), "PD-CH2-037", "Missing required manifest keys: {'task_id'}")
    for key, val, mid in (
        ("has_execution_gate_auth", False, "PD-CH2-037"),
        ("is_out_of_scope", True, "PD-CH2-038"),
        ("claimed_symbols", ["missing"], "PD-F7-006"),
        ("kernel_denied", True, "PD-CH2-040"),
        ("p6_modifies_test_input_set", True, "PD-CH2-048"),
    ):
        m = _valid_p6_manifest()
        m[key] = val
        r = evaluate_p6_gate(m, authority=AUTH)
        assert r.state == GateState.MISSING
        assert r.must_id == mid
    ok_all = evaluate_p6_gate(_valid_p6_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P6 implementation governance invariants satisfied"


# =============================================================================
# lifecycle_p7
# =============================================================================


def _valid_p7_manifest() -> dict:
    return {
        "evidence_identity_bound": True,
        "current_target_bound": True,
        "current_step_bound": True,
        "adapter_name": "pytest-sclass",
        "is_f10_qualified": True,
        "independence_level": 3,
        "required_floor": 2,
        "evidence_digest": "sha256:1",
        "current_code_digest": "sha256:1",
        "recorded_evaluation_instant": 100,
        "kernel_closure_result": "CLOSED",
        "agent_asserts_closure": False,
        "task_gate_output": {"state": "SATISFIED", "failures": [], "explain": {"blocked": []}},
        "aggregation_destinations": ["P9", "P10"],
        "rerun_results": ["PASS", "PASS"],
    }


def test_p7_all_functions_and_composite_short_circuits() -> None:
    _assert_fail(evaluate_pd_ch2_041_evidence_binding(True, True, True, authority=None), "PD-CH2-041", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_041_evidence_binding("y", True, True, authority=AUTH), "PD-CH2-041", "Invalid type for boolean key 'evidence_identity_bound': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_041_evidence_binding(True, "y", True, authority=AUTH), "PD-CH2-041", "Invalid type for boolean key 'current_target_bound': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_041_evidence_binding(True, True, "y", authority=AUTH), "PD-CH2-041", "Invalid type for boolean key 'current_step_bound': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_041_evidence_binding(True, False, True, authority=AUTH), "PD-CH2-041", "Missing frozen evidence identity, current target, or current step binding")
    ok41 = evaluate_pd_ch2_041_evidence_binding(True, True, True, authority=AUTH)
    assert ok41.state == GateState.SATISFIED
    assert ok41.detail == "Verification evidence cleanly bound to frozen identity, target, and step"

    _assert_fail(evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", True, phase="P7", authority=None), "PD-CH2-042", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", "y", phase="P7", authority=AUTH), "PD-CH2-042", "Invalid type for boolean key 'is_f10_qualified': expected bool, got str", failures=[])  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", True, phase="P5", authority=AUTH), "PD-CH2-042", "PD-CH2-042 requires phase='P7', got 'P5'")
    _assert_fail(evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", True, qualified_adapters=["pytest-sclass"], phase="P7", authority=AUTH), "PD-CH2-042", "Caller override of qualified_adapters is forbidden; authority must come from qualified registry")
    _assert_fail(evaluate_pd_ch2_042_adapter_qualification("bad-ad", False, phase="P7", authority=AUTH), "PD-CH2-042", "Verification adapter bad-ad is unqualified under F10")
    with use_test_only_qualified_registry():
        ok42 = evaluate_pd_ch2_042_adapter_qualification("pytest-sclass", True, phase="P7", authority=AUTH)
    assert ok42.state == GateState.SATISFIED
    assert ok42.detail == "Verification adapter pytest-sclass qualified under F10"

    _assert_fail(evaluate_pd_ch2_043_independence_floor(2, 2, authority=None), "PD-CH2-043", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_043_independence_floor(True, 2, authority=AUTH), "PD-CH2-043", "Arguments must be exact ints")  # type: ignore[arg-type]
    # B7-R7: required_floor >= 0 is valid for D0/D1; (0, 1) fails floor comparison; (1, 0) without depth rejects
    _assert_fail(evaluate_pd_ch2_043_independence_floor(0, 1, authority=AUTH), "PD-CH2-043", "Independence floor not met: level 0 < required floor 1")
    _assert_fail(evaluate_pd_ch2_043_independence_floor(1, 0, authority=AUTH), "PD-CH2-043", "required_floor=0 is only valid for depth D0/D1 (B7-R7)")
    _assert_fail(evaluate_pd_ch2_043_independence_floor(1, 2, authority=AUTH), "PD-CH2-043", "Independence floor not met: level 1 < required floor 2")
    assert evaluate_pd_ch2_043_independence_floor(1, 1, authority=AUTH).state == GateState.SATISFIED
    ok43 = evaluate_pd_ch2_043_independence_floor(2, 2, authority=AUTH)
    assert ok43.state == GateState.SATISFIED
    assert ok43.detail == "Independence level (2) meets depth-derived floor (2)"

    _assert_fail(evaluate_pd_ch2_044_freshness_predicate("d", "d", 100, authority=None), "PD-CH2-044", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_044_freshness_predicate("", "d", 100, authority=AUTH), "PD-CH2-044", "Arguments require non-empty exact str digests and non-negative exact int recorded_evaluation_instant")
    _assert_fail(evaluate_pd_ch2_044_freshness_predicate("d1", "d2", 100, authority=AUTH), "PD-CH2-044", "Stale evidence digest: verification evidence does not match current code digest")
    _assert_fail(evaluate_pd_ch2_044_freshness_predicate("d", "d", 100, evidence_recorded_at=101, authority=AUTH), "PD-CH2-044", "Evidence recorded_at postdates recorded evaluation instant")
    assert evaluate_pd_ch2_044_freshness_predicate("d", "d", 100, authority=AUTH).state == GateState.SATISFIED
    ok44 = evaluate_pd_ch2_044_freshness_predicate("d", "d", 100, evidence_recorded_at=100, authority=AUTH)
    assert ok44.state == GateState.SATISFIED
    assert ok44.detail == "Verification evidence freshness verified at recorded evaluation instant"

    _assert_fail(evaluate_pd_ch2_045_closure_ownership("CLOSED", False, authority=None), "PD-CH2-045", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_045_closure_ownership("CLOSED", True, authority=AUTH), "PD-CH2-045", "agent_asserts_closure must be explicitly False")
    _assert_fail(evaluate_pd_ch2_045_closure_ownership("OPEN", False, authority=AUTH), "PD-CH2-045", "Agent asserts closure without authoritative kernel result")
    ok45 = evaluate_pd_ch2_045_closure_ownership("closed", False, task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}}, aggregation_destinations=("P9", "P10"), authority=AUTH)
    assert ok45.state == GateState.SATISFIED
    assert ok45.detail == "Closure verified under kernel ownership with F5 schema and P9/P10 feeds"

    _assert_fail(evaluate_pd_ch2_050_deterministic_rerun(["PASS"], authority=None), "PD-CH2-050", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch2_050_deterministic_rerun([], authority=AUTH), "PD-CH2-050", "Empty sequence not allowed for key 'rerun_results'", failures=[])
    _assert_fail(evaluate_pd_ch2_050_deterministic_rerun(["PASS", "FAIL"], authority=AUTH), "PD-CH2-050", "Nondeterministic rerun results across identical inputs: ['PASS', 'FAIL']")
    _assert_fail(evaluate_pd_ch2_050_deterministic_rerun(["FAIL", "FAIL"], authority=AUTH), "PD-CH2-050", "Test reruns did not pass: ['FAIL', 'FAIL']")
    ok50 = evaluate_pd_ch2_050_deterministic_rerun(["SATISFIED", "SATISFIED"], authority=AUTH)
    assert ok50.state == GateState.SATISFIED
    assert ok50.detail == "Test execution determinism confirmed across all reruns"

    _assert_fail(
        evaluate_p7_gate({}, authority=None),
        "PD-CH2-041",
        "Caller lacks qualified evaluator authority",
        failures=[
            "MISSING[PD-CH2-041]", "MISSING[PD-CH2-042]", "MISSING[PD-CH2-043]",
            "MISSING[PD-CH2-044]", "MISSING[PD-CH2-045]", "MISSING[PD-CH2-050]",
        ],
    )
    for bad in ("bad", {}):
        _assert_fail(evaluate_p7_gate(bad, authority=AUTH), "PD-CH2-041", "Manifest is empty or missing required fields")  # type: ignore[arg-type]
    missing_k = _valid_p7_manifest()
    missing_k.pop("rerun_results")
    _assert_fail(evaluate_p7_gate(missing_k, authority=AUTH), "PD-CH2-041", "Missing required manifest keys: {'rerun_results'}")

    with use_test_only_qualified_registry():
        for key, val, mid in (
            ("current_step_bound", False, "PD-CH2-041"),
            ("adapter_name", "unknown-ad", "PD-CH2-042"),
            ("independence_level", 1, "PD-CH2-043"),
            ("recorded_evaluation_instant", -1, "PD-CH2-044"),
            ("kernel_closure_result", "OPEN", "PD-CH2-045"),
            ("rerun_results", ["PASS", "FAIL"], "PD-CH2-050"),
        ):
            m = _valid_p7_manifest()
            m[key] = val
            r = evaluate_p7_gate(m, authority=AUTH)
            assert r.state == GateState.MISSING
            assert r.must_id == mid
        ok_all = evaluate_p7_gate(_valid_p7_manifest(), authority=AUTH)
    assert ok_all.state == GateState.SATISFIED
    assert ok_all.detail == "All P7 verification evidence and rerun invariants satisfied"


# =============================================================================
# lifecycle_p11
# =============================================================================


def test_p11_all_functions_and_composite_gate() -> None:
    _assert_fail(evaluate_pd_ch2_054_signal({}, caller_authority=None), "PD-CH2-054", "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR", failures=["MISSING[PD-CH2-054]"])
    _assert_fail(evaluate_pd_ch2_054_signal({"source_event_ref": 123}, caller_authority=AUTH), "PD-CH2-054", "Invalid type for key 'source_event_ref': expected str, got int", failures=["MISSING[PD-CH2-054]"])
    _assert_fail(evaluate_pd_ch2_054_signal({"source_event_ref": "absent"}, caller_authority=AUTH), "PD-CH2-054", "P11 signal lacks canonical source_event_ref or digest binding", failures=["MISSING[PD-CH2-054]"])
    _assert_fail(evaluate_pd_ch2_054_signal({"source_event_ref": "ev-1", "digest_binding": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "proposed_action": "please_MUTATE"}, caller_authority=AUTH), "PD-CH2-054", "P11 signal may only propose P0 re-entry, never autonomous canonical mutation or phase skip", failures=["MISSING[PD-CH2-054]"])
    assert evaluate_pd_ch2_054_signal({"source_event_ref": "ev-1", "digest_binding": "sha256:" + "a" * 64, "proposed_action": "propose_p0_reentry"}, caller_authority=AUTH).state == GateState.SATISFIED

    full_dict = {p: "APPLICABLE" for p in STANDARD_LIFECYCLE_PHASES}
    full_list = ["APPLICABLE"] * 12
    _assert_fail(evaluate_pd_ch2_058_applicability({}, caller_authority=None), "PD-CH2-058", "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR", failures=["MISSING[PD-CH2-058]"])
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": "BOGUS"}, caller_authority=AUTH), "PD-CH2-058", f"work_type must be a registered work type in {sorted(REGISTERED_WORK_TYPES)}, got 'BOGUS'", failures=["MISSING[PD-CH2-058]"])
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": WT}, caller_authority=AUTH), "PD-CH2-058", "applicability_records must cover all P0..P11 phases without implicit defaults", failures=["MISSING[PD-CH2-058]"])
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records": ["APPLICABLE"] * 11}, caller_authority=AUTH), "PD-CH2-058", "applicability_records has 11 phases, exactly 12 required (P0..P11)", failures=["MISSING[PD-CH2-058]"])
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records": {"P0": "APPLICABLE"}}, caller_authority=AUTH), "PD-CH2-058", f"applicability_records missing phases: {list(STANDARD_LIFECYCLE_PHASES[1:])}", failures=["MISSING[PD-CH2-058]"])
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records": full_list, "skip_reason": "   "}, caller_authority=AUTH), "PD-CH2-058", "skip_reason cannot be empty for a skipped phase", failures=["MISSING[PD-CH2-058]"])
    assert evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records": full_list, "skip_reason": "valid reason", "evaluator_record_ref": "ev-r"}, caller_authority=AUTH).state == GateState.SATISFIED
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records[P0..P11]": full_dict, "evaluator_record_ref": 99}, caller_authority=AUTH), "PD-CH2-058", "Invalid type for key 'evaluator_record_ref': expected str, got int", failures=["MISSING[PD-CH2-058]"])
    _assert_fail(evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records[P0..P11]": full_dict}, caller_authority=AUTH), "PD-CH2-058", "evaluator_record_ref is absent; agent cannot mark phases NOT_APPLICABLE without evaluator outcome", failures=["MISSING[PD-CH2-058]"])
    assert evaluate_pd_ch2_058_applicability({"work_type": WT, "applicability_records[P0..P11]": full_dict, "evaluator_record_ref": "ev-r"}, caller_authority=AUTH).state == GateState.SATISFIED

    _assert_fail(evaluate_pd_ch2_060_flow_order({}, caller_authority=None), "PD-CH2-060", "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR", failures=["MISSING[PD-CH2-060]"])
    _assert_fail(evaluate_pd_ch2_060_flow_order({"phase_order": "P0P1"}, caller_authority=AUTH), "PD-CH2-060", "phase_order is absent or invalid", failures=["MISSING[PD-CH2-060]"])
    _assert_fail(evaluate_pd_ch2_060_flow_order({"phase_order": ["P2", "P1"]}, caller_authority=AUTH), "PD-CH2-060", "phase_order violates canonical P0..P11 lifecycle ordering: ['P2', 'P1']", failures=["MISSING[PD-CH2-060]"])
    assert evaluate_pd_ch2_060_flow_order({"phase_order": ["P0", "UNKNOWN_P", "P1"], "defect_origin_phase": "P1", "replay_start_phase": "P1"}, caller_authority=AUTH).state == GateState.SATISFIED
    _assert_fail(evaluate_pd_ch2_060_flow_order({"phase_order": ["P0", "P1"], "defect_origin_phase": ""}, caller_authority=AUTH), "PD-CH2-060", "defect_origin_phase must be provided", failures=["MISSING[PD-CH2-060]"])
    _assert_fail(evaluate_pd_ch2_060_flow_order({"phase_order": ["P0", "P1"], "defect_origin_phase": "P1", "replay_start_phase": ""}, caller_authority=AUTH), "PD-CH2-060", "replay_start_phase must be provided", failures=["MISSING[PD-CH2-060]"])
    _assert_fail(evaluate_pd_ch2_060_flow_order({"phase_order": ["P0", "P1"], "defect_origin_phase": "P1", "replay_start_phase": "P2"}, caller_authority=AUTH), "PD-CH2-060", "Defect origin P1 routes to mismatched replay start P2", failures=["MISSING[PD-CH2-060]"])
    assert evaluate_pd_ch2_060_flow_order({"phase_order": ["P0", "P1"], "defect_origin_phase": "P1", "replay_start_phase": "P1"}, caller_authority=AUTH).state == GateState.SATISFIED

    _assert_fail(evaluate_pd_ch2_061_delivery_flow({}, caller_authority=None), "PD-CH2-061", "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR", failures=["MISSING[PD-CH2-061]"])
    _assert_fail(evaluate_pd_ch2_061_delivery_flow({"rollback_condition_digest": " "}, caller_authority=AUTH), "PD-CH2-061", "rollback_condition_digest must be a non-empty string for operations/delivery flow", failures=["MISSING[PD-CH2-061]"])
    _assert_fail(evaluate_pd_ch2_061_delivery_flow({"rollback_condition_digest": "r", "entry_predicate_digest": "e", "entry_predicate_stale": True}, caller_authority=AUTH), "PD-CH2-061", "entry_predicate_digest is absent, invalid type, or stale", failures=["MISSING[PD-CH2-061]"])
    _assert_fail(evaluate_pd_ch2_061_delivery_flow({"rollback_condition_digest": "r", "entry_predicate_digest": "e", "gate_output_digests": "bad"}, caller_authority=AUTH), "PD-CH2-061", "gate_output_digests must be a non-empty sequence; stop condition cannot be satisfied without gate outputs", failures=["MISSING[PD-CH2-061]"])
    assert evaluate_pd_ch2_061_delivery_flow({"rollback_condition_digest": "r", "entry_predicate_digest": "e", "gate_output_digests": ["g1"]}, caller_authority=AUTH).state == GateState.SATISFIED

    _assert_fail(evaluate_pd_ch2_062_project_class({}, caller_authority=None), "PD-CH2-062", "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR", failures=["MISSING[PD-CH2-062]"])
    _assert_fail(evaluate_pd_ch2_062_project_class({"fit_evidence_digest": ""}, caller_authority=AUTH), "PD-CH2-062", "fit_evidence_digest is absent or invalid type; qualification cannot be inferred from language or size alone", failures=["MISSING[PD-CH2-062]"])
    _assert_fail(evaluate_pd_ch2_062_project_class({"fit_evidence_digest": "100_files"}, caller_authority=AUTH), "PD-CH2-062", "Repository size cannot be used as fit evidence", failures=["MISSING[PD-CH2-062]"])
    _assert_fail(evaluate_pd_ch2_062_project_class({"fit_evidence_digest": "fit:ok", "qualification_record_digest": "agent_self"}, caller_authority=AUTH), "PD-CH2-062", "qualification_record_digest is absent, invalid type, or forged; agent cannot self-qualify", failures=["MISSING[PD-CH2-062]"])
    _assert_fail(evaluate_pd_ch2_062_project_class({"fit_evidence_digest": "fit:ok", "qualification_record_digest": "forged"}, caller_authority=AUTH), "PD-CH2-062", "qualification_record_digest is absent, invalid type, or forged; agent cannot self-qualify", failures=["MISSING[PD-CH2-062]"])
    assert evaluate_pd_ch2_062_project_class({"fit_evidence_digest": "fit:ok", "qualification_record_digest": "qual:ok"}, caller_authority=AUTH).state == GateState.SATISFIED

    _assert_fail(evaluate_pd_ch2_063_question_budget({}, caller_authority=None), "PD-CH2-063", "Unauthorized evaluation: caller_authority must be QUALIFIED_EVALUATOR", failures=["MISSING[PD-CH2-063]"])
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": -1}, caller_authority=AUTH), "PD-CH2-063", "questions_asked must be a non-negative integer", failures=["MISSING[PD-CH2-063]"])
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": 0, "question_budget": -1}, caller_authority=AUTH), "PD-CH2-063", "question_budget must be a non-negative integer", failures=["MISSING[PD-CH2-063]"])
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": 0, "question_budget": 1}, caller_authority=AUTH), "PD-CH2-063", "treated_as_complete boolean attestation is required and cannot be omitted", failures=["MISSING[PD-CH2-063]"])
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": 0, "question_budget": 1, "treated_as_complete": "y"}, caller_authority=AUTH), "PD-CH2-063", "Invalid type for boolean key 'treated_as_complete': expected bool, got str", failures=["MISSING[PD-CH2-063]"])
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": 2, "question_budget": 1, "open_blockers_digest": "b1", "treated_as_complete": True}, caller_authority=AUTH), "PD-CH2-063", "questions_asked (2) exceeds budget (1) while open blockers remain; unresolved blockers must remain open", failures=["MISSING[PD-CH2-063]"])
    assert evaluate_pd_ch2_063_question_budget({"questions_asked": 2, "question_budget": 1, "open_blockers_digest": "b1", "treated_as_complete": False}, caller_authority=AUTH).state == GateState.SATISFIED
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": 1, "question_budget": 1, "open_blockers_digest": "b1", "treated_as_complete": True}, caller_authority=AUTH), "PD-CH2-063", "Cannot mark completion as treated_as_complete=True while unresolved open_blockers remain", failures=["MISSING[PD-CH2-063]"])
    _assert_fail(evaluate_pd_ch2_063_question_budget({"questions_asked": 0, "question_budget": 1, "open_blockers_digest": "cleared_by_agent", "treated_as_complete": False}, caller_authority=AUTH), "PD-CH2-063", "open_blockers_digest cannot be cleared autonomously by agent write upon budget exhaustion", failures=["MISSING[PD-CH2-063]"])
    assert evaluate_pd_ch2_063_question_budget({"questions_asked": 0, "question_budget": 0, "open_blockers_digest": "", "treated_as_complete": False}, caller_authority=AUTH).state == GateState.SATISFIED

    _assert_fail(evaluate_p11_gate({}, authority=None), "PD-CH2-054", "Caller lacks qualified evaluator authority")
    for bad in ("bad", {}):
        _assert_fail(evaluate_p11_gate(bad, authority=AUTH), "PD-CH2-054", "Payload is empty or missing required fields")  # type: ignore[arg-type]
    _assert_fail(evaluate_p11_gate({"must_id": "UNKNOWN"}, authority=AUTH), "PD-CH2-054", "Unrecognized P11 MUST ID or payload", failures=["MISSING[PD-CH2-054]"])
    assert evaluate_p11_gate({"must_id": "PD-CH2-054", "source_event_ref": "ev-1", "digest_binding": "sha256:" + "a" * 64, "proposed_action": "propose_p0_reentry"}, caller_authority=AUTH).state == GateState.SATISFIED
    assert evaluate_p11_gate({"must_id": "PD-CH2-058", "work_type": WT, "applicability_records": full_list, "evaluator_record_ref": "ev-r"}, authority=AUTH).state == GateState.SATISFIED
    assert evaluate_p11_gate({"must_id": "PD-CH2-060", "phase_order": ["P0"], "defect_origin_phase": "P0", "replay_start_phase": "P0"}, authority=AUTH).state == GateState.SATISFIED
    assert evaluate_p11_gate({"must_id": "PD-CH2-061", "rollback_condition_digest": "r", "entry_predicate_digest": "e", "gate_output_digests": ["g"]}, authority=AUTH).state == GateState.SATISFIED
    assert evaluate_p11_gate({"must_id": "PD-CH2-062", "fit_evidence_digest": "fit:ok", "qualification_record_digest": "qual:ok"}, authority=AUTH).state == GateState.SATISFIED
    assert evaluate_p11_gate({"must_id": "PD-CH2-063", "questions_asked": 0, "question_budget": 1, "treated_as_complete": False}, authority=AUTH).state == GateState.SATISFIED
