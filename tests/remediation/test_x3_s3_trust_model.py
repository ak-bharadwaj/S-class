"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.product.trust_model."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import pathlib
import subprocess
import sys
from types import SimpleNamespace

from sclass_semantics_v6_0_1 import Authority, EventType, canonical_c1

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY
from sclass.product import trust_model as tm
from sclass.product.artifacts import freeze_to_c1_compatible
from sclass.product.gate import GateState

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "product" / "trust_model.py"


def _form_digest(form: object) -> str:
    if isinstance(form, dict):
        clean = {k: v for k, v in form.items() if k != "content_digest"}
    else:
        clean = form
    return hashlib.sha256(canonical_c1(freeze_to_c1_compatible(clean))).hexdigest()


def test_trust_model_import_time_constants_and_probe() -> None:
    assert tm.ADMISSIBLE_SURFACES == frozenset({"host_native", "sclass_controlled"})
    assert tm.CheckRecord.__dataclass_params__.frozen is True
    assert tm.ConfirmationScope.__dataclass_params__.frozen is True

    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.product.trust_model as tm\n"
        "assert tm.ADMISSIBLE_SURFACES == frozenset({'host_native', 'sclass_controlled'})\n"
        "assert tm.CheckRecord.__dataclass_params__.frozen is True\n"
        "assert tm.ConfirmationScope.__dataclass_params__.frozen is True\n"
        "hs = tm.InMemoryHostAttestationSource()\n"
        "assert hs.get_host_attestation() == {\n"
        "    'confirmation_surface': 'host_native',\n"
        "    'principal_key_accessible_to_agent': False,\n"
        "    'approval_forwarding_tool_available': False,\n"
        "    'user_presence_required': True,\n"
        "}\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_trust_model_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        spec.loader.exec_module(probe)
        assert probe.ADMISSIBLE_SURFACES == frozenset({"host_native", "sclass_controlled"})
    finally:
        sys.modules.pop(probe_name, None)


def test_records_sources_and_confirmation_scope_all_branches() -> None:
    # CheckRecord optional fields omitted vs present
    assert tm.CheckRecord("c1").to_dict() == {"check_id": "c1"}
    cr_full = tm.CheckRecord("c1", producer="evaluator", status="PASS", object_digest="o1", target_digest="t1", details={"k": 1})
    assert cr_full.to_dict() == {
        "check_id": "c1",
        "producer": "evaluator",
        "status": "PASS",
        "object_digest": "o1",
        "target_digest": "t1",
        "details": {"k": 1},
    }

    # InMemoryCheckRecordSource: None, mapping with bad key, sequence with missing digests, non-seq/non-map (123)
    assert tm.InMemoryCheckRecordSource().get_check_records("o", "t") == []
    assert tm.InMemoryCheckRecordSource(123).get_check_records("o", "t") == []  # type: ignore[arg-type]
    src_map = tm.InMemoryCheckRecordSource({("o1", "t1"): [cr_full], "bad": [cr_full], ("only1",): [cr_full]})  # type: ignore[dict-item]
    assert len(src_map.get_check_records("o1", "t1")) == 1
    src_seq = tm.InMemoryCheckRecordSource([
        cr_full,
        {"status": "PASS", "object_digest": "o2"},
        {"status": "PASS", "target_digest": "t2"},
    ])
    assert len(src_seq.get_check_records("o1", "t1")) == 1
    assert src_seq.get_check_records("o2", "") == []
    assert src_seq.get_check_records("o2", "None") == []
    assert src_seq.get_check_records("", "t2") == []
    assert src_seq.get_check_records("None", "t2") == []

    # query_check_record_source non-protocol & non-sequence return
    assert tm.query_check_record_source(object(), "o", "t") == []
    assert tm.query_check_record_source(SimpleNamespace(get_check_records=lambda o, t: 123), "o", "t") == []

    # InMemoryConfirmationEventSource empty vs populated
    assert tm.InMemoryConfirmationEventSource().get_confirmation() is None
    cs = tm.InMemoryConfirmationEventSource({"event_type": "REQUIREMENT_CONFIRMED"}, {"x": 1})
    assert cs.get_confirmation_event() == {"event": {"event_type": "REQUIREMENT_CONFIRMED"}, "canonical_structured_form": {"x": 1}}
    assert tm.InMemoryHostAttestationSource().get_attestation()["confirmation_surface"] == "host_native"

    # ConfirmationScope optional fields
    assert tm.ConfirmationScope("r1", "SPEC").to_dict() == {"artifact_type": "SPEC", "objective_revision": "r1"}
    sc = tm.ConfirmationScope("r1", "SPEC", obligation_ref="ob1", decision_ref="d1")
    assert sc.to_dict() == {"artifact_type": "SPEC", "objective_revision": "r1", "obligation_ref": "ob1", "decision_ref": "d1"}
    assert len(sc.digest()) == 64


