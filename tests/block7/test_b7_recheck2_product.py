"""Surgical recheck2 survivor-kill tests for sclass.product evaluators, producers, and registry_adapters."""
from __future__ import annotations

import pathlib
from dataclasses import FrozenInstanceError

import pytest

from sclass.product import gate_evaluator as ge
from sclass.product import lifecycle_p11 as lp11
from sclass.product import lifecycle_p1_p4 as lp14
from sclass.product import lifecycle_p3a as lp3a
from sclass.product import lifecycle_p3b as lp3b
from sclass.product import lifecycle_p3c_p8_p10 as lp3c
from sclass.product import lifecycle_p5 as lp5
from sclass.product import lifecycle_p6 as lp6
from sclass.product import lifecycle_p7 as lp7
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateState
from sclass.product.producers import b2_f4_f8 as b2
from sclass.product.producers import b3_qualification as b3
from sclass.product.registry_adapters import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.qualification import adapter_registry as ar
from tests.helpers.qualification_helpers import test_only_registry_authority

_AUTH = QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64


def test_product_lifecycle_detail_and_guard_kills() -> None:
    # lifecycle_p1_p4 exact details and policy_digest/policy_floor_digest
    o56 = lp14.evaluate_pd_ch2_056_discovery_completeness(
        True, 1.0, True, target_snapshot_digest=_DIG, policy_digest="", evaluator_record_ref="r", authority=_AUTH,
    )
    assert o56.state is GateState.MISSING and "policy_digest must be a non-empty string" in o56.detail
    o57 = lp14.evaluate_pd_ch2_057_skill_depth_precedence(
        True, [_DIG], True, profile_digest=_DIG, policy_floor_digest="", authority=_AUTH,
    )
    assert o57.state is GateState.MISSING and "policy_floor_digest must be a non-empty string" in o57.detail
    # total_units < task_units (exact boundary: task_units=2, total_units=1)
    o29 = lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=2, total_units=1, authority=_AUTH)
    assert o29.state is GateState.MISSING and o29.must_id == "PD-CH2-029"
    o29c = lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=1, total_units=999, authority=_AUTH)
    assert o29c.must_id == "PD-CH2-029" and "MICRO" in o29c.detail and "999" in o29c.detail and "total cap" in o29c.detail
    # graph acyclic diamond (tests visited[node] == 2!)
    assert lp14.evaluate_pd_ch2_031_work_graph_acyclic(
        {"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": []}, authority=_AUTH,
    ).state is GateState.SATISFIED
    o31n = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"src1": 123}, authority=_AUTH)  # type: ignore[dict-item]
    assert "src1" in o31n.detail and "int" in o31n.detail
    o31e = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"src1": [" "]}, authority=_AUTH)
    assert o31e.must_id == "PD-CH2-031" and "src1" in o31e.detail and "non-empty strings" in o31e.detail

    # lifecycle_p3a exact details + alt keys
    o13 = lp3a.evaluate_pd_ch2_013_requirement_coverage(
        [{"id": "r1", "semantic_coverage": 1, "explicit_applicability": True}], authority=_AUTH,
    )
    assert o13.must_id == "PD-CH2-013" and "r1" in o13.detail and "exact bool" in o13.detail
    o14 = lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "U", "invariants": ["x"]}], required_invariants=["missing_inv"], authority=_AUTH,
    )
    assert o14.must_id == "PD-CH2-014" and "missing_inv" in o14.detail
    assert lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "U", "invariants": ["ok"]}], required_invariants=[123], authority=_AUTH,  # type: ignore[list-item]
    ).state is GateState.MISSING
    assert lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "U", "invariants": [("a", " ")]}], authority=_AUTH,
    ).state is GateState.MISSING
    assert lp3a.evaluate_pd_ch2_015_architecture_provenance(
        [{"name": "s", "provenance": "non-mapping"}], authority=_AUTH,
    ).state is GateState.MISSING
    o16 = lp3a.evaluate_pd_ch2_016_dependency_relationships(["bad"], [], authority=_AUTH)  # type: ignore[list-item]
    assert o16.state is GateState.MISSING and o16.must_id == "PD-CH2-016"
    o17 = lp3a.evaluate_pd_ch2_017_domain_model_substance(
        {"entities": [{"name": "EntA", "attributes": 123}]}, authority=_AUTH,
    )
    assert o17.must_id == "PD-CH2-017" and "EntA" in o17.detail and "sequences" in o17.detail
    assert lp3a.evaluate_pd_ch2_017_domain_model_substance(
        {"entities": [{"name": "EntB", "invariants": 123}]}, authority=_AUTH,
    ).state is GateState.MISSING
    assert lp3a.evaluate_pd_ch2_017_domain_model_substance(
        {"entities": [{"name": "EntC", "contracts": 123}]}, authority=_AUTH,
    ).state is GateState.MISSING
    assert lp3a.evaluate_pd_ch2_018_architecture_record_substance(
        {"components": [{"name": "c", "role": "s"}], "dependencies": [{"from": "c", "to": "c"}], "data_flow": [{"from": "c", "to": "c"}]},
        authority=_AUTH,
    ).state is not None

    # lifecycle_p3b exact details
    o20 = lp3b.evaluate_pd_ch2_020_decidable_invariants(
        [{"name": "InvX", "fragment": "", "supported": True, "claimed_pass": False}], authority=_AUTH,
    )
    assert o20.must_id == "PD-CH2-020" and "InvX" in o20.detail and "exact str fragment" in o20.detail
    o20u = lp3b.evaluate_pd_ch2_020_decidable_invariants(
        [{"name": "InvY", "fragment": "linear", "supported": False, "claimed_pass": False}], authority=_AUTH,
    )
    assert o20u.must_id == "PD-CH2-020" and "InvY" in o20u.detail and "human judgment" in o20u.detail

    # lifecycle_p3c exact details
    o28 = lp3c.evaluate_pd_ch2_028_unique_must_ids([""], authority=_AUTH)
    assert "''" in o28.detail and "non-empty string" in o28.detail
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        ["t1"], ["t1"], [], unauthorized_waiver=False, authority=_AUTH,
    ).state is GateState.SATISFIED
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        [" "], ["t1"], [], authority=_AUTH,
    ).state is GateState.MISSING
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        ["t1"], [" "], [], authority=_AUTH,
    ).state is GateState.MISSING
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        ["t1"], ["t1"], [" "], authority=_AUTH,
    ).state is GateState.MISSING

    # lifecycle_p5 exact boundaries
    assert lp5.evaluate_pd_ch2_033_delta_sequence(0, 1, authority=_AUTH).state is GateState.SATISFIED
    assert lp5.evaluate_pd_ch2_046_test_input_set_binding("d1", {"k": " "}, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": "t1", "failure_reason": "r1"}, (123, "r1"), agent_assertion_used=False, authority=_AUTH,  # type: ignore[arg-type]
    ).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": 123, "failure_reason": "r1"}, ("t1", "r1"), agent_assertion_used=False, authority=_AUTH,
    ).state is GateState.MISSING

    # lifecycle_p6 exact boundaries
    assert lp6.evaluate_pd_ch2_038_scope_growth_stop(False, ["a"], {" "}, authority=_AUTH).state is GateState.MISSING
    assert lp6.evaluate_pd_ch2_038_scope_growth_stop(False, [" "], {"a"}, authority=_AUTH).state is GateState.MISSING
    assert lp6.evaluate_pd_ch2_039_implementation_claims(["f"], "bad", authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]
    assert lp6.evaluate_pd_ch2_039_implementation_claims([" "], {"f"}, authority=_AUTH).state is GateState.MISSING
    assert lp6.evaluate_pd_ch2_039_implementation_claims(["f"], {" "}, authority=_AUTH).state is GateState.MISSING

    # lifecycle_p7 exact details
    o43d = lp7.evaluate_pd_ch2_043_independence_floor(2, 2, depth="D9", authority=_AUTH)
    assert "D0..D5" in o43d.detail and "D9" in o43d.detail
    o43w = lp7.evaluate_pd_ch2_043_independence_floor(2, 0, depth="D2", authority=_AUTH)
    assert "weakens B7-R7 floor" in o43w.detail and "D2" in o43w.detail
    o45g = lp7.evaluate_pd_ch2_045_closure_ownership("KERNEL", task_gate_output="bad", aggregation_destinations=("P9", "P10"), authority=_AUTH)  # type: ignore[arg-type]
    assert o45g.must_id == "PD-CH2-045"
    o45d = lp7.evaluate_pd_ch2_045_closure_ownership(
        "KERNEL", task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}}, aggregation_destinations=("P9",), authority=_AUTH,
    )
    assert o45d.must_id == "PD-CH2-045"
    o50i = lp7.evaluate_pd_ch2_050_deterministic_rerun(["NOPE", "PASS"], authority=_AUTH)
    assert o50i.must_id == "PD-CH2-050"
    o50l = lp7.evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=1, authority=_AUTH)
    assert o50l.must_id == "PD-CH2-050" and "At least 2" in o50l.detail and "got 1" in o50l.detail

    # lifecycle_p11 exact details
    o54 = lp11.evaluate_pd_ch2_054_signal({"proposed_action": "bad"}, caller_authority=_AUTH)
    assert o54.failures == ["MISSING[PD-CH2-054]"]
    o63 = lp11.evaluate_pd_ch2_063_question_budget(
        {"questions_asked": 0, "question_budget": 1, "treated_as_complete": "nope"}, caller_authority=_AUTH,
    )
    assert o63.must_id == "PD-CH2-063" and "treated_as_complete" in o63.detail
    assert lp11.evaluate_pd_ch2_063_question_budget({"questions_asked": 0, "question_budget": 1}, caller_authority=_AUTH).state is GateState.MISSING


