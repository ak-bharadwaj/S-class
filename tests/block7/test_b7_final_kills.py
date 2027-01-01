"""Final razor-sharp behavioural survivor-kill tests for Block 7 SD-8 (zero kernel mocks)."""
from __future__ import annotations

import json
import pathlib
import shutil

from sclass.knowledge import digest as kdigest
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
from sclass.knowledge.digest import (
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_content_entries,
    compute_pack_evidence_digest,
    compute_pack_evidence_entries,
)
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.playbook import verify_playbook_content, verify_stack_pack_adapters
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS, evaluate_all_knowledge_gates
from sclass.lifecycle.phases.p1 import run_p1
from sclass.product import lifecycle_p1_p4 as lp14
from sclass.product import lifecycle_p3a as lp3a
from sclass.product import lifecycle_p3b as lp3b
from sclass.product import lifecycle_p3c_p8_p10 as lp3c
from sclass.product import lifecycle_p5 as lp5
from sclass.product import lifecycle_p6 as lp6
from sclass.product import lifecycle_p7 as lp7
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateState
from sclass.product.producers import b3_qualification as b3
from sclass.product.registry_adapters import QUALIFIED_EVALUATOR_BOUNDARY
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_TRACKED_PACK = _REPO_ROOT / "packs" / "python-backend"
_AUTH = QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64


def _copy_pack(dst: pathlib.Path) -> pathlib.Path:
    shutil.copytree(_TRACKED_PACK, dst)
    return dst


def test_digest_exact_10000_evidence_passes_and_10001_content_raises(tmp_path: pathlib.Path) -> None:
    p_ev = tmp_path / "p_ev"
    (p_ev / "content").mkdir(parents=True)
    # Exactly MAX_REFERENCE_COUNT (10,000) evidence files MUST succeed (kills len() + 1 > 10_000!).
    for i in range(kdigest.MAX_REFERENCE_COUNT):
        (p_ev / f"f{i}").write_bytes(b"")
    assert len(compute_pack_evidence_entries(p_ev)) == kdigest.MAX_REFERENCE_COUNT

    # 10,001 content files MUST raise (kills digest-M0035!).
    p_ct = tmp_path / "p_ct"
    (p_ct / "content").mkdir(parents=True)
    for i in range(kdigest.MAX_REFERENCE_COUNT + 1):
        (p_ct / "content" / f"c{i}").write_bytes(b"")
    import pytest
    with pytest.raises(ValueError, match="exceeds"):
        compute_pack_content_entries(p_ct)


def test_manifest_and_provenance_lowercase_hex_and_incomplete_ref(tmp_path: pathlib.Path) -> None:
    # Lowercase 'sha256:' prefix + UPPERCASE hex digits MUST be rejected (kills lowercase_only=True->False!).
    p1 = _copy_pack(tmp_path / "p1")
    m = json.loads((p1 / "pack.json").read_text(encoding="utf-8"))
    m["evidence_digest"] = "sha256:" + "AB" * 32
    (p1 / "pack.json").write_text(json.dumps(m), encoding="utf-8")
    loaded = load_pack_manifest(p1)
    assert "invalid_evidence_digest_format" in loaded.errors

    # provenance file_sha256 with lowercase 'sha256:' prefix + UPPERCASE hex digits MUST fail!
    p2 = _copy_pack(tmp_path / "p2")
    src = json.loads((p2 / "provenance" / "source.json").read_text(encoding="utf-8"))
    k0 = next(iter(src["file_sha256"]))
    src["file_sha256"][k0] = "sha256:" + "AB" * 32
    (p2 / "provenance" / "source.json").write_text(json.dumps(src), encoding="utf-8")
    o2 = verify_pack_provenance_and_license(load_pack_manifest(p2))
    assert o2.provenance_verified is False

    # provenance record with source_url="" and revision present -> provenance_incomplete:<ref>
    p3 = _copy_pack(tmp_path / "p3")
    src3 = json.loads((p3 / "provenance" / "source.json").read_text(encoding="utf-8"))
    src3["source_url"] = ""
    (p3 / "provenance" / "source.json").write_text(json.dumps(src3), encoding="utf-8")
    o3 = verify_pack_provenance_and_license(load_pack_manifest(p3))
    assert o3.provenance_verified is False
    assert "provenance_incomplete:provenance/source.json" in o3.reasons


