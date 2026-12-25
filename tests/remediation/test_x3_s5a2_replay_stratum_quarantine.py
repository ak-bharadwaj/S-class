"""X3 Session S5a-2 behavioral kill tests for replay, stratum_sampling_compatibility, knowledge_package_quarantine."""
from __future__ import annotations

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product.gate import GateState
from sclass.product.knowledge_package_quarantine import (
    REQUIRED_PACKAGE_METADATA_FIELDS,
    evaluate_b6_a_gate,
    evaluate_pd_ch6_007_package_metadata,
    evaluate_pd_ch6_008_precedence_and_conflicts,
    evaluate_pd_ch6_009_lifecycle_projection,
    evaluate_pd_ch6_010_quarantine_conditions,
    evaluate_pd_ch6_011_license_provenance_verification,
    evaluate_pd_ch6_012_steppack_digest_pinning,
)
from sclass.product.replay import (
    evaluate_ch2_064_replay_invalidation,
    evaluate_ch2_065_lifecycle_proof,
    evaluate_replay_gate,
)
from sclass.product.stratum_sampling_compatibility import (
    REQUIRED_AUDIT_EXPORT_FIELDS,
    REQUIRED_COMPATIBILITY_FIELDS,
    VALID_FACT_CLASSIFICATIONS,
    VALID_ROADMAP_HORIZONS,
    evaluate_b9_b_gate,
    evaluate_pd_ch10_008_explicit_compatibility,
    evaluate_pd_ch10_009_audit_export_bindings,
    evaluate_pd_ch10_010_roadmap_integrity,
    evaluate_pd_ch10_011_fact_classification,
    evaluate_pd_ch9_006_stratum_sampling_promotion,
    evaluate_pd_ch9_007_secret_egress_claims,
)

AUTH = QUALIFIED_EVALUATOR_BOUNDARY


def _assert_fail(res, must_id: str, detail: str, failures=None) -> None:
    assert res.state == GateState.MISSING
    assert res.must_id == must_id
    assert res.detail == detail
    if failures is not None:
        assert res.failures == failures


# =============================================================================
# replay
# =============================================================================


