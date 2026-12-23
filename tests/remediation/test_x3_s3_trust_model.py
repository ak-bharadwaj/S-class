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

    # InMemoryCheckRecordSource: None, mapping with bad key, sequence with missing digests
    assert tm.InMemoryCheckRecordSource().get_check_records("o", "t") == []
    src_map = tm.InMemoryCheckRecordSource({("o1", "t1"): [cr_full], "bad": [cr_full], ("only1",): [cr_full]})  # type: ignore[dict-item]
    assert len(src_map.get_check_records("o1", "t1")) == 1
    src_seq = tm.InMemoryCheckRecordSource([cr_full, {"status": "PASS", "object_digest": "o2"}])
    assert len(src_seq.get_check_records("o1", "t1")) == 1
    assert src_seq.get_check_records("o2", "") == []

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
    assert (r1.state, r1.must_id, r1.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", "candidate_embedded_evaluator_records_ignored"
    )
    # No source + agent records
    r2 = tm.evaluate_claim({"check_records": [{"producer": "agent", "status": "PASS"}]})
    assert (r2.state, r2.must_id, r2.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", "agent_supplied_check_records_have_no_authority"
    )
    # No source + spec_evaluator_records
    r3 = tm.evaluate_claim({}, spec_evaluator_records=[{"status": "PASS"}])
    assert (r3.state, r3.must_id, r3.explain["reason"]) == (GateState.MISSING, "PD-F3-002", "missing_check_record_source")
    # No source + expected digest passed
    r4 = tm.evaluate_claim({}, expected_object_digest="o1")
    assert (r4.state, r4.must_id, r4.explain["reason"]) == (GateState.MISSING, "PD-F3-002", "missing_check_record_source")
    # No source + verified candidate
    r5 = tm.evaluate_claim({"verified": True})
    assert (r5.state, r5.must_id, r5.explain["reason"]) == (
        GateState.MISSING, "PD-F3-001", "candidate_verified_claim_unsupported_by_evaluator"
    )
    # No source + plain candidate
    r6 = tm.evaluate_claim({"note": "x"})
    assert (r6.state, r6.must_id, r6.explain["reason"]) == (GateState.MISSING, "PD-F3-002", "missing_check_record_source")

    # Source with agent records but zero evaluator records -> agent_supplied_check_records_have_no_authority (L434->435)
    empty_src = tm.InMemoryCheckRecordSource([])
    r7 = tm.evaluate_claim(
        {"check_records": [{"producer": "agent", "status": "PASS"}]},
        check_record_source=empty_src,
        expected_object_digest="o1",
        expected_target_digest="t1",
    )
    assert (r7.state, r7.must_id, r7.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", "agent_supplied_check_records_have_no_authority"
    )

    # Empty source, no agent records, valid digests
    r8 = tm.evaluate_claim({}, check_record_source=empty_src, expected_object_digest="o1", expected_target_digest="t1")
    assert (r8.state, r8.must_id, r8.explain["reason"]) == (
        GateState.MISSING, "PD-F3-002", "evaluator_record_digest_binding_mismatch"
    )

    # Record missing status / invalid status / digest mismatches
    bad_obj_src = SimpleNamespace(get_check_records=lambda o, t: [{"status": "PASS", "object_digest": "WRONG", "target_digest": "t1"}])
    assert "object digest mismatch" in tm.evaluate_claim({}, bad_obj_src, "o1", "t1").detail
    bad_tgt_src = SimpleNamespace(get_check_records=lambda o, t: [{"status": "PASS", "object_digest": "o1", "target_digest": "WRONG"}])
    assert "target digest mismatch" in tm.evaluate_claim({}, bad_tgt_src, "o1", "t1").detail
    no_st_src = SimpleNamespace(get_check_records=lambda o, t: [{"object_digest": "o1", "target_digest": "t1"}])
    assert tm.evaluate_claim({}, no_st_src, "o1", "t1").explain["reason"] == "evaluator_record_status_missing"
    fail_st_src = SimpleNamespace(get_check_records=lambda o, t: [{"status": "FAIL", "object_digest": "o1", "target_digest": "t1"}])
    assert tm.evaluate_claim({}, fail_st_src, "o1", "t1").explain["reason"] == "evaluator_record_status_invalid"

    # Valid record returns SATISFIED with exact explain
    good_src = tm.InMemoryCheckRecordSource([tm.CheckRecord("c1", "evaluator", "PASS", "o1", "t1")])
    r_ok = tm.evaluate_claim({}, good_src, "o1", "t1")
    assert r_ok.state == GateState.SATISFIED
    assert r_ok.explain == {"evaluator_check_records_count": 1, "object_digest": "o1", "target_digest": "t1"}