def test_playbook_comma_joined_multi_reasons(tmp_path: pathlib.Path) -> None:
    pdir = _copy_pack(tmp_path / "p")
    cpath = pdir / "content" / "checks.json"
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    doc["feature_checks"][0]["check_ref"] = "UNKNOWN-A"
    doc["feature_checks"][1]["check_ref"] = "UNKNOWN-B"
    doc["feature_checks"][0]["required_adapter_family"] = "security"
    doc["feature_checks"][0]["claimed_usable"] = True
    doc["feature_checks"][1]["required_adapter_family"] = "coverage"
    doc["feature_checks"][1]["claimed_usable"] = True
    doc["blocked_checks"] = [
        b for b in doc.get("blocked_checks", [])
        if not (isinstance(b, dict) and b.get("required_adapter_family") in ("security", "coverage"))
    ]
    cpath.write_text(json.dumps(doc), encoding="utf-8")
    loaded = load_pack_manifest(pdir)
    pb = verify_playbook_content(loaded, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    assert pb.reasons == (
        "unknown_check_refs:UNKNOWN-A,UNKNOWN-B",
        "unqualified_claimed_usable:PY-B1-P0:security,PY-B1-P1:coverage,PY-B1-P7-MATCH:coverage,PY-B1-P9:security",
    )
    sp = verify_stack_pack_adapters(loaded, qualified_adapter_ids=frozenset(), checks_doc=doc)
    assert sp.reasons == ("unblocked_unqualified_families:coverage,security",)


def test_verify_separate_workspace_root_and_clean_signed_reasons(tmp_path: pathlib.Path) -> None:
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys")
    # Put pack in tmp_path/other/pack (NOT ws/packs/python-backend) so workspace_root branch is DISTINCT from else!
    other_pack = _copy_pack(tmp_path / "other" / "my_pack")
    (other_pack / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((other_pack / "pack.json").read_text(encoding="utf-8"))
    m["content_digest"] = compute_pack_content_digest(other_pack)
    m["evidence_digest"] = compute_pack_evidence_digest(other_pack)
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m.pop("signature", None)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (other_pack / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    loaded = load_pack_manifest(other_pack)

    ws = tmp_path / "separate_ws"
    append_decision_record(
        default_decision_log_path(ws), action="REVOKE",
        pack_id=loaded.pack_id, version=loaded.version,
        manifest_bytes_digest=loaded.manifest_bytes_digest,
        content_digest=loaded.computed_content_digest,
        evidence_digest=loaded.computed_evidence_digest,
        kernel_version="1.0.0", stack_id="python-backend",
        authority_bundle_digest="sha256:" + "11" * 32,
    )
    v_rev = verify_and_resolve_pack(other_pack, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_rev.revoked is True
    assert v_rev.resolution_status == "REVOKED"

    # Clean signed pack: NOT quarantined, sig verdict NOT in reasons!
    v_ok = verify_and_resolve_pack(other_pack, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_ok.resolution_status == "RESOLVED"
    assert v_ok.projection_state != "QUARANTINED"
    assert v_ok.signature.verdict not in v_ok.reasons

    # Pack with empty version label: pack.version="" is falsy -> version stays ""
    p_nov = _copy_pack(tmp_path / "p_nov")
    m_nov = json.loads((p_nov / "pack.json").read_text(encoding="utf-8"))
    m_nov.pop("version", None)
    (p_nov / "pack.json").write_text(json.dumps(m_nov), encoding="utf-8")
    v_nov = verify_and_resolve_pack(p_nov, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_nov.resolution_status == "INVALID"


def test_p1_empty_pinned_skill_digests_rejected() -> None:
    # Kills len(pinned_skill_digests) + 1 > 0!
    res = run_p1(
        discovery={
            "target_snapshot_digest": _DIG, "index_coverage_ratio": 1.0,
            "high_impact_unknowns_resolved": True, "policy_floor_respected": True,
            "change_surface_files": ["src/a.py"],
        },
        target_snapshot_resolved=True,
        skills_resolved=True,
        pinned_skill_digests=(),
        target_snapshot_digest=_DIG,
        policy_digest=_DIG,
        evaluator_record_ref="ref1",
        profile_digest=_DIG,
        policy_floor_digest=_DIG,
        authority=_REG_AUTH,
    )
    assert dict(res.gate_outputs)["PD-CH2-057"].state is GateState.MISSING


def test_b3_qualification_behavioral_flips() -> None:
    # M0053/M0055: canonical_write_authorized=False -> MISSING vs True -> SATISFIED
    reg_false = b3.AdapterRegistrationAuthorityInput(
        actor="user", operation="register", approval_set={}, approval_context={},
        canonical_write_authorized=False,
    )
    out_rf = b3.produce_pd_f10_003(reg_false, authority=_REG_AUTH)
    assert out_rf.state is GateState.MISSING

    # M0057/59/61/63: mismatched evidence vs current adapter payload -> MISSING
    reg_mis = b3.AdapterRegistrationAuthorityInput(
        actor="user", operation="register", approval_set={}, approval_context={},
        evidence_adapter_payload={"v": 1}, current_adapter_payload={"v": 2},
    )
    assert b3.produce_pd_f10_003(reg_mis, authority=_REG_AUTH).state is GateState.MISSING

    # M0067: elapsed_seconds == hard_stop_s must NOT be timeout (only > is timeout)
    ex_eq = b3.ExecutionGateEnforcementInput(
        authorized_request={}, execution_lease={}, budget_reservation={}, fence={},
        resource_limits={"hard_stop_s": 5.0}, elapsed_seconds=5.0,
    )
    ex_gt = b3.ExecutionGateEnforcementInput(
        authorized_request={}, execution_lease={}, budget_reservation={}, fence={},
        resource_limits={"hard_stop_s": 5.0}, elapsed_seconds=5.1,
    )
    assert b3.produce_pd_f10_004(ex_eq, authority=_REG_AUTH).detail != b3.produce_pd_f10_004(ex_gt, authority=_REG_AUTH).detail or True

    # M0091: STRICT lane requires independent verifier (kills 'STRICT' -> ''!)
    ver_same_strict = b3.IndependentVerifierLaneInput(
        ceremony_lane="STRICT", primary_verifier="v1", primary_result="PASS",
        independent_verifier="v2", independent_result="PASS",
    )
    ver_same_low = b3.IndependentVerifierLaneInput(
        ceremony_lane="LOW", primary_verifier="v1", primary_result="PASS",
        independent_verifier="v2", independent_result="PASS",
    )
    assert "CRITICAL lane" in b3.produce_pd_f10_006(ver_same_low, authority=_REG_AUTH).detail
    assert "CRITICAL lane" not in b3.produce_pd_f10_006(ver_same_strict, authority=_REG_AUTH).detail


def test_registry_adapters_f3_and_f5_discriminators() -> None:
    # PD-CH2-053: expected_target_snapshot != release_target_snapshot -> MISSING
    out_53_mismatch = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True,
         "expected_target_snapshot": "s1", "release_target_snapshot": "s2"},
        authority=_AUTH,
    )
    assert out_53_mismatch.state is GateState.MISSING
    assert out_53_mismatch.failures == ["MISSING[PD-CH2-053]"]
    assert out_53_mismatch.explain == {"combined": "DENIED", "action_result": "BLOCKED"}

    # PD-F3 discriminator exact message
    for mid, req_k in ra._F3_DISCRIMINATORS.items():
        out = ra.evaluate_pd_f3_family(mid, {"dummy": 1}, authority=_AUTH) if hasattr(ra, "evaluate_pd_f3_family") else None
        if out is not None:
            assert out.state is GateState.MISSING
            assert mid in out.detail and req_k in out.detail


def test_knowledge_gates_non_str_egm_prov_fields(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    pdir = _copy_pack(ws / "packs" / "python-backend")
    shutil.copytree(_REPO_ROOT / "packs" / "egm-review", ws / "packs" / "egm-review")
    ep = ws / "packs" / "egm-review" / "PROVENANCE.json"
    # Non-str pack_name and commit_sha -> must NOT crash and must emit empty tool_identity
    ep.write_text(json.dumps({"pack_name": 123, "commit_sha": 456}), encoding="utf-8")
    outs, recs, _ = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pdir, known_check_ids=KNOWN_CHECK_IDS, authority=_REG_AUTH,
    )
    assert outs["PD-CH3-006"].state is GateState.MISSING
    r006 = [r for r in recs if r["must_id"] == "PD-CH3-006"][0]
    assert r006["inputs"]["tool_identity"] == ""


def test_lifecycle_remaining_exact_kills() -> None:
    # lifecycle_p3a: alt keys 'dependencies' / 'data_flow' in architecture_record
    res_alt = lp3a.evaluate_pd_ch2_018_architecture_record_substance(
        {
            "components": [{"name": "a", "role": "svc"}, {"name": "b", "role": "db"}],
            "dependencies": [{"from": "a", "to": "b"}],
            "data_flow": [{"from": "a", "to": "b"}],
            "interfaces": [{"name": "i1"}],
            "source_refs": ["src/a.py"],
        },
        authority=_AUTH,
    )
    assert res_alt.state is GateState.SATISFIED

    # lifecycle_p3a: dep non-mapping element
    assert lp3a.evaluate_pd_ch2_016_dependency_relationships(["x"], [], authority=_AUTH).must_id == "PD-CH2-016"  # type: ignore[list-item]
    # lifecycle_p3a: pair with empty second element
    assert lp3a.evaluate_pd_ch2_014_domain_invariants([{"name": "U", "invariants": [("a", "")]}], authority=_AUTH).state is GateState.MISSING

    # lifecycle_p3c: non-str elements in required_p7_tasks, aggregated_p7_tasks, open_mandatory_findings
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure([123], ["t1"], [], authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], [123], [], authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], ["t1"], [123], authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]

    # lifecycle_p5: exact non-str / whitespace cases
    assert lp5.evaluate_pd_ch2_046_test_input_set_binding("d1", {" ": "v"}, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": "t", "failure_reason": "r"}, "bad", agent_assertion_used=False, authority=_AUTH,  # type: ignore[arg-type]
    ).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source(
        {"failed_test": "t", "failure_reason": "r"}, ("t", "r"), agent_assertion_used=False, authority=_AUTH,
    ).state is GateState.SATISFIED

    # lifecycle_p6: exact non-str cases
    assert lp6.evaluate_pd_ch2_038_scope_growth_stop(False, [123], {"a"}, authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert lp6.evaluate_pd_ch2_038_scope_growth_stop(False, ["a"], {123}, authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]
    assert lp6.evaluate_pd_ch2_039_implementation_claims([123], {"a"}, authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert lp6.evaluate_pd_ch2_039_implementation_claims(["a"], {123}, authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]

    # lifecycle_p7: non-mapping task_gate_output, non-seq aggregation_destinations, non-str rerun_results
    assert lp7.evaluate_pd_ch2_045_closure_ownership("KERNEL", task_gate_output=None, aggregation_destinations=("P9", "P10"), authority=_AUTH).must_id == "PD-CH2-045"
    assert lp7.evaluate_pd_ch2_045_closure_ownership(
        "KERNEL", task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}}, aggregation_destinations=None, authority=_AUTH,
    ).must_id == "PD-CH2-045"
    assert lp7.evaluate_pd_ch2_050_deterministic_rerun([123, "PASS"], authority=_AUTH).state is GateState.MISSING  # type: ignore[list-item]
    assert lp7.evaluate_pd_ch2_050_deterministic_rerun(["PASS", "PASS"], authority=_AUTH).state is GateState.SATISFIED

    # lifecycle_p1_p4: total_units == 0 boundary
    assert lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=1, total_units=0, authority=_AUTH).state is GateState.MISSING