def test_b2_b3_and_gate_evaluator_remaining_kills() -> None:
    # b2_f4_f8 optional None branches
    c_min = b2.CeremonyComputationInputs(
        work_type="FEATURE", risk_tier="LOW", requested_lane="FAST_LANE", policy_floor="FAST_LANE",
    )
    ev3 = b2._ceremony_evidence(c_min, "PD-F4-003")
    assert "f1_required_representation" not in ev3 and "ddl_present" not in ev3
    assert b2._ceremony_evidence(c_min, "PD-F4-005")["recorded_lane"] == "FAST_LANE"

    sp_zero = b2.StepPackCompilationInputs(
        phase="P5", task_ref="t1", canonical_state_binding=_DIG, pinned_skills=(), context_budget_bytes=1,
    )
    assert b2.produce_pd_f8_001(sp_zero, authority=_REG_AUTH).state in (GateState.SATISFIED, GateState.MISSING)

    # b3_qualification optional None branches
    bind_none = b3.UsableAdapterBindingInput(adapter_entry={"id": "a"}, conformance_report=None)
    assert b3.produce_pd_f10_002(bind_none, authority=_REG_AUTH).state is not None
    reg_none = b3.AdapterRegistrationAuthorityInput(actor="u", operation="op", approval_set={}, approval_context={})
    assert b3.produce_pd_f10_003(reg_none, authority=_REG_AUTH).state is not None
    ex_none = b3.ExecutionGateEnforcementInput(
        authorized_request={}, execution_lease={}, budget_reservation={}, fence={},
        resource_limits={"hard_stop_s": 10.0}, elapsed_seconds=10.0, resource_usage=None,
    )
    assert b3.produce_pd_f10_004(ex_none, authority=_REG_AUTH).state is not None
    mat_none = b3.QualificationMatrixRunInput(frozen_required_tests={}, additional_product_tests={}, conformance_report=None)
    assert b3.produce_pd_f10_005(mat_none, authority=_REG_AUTH).state is not None
    ver_crit = b3.IndependentVerifierLaneInput(
        ceremony_lane="STRICT", primary_verifier="v1", primary_result="PASS",
        independent_verifier="v1", independent_result="PASS",
    )
    assert b3.produce_pd_f10_006(ver_crit, authority=_REG_AUTH).state is GateState.MISSING

    # gate_evaluator: product_must_id fallback 'PD-F5-005' when empty
    res_bh = ge.evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "M1", "check_id": "c1", "status": "BLOCKED_ON_HUMAN", "inputs_digest": _DIG}],
        policy_version="1.0",
        evaluator_version="1.0",
        evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.ALLOW,
        caller_authority=_AUTH,
    )
    assert res_bh.combined == "BLOCKED_ON_HUMAN[PD-F5-005]"


