"""Targeted behavioural kills for remaining unexplained survivors in sclass.product.* (zero mocks)."""
from __future__ import annotations

import pathlib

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
from tests.helpers.qualification_helpers import test_only_registry_authority

_AUTH = QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64


def test_gate_evaluator_and_p11_remaining() -> None:
    # _classify_kernel_value with non-str non-enum returns None
    assert ge._classify_kernel_value(123) is None
    assert ge._classify_kernel_value("ALLOW") == "ALLOW"
    assert ge._classify_kernel_value("DENY") == "DENY"

    # evaluate_f5_gate with BLOCKED_ON_HUMAN vs UNKNOWN check status
    res_bh = ge.evaluate_f5_gate(
        phase="P5", canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "M1", "check_id": "c1", "status": "BLOCKED", "inputs_digest": _DIG}],
        policy_version="1.0", evaluator_version="1.0", evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.ALLOW, caller_authority=_AUTH,
    )
    assert res_bh.product_gate.state is GateState.BLOCKED_ON_HUMAN
    assert res_bh.combined == "BLOCKED_ON_HUMAN[PD-F5-005]"

    # MISSING check with empty must_id falls back to PD-F5-005? FailureEntry forbids empty; check combined prefix
    res_m = ge.evaluate_f5_gate(
        phase="P5", canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "PD-F5-005", "check_id": "c1", "status": "MISSING", "inputs_digest": _DIG}],
        policy_version="1.0", evaluator_version="1.0", evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.ALLOW, caller_authority=_AUTH,
    )
    assert res_m.combined == "MISSING[PD-F5-005]"

    # p11 M0037
    out_54 = lp11.evaluate_pd_ch2_054_signal({"proposed_action": "nope"}, caller_authority=_AUTH)
    assert out_54.failures == ["MISSING[PD-CH2-054]"]


def test_lifecycle_p1_to_p7_exact_validation_kills() -> None:
    # lifecycle_p1_p4
    assert lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=1, total_units=0, authority=_AUTH).state is GateState.MISSING
    o29 = lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=1, total_units=999, authority=_AUTH)
    assert "exceeds 8-unit total cap" in o29.detail and "999" in o29.detail
    o31n = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"nodeX": 42}, authority=_AUTH)  # type: ignore[dict-item]
    assert "Neighbors for nodeX must be a sequence/set, not int" == o31n.detail
    o31e = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"nodeX": [""]}, authority=_AUTH)
    assert o31e.detail == "Neighbors for nodeX must be non-empty strings"
    # Cycle vs diamond (visited 0 -> 1 -> 2)
    assert lp14.evaluate_pd_ch2_031_work_graph_acyclic({"a": ["b"], "b": ["c"], "c": ["a"]}, authority=_AUTH).state is GateState.MISSING
    assert lp14.evaluate_pd_ch2_031_work_graph_acyclic({"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": []}, authority=_AUTH).state is GateState.SATISFIED

    # lifecycle_p3a
    assert lp3a.evaluate_pd_ch2_014_domain_invariants([{"name": "U", "invariants": [("k", "")]}], authority=_AUTH).state is GateState.MISSING
    o13 = lp3a.evaluate_pd_ch2_013_requirement_coverage([{"id": "R9", "semantic_coverage": 1, "explicit_applicability": True}], authority=_AUTH)
    assert o13.detail == "Requirement R9 semantic_coverage and explicit_applicability must be exact bool"
    o14 = lp3a.evaluate_pd_ch2_014_domain_invariants([{"name": "U", "invariants": ["a"]}], required_invariants=["INV_MISS"], authority=_AUTH)
    assert "INV_MISS" in o14.detail
    o16 = lp3a.evaluate_pd_ch2_016_dependency_relationships(["not-mapping"], [], authority=_AUTH)  # type: ignore[list-item]
    assert o16.state is GateState.MISSING and o16.must_id == "PD-CH2-016"
    o17 = lp3a.evaluate_pd_ch2_017_domain_model_substance({"entities": [{"name": "EntZ", "invariants": "str"}]}, authority=_AUTH)
    assert "Domain entity EntZ substance fields" in o17.detail
    o17c = lp3a.evaluate_pd_ch2_017_domain_model_substance({"entities": [{"name": "EntZ", "contracts": "str"}]}, authority=_AUTH)
    assert "Domain entity EntZ substance fields" in o17c.detail

    # lifecycle_p3b
    o20 = lp3b.evaluate_pd_ch2_020_decidable_invariants([{"name": "I1", "fragment": "", "supported": True, "claimed_pass": False}], authority=_AUTH)
    assert o20.detail == "Invariant I1 must specify exact str fragment and exact bool supported/claimed_pass"
    o20u = lp3b.evaluate_pd_ch2_020_decidable_invariants([{"name": "I2", "fragment": "linear", "supported": False, "claimed_pass": False}], authority=_AUTH)
    assert o20u.detail == "Unsupported/undecidable invariant I2 routes to human judgment (J) and cannot PASS"
    o3b_25 = lp3b.evaluate_p3b_gate({
        "invariants": [{"name": "I1", "fragment": "FIRST_ORDER_MONADIC", "supported": True, "claimed_pass": False}],
        "constraints": [{"id": "C1", "relationship": "owns", "cardinality": "1:N"}],
        "change_surface_boundaries": ["A"],
        "dependency_edges": [("A", "B")],
        "data_flows": [{"id": "DF1", "source": "A", "destination": "B", "contract": "C", "transformation": "id"}],
        "interfaces": [{"name": "IF1", "signature_type": "T", "domain_contract_type": "T", "requirement_predicate_type": "T"}],
        "has_unknown_contradiction": True,
    }, authority=_AUTH)
    assert o3b_25.state is GateState.MISSING and o3b_25.must_id == "PD-CH2-025"

    # lifecycle_p3c_p8_p10
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure([""], ["t1"], [], authority=_AUTH).state is GateState.MISSING
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], [""], [], authority=_AUTH).state is GateState.MISSING
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], ["t1"], [""], authority=_AUTH).state is GateState.MISSING

    # lifecycle_p5
    assert lp5.evaluate_pd_ch2_046_test_input_set_binding("d1", {"k": ""}, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("", "r"), agent_assertion_used=False, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, "bad", agent_assertion_used=False, authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]
    assert lp5.evaluate_pd_ch2_047_red_classification_source("bad", ("t", "r"), agent_assertion_used=False, authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]

    # lifecycle_p6
    assert lp6.evaluate_pd_ch2_039_implementation_claims(["f"], "not-a-set", authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]

    # lifecycle_p7
    o43 = lp7.evaluate_pd_ch2_043_independence_floor(2, 1, depth="D3", authority=_AUTH)
    assert "weakens B7-R7 floor" in o43.detail and "D3" in o43.detail
    assert lp7.evaluate_pd_ch2_045_closure_ownership("KERNEL", task_gate_output=None, aggregation_destinations=("P9", "P10"), authority=_AUTH).must_id == "PD-CH2-045"
    assert lp7.evaluate_pd_ch2_045_closure_ownership("KERNEL", task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}}, aggregation_destinations=("P9",), authority=_AUTH).must_id == "PD-CH2-045"