def test_replay_all_functions_and_routing() -> None:
    # PD-CH2-064 (covers cov exc L39, CF M0026 L61)
    _assert_fail(evaluate_ch2_064_replay_invalidation({}, caller_authority=None), "PD-CH2-064", "Unauthorized replay evaluation: caller_authority must be QUALIFIED_EVALUATOR", ["MISSING[PD-CH2-064]"])
    _assert_fail(evaluate_ch2_064_replay_invalidation("bad", caller_authority=AUTH), "PD-CH2-064", "Payload must be a mapping", ["MISSING[PD-CH2-064]"])  # type: ignore[arg-type]
    for bad_dep in (None, 123, "", "   "):
        _assert_fail(evaluate_ch2_064_replay_invalidation({"dependency_set_digest": bad_dep}, caller_authority=AUTH), "PD-CH2-064", "dependency_set_digest is absent or invalid type", ["MISSING[PD-CH2-064]"])
    _assert_fail(evaluate_ch2_064_replay_invalidation({"dependency_set_digest": "d", "earliest_affected_phase": "P2"}, caller_authority=AUTH), "PD-CH2-064", "earliest_affected_phase or replay_start_phase is absent after invalidation", ["MISSING[PD-CH2-064]"])
    _assert_fail(evaluate_ch2_064_replay_invalidation({"dependency_set_digest": "d", "replay_start_phase": "P2"}, caller_authority=AUTH), "PD-CH2-064", "earliest_affected_phase or replay_start_phase is absent after invalidation", ["MISSING[PD-CH2-064]"])
    _assert_fail(evaluate_ch2_064_replay_invalidation({"dependency_set_digest": "d", "earliest_affected_phase": "P2", "replay_start_phase": "P4"}, caller_authority=AUTH), "PD-CH2-064", "Replay start phase (P4) does not equal earliest affected phase (P2); stale downstream work cannot be skipped", ["MISSING[PD-CH2-064]"])
    ok64 = evaluate_ch2_064_replay_invalidation({"dependency_set_digest": "d", "earliest_affected_phase": "P2", "replay_start_phase": "P2"}, caller_authority=AUTH)
    assert ok64.state == GateState.SATISFIED
    assert ok64.explain == {"earliest_affected_phase": "P2", "replay_start_phase": "P2"}

    # PD-CH2-065 (covers cov exc L140/L151, CF M0085 L136)
    base = {
        "example_preconditions": {"k": "v"},
        "bound_input_digests": ["sha256:a"],
        "expected_gate_output": "SATISFIED",
        "evaluator_record_ref": "rec-1",
    }
    good_rec = {"status": "VERIFIED", "evaluator_record_ref": "rec-1", "gate_output": "SATISFIED"}
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=None), "PD-CH2-065", "Unauthorized lifecycle proof evaluation: caller_authority must be QUALIFIED_EVALUATOR", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof("bad", caller_authority=AUTH), "PD-CH2-065", "Payload must be a mapping, got str", ["MISSING[PD-CH2-065]"])  # type: ignore[arg-type]
    for bad in (None, {}, [], "str"):
        _assert_fail(evaluate_ch2_065_lifecycle_proof({**base, "example_preconditions": bad}, caller_authority=AUTH), "PD-CH2-065", "example_preconditions is absent or malformed", ["MISSING[PD-CH2-065]"])
    for bad in (None, [], "d", ["  "], [123]):
        _assert_fail(evaluate_ch2_065_lifecycle_proof({**base, "bound_input_digests": bad}, caller_authority=AUTH), "PD-CH2-065", "bound_input_digests is absent or malformed", ["MISSING[PD-CH2-065]"])
    for bad in (None, "", "  ", 123):
        _assert_fail(evaluate_ch2_065_lifecycle_proof({**base, "expected_gate_output": bad}, caller_authority=AUTH), "PD-CH2-065", "expected_gate_output is absent; prose-only examples are not proof", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof({**base, "expected_gate_output": "BOGUS"}, caller_authority=AUTH), "PD-CH2-065", "expected_gate_output 'BOGUS' is outside closed gate vocabulary", ["MISSING[PD-CH2-065]"])

    # Failure route validation for MISSING and BLOCKED_ON_HUMAN
    _assert_fail(
        evaluate_ch2_065_lifecycle_proof({**base, "expected_gate_output": "MISSING[PD-X]", "failure_route": "OTHER"}, caller_authority=AUTH),
        "PD-CH2-065",
        "failure_route (OTHER) does not match expected failure output (MISSING[PD-X])",
        ["MISSING[PD-CH2-065]"],
    )
    _assert_fail(
        evaluate_ch2_065_lifecycle_proof({**base, "expected_gate_output": "MISSING[PD-X]", "failure_route": None}, caller_authority=AUTH),
        "PD-CH2-065",
        "failure_route (None) does not match expected failure output (MISSING[PD-X])",
        ["MISSING[PD-CH2-065]"],
    )
    assert evaluate_ch2_065_lifecycle_proof(
        {**base, "expected_gate_output": "BLOCKED_ON_HUMAN[X]", "failure_route": "BLOCKED_ON_HUMAN"},
        caller_authority=AUTH,
        record_verifier={"rec-1": {**good_rec, "gate_output": "BLOCKED_ON_HUMAN[X]"}},
    ).state == GateState.SATISFIED
    assert evaluate_ch2_065_lifecycle_proof(
        {**base, "expected_gate_output": "MISSING[PD-X]", "failure_route": "MISSING[PD-X]"},
        caller_authority=AUTH,
        record_verifier=lambda ref: {**good_rec, "gate_output": "MISSING[PD-X]"},
    ).state == GateState.SATISFIED

    # Forged / agent ref
    for bad in (None, "", 123, "forged", "my-AGENT-ref"):
        _assert_fail(evaluate_ch2_065_lifecycle_proof({**base, "evaluator_record_ref": bad}, caller_authority=AUTH), "PD-CH2-065", "evaluator_record_ref is absent or forged; agent self-assertion has no proof authority", ["MISSING[PD-CH2-065]"])

    # Missing verifier / exception / invalid record
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH), "PD-CH2-065", "Authority-backed record_verifier is required: payload records and caller claims are not proof", ["MISSING[PD-CH2-065]"])

    def _boom(_ref):
        raise RuntimeError("boom")

    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier=_boom), "PD-CH2-065", "Record verifier raised exception: boom", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={}), "PD-CH2-065", "Missing or unverified canonical evaluator record: verifier returned empty or invalid record", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": "bad"}), "PD-CH2-065", "Missing or unverified canonical evaluator record: verifier returned empty or invalid record", ["MISSING[PD-CH2-065]"])  # type: ignore[dict-item]
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {**good_rec, "status": "PENDING"}}), "PD-CH2-065", "Canonical record has unverified status: PENDING", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {"status": "VERIFIED", "gate_output": "SATISFIED"}}), "PD-CH2-065", "Canonical record is missing or has empty evaluator_record_ref", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {**good_rec, "evaluator_record_ref": "other"}}), "PD-CH2-065", "Record reference mismatch: claimed rec-1 vs record other", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {"status": "VERIFIED", "evaluator_record_ref": "rec-1", "gate_output": "  "}}), "PD-CH2-065", "Canonical record is missing or has empty gate_output", ["MISSING[PD-CH2-065]"])
    _assert_fail(evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {**good_rec, "gate_output": "MISSING[X]"}}), "PD-CH2-065", "Verified record output 'MISSING[X]' contradicts claimed expected output 'SATISFIED'", ["MISSING[PD-CH2-065]"])

    # Alternate record field names & enum value
    assert evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {"status": "VERIFIED", "record_ref": "rec-1", "output_state": "SATISFIED"}}).state == GateState.SATISFIED
    ok65 = evaluate_ch2_065_lifecycle_proof(base, caller_authority=AUTH, record_verifier={"rec-1": {"status": "VERIFIED", "ref": "rec-1", "state": GateState.SATISFIED}})
    assert ok65.state == GateState.SATISFIED
    assert ok65.explain == {"expected_gate_output": "SATISFIED", "evaluator_record_ref": "rec-1", "canonical_record_verified": True}

    # evaluate_replay_gate routing (covers cov exc L264-L277)
    _assert_fail(evaluate_replay_gate("bad", caller_authority=AUTH), "PD-CH2-064", "Unrecognized replay payload schema", ["MISSING[PD-CH2-064]"])  # type: ignore[arg-type]
    _assert_fail(evaluate_replay_gate({}, caller_authority=AUTH), "PD-CH2-064", "Unrecognized replay payload schema", ["MISSING[PD-CH2-064]"])
    # Explicit must_id overrides heuristic routing (kills M0209..M0219!)
    assert evaluate_replay_gate({"must_id": "PD-CH2-064", "example_preconditions": {"a": 1}, "dependency_set_digest": "d", "earliest_affected_phase": "P1", "replay_start_phase": "P1"}, caller_authority=AUTH).state == GateState.SATISFIED
    assert evaluate_replay_gate({"must_id": "PD-CH2-064", "example_preconditions": {"a": 1}}, caller_authority=AUTH).must_id == "PD-CH2-064"
    assert evaluate_replay_gate({"must_id": "PD-CH2-065", "earliest_affected_phase": "P1", **base}, caller_authority=AUTH, record_verifier={"rec-1": good_rec}).state == GateState.SATISFIED
    assert evaluate_replay_gate({"must_id": "PD-CH2-065", "earliest_affected_phase": "P1"}, caller_authority=AUTH).must_id == "PD-CH2-065"
    assert evaluate_replay_gate({"earliest_affected_phase": "P1"}, caller_authority=AUTH).detail == "dependency_set_digest is absent or invalid type"
    assert evaluate_replay_gate({"replay_start_phase": "P1"}, caller_authority=AUTH).detail == "dependency_set_digest is absent or invalid type"
    assert evaluate_replay_gate({"example_preconditions": {"a": 1}}, caller_authority=AUTH).detail == "bound_input_digests is absent or malformed"
    assert evaluate_replay_gate({"evaluator_record_ref": "rec-1"}, caller_authority=AUTH).detail == "example_preconditions is absent or malformed"


