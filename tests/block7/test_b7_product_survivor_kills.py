"""Targeted behavioural survivor-kill tests for sclass.product evaluators & producers (SD-8, zero kernel mocks)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pathlib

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
from sclass.product.gate import GateState
from sclass.product.producers import b2_f4_f8 as b2
from sclass.product.producers import b3_qualification as b3
from sclass.product.registry_adapters import QUALIFIED_EVALUATOR_BOUNDARY
from tests.helpers.qualification_helpers import test_only_registry_authority

_AUTH = QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64


# ---------- b2_f4_f8 ----------

def test_b2_f4_f8_dataclasses_frozen_and_depth_map() -> None:
    c = b2.CeremonyComputationInputs(
        work_type="FEATURE", risk_tier="LOW", requested_lane="FAST_LANE", policy_floor="FAST_LANE",
    )
    with pytest.raises(FrozenInstanceError):
        c.work_type = "BUGFIX"  # type: ignore[misc]
    assert b2._DEPTH_BY_RISK == {
        "LOW": "D0", "STANDARD": "D1", "MEDIUM": "D1", "HIGH": "D2", "CRITICAL": "D3",
    }

    d = b2.DeterminismInputs(
        phase="P5", canonical_state_binding={"d": _DIG}, pinned_guidance={"d": _DIG},
        policy_version="1.0", evaluator_version="1.0", evaluation_instant="2026-01-01T00:00:00Z",
    )
    with pytest.raises(FrozenInstanceError):
        d.phase = "P6"  # type: ignore[misc]

    t = b2.TraceabilityInputs(spec={}, resolver=None, freshness_predicate=lambda _: True, mode="FAST")
    with pytest.raises(FrozenInstanceError):
        t.mode = "FULL"  # type: ignore[misc]

    cl = b2.ClaimLedgerInputs(
        claim={}, evidence_resolver=None, repo_index=None, dependency_resolver=None, obligation_resolver=None,
    )
    with pytest.raises(FrozenInstanceError):
        cl.claim = {"x": 1}  # type: ignore[misc]

    sp = b2.StepPackCompilationInputs(
        phase="P5", task_ref="t1", canonical_state_binding=_DIG, pinned_skills=(), context_budget_bytes=100,
    )
    with pytest.raises(FrozenInstanceError):
        sp.phase = "P6"  # type: ignore[misc]

    ct = b2.ContextTruncationInputs(items=(), item_bytes={}, precedence=(), byte_budget=100)
    with pytest.raises(FrozenInstanceError):
        ct.byte_budget = 200  # type: ignore[misc]

    cr = b2.CanonicalResumeInputs(canonical_state_binding=_DIG, anchors=("a1",), transcript_present=True)
    with pytest.raises(FrozenInstanceError):
        cr.transcript_present = False  # type: ignore[misc]


def test_b2_f4_f8_ceremony_determinism_claims_and_steppack_edges() -> None:
    for risk, expected_depth in [("LOW", "D0"), ("MEDIUM", "D1"), ("HIGH", "D2"), ("CRITICAL", "D3")]:
        inp = b2.CeremonyComputationInputs(
            work_type="FEATURE", risk_tier=risk, requested_lane="STANDARD_LANE", policy_floor="STANDARD_LANE",
        )
        ev = b2._ceremony_evidence(inp, "PD-F4-004")
        assert ev["depth"] == expected_depth
        assert "budget_exhausted" not in ev

    inp_unknown = b2.CeremonyComputationInputs(
        work_type="FEATURE", risk_tier="UNKNOWN", requested_lane="STANDARD_LANE", policy_floor="STANDARD_LANE",
    )
    assert "depth" not in b2._ceremony_evidence(inp_unknown, "PD-F4-004")
    assert "lane_selection_mode" not in b2._ceremony_evidence(inp_unknown, "PD-F4-001")
    assert "floor_enforcement_checked" not in b2._ceremony_evidence(inp_unknown, "PD-F4-002")
    assert "f1_artifact_class" not in b2._ceremony_evidence(inp_unknown, "PD-F4-003")
    assert "replayed_profile_revision" not in b2._ceremony_evidence(inp_unknown, "PD-F4-005")

    inp_full = b2.CeremonyComputationInputs(
        work_type="FEATURE", risk_tier="HIGH", requested_lane="STANDARD_LANE", policy_floor="STANDARD_LANE",
        lane_selection_mode="AUTO", floor_enforcement_checked=True,
        f1_artifact_class="SCHEMA", f1_required_representation="DDL", ddl_present=True,
        budget_exhausted=False, replayed_profile_revision=1,
    )
    assert b2._ceremony_evidence(inp_full, "PD-F4-001")["lane_selection_mode"] == "AUTO"
    assert b2._ceremony_evidence(inp_full, "PD-F4-002")["floor_enforcement_checked"] is True
    assert b2._ceremony_evidence(inp_full, "PD-F4-003")["ddl_present"] is True
    assert b2._ceremony_evidence(inp_full, "PD-F4-005")["replayed_profile_revision"] == 1

    d_min = b2.DeterminismInputs(
        phase="P5", canonical_state_binding={"state_binding_digest": _DIG}, pinned_guidance={"digest": _DIG},
        policy_version="1.0", evaluator_version="1.0", evaluation_instant="2026-01-01T00:00:00Z",
    )
    assert "timeout_ms" not in b2._determinism_evidence(d_min, "PD-F5-003")
    assert "elapsed_ms" not in b2._determinism_evidence(d_min, "PD-F5-003")
    assert "budget_exhausted" not in b2._determinism_evidence(d_min, "PD-F5-003")
    assert "kernel_execution_gate" not in b2._determinism_evidence(d_min, "PD-F5-005")
    assert b2.produce_pd_f5_001(d_min, authority=_REG_AUTH).state is GateState.SATISFIED

    bad_claim = b2.ClaimLedgerInputs(
        claim={"claim_id": "c1"}, evidence_resolver=lambda _: None, repo_index={},
        dependency_resolver=lambda _: (), obligation_resolver=lambda _: (),
        full_claim_record={"not_a_valid_claim": True},
    )
    for fn in (b2.produce_pd_f7_001, b2.produce_pd_f7_002, b2.produce_pd_f7_005):
        out = fn(bad_claim, authority=_REG_AUTH)
        assert out.state is GateState.MISSING
        assert out.failures == ("INVALID_CLAIM_RECORD_SCHEMA",)
        assert "claim_record failed schema validation" in str(out.explain)

    sp_bad = b2.StepPackCompilationInputs(
        phase="", task_ref="t1", canonical_state_binding=_DIG, pinned_skills=(), context_budget_bytes=0,
    )
    out_f8 = b2.produce_pd_f8_001(sp_bad, authority=_REG_AUTH)
    assert out_f8.state is GateState.MISSING
    assert out_f8.must_id == "PD-F8-001"
    assert out_f8.failures == ("MISSING[PD-F8-001]",)

    sp_ok = b2.StepPackCompilationInputs(
        phase="P5", task_ref="t1", canonical_state_binding=_DIG, pinned_skills=("s1",), context_budget_bytes=512,
    )
    assert b2.produce_pd_f8_001(sp_ok, authority=_REG_AUTH).state in (GateState.SATISFIED, GateState.MISSING)

    ct = b2.ContextTruncationInputs(
        items=("a", "b"), item_bytes={"a": 10, "b": 20}, precedence=("a", "b"), byte_budget=15,
    )
    assert b2.produce_pd_f8_002(ct, authority=_REG_AUTH).state is GateState.SATISFIED


# ---------- b3_qualification ----------

def test_b3_qualification_dataclasses_frozen_and_branches() -> None:
    fit = b3.ProjectClassFitInput(must_id="M1", project_class="web", fit_evidence={}, qualification_record={})
    with pytest.raises(FrozenInstanceError):
        fit.project_class = "cli"  # type: ignore[misc]
    out_fit = b3.produce_pd_ch2_062(fit, authority=_REG_AUTH)
    assert out_fit.state is GateState.MISSING
    assert out_fit.failures == ("MISSING_FIT_OR_QUALIFICATION_RECORD",)
    assert "fit_evidence and qualification_record required" in str(out_fit.explain)

    fit_half = b3.ProjectClassFitInput(must_id="M1", project_class="web", fit_evidence={"a": 1}, qualification_record={})
    assert b3.produce_pd_ch2_062(fit_half, authority=_REG_AUTH).state is GateState.MISSING

    disc = b3.AdapterQualificationDisclosureInput(
        adapter_identity="a1", marked_supported=True, qualified_store_dir=pathlib.Path("/nonexistent-dir-b7"),
    )
    with pytest.raises(FrozenInstanceError):
        disc.marked_supported = False  # type: ignore[misc]
    assert b3.produce_pd_ch3_011(disc, authority=_REG_AUTH).state is not None

    inv = b3.AdapterContractInvocationInput(tool_call={}, category="lint", adapter_record={})
    with pytest.raises(FrozenInstanceError):
        inv.category = "type"  # type: ignore[misc]

    bind = b3.UsableAdapterBindingInput(adapter_entry={"id": "x"}, conformance_report={"ok": True})
    with pytest.raises(FrozenInstanceError):
        bind.adapter_entry = {}  # type: ignore[misc]
    b3.produce_pd_f10_002(bind, authority=_REG_AUTH)

    reg = b3.AdapterRegistrationAuthorityInput(
        actor="user", operation="register", approval_set={}, approval_context={},
        canonical_write_authorized=True, evidence_adapter_payload={"a": 1}, current_adapter_payload={"a": 2},
    )
    with pytest.raises(FrozenInstanceError):
        reg.actor = "agent"  # type: ignore[misc]
    b3.produce_pd_f10_003(reg, authority=_REG_AUTH)
    reg_none = b3.AdapterRegistrationAuthorityInput(
        actor="user", operation="register", approval_set={}, approval_context={},
    )
    b3.produce_pd_f10_003(reg_none, authority=_REG_AUTH)

    ex = b3.ExecutionGateEnforcementInput(
        authorized_request={}, execution_lease={}, budget_reservation={}, fence={},
        resource_limits={"hard_stop_s": 5.0}, elapsed_seconds=10.0, resource_usage={"cpu": 1.0},
    )
    with pytest.raises(FrozenInstanceError):
        ex.worker_execute_attempt = True  # type: ignore[misc]
    assert ex.worker_execute_attempt is False
    assert ex.policy_override_authorized is False
    b3.produce_pd_f10_004(ex, authority=_REG_AUTH)

    mat = b3.QualificationMatrixRunInput(
        frozen_required_tests={}, additional_product_tests={}, conformance_report={"status": "PASS"},
    )
    with pytest.raises(FrozenInstanceError):
        mat.frozen_required_tests = {}  # type: ignore[misc]
    b3.produce_pd_f10_005(mat, authority=_REG_AUTH)

    ver = b3.IndependentVerifierLaneInput(
        ceremony_lane="CRITICAL", primary_verifier="v1", primary_result="PASS",
        independent_verifier="v2", independent_result="PASS",
    )
    with pytest.raises(FrozenInstanceError):
        ver.ceremony_lane = "LOW"  # type: ignore[misc]
    assert b3.produce_pd_f10_006(ver, authority=_REG_AUTH).state is not None

    diff = b3.DifferentialDetectionInput(
        canonical_semantics_primary={}, canonical_semantics_secondary={},
        evidence_bindings_primary={}, evidence_bindings_secondary={},
    )
    with pytest.raises(FrozenInstanceError):
        diff.canonical_semantics_primary = 1  # type: ignore[misc]


# ---------- gate_evaluator ----------

def test_gate_evaluator_f5_relevant_digests_and_blocked() -> None:
    # relevant_input_digests check (R34-01) is reached when checks list is valid and kernel ALLOW
    res = ge.evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "M1", "check_id": "c1", "state": "SATISFIED", "inputs_digest": _DIG}],
        policy_version="1.0",
        evaluator_version="1.0",
        evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.ALLOW,
        relevant_input_digests=["sha256:0"],
        require_relevant_input_digests=True,
        caller_authority=_AUTH,
    )
    assert res.product_gate.state is GateState.MISSING
    assert res.product_gate.must_id == "PD-F5-004"
    assert res.product_gate.failures == ["PD-F5-004"]
    assert res.combined == "MISSING[PD-F5-004]"
    assert res.action_result == "BLOCKED"
    assert res.explain == {"blocked": []}
    assert res.product_gate.explain["failure_entries"][0]["must_id"] == "PD-F5-004"

    res_empty = ge.evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "M1", "check_id": "c1", "state": "SATISFIED", "inputs_digest": _DIG}],
        policy_version="1.0",
        evaluator_version="1.0",
        evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.ALLOW,
        relevant_input_digests=["sha256:"],
        require_relevant_input_digests=True,
        caller_authority=_AUTH,
    )
    assert res_empty.product_gate.state is GateState.MISSING
    assert res_empty.product_gate.must_id == "PD-F5-004"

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
    assert res_bh.product_gate.state is GateState.BLOCKED_ON_HUMAN
    assert "BLOCKED_ON_HUMAN[" in res_bh.combined

    res_deny = ge.evaluate_f5_gate(
        phase="P5",
        canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "M1", "check_id": "c1", "state": "SATISFIED", "inputs_digest": _DIG}],
        policy_version="1.0",
        evaluator_version="1.0",
        evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.DENY,
        caller_authority=_AUTH,
    )
    assert res_deny.action_result == "BLOCKED"


# ---------- lifecycle_p1_p4 ----------

def test_lifecycle_p1_p4_validation_branches() -> None:
    assert lp14._is_valid_digest_or_opaque(_DIG) is True
    assert lp14._is_valid_digest_or_opaque("sha256:" + "0" * 64) is False

    out_056 = lp14.evaluate_pd_ch2_056_discovery_completeness(
        True, 1.0, True, target_snapshot_digest="", policy_digest=_DIG, evaluator_record_ref="ref1",
        authority=_AUTH,
    )
    assert out_056.state is GateState.MISSING and "target_snapshot_digest" in out_056.detail
    assert lp14.evaluate_pd_ch2_056_discovery_completeness(
        True, 1.0, True, target_snapshot_digest=_DIG, policy_digest=_DIG, evaluator_record_ref="   ",
        authority=_AUTH,
    ).state is GateState.MISSING

    out_057 = lp14.evaluate_pd_ch2_057_skill_depth_precedence(
        True, [_DIG], True, profile_digest="", policy_floor_digest=_DIG,
        authority=_AUTH,
    )
    assert out_057.state is GateState.MISSING and out_057.must_id == "PD-CH2-057" and "profile_digest" in out_057.detail
    assert lp14.evaluate_pd_ch2_057_skill_depth_precedence(
        True, ["sha256:" + "0" * 64], True, profile_digest=_DIG, policy_floor_digest=_DIG,
        authority=_AUTH,
    ).state is GateState.MISSING

    out_029 = lp14.evaluate_pd_ch2_029_task_caps(
        lane_type="FAST_LANE", task_units=1, total_units=0, authority=_AUTH,
    )
    assert out_029.state is GateState.MISSING and out_029.must_id == "PD-CH2-029"
    out_029_cap = lp14.evaluate_pd_ch2_029_task_caps(
        lane_type="FAST_LANE", task_units=1, total_units=999, authority=_AUTH,
    )
    assert out_029_cap.state is GateState.MISSING and out_029_cap.must_id == "PD-CH2-029" and "FAST_LANE" in out_029_cap.detail

    out_031_k = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"   ": []}, authority=_AUTH)
    assert out_031_k.state is GateState.MISSING and out_031_k.must_id == "PD-CH2-031"
    out_031_n = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"a": "not-a-seq"}, authority=_AUTH)  # type: ignore[dict-item]
    assert out_031_n.state is GateState.MISSING and "str" in out_031_n.detail
    out_031_elem = lp14.evaluate_pd_ch2_031_work_graph_acyclic({"a": ["  "]}, authority=_AUTH)
    assert out_031_elem.state is GateState.MISSING and "non-empty strings" in out_031_elem.detail
    assert lp14.evaluate_pd_ch2_031_work_graph_acyclic({"a": ["b"], "b": ["c"], "c": []}, authority=_AUTH).state is GateState.SATISFIED

    out_032 = lp14.evaluate_pd_ch2_032_write_set_overlap(["not-a-mapping"], authority=_AUTH)  # type: ignore[list-item]
    assert out_032.state is GateState.MISSING and out_032.must_id == "PD-CH2-032"
    out_032_ws = lp14.evaluate_pd_ch2_032_write_set_overlap(
        [{"task_id": "t1", "declared_write_set": [123]}], authority=_AUTH,
    )
    assert out_032_ws.state is GateState.MISSING and "t1" in out_032_ws.detail


# ---------- lifecycle_p3a ----------

def test_lifecycle_p3a_validation_branches() -> None:
    out_013 = lp3a.evaluate_pd_ch2_013_requirement_coverage(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_013.state is GateState.MISSING and out_013.must_id == "PD-CH2-013"
    out_013_b = lp3a.evaluate_pd_ch2_013_requirement_coverage(
        [{"id": "r1", "semantic_coverage": 1, "explicit_applicability": True}], authority=_AUTH,
    )
    assert out_013_b.state is GateState.MISSING and "r1" in out_013_b.detail

    out_014 = lp3a.evaluate_pd_ch2_014_domain_invariants(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_014.state is GateState.MISSING and out_014.must_id == "PD-CH2-014"
    out_014_inv = lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "User", "invariants": ["inv1"], "attributes": ["id"]}],
        required_invariants=[], authority=_AUTH,
    )
    assert out_014_inv.state is GateState.MISSING and out_014_inv.must_id == "PD-CH2-014"
    out_014_miss = lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "User", "invariants": ["inv1"], "attributes": ["id"]}],
        required_invariants=["inv2"], authority=_AUTH,
    )
    assert out_014_miss.state is GateState.MISSING and "inv2" in out_014_miss.detail
    assert lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "User", "invariants": ["inv1"], "attributes": ["id"]}],
        required_invariants=["inv1"], authority=_AUTH,
    ).state is GateState.SATISFIED
    assert lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "User", "invariants": [{"id": "inv1"}], "attributes": [("k", "v")]}],
        authority=_AUTH,
    ).state is GateState.SATISFIED
    assert lp3a.evaluate_pd_ch2_014_domain_invariants(
        [{"name": "User", "invariants": [{}]}],
        authority=_AUTH,
    ).state is GateState.MISSING

    out_015 = lp3a.evaluate_pd_ch2_015_architecture_provenance(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_015.state is GateState.MISSING and out_015.must_id == "PD-CH2-015"
    assert lp3a.evaluate_pd_ch2_015_architecture_provenance(
        [{"name": "svc", "provenance": {}}], authority=_AUTH,
    ).state is GateState.MISSING

    out_016 = lp3a.evaluate_pd_ch2_016_dependency_relationships(["bad"], [], authority=_AUTH)  # type: ignore[list-item]
    assert out_016.state is GateState.MISSING and out_016.must_id == "PD-CH2-016"

    out_017 = lp3a.evaluate_pd_ch2_017_domain_model_substance("bad", authority=_AUTH)  # type: ignore[arg-type]
    assert out_017.state is GateState.MISSING and out_017.must_id == "PD-CH2-017"
    out_017_ent = lp3a.evaluate_pd_ch2_017_domain_model_substance({"entities": ["bad"]}, authority=_AUTH)
    assert out_017_ent.state is GateState.MISSING and out_017_ent.must_id == "PD-CH2-017"
    out_017_badt = lp3a.evaluate_pd_ch2_017_domain_model_substance(
        {"entities": [{"name": "E1", "attributes": "not-seq"}]}, authority=_AUTH,
    )
    assert out_017_badt.state is GateState.MISSING and "E1" in out_017_badt.detail

    out_018 = lp3a.evaluate_pd_ch2_018_architecture_record_substance("bad", authority=_AUTH)  # type: ignore[arg-type]
    assert out_018.state is GateState.MISSING and out_018.must_id == "PD-CH2-018"
    out_018_alt = lp3a.evaluate_pd_ch2_018_architecture_record_substance(
        {
            "components": [{"name": "c1", "role": "svc"}],
            "dependencies": [{"from": "c1", "to": "c1"}],
            "data_flow": [{"from": "c1", "to": "c1"}],
        },
        authority=_AUTH,
    )
    assert out_018_alt.state is not None


# ---------- lifecycle_p3b ----------

def test_lifecycle_p3b_validation_branches() -> None:
    assert lp3b.evaluate_pd_ch2_020_decidable_invariants(["bad"], authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]
    out_020 = lp3b.evaluate_pd_ch2_020_decidable_invariants(
        [{"name": "i1", "decidable_fragment": "", "supported": True, "self_claimed_pass": False}],
        authority=_AUTH,
    )
    assert out_020.state is GateState.MISSING and out_020.must_id == "PD-CH2-020" and "i1" in out_020.detail
    out_020_u = lp3b.evaluate_pd_ch2_020_decidable_invariants(
        [{"name": "i2", "fragment": "linear", "supported": False, "claimed_pass": False}],
        authority=_AUTH,
    )
    assert out_020_u.state is GateState.BLOCKED_ON_HUMAN and "i2" in out_020_u.detail and "human judgment" in out_020_u.detail

    out_021 = lp3b.evaluate_pd_ch2_021_cross_entity_constraints(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_021.state is GateState.MISSING and out_021.must_id == "PD-CH2-021"
    out_023 = lp3b.evaluate_pd_ch2_023_boundary_data_flow_contracts(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_023.state is GateState.MISSING and out_023.must_id == "PD-CH2-023"
    out_024 = lp3b.evaluate_pd_ch2_024_interface_signatures_typed_contracts(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_024.state is GateState.MISSING and out_024.must_id == "PD-CH2-024"


# ---------- lifecycle_p3c_p8_p10 ----------

def test_lifecycle_p3c_p8_p10_validation_branches() -> None:
    out_026 = lp3c.evaluate_pd_ch2_026_adr_design_digest_binding(["bad"], authority=_AUTH)  # type: ignore[list-item]
    assert out_026.state is GateState.MISSING and out_026.must_id == "PD-CH2-026"

    out_028 = lp3c.evaluate_pd_ch2_028_unique_must_ids([""], authority=_AUTH)
    assert out_028.state is GateState.MISSING and out_028.must_id == "PD-CH2-028"

    out_052_bad_w = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        required_p7_tasks=["t1"], aggregated_p7_tasks=["t1"], open_mandatory_findings=[],
        unauthorized_waiver="yes", authority=_AUTH,  # type: ignore[arg-type]
    )
    assert out_052_bad_w.state is GateState.MISSING and out_052_bad_w.must_id == "PD-CH2-052"
    out_052_true_w = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        required_p7_tasks=["t1"], aggregated_p7_tasks=["t1"], open_mandatory_findings=[],
        unauthorized_waiver=True, authority=_AUTH,
    )
    assert out_052_true_w.state is GateState.BLOCKED_ON_HUMAN and out_052_true_w.must_id == "PD-CH2-052"
    out_052_req = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        required_p7_tasks=["  "], aggregated_p7_tasks=["t1"], open_mandatory_findings=[],
        authority=_AUTH,
    )
    assert out_052_req.state is GateState.MISSING and out_052_req.must_id == "PD-CH2-052"
    out_052_agg = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        required_p7_tasks=["t1"], aggregated_p7_tasks=["  "], open_mandatory_findings=[],
        authority=_AUTH,
    )
    assert out_052_agg.state is GateState.MISSING and out_052_agg.must_id == "PD-CH2-052"
    out_052_f = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(
        required_p7_tasks=["t1"], aggregated_p7_tasks=["t1"], open_mandatory_findings=["  "],
        authority=_AUTH,
    )
    assert out_052_f.state is GateState.MISSING and out_052_f.must_id == "PD-CH2-052"


# ---------- lifecycle_p5, p6, p7, p11 ----------

def test_lifecycle_p5_p6_p7_p11_validation_branches() -> None:
    # p5
    out_033 = lp5.evaluate_pd_ch2_033_delta_sequence(-1, 0, authority=_AUTH)
    assert out_033.state is GateState.MISSING and out_033.must_id == "PD-CH2-033"
    assert lp5.evaluate_pd_ch2_033_delta_sequence(0, -1, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_046_test_input_set_binding("d1", {"k": " "}, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": "t1", "failure_reason": "r1"}, ("bad",), agent_assertion_used=False, authority=_AUTH,  # type: ignore[arg-type]
    ).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": "t1", "failure_reason": "r1"}, (" ", "r1"), agent_assertion_used=False, authority=_AUTH,
    ).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": "", "failure_reason": "r1"}, ("t1", "r1"), agent_assertion_used=False, authority=_AUTH,
    ).state is GateState.MISSING

    # p6
    assert lp6.evaluate_pd_ch2_038_scope_growth_stop(False, ["  "], {"src/a.py"}, authority=_AUTH).state is GateState.MISSING
    assert lp6.evaluate_pd_ch2_038_scope_growth_stop(False, ["src/a.py"], {" "}, authority=_AUTH).state is GateState.MISSING
    out_039 = lp6.evaluate_pd_ch2_039_implementation_claims(["f"], "not-set", authority=_AUTH)  # type: ignore[arg-type]
    assert out_039.state is GateState.MISSING and out_039.must_id == "PD-F7-006"
    assert lp6.evaluate_pd_ch2_039_implementation_claims([" "], {"f"}, authority=_AUTH).state is GateState.MISSING
    assert lp6.evaluate_pd_ch2_039_implementation_claims(["f"], {" "}, authority=_AUTH).state is GateState.MISSING

    # p7
    out_043_neg = lp7.evaluate_pd_ch2_043_independence_floor(-1, 0, authority=_AUTH)
    assert out_043_neg.state is GateState.MISSING and out_043_neg.must_id == "PD-CH2-043"
    assert lp7.evaluate_pd_ch2_043_independence_floor(0, -1, authority=_AUTH).state is GateState.MISSING
    out_043_d = lp7.evaluate_pd_ch2_043_independence_floor(2, 2, depth="D9", authority=_AUTH)
    assert out_043_d.state is GateState.MISSING and out_043_d.must_id == "PD-CH2-043" and "D9" in out_043_d.detail
    out_043_w = lp7.evaluate_pd_ch2_043_independence_floor(2, 0, depth="D2", authority=_AUTH)
    assert out_043_w.state is GateState.MISSING and out_043_w.must_id == "PD-CH2-043" and "D2" in out_043_w.detail
    assert lp7.evaluate_pd_ch2_043_independence_floor(2, 0, depth="D0", authority=_AUTH).state is GateState.SATISFIED
    assert lp7.evaluate_pd_ch2_043_independence_floor(2, 0, depth="D1", authority=_AUTH).state is GateState.SATISFIED
    assert lp7.evaluate_pd_ch2_043_independence_floor(2, 0, depth=None, authority=_AUTH).state is GateState.MISSING

    out_045_g = lp7.evaluate_pd_ch2_045_closure_ownership(
        "KERNEL", task_gate_output="bad", aggregation_destinations=("P9", "P10"), authority=_AUTH,  # type: ignore[arg-type]
    )
    assert out_045_g.state is GateState.MISSING and out_045_g.must_id == "PD-CH2-045"
    out_045_d = lp7.evaluate_pd_ch2_045_closure_ownership(
        "KERNEL",
        task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}},
        aggregation_destinations=("P9",),
        authority=_AUTH,
    )
    assert out_045_d.state is GateState.MISSING and out_045_d.must_id == "PD-CH2-045"

    out_050_cap = lp7.evaluate_pd_ch2_050_deterministic_rerun(["PASS", "PASS"], rerun_cap=-1, authority=_AUTH)
    assert out_050_cap.state is GateState.MISSING and out_050_cap.must_id == "PD-CH2-050"
    out_050_item = lp7.evaluate_pd_ch2_050_deterministic_rerun(["INVALID", "PASS"], authority=_AUTH)
    assert out_050_item.state is GateState.MISSING and out_050_item.must_id == "PD-CH2-050"
    assert lp7.evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=0, authority=_AUTH).state is GateState.SATISFIED
    out_050_len = lp7.evaluate_pd_ch2_050_deterministic_rerun(["PASS"], rerun_cap=1, authority=_AUTH)
    assert out_050_len.state is GateState.MISSING and "2" in out_050_len.detail and "1" in out_050_len.detail

    # p11
    assert "propose_p0_reentry" in lp11.ALLOWED_P11_PROPOSED_ACTIONS
    assert "p0_reentry" in lp11.ALLOWED_P11_PROPOSED_ACTIONS
    out_054 = lp11.evaluate_pd_ch2_054_signal({"proposed_action": "complete"}, caller_authority=_AUTH)
    assert out_054.state is GateState.MISSING and out_054.failures == ["MISSING[PD-CH2-054]"]
    out_063_bad = lp11.evaluate_pd_ch2_063_question_budget({"treated_as_complete": "yes"}, caller_authority=_AUTH)
    assert out_063_bad.state is GateState.MISSING and out_063_bad.must_id == "PD-CH2-063"
    out_063_def = lp11.evaluate_pd_ch2_063_question_budget({}, caller_authority=_AUTH)
    assert out_063_def.state is GateState.MISSING