def test_b2_b3_and_registry_adapters_exact_kills() -> None:
    # b2_f4_f8
    d_in = b2.DeterminismInputs(
        phase="P5", canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG}, policy_version="1.0", evaluator_version="1.0",
        evaluation_instant="2026-01-01T00:00:00Z",
    )
    o_f5_1 = b2.produce_pd_f5_001(d_in, authority=_REG_AUTH)
    assert o_f5_1.state is GateState.SATISFIED and b2.produce_pd_f5_001(d_in, authority=None).must_id == "PD-F5-001"
    cl_bad = b2.ClaimLedgerInputs(
        claim={"claim_id": "c1"}, evidence_resolver=None, repo_index=None,
        dependency_resolver=None, obligation_resolver=None, full_claim_record={"x": 1},
    )
    assert b2.produce_pd_f7_001(cl_bad, authority=_REG_AUTH).failures == ("INVALID_CLAIM_RECORD_SCHEMA",)
    sp_bad = b2.StepPackCompilationInputs(phase="P5", task_ref="t", canonical_state_binding=_DIG, pinned_skills=(), context_budget_bytes=0)
    assert b2.produce_pd_f8_001(sp_bad, authority=_REG_AUTH).state is GateState.MISSING

    # b3_qualification: exact behavioural assertions distinguishing None vs populated / boundary values
    d_none = b3.AdapterQualificationDisclosureInput(adapter_identity="a1", marked_supported=True, qualified_store_dir=None)
    o_311 = b3.produce_pd_ch3_011(d_none, authority=_REG_AUTH)
    assert o_311.state is GateState.MISSING

    from sclass.product.adapter_qualification_contract import (
        ADDITIONAL_PRODUCT_TESTS,
        FROZEN_ADAPTER_TESTS,
        FROZEN_EVIDENCE_BINDING_FIELDS,
    )
    valid_adapter = {
        "adapter_id": "a1", "adapter_version": "1.0", "adapter_digest": _DIG,
        "qualification_record_ref": "qual-ref-1",
        "evidence_binding_fields": sorted(FROZEN_EVIDENCE_BINDING_FIELDS),
        "schemas": {"input_schema": "in.json", "output_schema": "out.json"},
    }
    o_f10_2_bad = b3.produce_pd_f10_002(b3.UsableAdapterBindingInput(adapter_entry=valid_adapter, conformance_report={"verdict": "UNQUALIFIED"}), authority=_REG_AUTH)
    o_f10_2_none = b3.produce_pd_f10_002(b3.UsableAdapterBindingInput(adapter_entry=valid_adapter, conformance_report=None), authority=_REG_AUTH)
    assert "conformance_report" in o_f10_2_bad.detail and "conformance_report" not in o_f10_2_none.detail

    o_f10_3_false = b3.produce_pd_f10_003(b3.AdapterRegistrationAuthorityInput(actor="u", operation="op", approval_set={}, approval_context={}, canonical_write_authorized=False), authority=_REG_AUTH)
    o_f10_3_none = b3.produce_pd_f10_003(b3.AdapterRegistrationAuthorityInput(actor="u", operation="op", approval_set={}, approval_context={}, canonical_write_authorized=None), authority=_REG_AUTH)
    assert "Unauthorized write rejected" in o_f10_3_false.detail
    assert "Unauthorized write rejected" not in o_f10_3_none.detail

    o_f10_3_dig = b3.produce_pd_f10_003(b3.AdapterRegistrationAuthorityInput(actor="u", operation="op", approval_set={}, approval_context={}, evidence_adapter_payload={"k": 1}, current_adapter_payload={"k": 2}), authority=_REG_AUTH)
    assert "Adapter digest changed" in o_f10_3_dig.detail
    o_f10_3_same = b3.produce_pd_f10_003(b3.AdapterRegistrationAuthorityInput(actor="u", operation="op", approval_set={}, approval_context={}, evidence_adapter_payload={"k": 1}, current_adapter_payload={"k": 1}), authority=_REG_AUTH)
    assert "Adapter digest changed" not in o_f10_3_same.detail

    ok_lims = {"cpu_s": 10, "memory_bytes": 1024, "tokens": 100, "hard_stop_s": 5.0, "latency_soft_s": 2.0, "max_executions": 1}
    ok_exec = dict(authorized_request={"id": "r1"}, execution_lease={"id": "l1"}, budget_reservation={"id": "b1"}, fence={"id": "f1"})
    o_f10_4_eq = b3.produce_pd_f10_004(b3.ExecutionGateEnforcementInput(**ok_exec, resource_limits=ok_lims, elapsed_seconds=5.0, resource_usage={"cpu_s": 1, "memory_bytes": 10, "tokens": 1}), authority=_REG_AUTH)
    o_f10_4_gt = b3.produce_pd_f10_004(b3.ExecutionGateEnforcementInput(**ok_exec, resource_limits=ok_lims, elapsed_seconds=5.1, resource_usage={"cpu_s": 1, "memory_bytes": 10, "tokens": 1}), authority=_REG_AUTH)
    o_f10_4_over = b3.produce_pd_f10_004(b3.ExecutionGateEnforcementInput(**ok_exec, resource_limits=ok_lims, elapsed_seconds=1.0, resource_usage={"cpu_s": 999, "memory_bytes": 10, "tokens": 1}), authority=_REG_AUTH)
    o_f10_4_none = b3.produce_pd_f10_004(b3.ExecutionGateEnforcementInput(**ok_exec, resource_limits=ok_lims, elapsed_seconds=1.0, resource_usage=None), authority=_REG_AUTH)
    assert o_f10_4_eq.state is GateState.SATISFIED
    assert o_f10_4_gt.state is GateState.MISSING and "timed out" in o_f10_4_gt.detail
    assert o_f10_4_over.state is GateState.MISSING and "exceeded declared" in o_f10_4_over.detail
    assert o_f10_4_none.state is GateState.SATISFIED

    req_tests = {k: {"result": "PASS"} for k in FROZEN_ADAPTER_TESTS}
    add_tests = {k: {"result": "PASS"} for k in ADDITIONAL_PRODUCT_TESTS}
    o_f10_5_bad = b3.produce_pd_f10_005(b3.QualificationMatrixRunInput(frozen_required_tests=req_tests, additional_product_tests=add_tests, conformance_report={"verdict": "UNQUALIFIED"}), authority=_REG_AUTH)
    o_f10_5_none = b3.produce_pd_f10_005(b3.QualificationMatrixRunInput(frozen_required_tests=req_tests, additional_product_tests=add_tests, conformance_report=None), authority=_REG_AUTH)
    assert "Conformance runner report verdict is not QUALIFIED" in o_f10_5_bad.detail
    assert "Conformance runner report verdict is not QUALIFIED" not in o_f10_5_none.detail

    # registry_adapters: F2/F3 discriminators, PD-F5-004 empty digests, PD-F5-005 missing kernel decision, PD-CH2-053
    for mid, req_k in ra._F2_DISCRIMINATORS.items():
        if isinstance(req_k, tuple):
            req_k = req_k[0]
        o = ra._eval_f2_must(mid, {"dummy": 1}, _AUTH)
        assert o.state is GateState.MISSING and mid in o.detail and req_k in o.detail
    for mid, req_k in ra._F3_DISCRIMINATORS.items():
        if isinstance(req_k, tuple):
            req_k = req_k[0]
        o = ra._eval_f3_claim_must(mid, {"dummy": 1}, _AUTH)
        assert o.state is GateState.MISSING and mid in o.detail and req_k in o.detail
    o_f5_4 = ra.evaluate_pd_f5_004(
        {
            "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
            "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
            "evaluation_instant": "2026-01-01T00:00:00Z", "relevant_input_digests": [],
            "checks": [{"must_id": "M1", "check_id": "c1", "state": "SATISFIED", "inputs_digest": _DIG}],
        },
        authority=_AUTH,
    )
    assert o_f5_4.state is GateState.MISSING and o_f5_4.must_id == "PD-F5-004"
    o_f5_5 = ra.evaluate_pd_f5_005(
        {
            "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
            "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
            "evaluation_instant": "2026-01-01T00:00:00Z", "skill_added_checks": [],
        },
        authority=_AUTH,
    )
    assert o_f5_5.state is GateState.MISSING and o_f5_5.explain["combined"] == "MISSING[PD-F5-005]"
    o_53 = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": "s1", "release_target_snapshot": "  "},
        authority=_AUTH,
    )
    assert o_53.state is GateState.MISSING and o_53.explain == {"combined": "DENIED", "action_result": "BLOCKED"}
    o_53_2 = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": "s1"},
        authority=_AUTH,
    )
    assert o_53_2.state is GateState.MISSING

    # M0979, M0983, M0987: _valid_td30_digest in PD-F5-004
    for bad_rel in ([123], [""], ["0"], ["sha256:" + "0" * 64]):
        o_bad_rel = ra.evaluate_pd_f5_004(
            {
                "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
                "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
                "evaluation_instant": "2026-01-01T00:00:00Z", "relevant_input_digests": bad_rel,
                "checks": [{"must_id": "M1", "check_id": "c1", "state": "SATISFIED", "inputs_digest": _DIG}],
            },
            authority=_AUTH,
        )
        assert o_bad_rel.state is GateState.MISSING and o_bad_rel.must_id == "PD-F5-004", f"failed on {bad_rel!r}"

    # M1271, M1273: dependency_resolver and obligation_resolver must actually be forwarded
    from types import SimpleNamespace
    claim_pkg = {
        "claim_id": "c-pkg", "type": "reference", "reference_kind": "package",
        "subject": "pkg-a", "digest": _DIG, "source_ref": "s1",
    }
    o_dep_with = ra.evaluate_pd_f7_001(
        {"claim": claim_pkg, "claim_structure_checked": True, "dependency_resolver": SimpleNamespace(get_canonical_digest=lambda _s: _DIG)},
        authority=_AUTH,
    )
    o_dep_none = ra.evaluate_pd_f7_001(
        {"claim": claim_pkg, "claim_structure_checked": True, "dependency_resolver": None},
        authority=_AUTH,
    )
    assert "CanonicalDependencyResolver" in o_dep_none.detail and "CanonicalDependencyResolver" not in o_dep_with.detail

    claim_comp = {
        "claim_id": "c-comp", "type": "completion", "subject": "obl-1",
        "obligation_ref": "obl-1", "evidence_refs": ["ev-1"], "source_ref": "s1",
    }
    o_obl_with = ra.evaluate_pd_f7_001(
        {"claim": claim_comp, "claim_structure_checked": True, "obligation_resolver": SimpleNamespace(is_obligation_closed=lambda _r: True)},
        authority=_AUTH,
    )
    o_obl_none = ra.evaluate_pd_f7_001(
        {"claim": claim_comp, "claim_structure_checked": True, "obligation_resolver": None},
        authority=_AUTH,
    )
    assert "ObligationClosureResolver" in o_obl_none.detail and "ObligationClosureResolver" not in o_obl_with.detail

    # M1664: non-str expected_target_snapshot in PD-CH2-053
    o_53_nonstr = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": 123, "release_target_snapshot": "s1"},
        authority=_AUTH,
    )
    assert o_53_nonstr.state is GateState.MISSING and "Release binding mismatch" in o_53_nonstr.detail