def test_check_structured_conflict_all_branches() -> None:
    # Unauthorized authority kwarg
    r_auth = tm.check_structured_conflict({"a": 1}, {"a": 1}, authority="AGENT")
    assert r_auth.state == GateState.MISSING and r_auth.must_id == "PD-F3-003"
    assert r_auth.detail == "Caller lacks qualified evaluator authority"
    assert tm.check_structured_conflict({"a": 1}, {"a": 1}, authority=QUALIFIED_EVALUATOR_BOUNDARY).state == GateState.SATISFIED

    # Non-mapping / empty
    assert tm.check_structured_conflict("bad", {"a": 1}).must_id == "PD-F3-003"
    assert tm.check_structured_conflict({"a": 1}, "bad").must_id == "PD-F3-003"
    assert tm.check_structured_conflict({}, {"a": 1}).must_id == "PD-F3-003"
    assert tm.check_structured_conflict({"a": 1}, {}).must_id == "PD-F3-003"

    # Hostile keys
    assert "Hostile prototype pollution" in tm.check_structured_conflict({"__proto__": {}}, {"a": 1}).detail
    assert "Hostile prototype pollution" in tm.check_structured_conflict({"a": 1}, {"$where": "1"}).detail

    # Admin + authority payload rejection (in structured_a or structured_b)
    assert "Payload claiming authority" in tm.check_structured_conflict({"admin": True, "authority": "x"}, {"a": 1}).detail
    assert "Payload claiming authority" in tm.check_structured_conflict({"a": 1}, {"admin": True, "authority": "x"}).detail

    # Raising membership test in check_structured_conflict (L529-530) & circular dict (L541-542)
    class _ExplodingDict(dict):
        def __contains__(self, key: object) -> bool:
            raise RuntimeError("boom")
    assert tm.check_structured_conflict(_ExplodingDict({"a": 1}), {"a": 1}).detail == "Malformed structured representation keys"
    circ: dict[str, object] = {}
    circ["self"] = circ
    assert "Malformed or circular" in tm.check_structured_conflict(circ, {"a": 1}).detail

    # Conflict ignores prose
    r_conf = tm.check_structured_conflict({"a": 1}, {"a": 2}, prose="matches")
    assert r_conf.state == GateState.BLOCKED_ON_HUMAN and r_conf.must_id == "PD-F3-003"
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
    assert r_emp.state == GateState.BLOCKED_ON_HUMAN and r_emp.explain["reason"] == "empty_canonical_structured_form_digest"

    # Conflicting comparison digest
    r_cfg = tm.evaluate_requirement_confirmation(evt, form, "wrong")
    assert r_cfg.explain["reason"] == "conflicting_canonical_form_digests"

    # Mismatched source_provenance
    r_mm = tm.evaluate_requirement_confirmation({**evt, "source_provenance": "wrong"}, form)
    assert r_mm.explain["reason"] == "canonical_digest_mismatch_requires_reconfirmation"

    # Invalid event type / authority / missing source_provenance / ApprovalRecord dict
    assert tm.evaluate_requirement_confirmation({"approval_id": "a1"}, form).explain["reason"] == "approval_record_used_for_requirement_confirmation"
    assert tm.evaluate_requirement_confirmation({"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER"}, form).explain["reason"] == "missing_or_empty_source_provenance"
    assert tm.evaluate_requirement_confirmation({"event_type": "OTHER", "authority": "USER", "source_provenance": dig}, form).explain["reason"] == "invalid_event_type"
    assert tm.evaluate_requirement_confirmation({"event_type": "REQUIREMENT_CONFIRMED", "authority": "AGENT", "source_provenance": dig}, form).explain["reason"] == "invalid_authority"
    assert tm.evaluate_requirement_confirmation(evt, None).explain["reason"] == "canonical_structured_form_required_digest_only_rejected"

    # Object event (getattr branch)
    obj_evt = SimpleNamespace(event_type="REQUIREMENT_CONFIRMED", authority="USER", source_provenance=dig)
    assert tm.evaluate_requirement_confirmation(obj_evt, form).state == GateState.SATISFIED

    # verify_content_digest
    assert tm.verify_content_digest("", form).explain["reason"] == "claimed_digest_empty_or_non_string"
    assert tm.verify_content_digest(dig, "digest-string").explain["reason"] == "missing_artifact_for_recomputation"
    assert tm.verify_content_digest("bad", form).explain["reason"] == "content_digest_mismatch"
    assert tm.verify_content_digest(dig, {**form, "content_digest": "ignored"}).state == GateState.SATISFIED
    assert tm.verify_content_digest(ldig, list_form).state == GateState.SATISFIED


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
    assert res_no_att_method.explain["reason"] == "host_attestation_source_returned_none"

    # Payload strict conflict on user_presence_required=False (L978-979) and other flags
    for bad_spec in (
        {"confirmation_surface": "evil_surface"},
        {"principal_key_accessible_to_agent": True},
        {"approval_forwarding_tool_available": True},
        {"user_presence_required": False},
    ):
        r_pc = tm.evaluate_f3_trust(bad_spec, host_attestation_source=tm.InMemoryHostAttestationSource())
        assert r_pc.state == GateState.BLOCKED_ON_HUMAN
        assert r_pc.explain["reason"] == "payload_surface_facts_inadmissible"

    # PD-F3-005: both keys equal, both keys conflicting, claimed_content_digest empty, claimed_digest empty/valid
    assert tm.evaluate_f3_trust({"claimed_content_digest": dig, "claimed_digest": dig, "artifact": form}).state == GateState.SATISFIED
    assert tm.evaluate_f3_trust({"claimed_content_digest": dig, "claimed_digest": "other", "artifact": form}).explain["reason"] == "conflicting_claimed_digest_keys"
    assert tm.evaluate_f3_trust({"claimed_content_digest": " ", "artifact": form}).explain["reason"] == "empty_claimed_content_digest"
    assert tm.evaluate_f3_trust({"claimed_digest": " ", "artifact": form}).explain["reason"] == "empty_claimed_digest"
    assert tm.evaluate_f3_trust({"claimed_digest": dig, "artifact": form}).state == GateState.SATISFIED

    # PD-F3-004 without source: empty digests, conflicting digests, source_provenance mismatch, non-mapping form
    assert tm.evaluate_f3_trust({
        "requirement_confirmation": {"canonical_structured_form_digest": ""},
        "canonical_structured_form_digest": dig,
        "canonical_structured_form": form,
    }).explain["reason"] == "empty_canonical_structured_form_digest"
    assert tm.evaluate_f3_trust({
        "requirement_confirmation": {"canonical_structured_form_digest": "a"},
        "canonical_structured_form_digest": "b",
        "canonical_structured_form": form,
    }).explain["reason"] == "conflicting_canonical_form_digests"
    assert tm.evaluate_f3_trust({
        "requirement_confirmation": {"source_provenance": "x", "canonical_structured_form_digest": "y"},
        "canonical_structured_form": form,
    }).explain["reason"] == "canonical_digest_mismatch_requires_reconfirmation"
    assert tm.evaluate_f3_trust({
        "requirement_confirmation": {"source_provenance": "wrong"},
        "canonical_structured_form": ["list-form"],
    }).explain["reason"] == "canonical_digest_mismatch_requires_reconfirmation"

    # PD-F3-004 with source: get_confirmation_event fallback, missing method, tuple return, object return, payload digest conflict
    evt_ok = {"event_type": "REQUIREMENT_CONFIRMED", "authority": "USER", "source_provenance": dig}
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=SimpleNamespace(get_confirmation_event=lambda rid: {"event": evt_ok, "canonical_structured_form": form}),
    ).state == GateState.SATISFIED
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}},
        confirmation_event_source=object(),  # type: ignore[arg-type]
    ).explain["reason"] == "confirmation_source_returned_none"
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
    assert r_pdc.explain["reason"] == "payload_canonical_structured_form_digest_conflict"
    # Matching payload digest (L1221->1223)
    assert tm.evaluate_f3_trust(
        {"requirement_confirmation": {}, "canonical_structured_form_digest": dig},
        confirmation_event_source=tm.InMemoryConfirmationEventSource(evt_ok, form),
    ).state == GateState.SATISFIED
    # Equal top_d and req_d (L1088->1098)
    assert tm.evaluate_f3_trust({
        "requirement_confirmation": {"canonical_structured_form_digest": dig},
        "canonical_structured_form_digest": dig,
        "canonical_structured_form": form,
    }).explain["reason"] == "missing_confirmation_event_source"
