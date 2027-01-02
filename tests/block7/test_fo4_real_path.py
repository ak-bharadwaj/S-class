"""Real-path tests for Block 7 Fix Order 4 (A1..A8, B1..B6)."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from sclass.config.canonical import sha256_prefixed
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path, load_decision_log
from sclass.knowledge.digest import compute_pack_transformation_digest
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.normalize import inspect_advisory_egm_pack, normalize_process_source
from sclass.knowledge.pinning import pinnable_digests
from sclass.knowledge.playbook import load_checks_document, verify_playbook_content
from sclass.knowledge.qualification import REQUIRED_16_FIELDS, derive_activation_facts
from sclass.knowledge.resolve import resolve_knowledge_packs
from sclass.knowledge.trust import _load_trusted_publishers
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS, evaluate_all_knowledge_gates
from sclass.lifecycle.run import _build_wire_request_envelope, run_t0_product_flow
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from sclass.mcp import SClassMCPServer
from sclass.product.audit_export import export_audit_bundle
from sclass.product.oss_qualification_playbook import (
    QUALIFIED_EVALUATOR_BOUNDARY,
    evaluate_pd_ch6_014_oss_qualification_record,
)
from sclass.product.producers.b3_qualification import ProjectClassFitInput, produce_pd_ch2_062
from sclass.qualification.trust_keys import load_trusted_registry_keys
from sclass_runtime_v6_0_1 import SQLiteEventStore
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _cli(ws: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{_REPO_ROOT / 'src'}:{_REPO_ROOT}"
    return subprocess.run(
        [sys.executable, "-m", "sclass.cli", "--workspace", str(ws), *args],
        cwd=ws,
        capture_output=True,
        text=True,
        env=env,
    )


def test_fo4_a1_playbook_separate_feature_bugfix_and_strict_items() -> None:
    pk = load_pack_manifest(_REPO_ROOT / "packs" / "python-backend")
    doc = load_checks_document(_REPO_ROOT / "packs" / "python-backend")
    ok = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=doc)
    assert ok.valid is True
    assert len(ok.phases_covered) == 12

    # Missing bugfix phase rejected
    d_bf = json.loads(json.dumps(doc))
    d_bf["bugfix_checks"] = [x for x in d_bf["bugfix_checks"] if x["phase"] != "P11"]
    r_bf = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_bf)
    assert r_bf.valid is False
    assert any(r.startswith("missing_bugfix_phases:") for r in r_bf.reasons)

    # Non-bool claimed_usable rejected
    d_cu = json.loads(json.dumps(doc))
    d_cu["feature_checks"][0]["claimed_usable"] = "yes"
    r_cu = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_cu)
    assert r_cu.valid is False
    assert "invalid_claimed_usable_type" in r_cu.reasons

    # Blocked item missing policy/reason rejected and never contributes coverage
    d_blk = json.loads(json.dumps(doc))
    d_blk["blocked_checks"].append({"id": "B-BAD", "phase": "P0", "required_adapter_family": "schema"})
    r_blk = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_blk)
    assert r_blk.valid is False
    assert "blocked_item_missing_policy" in r_blk.reasons
    assert "blocked_item_missing_reason" in r_blk.reasons


def test_fo4_a2_normalize_strict_and_knowledge_gates_absent_source_missing(tmp_path: pathlib.Path) -> None:
    empty_norm = normalize_process_source({"items": []}, known_check_ids=KNOWN_CHECK_IDS)
    assert empty_norm.normalized_into_sclass_owned_checks is False
    assert "no_items_supplied" in empty_norm.reasons

    good_cid = sorted(KNOWN_CHECK_IDS)[0]
    partial_norm = normalize_process_source(
        {"items": [{"id": "ok-1", "phase": "P1", "sclass_check_ref": good_cid}, {"id": "bad-1"}]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert partial_norm.normalized_into_sclass_owned_checks is False
    assert "dropped_items:1" in partial_norm.reasons

    outs, _recs, _sec = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=_REPO_ROOT / "packs" / "python-backend",
        known_check_ids=KNOWN_CHECK_IDS,
        authority=test_only_registry_authority(),
        external_source_doc=None,
    )
    assert outs["PD-CH7-015"].state.value == "MISSING"


def test_fo4_a3_resolve_protects_pack_checks_floors_and_validates_overlay_adds() -> None:
    known = {"P-A", "PK-1", "VALID-NEW"}
    res = resolve_knowledge_packs(
        policy_checks=["P-A"],
        policy_floors={"f": 5},
        selected_pack_checks=["PK-1"],
        selected_pack_floors={"pf": 4},
        org_overlay={"remove_checks": ["PK-1"], "add_checks": ["FAKE-99", "VALID-NEW"], "floors": {"pf": 2}},
        known_check_ids=known,
    )
    assert "PK-1" in res.effective_checks
    assert "PK-1" in res.mandatory_checks
    assert "VALID-NEW" in res.effective_checks
    assert "FAKE-99" not in res.effective_checks
    assert res.lower_tier_removes_mandatory is True
    assert "org_overlay:attempted_remove_mandatory:PK-1" in res.rejected_conflicts
    assert "org_overlay:unknown_check:FAKE-99" in res.rejected_conflicts
    assert any(c.startswith("org_overlay:attempted_weaken_floor:pf:") for c in res.rejected_conflicts)


def test_fo4_a4_a5_mcp_blocks_quarantined_and_stale_pin_and_unsigned_lint_quarantines(tmp_path: pathlib.Path) -> None:
    # A5: unsigned pack with lint defect must be QUARANTINED (not UNSIGNED_CANDIDATE) and pinnable_digests == ()
    qdir = tmp_path / "packs" / "python-backend"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", qdir)
    pm = json.loads((qdir / "pack.json").read_text(encoding="utf-8"))
    pm["check_refs"] = ["NO-SUCH-CHECK-999"]
    (qdir / "pack.json").write_text(json.dumps(pm, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_q = verify_and_resolve_pack(qdir, workspace_root=tmp_path, known_check_ids=KNOWN_CHECK_IDS)
    assert v_q.resolution_status == "QUARANTINED"
    assert pinnable_digests(v_q, allow_unsigned_candidate=True) == ()

    # Populate a real T0 SQLite DB in a workspace
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    db = tmp_path / "t0.sqlite"
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    run_t0_product_flow(
        workspace_root=ws,
        db_path=db,
        evidence_dir=ws / ".sclass" / "evidence",
        bundle_path=ws / ".sclass" / "t0_audit_bundle.json",
        workspace_id="ws-fo4-mcp",
        authority=auth,
    )
    store = SQLiteEventStore(str(db))
    try:
        st = store._load_canonical_state("ws-fo4-mcp")
    finally:
        store.close()
    prov = resolve_state_binding_provenance(st)
    assert prov.status == "SOURCED" and prov.binding is not None
    snap = prov.binding.workspace_snapshot_id

    # A4: QUARANTINED blocks session_open and next_step
    srv_q = SClassMCPServer(workspace_root=ws, db_path=str(db), workspace_id="ws-fo4-mcp")
    srv_q.wire_router.set_pack_resolver(
        lambda: {"skill_digests": ("sha256:" + "a" * 64,), "pack_digests": ("sha256:" + "b" * 64,), "resolution_status": "QUARANTINED", "trusted": False, "revoked": False}
    )
    r_open_q = srv_q.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 1, "method": "session_open",
        "params": _build_wire_request_envelope(
            method="session_open", request_id="fo4-q-open", principal_ref="dev", task_ref="t1", session_binding_ref="pending-open",
            payload={"task_ref": "t1", "principal_ref": "dev", "target_snapshot_ref": snap, "requested_capabilities": []},
        ),
    })
    assert r_open_q is not None and r_open_q["result"]["result"] == "BLOCKED"
    assert r_open_q["result"]["gate_output"]["failures"][0]["check_id"] == "QUARANTINED_KNOWLEDGE_PACK"

    # A4: stale pin blocks next_step when resolved digest changes after session_open
    dig_a = "sha256:" + "1" * 64
    dig_b = "sha256:" + "2" * 64
    holder = {"skill_digests": (dig_a,), "pack_digests": (dig_a,), "resolution_status": "RESOLVED", "trusted": True, "revoked": False}
    srv_s = SClassMCPServer(workspace_root=ws, db_path=str(db), workspace_id="ws-fo4-mcp")
    srv_s.wire_router.set_pack_resolver(lambda: dict(holder))
    r_open_ok = srv_s.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 1, "method": "session_open",
        "params": _build_wire_request_envelope(
            method="session_open", request_id="fo4-s-open", principal_ref="dev", task_ref="t1", session_binding_ref="pending-open",
            payload={"task_ref": "t1", "principal_ref": "dev", "target_snapshot_ref": snap, "requested_capabilities": []},
        ),
    })
    assert r_open_ok is not None and r_open_ok["result"]["result"] == "OK"
    sref = r_open_ok["result"]["resource_refs"][0].split("sclass://session/", 1)[1]
    holder["skill_digests"] = (dig_b,)
    r_next_stale = srv_s.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 2, "method": "next_step",
        "params": _build_wire_request_envelope(
            method="next_step", request_id="fo4-s-next", principal_ref="dev", task_ref="t1", session_binding_ref=sref,
            payload={"task_ref": "t1", "phase": "P0", "last_gate_digest": "sha256:" + "3" * 64},
        ),
    })
    assert r_next_stale is not None and r_next_stale["result"]["result"] == "BLOCKED"
    assert r_next_stale["result"]["gate_output"]["failures"][0]["check_id"] == "STALE_PACK_PIN"


def test_fo4_a6_cli_scope_replay_and_path_traversal_refused(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "other-pack")
    v = verify_and_resolve_pack(ws / "packs" / "python-backend", workspace_root=ws, known_check_ids=KNOWN_CHECK_IDS)
    cd = str(v.pack.computed_content_digest)
    log_p = default_decision_log_path(ws)

    # Path traversal rejected
    r_trav = _cli(ws, "pack", "revoke", "../python-backend", "--rehearsal")
    assert r_trav.returncode == 2
    assert not log_p.exists()

    # Revoke-scoped bundle replayed for activate -> refused (rc=6), nothing written
    bp_rev = _write_rehearsal_bundle(tmp_path / "b_rev", scope=f"pack:revoke:python-backend:{cd}")
    r_replay_act = _cli(ws, "pack", "activate", "python-backend", "--authority", str(bp_rev), "--rehearsal")
    assert r_replay_act.returncode == 6
    assert not log_p.exists()

    # Revoke-scoped bundle replayed for another pack_id -> refused (rc=6), nothing written
    r_replay_other = _cli(ws, "pack", "revoke", "other-pack", "--authority", str(bp_rev), "--rehearsal")
    assert r_replay_other.returncode == 6
    assert not log_p.exists()

    # Revoke-scoped bundle replayed for changed content digest -> refused (rc=6), nothing written
    bp_wrong_dig = _write_rehearsal_bundle(tmp_path / "b_dig", scope=f"pack:revoke:python-backend:sha256:{'9' * 64}")
    r_replay_dig = _cli(ws, "pack", "revoke", "python-backend", "--authority", str(bp_wrong_dig), "--rehearsal")
    assert r_replay_dig.returncode == 6
    assert not log_p.exists()

    # Exact matching scope succeeds and writes decisions.jsonl
    r_ok = _cli(ws, "pack", "revoke", "python-backend", "--authority", str(bp_rev), "--rehearsal")
    assert r_ok.returncode == 0
    assert load_decision_log(log_p).valid is True
    assert len(load_decision_log(log_p).records) == 1

    # MIGRATE without non-zero lowercase sha256 projection digest refused by decisions.py
    with pytest.raises(ValueError, match="MIGRATE requires"):
        append_decision_record(
            log_p, action="MIGRATE", pack_id="python-backend", version="migration",
            manifest_bytes_digest="sha256:" + "a" * 64, content_digest="sha256:" + "b" * 64,
            evidence_digest="NOT-A-DIGEST", kernel_version="6.0.1", stack_id="python-backend",
            authority_bundle_digest="sha256:" + "c" * 64,
        )


def test_fo4_a7_audit_export_roundtrip_preserves_knowledge_and_sources(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    res = run_t0_product_flow(
        workspace_root=ws, db_path=tmp_path / "t0.sqlite", evidence_dir=ws / ".sclass" / "evidence",
        bundle_path=ws / ".sclass" / "t0_audit_bundle.json", workspace_id="ws-fo4-rt", authority=auth,
    )
    src_bundle_p = ws / ".sclass" / "t0_audit_bundle.json"
    src_bundle = json.loads(src_bundle_p.read_text(encoding="utf-8"))
    assert src_bundle["sources"]["EventStore"]["record_count"] == res.event_count
    assert src_bundle["sources"]["VerificationPlan"]["record_count"] == 0

    out1 = tmp_path / "exp1.json"
    r1 = _cli(ws, "audit", "export", "--source-bundle", str(src_bundle_p), "--out", str(out1))
    assert r1.returncode == 0, r1.stderr
    b1 = json.loads(out1.read_text(encoding="utf-8"))
    assert b1["knowledge"] == src_bundle["knowledge"]
    assert b1["sources"] == src_bundle["sources"]

    out2 = tmp_path / "exp2.json"
    r2 = _cli(ws, "audit", "export", "--source-bundle", str(out1), "--out", str(out2))
    assert r2.returncode == 0, r2.stderr
    b2 = json.loads(out2.read_text(encoding="utf-8"))
    assert b2["knowledge"] == b1["knowledge"]
    assert b2["sources"] == b1["sources"]

    # Standalone export_audit_bundle must not fabricate EventStore count or VerificationPlan count=1
    bare = export_audit_bundle([], event_store_digest="sha256:" + "1" * 64, verification_plan_digest="sha256:" + "2" * 64)
    assert bare["sources"]["EventStore"]["record_count"] == 0
    assert bare["sources"]["VerificationPlan"]["record_count"] == 0


def test_fo4_b_group_regressions(tmp_path: pathlib.Path) -> None:
    # B1: scan_bundle rejects tampered bundle_sha256, replay_2 mismatch, None content_digest, bad evidence/decision_log
    sys.path.insert(0, str(_REPO_ROOT / "tools"))
    import b6_no_fabrication_scan as b6s
    ev = tmp_path / "ev"
    ev.mkdir()
    blob = b"data"
    h = sha256_prefixed(blob)
    (ev / h.split(":")[1]).write_bytes(blob)
    raw_map = {"a": h}
    b_bad = {
        "raw_artifacts": raw_map,
        "raw_artifacts_digest": sha256_prefixed(json.dumps(raw_map, sort_keys=True).encode()),
        "bundle_sha256": "WRONG",
        "event_count": 1,
        "event_store_digest": "sha256:" + "1" * 64,
        "replay_digest": "sha256:" + "1" * 64,
        "replay_2_digest": "sha256:" + "2" * 64,
        "knowledge": {"packs": [{"content_digest": None, "evidence_digest": "BAD"}], "decision_log": {"head_digest": "BAD", "records": "not-list"}},
    }
    bp = tmp_path / "b.json"
    bp.write_text(json.dumps(b_bad), encoding="utf-8")
    ok_s, errs = b6s.scan_bundle(bp, ev)
    assert ok_s is False
    assert any("bundle_sha256 mismatch" in e for e in errs)
    assert any("replay_2_digest != event_store_digest" in e for e in errs)
    assert any("content_digest missing or None" in e for e in errs)
    assert any("evidence_digest invalid" in e for e in errs)
    assert any("head_digest invalid" in e for e in errs)
    assert any("records must be a list" in e for e in errs)

    # B2: b3_qualification missing returns must_id and to_dict() succeeds
    out_b2 = produce_pd_ch2_062(ProjectClassFitInput(project_class="S1", must_id="PD-CH2-062", fit_evidence={}, qualification_record={}))
    assert out_b2.must_id == "PD-CH2-062"
    assert out_b2.to_dict()["explain"] == {"reason": "PD-CH2-062: fit_evidence and qualification_record required"}

    # B3: tampered egm PROVENANCE.json fails inspect_advisory_egm_pack; verify_egm_provenance error path has status='FAIL'
    ew = tmp_path / "ew"
    shutil.copytree(_REPO_ROOT / "packs/egm-review", ew / "packs/egm-review")
    pj = ew / "packs/egm-review/PROVENANCE.json"
    pd_doc = json.loads(pj.read_text(encoding="utf-8"))
    pd_doc["license"]["license_sha256"] = "sha256:" + "f" * 64
    pj.write_text(json.dumps(pd_doc), encoding="utf-8")
    ver_egm = inspect_advisory_egm_pack(ew)
    assert ver_egm.manifest_valid is False
    assert "provenance_license_sha256_mismatch" in ver_egm.reasons
    import verify_egm_provenance as vep
    ok_vep, sum_vep = vep.verify_provenance(tmp_path / "nope.json", repo_root=_REPO_ROOT, check_git_tree=False)
    assert ok_vep is False and sum_vep["status"] == "FAIL"

    # B4: REVOKED entry skipped while ACTIVE stays loaded in both trust.py & trust_keys.py; malformed fails closed
    p1 = Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    p2 = Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    tp_f = tmp_path / "tp.json"
    tp_f.write_text(json.dumps({"schema_version": "1.0", "publishers": {
        "a": {"key_id": "k1", "trust_root": "r1", "principal_id": "p1", "public_key_hex": p1, "status": "ACTIVE"},
        "r": {"key_id": "k2", "trust_root": "r2", "principal_id": "p2", "public_key_hex": p2, "status": "REVOKED"},
    }}), encoding="utf-8")
    pubs, err = _load_trusted_publishers(tp_f)
    assert err is None and list(pubs.keys()) == ["a"]
    tk_f = tmp_path / "tk.json"
    tk_f.write_text(json.dumps({"schema_version": "1.0", "trusted_keys": [
        {"key_id": "k1", "trust_root": "r1", "principal_id": "p1", "public_key_hex": p1, "status": "ACTIVE"},
        {"key_id": "k2", "trust_root": "r2", "principal_id": "p2", "public_key_hex": p2, "status": "REVOKED"},
    ]}), encoding="utf-8")
    assert [k.key_id for k in load_trusted_registry_keys(tk_f)] == ["k1"]

    # B5: bare QUALIFIED dict rejected by derive_activation_facts and PD-CH6-014
    sq, _rv = derive_activation_facts(
        pack_id="p", version="1.0.0", kernel_version="6.0.1", stack_id="python-backend", adapter_families=["unit"],
        qualification_records=[{"pack_id": "p", "version": "1.0.0", "kernel_version": "6.0.1", "stack_id": "python-backend", "adapter_families": ["unit"], "status": "QUALIFIED"}],
        revocation_records=[],
    )
    assert sq is False
    for bad_dig in ("x", "sha256:" + "0" * 64, "not-a-sha256"):
        bad_q = {
            **{f: "ev-" + f for f in REQUIRED_16_FIELDS},
            "qualification_status": "QUALIFIED",
            "install_digest": bad_dig,
            "record_digest": "sha256:" + "2" * 64,
        }
        assert evaluate_pd_ch6_014_oss_qualification_record(bad_q, authority=QUALIFIED_EVALUATOR_BOUNDARY).state.value == "MISSING"
        sq_bad, _ = derive_activation_facts(
            pack_id="p", version="1.0.0", kernel_version="6.0.1", stack_id="python-backend", adapter_families=["unit"],
            qualification_records=[{**bad_q, "pack_id": "p", "version": "1.0.0", "kernel_version": "6.0.1", "stack_id": "python-backend", "adapter_families": ["unit"], "status": "QUALIFIED"}],
            revocation_records=(),
        )
        assert sq_bad is False
    unv_q = {
        **{f: "UNVERIFIED" for f in REQUIRED_16_FIELDS},
        "qualification_status": "UNVERIFIED",
    }
    assert evaluate_pd_ch6_014_oss_qualification_record(unv_q, authority=QUALIFIED_EVALUATOR_BOUNDARY).state.value == "SATISFIED"
    sq_unv, _ = derive_activation_facts(
        pack_id="p", version="1.0.0", kernel_version="6.0.1", stack_id="python-backend", adapter_families=["unit"],
        qualification_records=[{**unv_q, "pack_id": "p", "version": "1.0.0", "kernel_version": "6.0.1", "stack_id": "python-backend", "adapter_families": ["unit"], "status": "UNVERIFIED"}],
        revocation_records=(),
    )
    assert sq_unv is False

    # B6: transformation_digest distinguishes identical bytes under different filenames
    da = tmp_path / "da"
    (da / "content").mkdir(parents=True)
    (da / "content/alpha.md").write_bytes(b"same")
    db = tmp_path / "db"
    (db / "content").mkdir(parents=True)
    (db / "content/beta.md").write_bytes(b"same")
    assert compute_pack_transformation_digest(da) != compute_pack_transformation_digest(db)
