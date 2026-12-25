"""X3 Session S5a-2 behavioral kill tests for enforcement_workspace_gate, wire_session_consequential_gate, threat_eval_regression_gate."""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.enforcement_workspace_gate import (
    evaluate_b5_gate,
    evaluate_pd_ch8_008_prevention_boundary,
    evaluate_pd_ch8_009_workspace_promotion,
    evaluate_pd_ch8_010_out_of_band_edits,
    evaluate_pd_ch8_011_parallel_work_serialization,
    evaluate_pd_ch8_012_repository_intelligence,
    evaluate_pd_ch8_013_budget_exhaustion_ledger,
)
from sclass.product.gate import GateState
from sclass.product.threat_eval_regression_gate import (
    REQUIRED_EVAL_RUN_BINDINGS,
    REQUIRED_METRIC_REPORT_FIELDS,
    REQUIRED_THREAT_FIELDS,
    evaluate_b9_a_gate,
    evaluate_pd_ch9_003_security_promotion_gate,
    evaluate_pd_ch9_004_metric_reporting_integrity,
    evaluate_pd_ch9_005_data_retention_policy,
    evaluate_pd_ch9_008_threat_coverage,
    evaluate_pd_ch9_009_eval_run_bindings,
    evaluate_pd_ch9_010_promotion_blockers,
)
from sclass.product.wire_session_consequential_gate import (
    IDE_CAPABILITY_TIERS,
    REQUIRED_SESSION_BINDINGS,
    evaluate_b7_a_gate,
    evaluate_pd_ch7_008_guidance_resources,
    evaluate_pd_ch7_009_protocol_idempotent_retries,
    evaluate_pd_ch7_011_ide_mode_capabilities,
    evaluate_pd_ch7_012_session_identity_bindings,
    evaluate_pd_ch7_013_consequential_developer_actions,
    evaluate_pd_ch7_016_wire_protocol_envelope,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY
VALID_DIGEST = "sha256:" + "a" * 64
ZERO_DIGEST = "sha256:" + "0" * 64
UPPER_DIGEST = "sha256:" + "A" * 64
BAD_PREFIX_DIGEST = "sha256:short"


def _assert_fail(res, must_id: str, detail: str) -> None:
    assert res.state == GateState.MISSING
    assert res.must_id == must_id
    assert res.detail == detail


# =============================================================================
# enforcement_workspace_gate
# =============================================================================


def test_enforcement_workspace_gate_all_functions_and_aggregate() -> None:
    # PD-CH8-008
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(True, True, is_native_ide_activity=False, authority=None), "PD-CH8-008", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(True, True, is_native_ide_activity=True, authority=AUTH), "PD-CH8-008", "is_native_ide_activity must be explicitly False (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(True, True, is_native_ide_activity=None, authority=AUTH), "PD-CH8-008", "is_native_ide_activity must be explicitly False (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(1, True, is_native_ide_activity=False, authority=AUTH), "PD-CH8-008", "prevention_claimed must be an exact boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(False, True, is_native_ide_activity=False, authority=AUTH), "PD-CH8-008", "PD-CH8-008 requires active prevention claim inside qualified enforcement boundary (prevention_claimed=True); bypass rejected")
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(True, 1, is_native_ide_activity=False, authority=AUTH), "PD-CH8-008", "Prevention claimed outside qualified enforcement boundary or on native IDE activity (action_result: BLOCKED)")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_008_prevention_boundary(True, False, is_native_ide_activity=False, authority=AUTH), "PD-CH8-008", "Prevention claimed outside qualified enforcement boundary or on native IDE activity (action_result: BLOCKED)")
    ok08 = evaluate_pd_ch8_008_prevention_boundary(True, True, is_native_ide_activity=False, authority=AUTH)
    assert ok08.state == GateState.SATISFIED
    assert ok08.must_id == "PD-CH8-008"
    assert ok08.detail == "Enforcement boundary verified or no unqualified prevention claimed"

    # PD-CH8-009
    _assert_fail(evaluate_pd_ch8_009_workspace_promotion(True, True, True, authority=None), "PD-CH8-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch8_009_workspace_promotion(1, True, True, authority=AUTH), "PD-CH8-009", "Invalid type for boolean key 'target_verified': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_009_workspace_promotion(True, 1, True, authority=AUTH), "PD-CH8-009", "Invalid type for boolean key 'kernel_release_authority': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_009_workspace_promotion(True, True, 1, authority=AUTH), "PD-CH8-009", "Invalid type for boolean key 'rollback_evidence_preserved': expected bool, got int")  # type: ignore[arg-type]
    for a, b, c in [(False, True, True), (True, False, True), (True, True, False)]:
        _assert_fail(evaluate_pd_ch8_009_workspace_promotion(a, b, c, authority=AUTH), "PD-CH8-009", "Workspace promotion requires target verification, kernel release authority, and rollback evidence")
    ok09 = evaluate_pd_ch8_009_workspace_promotion(True, True, True, authority=AUTH)
    assert ok09.state == GateState.SATISFIED
    assert ok09.must_id == "PD-CH8-009"
    assert ok09.detail == "Workspace promotion authorized with target verification and rollback evidence preserved"

    # PD-CH8-010
    _assert_fail(evaluate_pd_ch8_010_out_of_band_edits(False, authority=None), "PD-CH8-010", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch8_010_out_of_band_edits(1, authority=AUTH), "PD-CH8-010", "out_of_band_edits_detected must be an exact boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_010_out_of_band_edits(True, 1, True, authority=AUTH), "PD-CH8-010", "Invalid type for boolean key 're_snapshot_taken': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_010_out_of_band_edits(True, True, 1, authority=AUTH), "PD-CH8-010", "Invalid type for boolean key 'digest_comparison_passed': expected bool, got int")  # type: ignore[arg-type]
    for r, d in [(False, True), (True, False)]:
        _assert_fail(evaluate_pd_ch8_010_out_of_band_edits(True, r, d, authority=AUTH), "PD-CH8-010", "Out-of-band edits require re-snapshot and successful digest comparison before continuing")
    ok10 = evaluate_pd_ch8_010_out_of_band_edits(True, True, True, authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.must_id == "PD-CH8-010"
    assert ok10.detail == "Workspace snapshot consistency verified against out-of-band edits"
    assert evaluate_pd_ch8_010_out_of_band_edits(False, None, None, authority=AUTH).state == GateState.SATISFIED

    # PD-CH8-011
    _assert_fail(evaluate_pd_ch8_011_parallel_work_serialization(True, True, True, True, True, authority=None), "PD-CH8-011", "Caller lacks qualified evaluator authority")
    for idx, kname in enumerate(["dependencies_satisfied", "canonical_delta_order", "overlapping_writes_serialized", "target_identity_match", "all_task_verification_pass"]):
        args = [True] * 5
        args[idx] = 1  # type: ignore[call-overload]
        _assert_fail(evaluate_pd_ch8_011_parallel_work_serialization(*args, authority=AUTH), "PD-CH8-011", f"Invalid type for boolean key '{kname}': expected bool, got int")
    for idx in range(5):
        args = [True] * 5
        args[idx] = False
        _assert_fail(
            evaluate_pd_ch8_011_parallel_work_serialization(*args, authority=AUTH),
            "PD-CH8-011",
            "Parallel merge requires canonical delta order, serialized overlapping writes, matching target identity, and all task verification pass",
        )
    ok11 = evaluate_pd_ch8_011_parallel_work_serialization(True, True, True, True, True, authority=AUTH)
    assert ok11.state == GateState.SATISFIED
    assert ok11.must_id == "PD-CH8-011"
    assert ok11.detail == "Parallel execution following canonical delta order and task verification satisfied"

    # PD-CH8-012
    _assert_fail(evaluate_pd_ch8_012_repository_intelligence(True, True, unresolved_symbol_present=False, authority=None), "PD-CH8-012", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch8_012_repository_intelligence(True, True, unresolved_symbol_present=True, authority=AUTH), "PD-CH8-012", "unresolved_symbol_present must be explicitly False")
    _assert_fail(evaluate_pd_ch8_012_repository_intelligence(1, True, unresolved_symbol_present=False, authority=AUTH), "PD-CH8-012", "Invalid type for boolean key 'discloses_coverage': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_012_repository_intelligence(True, 1, unresolved_symbol_present=False, authority=AUTH), "PD-CH8-012", "Invalid type for boolean key 'discloses_freshness': expected bool, got int")  # type: ignore[arg-type]
    for a, b in [(False, True), (True, False)]:
        _assert_fail(evaluate_pd_ch8_012_repository_intelligence(a, b, unresolved_symbol_present=False, authority=AUTH), "PD-CH8-012", "Repository intelligence omits coverage/freshness disclosure or contains unresolved symbols")
    ok12 = evaluate_pd_ch8_012_repository_intelligence(True, True, unresolved_symbol_present=False, authority=AUTH)
    assert ok12.state == GateState.SATISFIED
    assert ok12.must_id == "PD-CH8-012"
    assert ok12.detail == "Repository intelligence discloses index coverage and freshness with zero unresolved symbols"

    # PD-CH8-013
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, authoritative_host_cost=True, authority=None), "PD-CH8-013", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(1, False, authoritative_host_cost=True, authority=AUTH), "PD-CH8-013", "budget_exhausted must be an exact boolean")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, authoritative_host_cost=None, authority=AUTH), "PD-CH8-013", "authoritative_host_cost must be an exact boolean and present")
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, authoritative_host_cost=1, authority=AUTH), "PD-CH8-013", "authoritative_host_cost must be an exact boolean and present")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, second_ledger_active=1, authoritative_host_cost=True, authority=AUTH), "PD-CH8-013", "Invalid type for boolean key 'second_ledger_active': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, model_reported_only_cost=1, authoritative_host_cost=True, authority=AUTH), "PD-CH8-013", "Invalid type for boolean key 'model_reported_only_cost': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(False, None, authoritative_host_cost=True, authority=AUTH), "PD-CH8-013", "Invalid type for boolean key 'routed_to_authorized_repair': expected bool, got NoneType")
    for s, m, a in [(True, False, True), (False, True, True), (False, False, False)]:
        _assert_fail(
            evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, second_ledger_active=s, model_reported_only_cost=m, authoritative_host_cost=a, authority=AUTH),
            "PD-CH8-013",
            "Hard budget gate rejects model-reported-only cost or second ledger; must use frozen RetryBudget and authoritative cost",
        )
    _assert_fail(evaluate_pd_ch8_013_budget_exhaustion_ledger(True, False, authoritative_host_cost=True, authority=AUTH), "PD-CH8-013", "Budget exhaustion must stop or route to authorized repair path")
    ok13 = evaluate_pd_ch8_013_budget_exhaustion_ledger(True, True, authoritative_host_cost=True, authority=AUTH)
    assert ok13.state == GateState.SATISFIED
    assert ok13.must_id == "PD-CH8-013"
    assert ok13.detail == "Budget controls enforced using frozen RetryBudget and authoritative host cost metrics"
    assert evaluate_pd_ch8_013_budget_exhaustion_ledger(False, False, authoritative_host_cost=True, authority=AUTH).state == GateState.SATISFIED

    # Aggregate evaluate_b5_gate: non-mapping with key names kills if-not-isinstance->if-False!
    non_map = evaluate_b5_gate("prevention_claimed target_verified out_of_band_edits_detected dependencies_satisfied discloses_coverage budget_exhausted", authority=AUTH)  # type: ignore[arg-type]
    assert non_map["PD-CH8-008"].detail == "Payload missing required key: prevention_claimed"
    empty = evaluate_b5_gate({}, authority=AUTH)
    _assert_fail(empty["PD-CH8-008"], "PD-CH8-008", "Payload missing required key: prevention_claimed")
    _assert_fail(empty["PD-CH8-009"], "PD-CH8-009", "Payload missing workspace promotion keys")
    _assert_fail(empty["PD-CH8-010"], "PD-CH8-010", "Payload missing required key: out_of_band_edits_detected")
    _assert_fail(empty["PD-CH8-011"], "PD-CH8-011", "Payload missing parallel work serialization keys")
    _assert_fail(empty["PD-CH8-012"], "PD-CH8-012", "Payload missing repository intelligence keys")
    _assert_fail(empty["PD-CH8-013"], "PD-CH8-013", "Payload missing required key: budget_exhausted")

    s1 = evaluate_b5_gate(
        {
            "prevention_claimed": True,
            "target_verified": True,
            "out_of_band_edits_detected": True,
            "dependencies_satisfied": True,
            "discloses_coverage": True,
            "budget_exhausted": True,
            "authoritative_host_cost": True,
        },
        authority=AUTH,
    )
    assert s1["PD-CH8-008"].detail == "Prevention claimed outside qualified enforcement boundary or on native IDE activity (action_result: BLOCKED)"
    assert s1["PD-CH8-009"].detail == "Workspace promotion requires target verification, kernel release authority, and rollback evidence"
    assert s1["PD-CH8-010"].detail == "Out-of-band edits require re-snapshot and successful digest comparison before continuing"
    assert s1["PD-CH8-011"].detail == "Parallel merge requires canonical delta order, serialized overlapping writes, matching target identity, and all task verification pass"
    assert s1["PD-CH8-012"].detail == "Repository intelligence omits coverage/freshness disclosure or contains unresolved symbols"
    assert s1["PD-CH8-013"].detail == "Budget exhaustion must stop or route to authorized repair path"

    s2 = evaluate_b5_gate(
        {
            "kernel_release_authority": True,
            "canonical_delta_order": True,
            "discloses_freshness": True,
        },
        authority=AUTH,
    )
    assert s2["PD-CH8-009"].detail == "Workspace promotion requires target verification, kernel release authority, and rollback evidence"
    assert s2["PD-CH8-011"].detail == "Parallel merge requires canonical delta order, serialized overlapping writes, matching target identity, and all task verification pass"
    assert s2["PD-CH8-012"].detail == "Repository intelligence omits coverage/freshness disclosure or contains unresolved symbols"

    full = evaluate_b5_gate(
        {
            "prevention_claimed": True,
            "inside_qualified_enforcement_boundary": True,
            "is_native_ide_activity": False,
            "target_verified": True,
            "kernel_release_authority": True,
            "rollback_evidence_preserved": True,
            "out_of_band_edits_detected": True,
            "re_snapshot_taken": True,
            "digest_comparison_passed": True,
            "dependencies_satisfied": True,
            "canonical_delta_order": True,
            "overlapping_writes_serialized": True,
            "target_identity_match": True,
            "all_task_verification_pass": True,
            "discloses_coverage": True,
            "discloses_freshness": True,
            "unresolved_symbol_present": False,
            "budget_exhausted": True,
            "routed_to_authorized_repair": True,
            "authoritative_host_cost": True,
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH8-008", "PD-CH8-009", "PD-CH8-010", "PD-CH8-011", "PD-CH8-012", "PD-CH8-013"}
    assert all(v.state == GateState.SATISFIED for v in full.values())
    # Default-False & explicit-True forwarding checks in aggregate evaluate_b5_gate
    assert evaluate_b5_gate({"prevention_claimed": True, "inside_qualified_enforcement_boundary": True}, authority=AUTH)["PD-CH8-008"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"prevention_claimed": True, "inside_qualified_enforcement_boundary": True, "is_native_ide_activity": True}, authority=AUTH)["PD-CH8-008"].state == GateState.MISSING
    for k in ("target_verified", "kernel_release_authority", "rollback_evidence_preserved"):
        p = {"target_verified": True, "kernel_release_authority": True, "rollback_evidence_preserved": True}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-009"].state == GateState.MISSING
    for k in ("re_snapshot_taken", "digest_comparison_passed"):
        p = {"out_of_band_edits_detected": True, "re_snapshot_taken": True, "digest_comparison_passed": True}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-010"].state == GateState.MISSING
    p11_keys = ("dependencies_satisfied", "canonical_delta_order", "overlapping_writes_serialized", "target_identity_match", "all_task_verification_pass")
    for k in p11_keys:
        p = {x: True for x in p11_keys}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-011"].state == GateState.MISSING
    assert evaluate_b5_gate({"discloses_coverage": True, "discloses_freshness": True}, authority=AUTH)["PD-CH8-012"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"discloses_coverage": True, "discloses_freshness": True, "unresolved_symbol_present": True}, authority=AUTH)["PD-CH8-012"].state == GateState.MISSING
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True}, authority=AUTH)["PD-CH8-013"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True, "second_ledger_active": True}, authority=AUTH)["PD-CH8-013"].state == GateState.MISSING
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True, "model_reported_only_cost": True}, authority=AUTH)["PD-CH8-013"].state == GateState.MISSING