def test_evaluate_claim_all_branches() -> None:
    # No source + embedded evaluator records
    r1 = tm.evaluate_claim({"check_records": [{"producer": "evaluator", "status": "PASS"}]})
    assert (r1.state, r1.must_id, r1.failures, r1.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "candidate_embedded_evaluator_records_ignored"
    )
    # No source + agent records (PASS and FAIL negative twin for L290 and->or)
    r2 = tm.evaluate_claim({"check_records": [{"producer": "agent", "status": "PASS"}]})
    assert (r2.state, r2.must_id, r2.failures, r2.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "agent_supplied_check_records_have_no_authority"
    )
    r2_fail = tm.evaluate_claim({"check_records": [{"producer": "agent", "status": "FAIL"}]})
    assert (r2_fail.state, r2_fail.must_id, r2_fail.failures, r2_fail.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source"
    )
    # No source + spec_evaluator_records
    r3 = tm.evaluate_claim({}, spec_evaluator_records=[{"status": "PASS"}])
    assert (r3.state, r3.must_id, r3.failures, r3.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source"
    )
    # No source + expected digest passed (object only, target only)
    r4 = tm.evaluate_claim({}, expected_object_digest="o1")
    assert (r4.state, r4.must_id, r4.failures, r4.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source"
    )
    r4_t = tm.evaluate_claim({}, expected_target_digest="t1")
    assert (r4_t.state, r4_t.must_id, r4_t.failures, r4_t.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source"
    )
    # No source + verified candidate
    r5 = tm.evaluate_claim({"verified": True})
    assert (r5.state, r5.must_id, r5.failures, r5.explain) == (
        GateState.MISSING, "PD-F3-001", ["MISSING[PD-F3-001]"], {"reason": "candidate_verified_claim_unsupported_by_evaluator"}
    )
    # No source + plain candidate
    r6 = tm.evaluate_claim({"note": "x"})
    assert (r6.state, r6.must_id, r6.failures, r6.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source"
    )

    # Source with agent records but zero evaluator records -> agent_supplied_check_records_have_no_authority (L434->435)
    empty_src = tm.InMemoryCheckRecordSource([])
    r7 = tm.evaluate_claim(
        {"check_records": [{"producer": "agent", "status": "PASS"}]},
        check_record_source=empty_src,
        expected_object_digest="o1",
        expected_target_digest="t1",
    )
    assert (r7.state, r7.must_id, r7.failures, r7.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], "agent_supplied_check_records_have_no_authority"
    )

    # Empty source, no agent records, valid digests (both, obj only, tgt only, neither)
    r8 = tm.evaluate_claim({}, check_record_source=empty_src, expected_object_digest="o1", expected_target_digest="t1")
    assert (r8.state, r8.must_id, r8.failures, r8.explain) == (
        GateState.MISSING,
        "PD-F3-002",
        ["MISSING[PD-F3-002]"],
        {"reason": "evaluator_record_digest_binding_mismatch", "expected_object_digest": "o1", "expected_target_digest": "t1"},
    )
    r8_o = tm.evaluate_claim({}, check_record_source=empty_src, expected_object_digest="o1")
    assert (r8_o.must_id, r8_o.failures, r8_o.explain["reason"]) == ("PD-F3-002", ["MISSING[PD-F3-002]"], "missing_expected_target_digest")
    r8_t = tm.evaluate_claim({}, check_record_source=empty_src, expected_target_digest="t1")
    assert (r8_t.must_id, r8_t.failures, r8_t.explain["reason"]) == ("PD-F3-002", ["MISSING[PD-F3-002]"], "missing_expected_object_digest")
    r8_v = tm.evaluate_claim({"verified": True}, check_record_source=empty_src, expected_object_digest="o1", expected_target_digest="t1")
    assert (r8_v.must_id, r8_v.failures, r8_v.explain["reason"]) == (
        "PD-F3-002", ["MISSING[PD-F3-002]"], "evaluator_record_digest_binding_mismatch"
    )
    # candidate.verified=True with expected digest but no source hits L322 PD-F3-002 (kills M0125/M0126/M0129)
    r_vd_o = tm.evaluate_claim({"verified": True}, expected_object_digest="o1")
    assert (r_vd_o.must_id, r_vd_o.failures, r_vd_o.explain["reason"]) == ("PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source")
    r_vd_t = tm.evaluate_claim({"verified": True}, expected_target_digest="t1")
    assert (r_vd_t.must_id, r_vd_t.failures, r_vd_t.explain["reason"]) == ("PD-F3-002", ["MISSING[PD-F3-002]"], "missing_check_record_source")

    # Record missing status / invalid status / digest mismatches (exact failures, detail, explain)
    bad_obj_src = SimpleNamespace(get_check_records=lambda o, t: [{"status": "PASS", "object_digest": "WRONG", "target_digest": "t1"}])
    r_bo = tm.evaluate_claim({}, bad_obj_src, "o1", "t1")
    assert r_bo.detail == "Evaluator check record object digest mismatch: 'WRONG' != 'o1'"
    assert r_bo.failures == ["MISSING[PD-F3-002]"]
    assert r_bo.explain["expected_object_digest"] == "o1" and r_bo.explain["record_object_digest"] == "WRONG"

    bad_tgt_src = SimpleNamespace(get_check_records=lambda o, t: [{"status": "PASS", "object_digest": "o1", "target_digest": "WRONG"}])
    r_bt = tm.evaluate_claim({}, bad_tgt_src, "o1", "t1")
    assert r_bt.detail == "Evaluator check record target digest mismatch: 'WRONG' != 't1'"
    assert r_bt.failures == ["MISSING[PD-F3-002]"]
    assert r_bt.explain["expected_target_digest"] == "t1" and r_bt.explain["record_target_digest"] == "WRONG"

    no_st_src = SimpleNamespace(get_check_records=lambda o, t: [{"object_digest": "o1", "target_digest": "t1"}])
    r_ns = tm.evaluate_claim({}, no_st_src, "o1", "t1")
    assert r_ns.failures == ["MISSING[PD-F3-001]"] and r_ns.explain["reason"] == "evaluator_record_status_missing"
    fail_st_src = SimpleNamespace(get_check_records=lambda o, t: [{"status": "FAIL", "object_digest": "o1", "target_digest": "t1"}])
    r_fs = tm.evaluate_claim({}, fail_st_src, "o1", "t1")
    assert r_fs.failures == ["MISSING[PD-F3-001]"]
    assert r_fs.explain == {"reason": "evaluator_record_status_invalid", "invalid_statuses": ["FAIL"]}

    # Valid record returns SATISFIED with exact explain; non-protocol source fails closed (kills M0184)
    r_bad_proto = tm.evaluate_claim({}, object(), "o1", "t1")  # type: ignore[arg-type]
    assert (r_bad_proto.state, r_bad_proto.must_id, r_bad_proto.failures, r_bad_proto.explain) == (
        GateState.MISSING, "PD-F3-002", ["MISSING[PD-F3-002]"], {"reason": "invalid_check_record_source_protocol"}
    )
    good_src = tm.InMemoryCheckRecordSource([tm.CheckRecord("c1", "evaluator", "PASS", "o1", "t1")])
    assert tm.evaluate_claim({}, good_src, "o1", "").failures == ["MISSING[PD-F3-002]"]
    assert tm.evaluate_claim({}, good_src, "o1", "").must_id == "PD-F3-002"
    r_ok = tm.evaluate_claim({}, good_src, "o1", "t1")
    assert r_ok.state == GateState.SATISFIED
    assert r_ok.explain == {"evaluator_check_records_count": 1, "object_digest": "o1", "target_digest": "t1"}