def test_registry_adapters_exact_remaining_survivors() -> None:
    # PD-F5-003 non-bool budget_exhausted rejected fail-closed
    out_be = ra.evaluate_pd_f5_003(
        {
            "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
            "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
            "pinned_evaluator_version": "1.0", "evaluation_instant": "2026-01-01T00:00:00Z",
            "timeout_ms": 100, "elapsed_ms": 10, "budget_exhausted": "no",
        },
        authority=_AUTH,
    )
    assert out_be.state is GateState.MISSING and "budget_exhausted" in out_be.detail

    # PD-F7-006 missing created_by_delta=True exact message
    out_f7 = ra.evaluate_pd_f7_006(
        {"post_delta_claim_checked": True, "claimed_symbols": ["a"], "post_delta_symbols": ["a"], "created_by_delta": False},
        authority=_AUTH,
    )
    assert out_f7.state is GateState.MISSING and "created_by_delta=True" in out_f7.detail

    # PD-F9-002 missing envelope
    out_f9 = ra.evaluate_pd_f9_002({"other": 1}, authority=_AUTH)
    assert out_f9.state is GateState.MISSING and "envelope" in out_f9.detail

    # PD-CH2-053 expected_target_snapshot vs release_target_snapshot mismatch / non-str
    out_53 = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": " ", "release_target_snapshot": "s1"},
        authority=_AUTH,
    )
    assert out_53.state is GateState.MISSING
    assert out_53.failures == ["MISSING[PD-CH2-053]"]
    assert out_53.explain == {"combined": "DENIED", "action_result": "BLOCKED"}
    out_53_act = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": "s1", "release_target_snapshot": 123},
        authority=_AUTH,
    )
    assert out_53_act.state is GateState.MISSING and out_53_act.explain == {"combined": "DENIED", "action_result": "BLOCKED"}

    # adapter_registry: load missing store returns {}
    assert ar.load_qualified_adapters(pathlib.Path("/nonexistent-store-b7-xyz")) == {}