# =============================================================================
# wire_session_consequential_gate
# =============================================================================


def test_wire_session_consequential_gate_all_functions_and_aggregate() -> None:
    assert IDE_CAPABILITY_TIERS == frozenset({"E0", "E1", "E2"})
    assert REQUIRED_SESSION_BINDINGS == frozenset({
        "task_id",
        "target_snapshot",
        "canonical_revision",
        "pinned_skill_digests",
        "pinned_pack_digests",
    })

    req = {"protocol_version": "1.0", "task_id": "t1", "session_id": "s1"}
    resp = {"request_id": "r1", "result": {}, "next_action": "none", "resource_refs": [], "error": None}
    # PD-CH7-016
    _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope(req, resp, authority=None), "PD-CH7-016", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope(None, resp, authority=AUTH), "PD-CH7-016", "Missing wire request or response envelope")
    _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope(req, None, authority=AUTH), "PD-CH7-016", "Missing wire request or response envelope")
    _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope({**req, "protocol_version": "9.9"}, resp, authority=AUTH), "PD-CH7-016", "Unsupported wire protocol version: 9.9")
    _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope({**req, "task_id": ""}, resp, authority=AUTH), "PD-CH7-016", "Wire request missing canonical task or session reference")
    _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope({**req, "session_id": ""}, resp, authority=AUTH), "PD-CH7-016", "Wire request missing canonical task or session reference")
    for k in ("request_id", "result", "next_action", "resource_refs", "error"):
        r2 = {kk: vv for kk, vv in resp.items() if kk != k}
        _assert_fail(evaluate_pd_ch7_016_wire_protocol_envelope(req, r2, authority=AUTH), "PD-CH7-016", f"Wire response envelope missing required field: {k}")
    ok16 = evaluate_pd_ch7_016_wire_protocol_envelope(req, resp, authority=AUTH)
    assert ok16.state == GateState.SATISFIED
    assert ok16.must_id == "PD-CH7-016"
    assert ok16.detail == "Wire request/response envelopes fully conform to protocol specification"

    # PD-CH7-008
    _assert_fail(evaluate_pd_ch7_008_guidance_resources(True, True, True, authority=None), "PD-CH7-008", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch7_008_guidance_resources(1, True, True, authority=AUTH), "PD-CH7-008", "Invalid type for boolean key 'versioned': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_008_guidance_resources(True, 1, True, authority=AUTH), "PD-CH7-008", "Invalid type for boolean key 'bounded': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_008_guidance_resources(True, True, 1, authority=AUTH), "PD-CH7-008", "Invalid type for boolean key 'subordinate_to_policy_and_kernel': expected bool, got int")  # type: ignore[arg-type]
    for a, b, c in [(False, True, True), (True, False, True), (True, True, False)]:
        _assert_fail(evaluate_pd_ch7_008_guidance_resources(a, b, c, authority=AUTH), "PD-CH7-008", "Guidance resource must be versioned, bounded, and subordinate to policy and kernel authorization")
    ok08 = evaluate_pd_ch7_008_guidance_resources(True, True, True, authority=AUTH)
    assert ok08.state == GateState.SATISFIED
    assert ok08.must_id == "PD-CH7-008"
    assert ok08.detail == "Guidance resources versioned, bounded, and properly subordinate"

    # PD-CH7-009
    _assert_fail(evaluate_pd_ch7_009_protocol_idempotent_retries(True, True, conflict_detected=False, authority=None), "PD-CH7-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch7_009_protocol_idempotent_retries(1, True, conflict_detected=False, authority=AUTH), "PD-CH7-009", "Invalid type for boolean key 'idempotent_under_request_identity': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_009_protocol_idempotent_retries(True, True, conflict_detected=1, authority=AUTH), "PD-CH7-009", "Invalid type for boolean key 'conflict_detected': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_009_protocol_idempotent_retries(True, 1, conflict_detected=False, authority=AUTH), "PD-CH7-009", "Invalid type for boolean key 'version_conflict_typed_error': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_009_protocol_idempotent_retries(False, True, conflict_detected=False, authority=AUTH), "PD-CH7-009", "Protocol retry is not idempotent under request identity (principal, method, key, digest)")
    _assert_fail(evaluate_pd_ch7_009_protocol_idempotent_retries(True, False, conflict_detected=True, authority=AUTH), "PD-CH7-009", "Version conflict failed to return typed protocol error")
    ok09 = evaluate_pd_ch7_009_protocol_idempotent_retries(True, False, conflict_detected=False, authority=AUTH)
    assert ok09.state == GateState.SATISFIED
    assert ok09.must_id == "PD-CH7-009"
    assert ok09.detail == "Protocol retries idempotent with typed version conflict handling"

    # PD-CH7-011
    _assert_fail(evaluate_pd_ch7_011_ide_mode_capabilities(True, "E1", authority=None), "PD-CH7-011", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch7_011_ide_mode_capabilities(1, "E1", authority=AUTH), "PD-CH7-011", "Invalid type for boolean key 'host_qualified': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_011_ide_mode_capabilities(False, "E1", authority=AUTH), "PD-CH7-011", "IDE mode host not qualified or invalid capability tier (must declare E0, E1, or E2)")
    _assert_fail(evaluate_pd_ch7_011_ide_mode_capabilities(True, "E9", authority=AUTH), "PD-CH7-011", "IDE mode host not qualified or invalid capability tier (must declare E0, E1, or E2)")
    ok11 = evaluate_pd_ch7_011_ide_mode_capabilities(True, "E2", authority=AUTH)
    assert ok11.state == GateState.SATISFIED
    assert ok11.must_id == "PD-CH7-011"
    assert ok11.detail == "IDE mode qualified with declared capability tier E2"

    # PD-CH7-012
    sb = {
        "task_id": "t1",
        "target_snapshot": VALID_DIGEST,
        "canonical_revision": "rev1",
        "pinned_skill_digests": [VALID_DIGEST],
        "pinned_pack_digests": (VALID_DIGEST,),
    }
    _assert_fail(evaluate_pd_ch7_012_session_identity_bindings(sb, transport_claims_canonical_authority=False, authority=None), "PD-CH7-012", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch7_012_session_identity_bindings(sb, transport_claims_canonical_authority=True, authority=AUTH), "PD-CH7-012", "transport_claims_canonical_authority must be explicitly False")
    _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", "Session identity bindings missing entirely")
    _assert_fail(evaluate_pd_ch7_012_session_identity_bindings("bad", transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", "Session identity bindings must be a Mapping")  # type: ignore[arg-type]
    for f in ("task_id", "target_snapshot", "canonical_revision"):
        _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({**sb, f: None}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", f"Session identity missing required binding: {f}")
        _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({**sb, f: "   "}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", f"Session identity missing required string binding: {f}")
    for bad_snap in (ZERO_DIGEST, UPPER_DIGEST, BAD_PREFIX_DIGEST, "SHA256:" + "a" * 64, "a" * 64 + " "):
        _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({**sb, "target_snapshot": bad_snap}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", "Session identity target_snapshot must not be a zero or malformed digest")
    # Non-sha256 plain label target_snapshot is allowed; zero-digest task_id/canonical_revision kills L266 if-True
    assert evaluate_pd_ch7_012_session_identity_bindings({**sb, "target_snapshot": "snap-label-1", "task_id": ZERO_DIGEST, "canonical_revision": ZERO_DIGEST}, transport_claims_canonical_authority=False, authority=AUTH).state == GateState.SATISFIED
    for f in ("pinned_skill_digests", "pinned_pack_digests"):
        _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({**sb, f: None}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", f"Session identity missing required binding: {f}")
        _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({**sb, f: []}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", f"Session identity {f} must be a non-empty digest collection")
        _assert_fail(evaluate_pd_ch7_012_session_identity_bindings({**sb, f: [ZERO_DIGEST]}, transport_claims_canonical_authority=False, authority=AUTH), "PD-CH7-012", f"Session identity {f}[0] must be a non-zero lowercase canonical sha256 digest")
    ok12 = evaluate_pd_ch7_012_session_identity_bindings(sb, transport_claims_canonical_authority=False, authority=AUTH)
    assert ok12.state == GateState.SATISFIED
    assert ok12.must_id == "PD-CH7-012"
    assert ok12.detail == "Session identity successfully binds task, target snapshot, revision, and digests without transport usurpation"

    # PD-CH7-013
    _assert_fail(evaluate_pd_ch7_013_consequential_developer_actions(True, True, authority=None), "PD-CH7-013", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch7_013_consequential_developer_actions(1, True, authority=AUTH), "PD-CH7-013", "Invalid type for boolean key 'authorization_scope_gate_passed': expected bool, got int")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch7_013_consequential_developer_actions(True, 1, authority=AUTH), "PD-CH7-013", "Invalid type for boolean key 'admissible_observation_emitted': expected bool, got int")  # type: ignore[arg-type]
    for a, b in [(False, True), (True, False)]:
        _assert_fail(evaluate_pd_ch7_013_consequential_developer_actions(a, b, authority=AUTH), "PD-CH7-013", "Consequential developer action failed authorization/scope gate or did not emit admissible observation")
    ok13 = evaluate_pd_ch7_013_consequential_developer_actions(True, True, authority=AUTH)
    assert ok13.state == GateState.SATISFIED
    assert ok13.must_id == "PD-CH7-013"
    assert ok13.detail == "Consequential developer action authorized with admissible observation emitted"

    # Aggregate evaluate_b7_a_gate empty (defaults False), single-flag omissions, and full satisfied
    empty = evaluate_b7_a_gate({}, authority=AUTH)
    assert set(empty.keys()) == {"PD-CH7-016", "PD-CH7-008", "PD-CH7-009", "PD-CH7-011", "PD-CH7-012", "PD-CH7-013"}
    assert all(v.state == GateState.MISSING for v in empty.values())
    assert empty["PD-CH7-008"].detail == "Guidance resource must be versioned, bounded, and subordinate to policy and kernel authorization"
    assert empty["PD-CH7-009"].detail == "Invalid type for boolean key 'version_conflict_typed_error': expected bool, got NoneType"
    assert empty["PD-CH7-011"].detail == "IDE mode host not qualified or invalid capability tier (must declare E0, E1, or E2)"
    assert empty["PD-CH7-012"].detail == "Session identity bindings missing entirely"
    assert empty["PD-CH7-013"].detail == "Consequential developer action failed authorization/scope gate or did not emit admissible observation"

    for k in ("versioned", "bounded", "subordinate_to_policy_and_kernel"):
        p = {"versioned": True, "bounded": True, "subordinate_to_policy_and_kernel": True}
        del p[k]
        assert evaluate_b7_a_gate(p, authority=AUTH)["PD-CH7-008"].state == GateState.MISSING
    assert evaluate_b7_a_gate({"version_conflict_typed_error": False}, authority=AUTH)["PD-CH7-009"].detail == "Protocol retry is not idempotent under request identity (principal, method, key, digest)"
    assert evaluate_b7_a_gate({"idempotent_under_request_identity": True, "version_conflict_typed_error": False}, authority=AUTH)["PD-CH7-009"].state == GateState.SATISFIED
    assert evaluate_b7_a_gate({"idempotent_under_request_identity": True, "version_conflict_typed_error": False, "conflict_detected": True}, authority=AUTH)["PD-CH7-009"].state == GateState.MISSING
    assert evaluate_b7_a_gate({"declared_tier": "E1"}, authority=AUTH)["PD-CH7-011"].state == GateState.MISSING
    assert evaluate_b7_a_gate({"session_bindings": sb}, authority=AUTH)["PD-CH7-012"].state == GateState.SATISFIED
    assert evaluate_b7_a_gate({"session_bindings": sb, "transport_claims_canonical_authority": True}, authority=AUTH)["PD-CH7-012"].state == GateState.MISSING
    for k in ("authorization_scope_gate_passed", "admissible_observation_emitted"):
        p = {"authorization_scope_gate_passed": True, "admissible_observation_emitted": True}
        del p[k]
        assert evaluate_b7_a_gate(p, authority=AUTH)["PD-CH7-013"].state == GateState.MISSING

    full = evaluate_b7_a_gate(
        {
            "request": req,
            "response": resp,
            "versioned": True,
            "bounded": True,
            "subordinate_to_policy_and_kernel": True,
            "idempotent_under_request_identity": True,
            "version_conflict_typed_error": True,
            "conflict_detected": True,
            "host_qualified": True,
            "declared_tier": "E0",
            "session_bindings": sb,
            "transport_claims_canonical_authority": False,
            "authorization_scope_gate_passed": True,
            "admissible_observation_emitted": True,
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH7-016", "PD-CH7-008", "PD-CH7-009", "PD-CH7-011", "PD-CH7-012", "PD-CH7-013"}
    assert all(v.state == GateState.SATISFIED for v in full.values())
    # Default-False & explicit-True forwarding checks in aggregate evaluate_b5_gate
    assert evaluate_b5_gate({"prevention_claimed": True, "inside_qualified_enforcement_boundary": True}, authority=AUTH)["PD-CH8-008"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"prevention_claimed": True, "inside_qualified_enforcement_boundary": True, "is_native_ide_activity": True}, authority=AUTH)["PD-CH8-008"].state == GateState.MISSING
    for k in ("target_verified", "kernel_release_authority", "rollback_evidence_preserved"):
        p = {"target_verified": True, "kernel_release_authority": True, "rollback_evidence_preserved": True}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-009"].state == GateState.MISSING
    for k in ("re_snapshot_taken", "digest_comparison_passed"):
        p = {"out_of_band_edits_detected": True, "re_snapshot_taken": True, "digest_comparison_passed": True}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-010"].state == GateState.MISSING
    p11_keys = ("dependencies_satisfied", "canonical_delta_order", "overlapping_writes_serialized", "target_identity_match", "all_task_verification_pass")
    for k in p11_keys:
        p = {x: True for x in p11_keys}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-011"].state == GateState.MISSING
    assert evaluate_b5_gate({"discloses_coverage": True, "discloses_freshness": True}, authority=AUTH)["PD-CH8-012"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"discloses_coverage": True, "discloses_freshness": True, "unresolved_symbol_present": True}, authority=AUTH)["PD-CH8-012"].state == GateState.MISSING
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True}, authority=AUTH)["PD-CH8-013"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True, "second_ledger_active": True}, authority=AUTH)["PD-CH8-013"].state == GateState.MISSING
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True, "model_reported_only_cost": True}, authority=AUTH)["PD-CH8-013"].state == GateState.MISSING


# =============================================================================
# threat_eval_regression_gate
# =============================================================================


def test_threat_eval_regression_gate_all_functions_and_aggregate() -> None:
    assert REQUIRED_THREAT_FIELDS == frozenset({"attack", "boundary", "prevention_or_detection", "containment", "mapped_fixture"})
    assert REQUIRED_EVAL_RUN_BINDINGS == frozenset({"benchmark_task_revision", "target", "policy", "model_worker_runtime", "ground_truth_audit_label"})
    assert REQUIRED_METRIC_REPORT_FIELDS == frozenset({"denominator", "observation_window", "stratum", "exclusions", "uncertainty"})

    # PD-CH9-008
    tr = {k: "val" for k in REQUIRED_THREAT_FIELDS}
    _assert_fail(evaluate_pd_ch9_008_threat_coverage(tr, authority=None), "PD-CH9-008", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_008_threat_coverage({}, authority=AUTH), "PD-CH9-008", "Threat record missing or improperly treating absence of findings as pass")
    _assert_fail(evaluate_pd_ch9_008_threat_coverage(tr, absence_of_findings_as_pass=True, authority=AUTH), "PD-CH9-008", "Threat record missing or improperly treating absence of findings as pass")
    for k in sorted(REQUIRED_THREAT_FIELDS):
        _assert_fail(evaluate_pd_ch9_008_threat_coverage({**tr, k: ""}, authority=AUTH), "PD-CH9-008", f"Threat record missing required field: {k}")
        _assert_fail(evaluate_pd_ch9_008_threat_coverage({**tr, k: None}, authority=AUTH), "PD-CH9-008", f"Threat record missing required field: {k}")
    ok08 = evaluate_pd_ch9_008_threat_coverage(tr, authority=AUTH)
    assert ok08.state == GateState.SATISFIED
    assert ok08.must_id == "PD-CH9-008"
    assert ok08.detail == "Threat coverage verified with attack, boundary, containment, and mapped fixture"

    # PD-CH9-009 (covers CF M0058 line 122)
    ev = {k: "val" for k in REQUIRED_EVAL_RUN_BINDINGS}
    _assert_fail(evaluate_pd_ch9_009_eval_run_bindings(ev, authority=None), "PD-CH9-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_009_eval_run_bindings(None, authority=AUTH), "PD-CH9-009", "Evaluation run record missing entirely")
    for k in sorted(REQUIRED_EVAL_RUN_BINDINGS):
        _assert_fail(evaluate_pd_ch9_009_eval_run_bindings({**ev, k: ""}, authority=AUTH), "PD-CH9-009", f"Evaluation run missing required binding: {k}")
        _assert_fail(evaluate_pd_ch9_009_eval_run_bindings({**ev, k: []}, authority=AUTH), "PD-CH9-009", f"Evaluation run missing required binding: {k}")
    # Single-char string has len==1 (kills len_off_by_one len()==0 -> len()==-1 / 1)
    assert evaluate_pd_ch9_009_eval_run_bindings({**ev, "target": "x"}, authority=AUTH).state == GateState.SATISFIED
    ok09 = evaluate_pd_ch9_009_eval_run_bindings(ev, authority=AUTH)
    assert ok09.state == GateState.SATISFIED
    assert ok09.must_id == "PD-CH9-009"
    assert ok09.detail == "Evaluation run fully binds revision, target, policy, runtime, and audit label"

    # PD-CH9-010
    _assert_fail(evaluate_pd_ch9_010_promotion_blockers(False, False, authority=None), "PD-CH9-010", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_010_promotion_blockers(True, False, authority=AUTH), "PD-CH9-010", "Promotion blocked due to critical regression or unqualified data handling")
    _assert_fail(evaluate_pd_ch9_010_promotion_blockers(False, True, authority=AUTH), "PD-CH9-010", "Promotion blocked due to critical regression or unqualified data handling")
    _assert_fail(evaluate_pd_ch9_010_promotion_blockers(0, False, authority=AUTH), "PD-CH9-010", "Promotion blocker evidence omitted, incomplete, or invalid type")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch9_010_promotion_blockers(False, 0, authority=AUTH), "PD-CH9-010", "Promotion blocker evidence omitted, incomplete, or invalid type")  # type: ignore[arg-type]
    ok10 = evaluate_pd_ch9_010_promotion_blockers(False, False, authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.must_id == "PD-CH9-010"
    assert ok10.detail == "Zero critical regressions and qualified data handling confirmed"

    # PD-CH9-003
    _assert_fail(evaluate_pd_ch9_003_security_promotion_gate(False, False, False, authority=None), "PD-CH9-003", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_003_security_promotion_gate(True, False, False, authority=AUTH), "PD-CH9-003", "Security critical regression detected on promotion (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_003_security_promotion_gate(False, True, False, authority=AUTH), "PD-CH9-003", "Mismatched environment/runner identity receipt")
    _assert_fail(evaluate_pd_ch9_003_security_promotion_gate(False, False, True, authority=AUTH), "PD-CH9-003", "Sandbox or trust-root verification failure (action_result: BLOCKED)")
    for idx in range(3):
        args = [False, False, False]
        args[idx] = 0  # type: ignore[call-overload]
        _assert_fail(evaluate_pd_ch9_003_security_promotion_gate(*args, authority=AUTH), "PD-CH9-003", "Security promotion evidence omitted, incomplete, or invalid type")
    ok03 = evaluate_pd_ch9_003_security_promotion_gate(False, False, False, authority=AUTH)
    assert ok03.state == GateState.SATISFIED
    assert ok03.must_id == "PD-CH9-003"
    assert ok03.detail == "Security scan, runner environment, and sandbox trust-root verified clean"

    # PD-CH9-004
    mr = {"denominator": 100, "observation_window": "7d", "stratum": "py", "exclusions": [], "uncertainty": "±1%"}
    _assert_fail(evaluate_pd_ch9_004_metric_reporting_integrity(mr, authority=None), "PD-CH9-004", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_004_metric_reporting_integrity({}, authority=AUTH), "PD-CH9-004", "Metric report missing entirely")
    _assert_fail(evaluate_pd_ch9_004_metric_reporting_integrity({**mr, "denominator": 0}, authority=AUTH), "PD-CH9-004", "Zero sample or omitted denominator in metric report")
    _assert_fail(evaluate_pd_ch9_004_metric_reporting_integrity({**mr, "denominator": None}, authority=AUTH), "PD-CH9-004", "Zero sample or omitted denominator in metric report")
    for k in sorted(REQUIRED_METRIC_REPORT_FIELDS - {"denominator"}):
        _assert_fail(evaluate_pd_ch9_004_metric_reporting_integrity({**mr, k: None}, authority=AUTH), "PD-CH9-004", f"Metric report missing required field: {k}")
    ok04 = evaluate_pd_ch9_004_metric_reporting_integrity(mr, authority=AUTH)
    assert ok04.state == GateState.SATISFIED
    assert ok04.must_id == "PD-CH9-004"
    assert ok04.detail == "Metric report contains denominator, window, stratum, exclusions, and uncertainty"

    # PD-CH9-005
    _assert_fail(evaluate_pd_ch9_005_data_retention_policy(True, True, recorded_action=True, authority=None), "PD-CH9-005", "Caller lacks qualified evaluator authority")
    for a, b, c in [(1, True, True), (False, True, True), (True, 1, True), (True, False, True), (True, True, 1), (True, True, False)]:
        _assert_fail(evaluate_pd_ch9_005_data_retention_policy(a, b, recorded_action=c, authority=AUTH), "PD-CH9-005", "Artifact beyond retention limit or data access without policy reference or unrecorded action")  # type: ignore[arg-type]
    ok05 = evaluate_pd_ch9_005_data_retention_policy(True, True, recorded_action=True, authority=AUTH)
    assert ok05.state == GateState.SATISFIED
    assert ok05.must_id == "PD-CH9-005"
    assert ok05.detail == "Data access within versioned retention limit with recorded action"

    # Aggregate evaluate_b9_a_gate: non-mapping containing key names kills if-not-isinstance->if-False!
    non_map = evaluate_b9_a_gate("threat_record eval_run critical_regression failed_security_scan metric_report within_retention_limit", authority=AUTH)  # type: ignore[arg-type]
    assert non_map["PD-CH9-008"].detail == "Payload missing required key: threat_record"
    empty = evaluate_b9_a_gate({}, authority=AUTH)
    assert set(empty.keys()) == {"PD-CH9-008", "PD-CH9-009", "PD-CH9-010", "PD-CH9-003", "PD-CH9-004", "PD-CH9-005"}
    _assert_fail(empty["PD-CH9-008"], "PD-CH9-008", "Payload missing required key: threat_record")
    _assert_fail(empty["PD-CH9-009"], "PD-CH9-009", "Payload missing required key: eval_run")
    _assert_fail(empty["PD-CH9-010"], "PD-CH9-010", "Payload missing required keys: critical_regression / unqualified_data_handling")
    _assert_fail(empty["PD-CH9-003"], "PD-CH9-003", "Payload missing required security promotion gate keys")
    _assert_fail(empty["PD-CH9-004"], "PD-CH9-004", "Payload missing required key: metric_report")
    _assert_fail(empty["PD-CH9-005"], "PD-CH9-005", "Payload missing required data retention keys")

    for key, gate in [
        ("critical_regression", "PD-CH9-010"),
        ("unqualified_data_handling", "PD-CH9-010"),
        ("failed_security_scan", "PD-CH9-003"),
        ("environment_mismatch", "PD-CH9-003"),
        ("sandbox_trust_root_failure", "PD-CH9-003"),
        ("within_retention_limit", "PD-CH9-005"),
        ("has_policy_reference", "PD-CH9-005"),
    ]:
        out = evaluate_b9_a_gate({key: False}, authority=AUTH)
        assert out[gate].detail != empty[gate].detail

    full = evaluate_b9_a_gate(
        {
            "threat_record": tr,
            "eval_run": ev,
            "critical_regression": False,
            "unqualified_data_handling": False,
            "failed_security_scan": False,
            "environment_mismatch": False,
            "sandbox_trust_root_failure": False,
            "metric_report": mr,
            "within_retention_limit": True,
            "has_policy_reference": True,
            "recorded_action": True,
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH9-008", "PD-CH9-009", "PD-CH9-010", "PD-CH9-003", "PD-CH9-004", "PD-CH9-005"}
    assert all(v.state == GateState.SATISFIED for v in full.values())
    assert evaluate_b9_a_gate({"threat_record": tr, "absence_of_findings_as_pass": True}, authority=AUTH)["PD-CH9-008"].state == GateState.MISSING
    # Default-False & explicit-True forwarding checks in aggregate evaluate_b5_gate
    assert evaluate_b5_gate({"prevention_claimed": True, "inside_qualified_enforcement_boundary": True}, authority=AUTH)["PD-CH8-008"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"prevention_claimed": True, "inside_qualified_enforcement_boundary": True, "is_native_ide_activity": True}, authority=AUTH)["PD-CH8-008"].state == GateState.MISSING
    for k in ("target_verified", "kernel_release_authority", "rollback_evidence_preserved"):
        p = {"target_verified": True, "kernel_release_authority": True, "rollback_evidence_preserved": True}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-009"].state == GateState.MISSING
    for k in ("re_snapshot_taken", "digest_comparison_passed"):
        p = {"out_of_band_edits_detected": True, "re_snapshot_taken": True, "digest_comparison_passed": True}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-010"].state == GateState.MISSING
    p11_keys = ("dependencies_satisfied", "canonical_delta_order", "overlapping_writes_serialized", "target_identity_match", "all_task_verification_pass")
    for k in p11_keys:
        p = {x: True for x in p11_keys}
        del p[k]
        assert evaluate_b5_gate(p, authority=AUTH)["PD-CH8-011"].state == GateState.MISSING
    assert evaluate_b5_gate({"discloses_coverage": True, "discloses_freshness": True}, authority=AUTH)["PD-CH8-012"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"discloses_coverage": True, "discloses_freshness": True, "unresolved_symbol_present": True}, authority=AUTH)["PD-CH8-012"].state == GateState.MISSING
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True}, authority=AUTH)["PD-CH8-013"].state == GateState.SATISFIED
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True, "second_ledger_active": True}, authority=AUTH)["PD-CH8-013"].state == GateState.MISSING
    assert evaluate_b5_gate({"budget_exhausted": False, "authoritative_host_cost": True, "model_reported_only_cost": True}, authority=AUTH)["PD-CH8-013"].state == GateState.MISSING