# =============================================================================
# stratum_sampling_compatibility
# =============================================================================


def test_stratum_sampling_compatibility_all_functions_and_aggregate() -> None:
    assert VALID_ROADMAP_HORIZONS == frozenset({"H0", "H1", "H2", "H3", "H4", "H5", "H6", "H7"})
    assert VALID_FACT_CLASSIFICATIONS == frozenset({"keep", "replace", "retire", "qualify"})
    assert REQUIRED_AUDIT_EXPORT_FIELDS == frozenset({"sequence_range", "digests", "gate_inputs_outputs", "declarations"})
    assert REQUIRED_COMPATIBILITY_FIELDS == frozenset({"kernel_version", "protocol_version", "schema_version", "adapter_version", "pack_version"})

    # PD-CH9-006
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": 100}, authority=None), "PD-CH9-006", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(True, {"s1": 100}, authority=AUTH), "PD-CH9-006", "false_completion_worsened must be explicitly False (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(None, {"s1": 100}, authority=AUTH), "PD-CH9-006", "false_completion_worsened must be explicitly False (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {}, authority=AUTH), "PD-CH9-006", "Zero registered strata provided (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": 100}, minimum_per_stratum=99, authority=AUTH), "PD-CH9-006", "Caller minimum_per_stratum 99 violates pinned policy minimum 100 (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": 100}, minimum_per_stratum=True, authority=AUTH), "PD-CH9-006", "Caller minimum_per_stratum True violates pinned policy minimum 100 (action_result: BLOCKED)")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": 99}, minimum_per_stratum=100, authority=AUTH), "PD-CH9-006", "Stratum s1 has 99 paired tasks, below minimum 100 (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": 119}, minimum_per_stratum=120, authority=AUTH), "PD-CH9-006", "Stratum s1 has 119 paired tasks, below minimum 120 (action_result: BLOCKED)")
    _assert_fail(evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": True}, minimum_per_stratum=100, authority=AUTH), "PD-CH9-006", "Stratum s1 has True paired tasks, below minimum 100 (action_result: BLOCKED)")  # type: ignore[dict-item]
    ok06 = evaluate_pd_ch9_006_stratum_sampling_promotion(False, {"s1": 100}, authority=AUTH)
    assert ok06.state == GateState.SATISFIED
    assert ok06.must_id == "PD-CH9-006"
    assert ok06.detail == "False-completion rate not worsened and all strata meet minimum paired task threshold"

    # PD-CH9-007
    _assert_fail(evaluate_pd_ch9_007_secret_egress_claims(True, unqualified_scanner_or_native_host_write=False, authority=None), "PD-CH9-007", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch9_007_secret_egress_claims(True, unqualified_scanner_or_native_host_write=True, authority=AUTH), "PD-CH9-007", "unqualified_scanner_or_native_host_write must be explicitly False")
    _assert_fail(evaluate_pd_ch9_007_secret_egress_claims(1, unqualified_scanner_or_native_host_write=False, authority=AUTH), "PD-CH9-007", "Arguments must be exact bool")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch9_007_secret_egress_claims(False, unqualified_scanner_or_native_host_write=False, authority=AUTH), "PD-CH9-007", "Unqualified egress scanner, native host write, or missing qualified receipt on launched worker")
    ok07 = evaluate_pd_ch9_007_secret_egress_claims(True, unqualified_scanner_or_native_host_write=False, authority=AUTH)
    assert ok07.state == GateState.SATISFIED
    assert ok07.must_id == "PD-CH9-007"
    assert ok07.detail == "Secret-egress controls backed by qualified receipt on launched worker"

    # PD-CH10-008
    cm = {k: "1.0" for k in REQUIRED_COMPATIBILITY_FIELDS}
    _assert_fail(evaluate_pd_ch10_008_explicit_compatibility(cm, unsupported_pair_present=False, authority=None), "PD-CH10-008", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch10_008_explicit_compatibility(cm, unsupported_pair_present=True, authority=AUTH), "PD-CH10-008", "unsupported_pair_present must be explicitly False")
    _assert_fail(evaluate_pd_ch10_008_explicit_compatibility({}, unsupported_pair_present=False, authority=AUTH), "PD-CH10-008", "Compatibility matrix missing or unsupported version pair detected")
    for k in sorted(REQUIRED_COMPATIBILITY_FIELDS):
        c2 = {kk: vv for kk, vv in cm.items() if kk != k}
        _assert_fail(evaluate_pd_ch10_008_explicit_compatibility(c2, unsupported_pair_present=False, authority=AUTH), "PD-CH10-008", f"Compatibility matrix missing required version field: {k}")
    ok08 = evaluate_pd_ch10_008_explicit_compatibility(cm, unsupported_pair_present=False, authority=AUTH)
    assert ok08.state == GateState.SATISFIED
    assert ok08.must_id == "PD-CH10-008"
    assert ok08.detail == "Compatibility explicitly declared and verified across all subsystems"

    # PD-CH10-009
    ae = {k: "x" for k in REQUIRED_AUDIT_EXPORT_FIELDS}
    _assert_fail(evaluate_pd_ch10_009_audit_export_bindings(ae, authority=None), "PD-CH10-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch10_009_audit_export_bindings(None, authority=AUTH), "PD-CH10-009", "Audit export payload missing entirely")
    for k in sorted(REQUIRED_AUDIT_EXPORT_FIELDS):
        _assert_fail(evaluate_pd_ch10_009_audit_export_bindings({**ae, k: ""}, authority=AUTH), "PD-CH10-009", f"Audit export missing required field: {k}")
        _assert_fail(evaluate_pd_ch10_009_audit_export_bindings({**ae, k: None}, authority=AUTH), "PD-CH10-009", f"Audit export missing required field: {k}")
    ok09 = evaluate_pd_ch10_009_audit_export_bindings(ae, authority=AUTH)
    assert ok09.state == GateState.SATISFIED
    assert ok09.must_id == "PD-CH10-009"
    assert ok09.detail == "Audit export fully binds sequence range, digests, gate I/O, and declarations"

    # PD-CH10-010 (covers CF M0146/M0148 line 263)
    cap = {"id": "cap1", "horizon": "H0", "dependency": "dep1", "exit_test": "t1"}
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([cap], authority=None), "PD-CH10-010", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([], authority=AUTH), "PD-CH10-010", "Roadmap capability list missing or empty")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([{"horizon": "H9", "dependency": "d", "exit_test": "t"}], authority=AUTH), "PD-CH10-010", "Capability unknown has invalid horizon H9 (must be H0-H7)")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([{"id": "c0", "horizon": "H9", "dependency": "d", "exit_test": "t"}], authority=AUTH), "PD-CH10-010", "Capability c0 has invalid horizon H9 (must be H0-H7)")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([{"horizon": "H0", "exit_test": "t"}], authority=AUTH), "PD-CH10-010", "Capability unknown missing dependency or exit test")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([{"id": "c1", "horizon": "H0", "dependency": "d"}], authority=AUTH), "PD-CH10-010", "Capability c1 missing dependency or exit test")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([{"horizon": "H0", "dependency": "d", "exit_test": "t", "planning_claimed_as_implemented": True}], authority=AUTH), "PD-CH10-010", "Capability unknown improperly represents planning as implemented")
    _assert_fail(evaluate_pd_ch10_010_roadmap_integrity([{"id": "c2", "horizon": "H0", "dependency": "d", "exit_test": "t", "planning_claimed_as_implemented": True}], authority=AUTH), "PD-CH10-010", "Capability c2 improperly represents planning as implemented")
    ok10 = evaluate_pd_ch10_010_roadmap_integrity([cap], authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.must_id == "PD-CH10-010"
    assert ok10.detail == "Roadmap conforms to H0-H7 with valid dependencies, exit tests, and honest implementation status"

    # PD-CH10-011 (covers CF M0194 line 311)
    fact = {"id": "f1", "classification": "keep", "evidence_ref": "ev-1"}
    _assert_fail(evaluate_pd_ch10_011_fact_classification([fact], authority=None), "PD-CH10-011", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch10_011_fact_classification([], authority=AUTH), "PD-CH10-011", "Implementation facts list empty or missing")
    _assert_fail(evaluate_pd_ch10_011_fact_classification([{"classification": "drop", "evidence_ref": "ev-1"}], authority=AUTH), "PD-CH10-011", "Fact unknown has invalid classification drop")
    _assert_fail(evaluate_pd_ch10_011_fact_classification([{"id": "fx", "classification": "drop", "evidence_ref": "ev-1"}], authority=AUTH), "PD-CH10-011", "Fact fx has invalid classification drop")
    _assert_fail(evaluate_pd_ch10_011_fact_classification([{"classification": "keep"}], authority=AUTH), "PD-CH10-011", "Fact unknown neither evidence-backed nor explicitly UNVERIFIED")
    _assert_fail(evaluate_pd_ch10_011_fact_classification([{"id": "fy", "classification": "keep"}], authority=AUTH), "PD-CH10-011", "Fact fy neither evidence-backed nor explicitly UNVERIFIED")
    assert evaluate_pd_ch10_011_fact_classification([{"id": "f2", "classification": "qualify", "unverified": True}], authority=AUTH).state == GateState.SATISFIED
    ok11 = evaluate_pd_ch10_011_fact_classification([fact], authority=AUTH)
    assert ok11.state == GateState.SATISFIED
    assert ok11.must_id == "PD-CH10-011"
    assert ok11.detail == "All implementation facts properly classified and evidence-backed or UNVERIFIED"

    # Aggregate evaluate_b9_b_gate: empty (defaults), explicit minimum_per_stratum forwarded, and full
    empty = evaluate_b9_b_gate({}, authority=AUTH)
    assert all(v.state == GateState.MISSING for v in empty.values())
    assert empty["PD-CH9-006"].detail == "false_completion_worsened must be explicitly False (action_result: BLOCKED)"
    assert empty["PD-CH9-007"].detail == "unqualified_scanner_or_native_host_write must be explicitly False"
    assert empty["PD-CH10-008"].detail == "unsupported_pair_present must be explicitly False"
    assert empty["PD-CH10-009"].detail == "Audit export payload missing entirely"
    assert empty["PD-CH10-010"].detail == "Roadmap capability list missing or empty"
    assert empty["PD-CH10-011"].detail == "Implementation facts list empty or missing"
    assert evaluate_b9_b_gate({"false_completion_worsened": False, "stratum_counts": {"s1": 100}, "minimum_per_stratum": 120}, authority=AUTH)["PD-CH9-006"].state == GateState.MISSING
    assert evaluate_b9_b_gate({"unqualified_scanner_or_native_host_write": False}, authority=AUTH)["PD-CH9-007"].detail == "Unqualified egress scanner, native host write, or missing qualified receipt on launched worker"

    full = evaluate_b9_b_gate(
        {
            "false_completion_worsened": False,
            "stratum_counts": {"s1": 100},
            "qualified_receipt_on_launched_worker": True,
            "unqualified_scanner_or_native_host_write": False,
            "compatibility_matrix": cm,
            "unsupported_pair_present": False,
            "audit_export": ae,
            "capabilities": [cap],
            "facts": [fact],
        },
        authority=AUTH,
    )
    assert set(full.keys()) == {"PD-CH9-006", "PD-CH9-007", "PD-CH10-008", "PD-CH10-009", "PD-CH10-010", "PD-CH10-011"}
    assert all(v.state == GateState.SATISFIED for v in full.values())


# =============================================================================
# knowledge_package_quarantine
# =============================================================================


def test_knowledge_package_quarantine_all_functions_and_aggregate() -> None:
    assert REQUIRED_PACKAGE_METADATA_FIELDS == frozenset({
        "closed_schema",
        "content_digest",
        "provenance",
        "license_reference",
        "declared_capability_set",
        "signature_binding",
    })

    # PD-CH6-007
    meta = {k: "val" for k in REQUIRED_PACKAGE_METADATA_FIELDS}
    _assert_fail(evaluate_pd_ch6_007_package_metadata(meta, authority=None), "PD-CH6-007", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_007_package_metadata(None, authority=AUTH), "PD-CH6-007", "Knowledge package metadata missing entirely or invalid type")
    _assert_fail(evaluate_pd_ch6_007_package_metadata("bad", authority=AUTH), "PD-CH6-007", "Knowledge package metadata missing entirely or invalid type")  # type: ignore[arg-type]
    for k in sorted(REQUIRED_PACKAGE_METADATA_FIELDS):
        _assert_fail(evaluate_pd_ch6_007_package_metadata({**meta, k: ""}, authority=AUTH), "PD-CH6-007", f"Knowledge package missing required metadata field: {k}")
        _assert_fail(evaluate_pd_ch6_007_package_metadata({**meta, k: None}, authority=AUTH), "PD-CH6-007", f"Knowledge package missing required metadata field: {k}")
    ok07 = evaluate_pd_ch6_007_package_metadata(meta, authority=AUTH)
    assert ok07.state == GateState.SATISFIED
    assert ok07.must_id == "PD-CH6-007"
    assert ok07.detail == "Knowledge package satisfies closed schema, digests, provenance, and signature bindings"

    # PD-CH6-008
    _assert_fail(evaluate_pd_ch6_008_precedence_and_conflicts(True, False, authority=None), "PD-CH6-008", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_008_precedence_and_conflicts(True, True, authority=AUTH), "PD-CH6-008", "lower_tier_removes_mandatory must be explicitly False")
    _assert_fail(evaluate_pd_ch6_008_precedence_and_conflicts(False, False, authority=AUTH), "PD-CH6-008", "Precedence or mandatory check evidence omitted or invalid type")
    _assert_fail(evaluate_pd_ch6_008_precedence_and_conflicts(1, False, authority=AUTH), "PD-CH6-008", "Precedence or mandatory check evidence omitted or invalid type")  # type: ignore[arg-type]
    ok08 = evaluate_pd_ch6_008_precedence_and_conflicts(True, False, authority=AUTH)
    assert ok08.state == GateState.SATISFIED
    assert ok08.must_id == "PD-CH6-008"
    assert ok08.detail == "Knowledge resolution applies deterministic precedence with mandatory check preservation"

    # PD-CH6-009
    _assert_fail(evaluate_pd_ch6_009_lifecycle_projection(True, independent_state_machine=False, authority=None), "PD-CH6-009", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_009_lifecycle_projection(True, independent_state_machine=True, authority=AUTH), "PD-CH6-009", "independent_state_machine must be explicitly False")
    _assert_fail(evaluate_pd_ch6_009_lifecycle_projection(False, independent_state_machine=False, authority=AUTH), "PD-CH6-009", "Lifecycle projection evidence omitted or invalid type")
    ok09 = evaluate_pd_ch6_009_lifecycle_projection(True, independent_state_machine=False, authority=AUTH)
    assert ok09.state == GateState.SATISFIED
    assert ok09.must_id == "PD-CH6-009"
    assert ok09.detail == "Pack lifecycle labels projected deterministically from qualification and revocation evidence"

    # PD-CH6-010 (covers cov exc L183)
    _assert_fail(evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, authority=None), "PD-CH6-010", "Caller lacks qualified evaluator authority")
    for idx in range(4):
        args = [False, False, False, False]
        args[idx] = True
        _assert_fail(evaluate_pd_ch6_010_quarantine_conditions(*args, authority=AUTH), "PD-CH6-010", "Package contains unknown checks, weakened floors, invalid signature or unsupported compatibility without quarantine")
    _assert_fail(evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, quarantined=True, authority=AUTH), "PD-CH6-010", "Package safely quarantined due to integrity/compatibility flaws")
    _assert_fail(evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, quarantined=0, authority=AUTH), "PD-CH6-010", "Quarantine conditions evidence omitted, incomplete, or invalid type")  # type: ignore[arg-type]
    _assert_fail(evaluate_pd_ch6_010_quarantine_conditions(0, False, False, False, quarantined=False, authority=AUTH), "PD-CH6-010", "Quarantine conditions evidence omitted, incomplete, or invalid type")  # type: ignore[arg-type]
    for idx in range(4):
        args = [False, False, False, False]
        args[idx] = 0  # type: ignore[call-overload]
        _assert_fail(evaluate_pd_ch6_010_quarantine_conditions(*args, authority=AUTH), "PD-CH6-010", "Quarantine conditions evidence omitted, incomplete, or invalid type")
    ok10 = evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, quarantined=False, authority=AUTH)
    assert ok10.state == GateState.SATISFIED
    assert ok10.must_id == "PD-CH6-010"
    assert ok10.detail == "Package verified clean of unknown checks, weakened floors, signature, and compatibility flaws"
    assert evaluate_pd_ch6_010_quarantine_conditions(False, False, False, False, quarantined=None, authority=AUTH).state == GateState.SATISFIED

    # PD-CH6-011
    _assert_fail(evaluate_pd_ch6_011_license_provenance_verification(True, True, public_url_only=False, authority=None), "PD-CH6-011", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_011_license_provenance_verification(True, True, public_url_only=True, authority=AUTH), "PD-CH6-011", "public_url_only must be explicitly False")
    _assert_fail(evaluate_pd_ch6_011_license_provenance_verification(False, True, public_url_only=False, authority=AUTH), "PD-CH6-011", "License reference and provenance evidence omitted or invalid type")
    _assert_fail(evaluate_pd_ch6_011_license_provenance_verification(True, False, public_url_only=False, authority=AUTH), "PD-CH6-011", "License reference and provenance evidence omitted or invalid type")
    ok11 = evaluate_pd_ch6_011_license_provenance_verification(True, True, public_url_only=False, authority=AUTH)
    assert ok11.state == GateState.SATISFIED
    assert ok11.must_id == "PD-CH6-011"
    assert ok11.detail == "License reference and provenance verified with explicit permissions"

    # PD-CH6-012
    _assert_fail(evaluate_pd_ch6_012_steppack_digest_pinning(True, True, True, authority=None), "PD-CH6-012", "Caller lacks qualified evaluator authority")
    _assert_fail(evaluate_pd_ch6_012_steppack_digest_pinning(True, False, True, authority=AUTH), "PD-CH6-012", "In-flight StepPack missing content digest or compiler digest pin")
    _assert_fail(evaluate_pd_ch6_012_steppack_digest_pinning(True, True, False, authority=AUTH), "PD-CH6-012", "In-flight StepPack missing content digest or compiler digest pin")
    _assert_fail(evaluate_pd_ch6_012_steppack_digest_pinning(True, None, True, authority=AUTH), "PD-CH6-012", "In-flight StepPack digest pin evidence omitted or invalid type")
    _assert_fail(evaluate_pd_ch6_012_steppack_digest_pinning(True, True, 1, authority=AUTH), "PD-CH6-012", "In-flight StepPack digest pin evidence omitted or invalid type")  # type: ignore[arg-type]
    ok12_t = evaluate_pd_ch6_012_steppack_digest_pinning(True, True, True, authority=AUTH)
    assert ok12_t.state == GateState.SATISFIED
    assert ok12_t.must_id == "PD-CH6-012"
    assert ok12_t.detail == "StepPack content and compiler digests pinned"
    ok12_f = evaluate_pd_ch6_012_steppack_digest_pinning(False, None, None, authority=AUTH)
    assert ok12_f.state == GateState.SATISFIED
    assert ok12_f.must_id == "PD-CH6-012"
    assert ok12_f.detail == "StepPack not in-flight"
    _assert_fail(evaluate_pd_ch6_012_steppack_digest_pinning(None, True, True, authority=AUTH), "PD-CH6-012", "In-flight parameter omitted or invalid type")

    # Aggregate evaluate_b6_a_gate: non-mapping with key names kills if-not-isinstance->if-False!
    non_map = evaluate_b6_a_gate("package_metadata precedence_deterministic is_evidence_projection unknown_checks license_verified in_flight", authority=AUTH)  # type: ignore[arg-type]
    assert non_map["PD-CH6-007"].detail == "Payload missing required key: package_metadata"
    empty = evaluate_b6_a_gate({}, authority=AUTH)
    assert set(empty.keys()) == {"PD-CH6-007", "PD-CH6-008", "PD-CH6-009", "PD-CH6-010", "PD-CH6-011", "PD-CH6-012"}
    _assert_fail(empty["PD-CH6-007"], "PD-CH6-007", "Payload missing required key: package_metadata")
    _assert_fail(empty["PD-CH6-008"], "PD-CH6-008", "Payload missing required key: precedence_deterministic")
    _assert_fail(empty["PD-CH6-009"], "PD-CH6-009", "Payload missing required key: is_evidence_projection")
    _assert_fail(empty["PD-CH6-010"], "PD-CH6-010", "Payload missing required quarantine condition keys")
    _assert_fail(empty["PD-CH6-011"], "PD-CH6-011", "Payload missing required license/provenance keys")
    _assert_fail(empty["PD-CH6-012"], "PD-CH6-012", "Payload missing required StepPack digest pinning keys")

    for k, g in [
        ("precedence_deterministic", "PD-CH6-008"),
        ("lower_tier_removes_mandatory", "PD-CH6-008"),
        ("is_evidence_projection", "PD-CH6-009"),
        ("independent_state_machine", "PD-CH6-009"),
        ("unknown_checks", "PD-CH6-010"),
        ("weakened_floors", "PD-CH6-010"),
        ("invalid_signature", "PD-CH6-010"),
        ("unsupported_compatibility", "PD-CH6-010"),
        ("quarantined", "PD-CH6-010"),
        ("license_verified", "PD-CH6-011"),
        ("provenance_verified", "PD-CH6-011"),
        ("public_url_only", "PD-CH6-011"),
        ("in_flight", "PD-CH6-012"),
        ("content_digest_pinned", "PD-CH6-012"),
        ("compiler_digest_pinned", "PD-CH6-012"),
    ]:
        out = evaluate_b6_a_gate({k: None}, authority=AUTH)
        assert out[g].detail != empty[g].detail

    full = evaluate_b6_a_gate(
        {
            "package_metadata": meta,
            "precedence_deterministic": True,
            "lower_tier_removes_mandatory": False,
            "is_evidence_projection": True,
            "independent_state_machine": False,
            "unknown_checks": False,
            "weakened_floors": False,
            "invalid_signature": False,
            "unsupported_compatibility": False,
            "quarantined": False,
            "license_verified": True,
            "provenance_verified": True,
            "public_url_only": False,
            "in_flight": True,
            "content_digest_pinned": True,
            "compiler_digest_pinned": True,
        },
        authority=AUTH,
    )
    assert evaluate_b6_a_gate({"unknown_checks": False, "weakened_floors": False, "invalid_signature": False, "unsupported_compatibility": False, "quarantined": True}, authority=AUTH)["PD-CH6-010"].detail == "Package safely quarantined due to integrity/compatibility flaws"
    assert set(full.keys()) == {"PD-CH6-007", "PD-CH6-008", "PD-CH6-009", "PD-CH6-010", "PD-CH6-011", "PD-CH6-012"}
    assert all(v.state == GateState.SATISFIED for v in full.values())