def test_check_structured_conflict_all_branches() -> None:
    # Unauthorized authority kwarg
    r_auth = tm.check_structured_conflict({"a": 1}, {"a": 1}, authority="AGENT")
    assert r_auth.state == GateState.MISSING and r_auth.must_id == "PD-F3-003"
    assert r_auth.detail == "Caller lacks qualified evaluator authority"
    assert tm.check_structured_conflict({"a": 1}, {"a": 1}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED

    # Non-mapping / empty (exact must_id and failures)
    for sa, sb in [("bad", {"a": 1}), ({"a": 1}, "bad"), ({}, {"a": 1}), ({"a": 1}, {})]:
        r_bad = tm.check_structured_conflict(sa, sb)
        assert r_bad.state == GateState.MISSING and r_bad.must_id == "PD-F3-003" and r_bad.failures == ["MISSING[PD-F3-003]"]

    # Hostile keys
    r_h1 = tm.check_structured_conflict({"__proto__": {}}, {"a": 1})
    r_h2 = tm.check_structured_conflict({"a": 1}, {"$where": "1"})
    assert r_h1.must_id == "PD-F3-003" and r_h1.failures == ["MISSING[PD-F3-003]"]
    assert r_h2.must_id == "PD-F3-003" and r_h2.failures == ["MISSING[PD-F3-003]"]

    # Admin + authority payload rejection (both present -> reject; only one -> SATISFIED! kills L522 and->or)
    r_aa1 = tm.check_structured_conflict({"admin": True, "authority": "x"}, {"a": 1})
    r_aa2 = tm.check_structured_conflict({"a": 1}, {"admin": True, "authority": "x"})
    assert r_aa1.must_id == "PD-F3-003" and r_aa1.failures == ["MISSING[PD-F3-003]"]
    assert r_aa2.must_id == "PD-F3-003" and r_aa2.failures == ["MISSING[PD-F3-003]"]
    assert tm.check_structured_conflict({"admin": True}, {"admin": True}).state == GateState.SATISFIED
    assert tm.check_structured_conflict({"authority": "x"}, {"authority": "x"}).state == GateState.SATISFIED

    # Raising membership test in check_structured_conflict (L529-530) & circular dict (L541-542)
    class _ExplodingDict(dict):
        def __contains__(self, key: object) -> bool:
            raise RuntimeError("boom")
    r_ex = tm.check_structured_conflict(_ExplodingDict({"a": 1}), {"a": 1})
    assert r_ex.must_id == "PD-F3-003" and r_ex.failures == ["MISSING[PD-F3-003]"] and r_ex.detail == "Malformed structured representation keys"
    circ: dict[str, object] = {}
    circ["self"] = circ
    r_ci = tm.check_structured_conflict(circ, {"a": 1})
    assert r_ci.must_id == "PD-F3-003" and r_ci.failures == ["MISSING[PD-F3-003]"] and "Malformed or circular" in r_ci.detail

    # Conflict ignores prose
    r_conf = tm.check_structured_conflict({"a": 1}, {"a": 2}, prose="matches")
    assert r_conf.state == GateState.BLOCKED_ON_HUMAN and r_conf.must_id == "PD-F3-003"
    assert r_conf.failures == ["BLOCKED_ON_HUMAN[PD-F3-003]"]
    assert r_conf.explain == {"reason": "structured_representation_mismatch", "prose_mechanically_compared": False}

    # Agreement ignores prose
    r_ok = tm.check_structured_conflict({"a": 1}, {"a": 1}, prose="conflicts")
    assert r_ok.state == GateState.SATISFIED and r_ok.explain == {"prose_mechanically_compared": False}


def test_evaluate_requirement_confirmation_and_digest_all_branches() -> None:
    form = {"req": "R1"}
    dig = _form_digest(form)

    # Non-mapping form hits else branch (L652-653)
    list_form = ["R1"]
    ldig = _form_digest(list_form)
    evt_list = {"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER", "source_provenance": ldig}
    assert tm.evaluate_requirement_confirmation(evt_list, list_form).state == GateState.SATISFIED

    # Empty canonical_structured_form_digest (L657-658)
    evt = {"event_type": EventType.REQUIREMENT_CONFIRMED, "authority": Authority.POLICY, "source_provenance": dig}
    r_emp = tm.evaluate_requirement_confirmation(evt, form, "   ")
    assert r_emp.state == GateState.BLOCKED_ON_HUMAN and r_emp.must_id == "PD-F3-004"
    assert r_emp.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_emp.explain["reason"] == "empty_canonical_structured_form_digest"

    # Conflicting comparison digest
    r_cfg = tm.evaluate_requirement_confirmation(evt, form, "wrong")
    assert r_cfg.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_cfg.explain == {"reason": "conflicting_canonical_form_digests", "supplied_digest": "wrong", "recomputed_digest": dig}

    # Mismatched source_provenance (exact reason kills M0436, M0439)
    r_mm = tm.evaluate_requirement_confirmation({**evt, "source_provenance": "wrong"}, form)
    assert r_mm.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_mm.detail.startswith(f"Canonical structured form digest changed (wrong != {dig}); ")
    assert r_mm.explain == {
        "reason": "canonical_digest_mismatch_requires_reconfirmation",
        "source_provenance": "wrong",
        "canonical_structured_form_digest": dig,
    }

    # Valid confirmation preserves source_provenance
    r_val = tm.evaluate_requirement_confirmation(evt, {**form, "content_digest": "ignored"})
    assert r_val.state == GateState.SATISFIED and r_val.explain["source_provenance"] == dig

    # Invalid event type / authority / missing source_provenance / ApprovalRecord dict
    r_ar = tm.evaluate_requirement_confirmation({"approval_id": "a1"}, form)
    assert r_ar.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"] and r_ar.explain["reason"] == "approval_record_used_for_requirement_confirmation"
    r_ms = tm.evaluate_requirement_confirmation({"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER"}, form)
    assert r_ms.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"] and r_ms.explain["reason"] == "missing_or_empty_source_provenance"
    r_it = tm.evaluate_requirement_confirmation({"event_type": "OTHER", "authority": "USER", "source_provenance": dig}, form)
    assert r_it.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_it.detail == "Requirement confirmation event type must be REQUIREMENT_CONFIRMED, got OTHER"
    r_ia = tm.evaluate_requirement_confirmation({"event_type": "REQUIREMENT_CONFIRMED", "authority": "AGENT", "source_provenance": dig}, form)
    assert r_ia.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_ia.detail == "Requirement confirmation authority must be USER or POLICY, got AGENT"
    assert r_ia.explain == {"reason": "invalid_authority", "authority": "AGENT"}
    # Empty authority must NOT match mutated valid_authorities (kills M0377, M0378)
    r_ea = tm.evaluate_requirement_confirmation({"event_type": "REQUIREMENT_CONFIRMED", "authority": "", "source_provenance": dig}, form)
    assert r_ea.state == GateState.BLOCKED_ON_HUMAN and r_ea.explain == {"reason": "invalid_authority", "authority": ""}
    r_nf = tm.evaluate_requirement_confirmation(evt, None)
    assert r_nf.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"] and r_nf.explain["reason"] == "canonical_structured_form_required_digest_only_rejected"
    assert tm.evaluate_requirement_confirmation({"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER", "source_provenance": dig}, form).state == GateState.SATISFIED

    # Object event (getattr branch)
    obj_evt = SimpleNamespace(event_type="REQUIREMENT_CONFIRMED", authority="USER", source_provenance=dig)
    assert tm.evaluate_requirement_confirmation(obj_evt, form).state == GateState.SATISFIED

    # verify_content_digest
    r_demp = tm.verify_content_digest("", form)
    assert r_demp.failures == ["MISSING[PD-F3-005]"] and r_demp.explain == {"reason": "claimed_digest_empty_or_non_string", "claimed_content_digest": ""}
    r_dmiss = tm.verify_content_digest(dig, "digest-string")
    assert r_dmiss.failures == ["MISSING[PD-F3-005]"] and r_dmiss.explain["reason"] == "missing_artifact_for_recomputation"
    r_dmm = tm.verify_content_digest("bad", form)
    assert r_dmm.explain["claimed_content_digest"] == "bad"
    assert tm.verify_content_digest(dig, {**form, "content_digest": "ignored"}).state == GateState.SATISFIED
    assert tm.verify_content_digest(ldig, list_form).state == GateState.SATISFIED

    # evaluate_confirmation_admissibility exact failures & explain dicts
    r_pk_t = tm.evaluate_confirmation_admissibility("host_native", "yes", False, True)  # type: ignore[arg-type]
    assert r_pk_t.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_pk_t.explain == {"reason": "principal_key_accessible_not_boolean", "value": "yes"}
    r_fw_t = tm.evaluate_confirmation_admissibility("host_native", False, "yes", True)  # type: ignore[arg-type]
    assert r_fw_t.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_fw_t.explain == {"reason": "forwarding_tool_not_boolean", "value": "yes"}
    r_up_t = tm.evaluate_confirmation_admissibility("host_native", False, False, "yes")  # type: ignore[arg-type]
    assert r_up_t.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_up_t.explain == {"reason": "user_presence_not_boolean", "value": "yes"}
    r_pk = tm.evaluate_confirmation_admissibility("host_native", True, False, True)
    assert r_pk.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_pk.explain == {"reason": "principal_key_accessible_to_agent"}
    r_fw = tm.evaluate_confirmation_admissibility("host_native", False, True, True)
    assert r_fw.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_fw.explain == {"reason": "approval_forwarding_tool_available"}
    r_up = tm.evaluate_confirmation_admissibility("host_native", False, False, False)
    assert r_up.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_up.explain == {"reason": "user_presence_not_required"}
    r_adm_ok = tm.evaluate_confirmation_admissibility("sclass_controlled", False, False, True)
    assert r_adm_ok.state == GateState.SATISFIED and r_adm_ok.explain["confirmation_surface"] == "sclass_controlled"


def test_evaluate_f3_trust_all_fallback_and_strict_branches() -> None:
    form = {"req": "R1"}
    dig = _form_digest(form)

    # Host attestation source via get_attestation fallback (L928-929) & non-callable (L928->931)
    att_ok = {
        "confirmation_surface": "sclass_controlled",
        "principal_key_accessible_to_agent": False,
        "approval_forwarding_tool_available": False,
        "user_presence_required": True,
    }
    res_alt_att = tm.evaluate_f3_trust(
        {"confirmation_surface": "sclass_controlled"},
        host_attestation_source=SimpleNamespace(get_attestation=lambda: att_ok),
    )
    assert res_alt_att.state == GateState.SATISFIED

    res_no_att_method = tm.evaluate_f3_trust(
        {"confirmation_surface": "sclass_controlled"},
        host_attestation_source=object(),  # type: ignore[arg-type]
    )
    assert res_no_att_method.state == GateState.BLOCKED_ON_HUMAN
    assert res_no_att_method.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"]
    assert res_no_att_method.explain["reason"] == "host_attestation_source_returned_none"

    # Missing host_attestation_source (every individual surface key triggers PD-F3-006!)
    for sk_spec in (
        {"confirmation_surface": "host_native"},
        {"principal_key_accessible_to_agent": False},
        {"approval_forwarding_tool_available": False},
        {"user_presence_required": True},
        {"key_custody_verified": True},
    ):
        r_no_has = tm.evaluate_f3_trust(sk_spec)
        assert r_no_has.must_id == "PD-F3-006" and r_no_has.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"] and r_no_has.explain == {"reason": "missing_host_attestation_source"}
    r_has_exc = tm.evaluate_f3_trust(
        {"key_custody_verified": True},
        host_attestation_source=SimpleNamespace(get_host_attestation=lambda: (_ for _ in ()).throw(RuntimeError("att-boom"))),
    )
    assert r_has_exc.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"]
    assert r_has_exc.detail == "Host attestation source raised exception: att-boom"
    assert r_has_exc.explain == {"reason": "host_attestation_source_raised_exception", "exception": "att-boom"}
    r_has_nm = tm.evaluate_f3_trust(
        {"confirmation_surface": "host_native"},
        host_attestation_source=SimpleNamespace(get_host_attestation=lambda: "not-a-map"),
    )
    assert r_has_nm.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"]
    assert r_has_nm.explain == {"reason": "host_attestation_non_mapping", "value": "not-a-map"}
    # Inadmissible host attestation fails closed even when payload also has inadmissible flag (kills M0617)
    r_has_inadm = tm.evaluate_f3_trust(
        {"confirmation_surface": "host_native", "principal_key_accessible_to_agent": True},
        host_attestation_source=SimpleNamespace(get_host_attestation=lambda: {
            "confirmation_surface": "host_native",
            "principal_key_accessible_to_agent": True,
            "approval_forwarding_tool_available": False,
            "user_presence_required": True,
        }),
    )
    assert r_has_inadm.state == GateState.BLOCKED_ON_HUMAN and r_has_inadm.explain == {"reason": "principal_key_accessible_to_agent"}

    # Payload strict conflict on user_presence_required=False (L978-979) and other flags
    for bad_spec in (
        {"confirmation_surface": "evil_surface"},
        {"principal_key_accessible_to_agent": True},
        {"approval_forwarding_tool_available": True},
        {"user_presence_required": False},
    ):
        r_pc = tm.evaluate_f3_trust(bad_spec, host_attestation_source=tm.InMemoryHostAttestationSource())
        assert r_pc.state == GateState.BLOCKED_ON_HUMAN
        assert r_pc.failures == ["BLOCKED_ON_HUMAN[PD-F3-006]"]
        assert r_pc.explain["reason"] == "payload_surface_facts_inadmissible"

    # PD-F3-005: both keys equal, both keys conflicting, claimed_content_digest empty, claimed_digest empty/valid
    assert tm.evaluate_f3_trust({"claimed_content_digest": dig, "claimed_digest": dig, "artifact": form}).state == GateState.SATISFIED
    r_b_ec = tm.evaluate_f3_trust({"claimed_content_digest": "", "claimed_digest": dig, "artifact": form})
    assert r_b_ec.must_id == "PD-F3-005" and r_b_ec.failures == ["MISSING[PD-F3-005]"] and r_b_ec.explain["reason"] == "empty_claimed_content_digest"
    r_b_ed = tm.evaluate_f3_trust({"claimed_content_digest": dig, "claimed_digest": "", "artifact": form})
    assert r_b_ed.must_id == "PD-F3-005" and r_b_ed.failures == ["MISSING[PD-F3-005]"] and r_b_ed.explain["reason"] == "empty_claimed_digest"
    r_ck = tm.evaluate_f3_trust({"claimed_content_digest": dig, "claimed_digest": "other", "artifact": form})
    assert r_ck.must_id == "PD-F3-005" and r_ck.failures == ["MISSING[PD-F3-005]"]
    assert r_ck.detail == f"Conflicting claimed digest keys supplied: claimed_content_digest={dig!r} != claimed_digest='other'"
    assert r_ck.explain == {"reason": "conflicting_claimed_digest_keys", "claimed_content_digest": dig, "claimed_digest": "other"}
    r_ec = tm.evaluate_f3_trust({"claimed_content_digest": " ", "artifact": form})
    assert r_ec.must_id == "PD-F3-005" and r_ec.failures == ["MISSING[PD-F3-005]"] and r_ec.explain["reason"] == "empty_claimed_content_digest"
    r_ed = tm.evaluate_f3_trust({"claimed_digest": " ", "artifact": form})
    assert r_ed.must_id == "PD-F3-005" and r_ed.failures == ["MISSING[PD-F3-005]"] and r_ed.explain["reason"] == "empty_claimed_digest"
    assert tm.evaluate_f3_trust({"claimed_digest": dig, "artifact": form}).state == GateState.SATISFIED
    # Digest-only requirement_confirmation (kills M0741)
    r_do = tm.evaluate_f3_trust({"requirement_confirmation": {"canonical_structured_form_digest": dig}})
    assert r_do.must_id == "PD-F3-004" and r_do.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"] and r_do.explain["reason"] == "canonical_structured_form_required_digest_only_rejected"

    # PD-F3-004 without source: empty digests, conflicting digests, source_provenance mismatch, non-mapping form
    r_e1 = tm.evaluate_f3_trust({
        "requirement_confirmation": {"canonical_structured_form_digest": ""},
        "canonical_structured_form_digest": dig,
        "canonical_structured_form": form,
    })
    assert r_e1.must_id == "PD-F3-004" and r_e1.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"] and r_e1.explain["reason"] == "empty_canonical_structured_form_digest"
    r_e2 = tm.evaluate_f3_trust({
        "requirement_confirmation": {"canonical_structured_form_digest": "a"},
        "canonical_structured_form_digest": "b",
        "canonical_structured_form": form,
    })
    assert r_e2.must_id == "PD-F3-004" and r_e2.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_e2.detail == "Conflicting canonical structured form digests supplied: 'b' != 'a'"
    assert r_e2.explain == {"reason": "conflicting_canonical_form_digests", "top_digest": "b", "req_digest": "a"}
    r_e3 = tm.evaluate_f3_trust({
        "requirement_confirmation": {"source_provenance": "x", "canonical_structured_form_digest": "y"},
        "canonical_structured_form": form,
    })
    assert r_e3.must_id == "PD-F3-004" and r_e3.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_e3.detail == "Canonical structured form digest changed (x != y); reconfirmation requires a human"
    assert r_e3.explain["reason"] == "canonical_digest_mismatch_requires_reconfirmation"
    assert r_e3.explain["source_provenance"] == "x" and r_e3.explain["canonical_structured_form_digest"] == "y"
    r_e4 = tm.evaluate_f3_trust({
        "requirement_confirmation": {"source_provenance": "wrong"},
        "canonical_structured_form": ["list-form"],
    })
    ldig = _form_digest(["list-form"])
    assert r_e4.must_id == "PD-F3-004" and r_e4.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_e4.detail == f"Canonical structured form digest changed (wrong != {ldig}); reconfirmation requires a human"
    assert r_e4.explain["reason"] == "canonical_digest_mismatch_requires_reconfirmation"
    assert r_e4.explain["source_provenance"] == "wrong" and r_e4.explain["canonical_structured_form_digest"] == ldig
    # Dict form with content_digest stripped (kills M0802/M0804)
    r_e5 = tm.evaluate_f3_trust({
        "requirement_confirmation": {"source_provenance": "wrong"},
        "canonical_structured_form": {**form, "content_digest": "ignored"},
    })
    assert r_e5.explain["canonical_structured_form_digest"] == dig

    # PD-F3-004 with source: requirement_id vs requirement_ref priority, 1-tuple, fallback keys, enum attrs, invalid conf
    evt_ok = {"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER", "source_provenance": dig}
    seen_rids: list[object] = []
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}, "requirement_id": "r-id-1", "requirement_ref": "r-ref-1"},
        confirmation_event_source=SimpleNamespace(get_confirmation_event=lambda rid: (seen_rids.append(rid), {"event": evt_ok, "canonical_structured_form": form})[1]),
    ).state == GateState.SATISFIED
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}, "requirement_ref": "r-ref-only"},
        confirmation_event_source=SimpleNamespace(get_confirmation_event=lambda rid: (seen_rids.append(rid), {"requirement_confirmation": evt_ok, "form": form})[1]),
    ).state == GateState.SATISFIED
    assert seen_rids == ["r-id-1", "r-ref-only"]
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: (evt_ok,)),
    ).explain["reason"] == "non_exact_confirmation_event_shape"
    class _HashVal:
        def __init__(self, value: str) -> None:
            self.value = value
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: SimpleNamespace(
            requirement_confirmation=SimpleNamespace(
                event_type=EventType.REQUIREMENT_CONFIRMED,
                authority=Authority.USER,
                source_provenance=dig,
            ),
            form=form,
        )),
    ).state == GateState.SATISFIED
    class _NameOnly:
        name = "USER"
    class _ValueOnly:
        value = "USER"
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: ({"event_type": "REQUIREMENT_CONFIRMED", "authority": _NameOnly(), "source_provenance": dig}, form)),
    ).state == GateState.SATISFIED
    r_vo = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: ({"event_type": "REQUIREMENT_CONFIRMED", "authority": _ValueOnly(), "source_provenance": dig}, form)),
    )
    assert r_vo.state == GateState.BLOCKED_ON_HUMAN and r_vo.explain["reason"] == "invalid_authority"
    r_ce_empty_auth = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: ({"event_type": "REQUIREMENT_CONFIRMED", "authority": "", "source_provenance": dig}, form)),
    )
    assert r_ce_empty_auth.state == GateState.MISSING and r_ce_empty_auth.explain["reason"] == "non_exact_confirmation_event_shape"
    # Failing res_conf with conflicting top-level digest must return res_conf reason (kills M0901)
    r_ce_fail = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}, "canonical_structured_form_digest": "other"},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: ({"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER", "source_provenance": "wrong"}, form)),
    )
    assert r_ce_fail.state == GateState.BLOCKED_ON_HUMAN and r_ce_fail.explain["reason"] == "canonical_digest_mismatch_requires_reconfirmation"
    r_ce_exc = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: (_ for _ in ()).throw(RuntimeError("ce-boom"))),
    )
    assert r_ce_exc.failures == ["MISSING[PD-F3-004]"]
    assert r_ce_exc.detail == "Confirmation event source raised exception: ce-boom"
    assert r_ce_exc.explain == {"reason": "confirmation_source_raised_exception", "exception": "ce-boom"}
    r_ce_none = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=object(),  # type: ignore[arg-type]
    )
    assert r_ce_none.failures == ["MISSING[PD-F3-004]"] and r_ce_none.explain["reason"] == "confirmation_source_returned_none"
    r_ce_bad_shape = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: ({"event_type": "OTHER", "authority": "AGENT"}, form)),
    )
    assert r_ce_bad_shape.failures == ["MISSING[PD-F3-004]"]
    assert r_ce_bad_shape.detail == "Confirmation event has non-exact shape (type=OTHER, authority=AGENT)"
    assert r_ce_bad_shape.explain == {"reason": "non_exact_confirmation_event_shape", "event_type": "OTHER", "authority": "AGENT"}
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: (evt_ok, form)),
    ).state == GateState.SATISFIED
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation=lambda rid: SimpleNamespace(event=evt_ok, canonical_structured_form=form)),
    ).state == GateState.SATISFIED
    r_pdc = tm.evaluate_f3_trust(
        {"requirement_confirmation": {}, "canonical_structured_form_digest": "mismatch"},
        confirmation_event_source=tm.InMemoryConfirmationEventSource(evt_ok, form),
    )
    assert r_pdc.state == GateState.BLOCKED_ON_HUMAN
    assert r_pdc.failures == ["BLOCKED_ON_HUMAN[PD-F3-004]"]
    assert r_pdc.explain["reason"] == "payload_canonical_structured_form_digest_conflict"
    # Matching payload digest (L1221->1223)
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}, "canonical_structured_form_digest": dig},
        confirmation_event_source=tm.InMemoryConfirmationEventSource(evt_ok, form),
    ).state == GateState.SATISFIED
    # Equal top_d and req_d (L1088->1098)
    r_m_src = tm.evaluate_f3_trust({
        "requirement_confirmation": {"canonical_structured_form_digest": dig},
        "canonical_structured_form_digest": dig,
        "canonical_structured_form": form,
    })
    assert r_m_src.failures == ["MISSING[PD-F3-004]"] and r_m_src.explain["reason"] == "missing_confirmation_event_source"

    # Dispatch: structured conflict with prose, single structured_a falls through to unrecognized with must_id
    r_sc_p = tm.evaluate_f3_trust({"structured_a": {"x": 1}, "structured_b": {"x": 2}, "prose": "same"})
    assert r_sc_p.state == GateState.BLOCKED_ON_HUMAN and r_sc_p.explain["prose_mechanically_compared"] is False
    r_unk_m = tm.evaluate_f3_trust({"structured_a": {"x": 1}, "must_id": "PD-F3-CUSTOM"})
    assert r_unk_m.must_id == "PD-F3-CUSTOM" and r_unk_m.detail == "Unrecognized F3 trust specification inputs (must_id=PD-F3-CUSTOM)"
    r_cand_only = tm.evaluate_f3_trust({"candidate": {"verified": True}})
    assert r_cand_only.must_id == "PD-F3-001"
    r_ecr_only = tm.evaluate_f3_trust({"evaluator_check_records": [{"status": "PASS"}]})
    assert r_ecr_only.must_id == "PD-F3-002"


def test_in_memory_check_record_source_sequence_not_mapping() -> None:
    src = tm.InMemoryCheckRecordSource([tm.CheckRecord("c1", "evaluator", "PASS", "o1", "t1")])
    assert len(src.get_check_records("o1", "t1")) == 1
