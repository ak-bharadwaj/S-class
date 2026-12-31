"""Real-path tests for Block 7 Fix Order 3 (SD-10..SD-13)."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from sclass.config.canonical import DEFAULT_PROTOCOL_VERSION, sha256_prefixed
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path, load_decision_log
from sclass.knowledge.digest import compute_pack_transformation_digest
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.migration import (
    PackMigrationError,
    project_pack_migration,
    project_revocation_invalidation,
)
from sclass.knowledge.pinning import pinnable_digests, pinning_descriptor
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    produce_pd_ch6_012_steppack_digest_pinning,
    produce_pd_ch6_013_stack_pack_adapters,
    produce_pd_ch6_014_oss_qualification_record,
)
from sclass.lifecycle.run import _build_wire_request_envelope, _is_mcp_batch_ok
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _pack_cli(ws: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{_REPO_ROOT / 'src'}:{_REPO_ROOT}"
    return subprocess.run(
        [sys.executable, "-m", "sclass.cli", "--workspace", str(ws), *args],
        cwd=ws,
        capture_output=True,
        text=True,
        env=env,
    )


def test_sd10_envelope_protocol_and_strict_batch_validation() -> None:
    env = _build_wire_request_envelope(
        method="session_open",
        request_id="req-1",
        principal_ref="dev-1",
        task_ref="T-1",
        session_binding_ref="pending-open",
        payload={
            "task_ref": "T-1",
            "principal_ref": "dev-1",
            "target_snapshot_ref": "snap-1",
            "requested_capabilities": [],
        },
    )
    assert env["protocol_version"] == DEFAULT_PROTOCOL_VERSION
    assert env["method"] == "session_open"
    assert env["request_digest"].startswith("sha256:")

    valid_batch = [
        {"id": 1, "result": {"result": "OK", "error": None, "resource_refs": ["sclass://session/s-1"]}},
        {"id": 2, "result": {"result": "OK", "error": None, "resource_refs": []}},
        {"id": 3, "result": {"result": "OK", "error": None, "resource_refs": []}},
        {"id": 4, "result": {"result": "OK", "error": None, "resource_refs": []}},
    ]
    assert _is_mcp_batch_ok(valid_batch) is True
    assert _is_mcp_batch_ok([{"id": i, "error": {"code": -1}} for i in range(1, 5)]) is False
    assert _is_mcp_batch_ok([{"id": i, "result": {"status": "INVALID_REQUEST"}} for i in range(1, 5)]) is False
    assert _is_mcp_batch_ok([{"id": i, "result": {"result": "OK", "error": {"code": "STALE_BINDING"}}} for i in range(1, 5)]) is False
    assert _is_mcp_batch_ok([valid_batch[0], valid_batch[1], valid_batch[3], valid_batch[2]]) is False
    assert _is_mcp_batch_ok([
        {"id": 1, "result": {"result": "OK", "error": None, "resource_refs": []}},
        *valid_batch[1:],
    ]) is False
    assert _is_mcp_batch_ok([
        valid_batch[0],
        {"id": 2, "result": {"result": "BLOCKED", "error": None, "resource_refs": []}},
        *valid_batch[2:],
    ]) is False


def test_sd11_pinnable_digests_all_statuses_and_type_guards(tmp_path: pathlib.Path) -> None:
    # 1. Shipped unsigned candidate pack -> () in production, digest+trusted=False only with explicit opt-in
    unsigned_dir = _REPO_ROOT / "packs" / "python-backend"
    v_unsigned = verify_and_resolve_pack(
        unsigned_dir,
        workspace_root=_REPO_ROOT,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_unsigned.resolution_status == "UNSIGNED_CANDIDATE"
    assert pinnable_digests(v_unsigned) == ()
    assert pinning_descriptor(v_unsigned) == {
        "digests": (),
        "trusted": False,
        "resolution_status": "UNSIGNED_CANDIDATE",
    }
    opt_in = pinning_descriptor(v_unsigned, allow_unsigned_candidate=True)
    assert opt_in["digests"] == (v_unsigned.pack.computed_content_digest,)
    assert opt_in["trusted"] is False
    assert opt_in["resolution_status"] == "UNSIGNED_CANDIDATE"

    q_dir = tmp_path / "q_unsigned"
    shutil.copytree(unsigned_dir, q_dir)
    q_m = json.loads((q_dir / "pack.json").read_text(encoding="utf-8"))
    q_m["check_refs"] = ["UNKNOWN-CHECK-999"]
    (q_dir / "pack.json").write_text(json.dumps(q_m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_q_uns = verify_and_resolve_pack(q_dir, workspace_root=tmp_path, known_check_ids=KNOWN_CHECK_IDS)
    assert v_q_uns.lint.quarantined is True
    assert pinnable_digests(v_q_uns, allow_unsigned_candidate=True) == ()

    with pytest.raises(TypeError, match="exact bool"):
        pinnable_digests(v_unsigned, allow_unsigned_candidate=1)  # type: ignore[arg-type]

    assert pinnable_digests(None) == ()  # type: ignore[arg-type]
    assert pinning_descriptor(None) == {"digests": (), "trusted": False, "resolution_status": "INVALID"}  # type: ignore[arg-type]

    # 2. Signed rehearsal pack -> RESOLVED -> pinnable + trusted=True
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys")
    signed_dir = tmp_path / "signed_pack"
    write_signed_rehearsal_pack(signed_dir, private_key=priv, publisher_key_ref="rehearsal-pub-1")
    v_ok = verify_and_resolve_pack(
        signed_dir,
        workspace_root=tmp_path,
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_ok.resolution_status == "RESOLVED"
    assert pinnable_digests(v_ok) == (v_ok.pack.computed_content_digest,)
    assert pinning_descriptor(v_ok) == {
        "digests": (v_ok.pack.computed_content_digest,),
        "trusted": True,
        "resolution_status": "RESOLVED",
    }

    # 3. Revoked via decision log -> REVOKED -> ()
    log_p = default_decision_log_path(tmp_path)
    append_decision_record(
        log_p,
        action="REVOKE",
        pack_id=str(v_ok.pack.pack_id),
        version=str(v_ok.pack.version),
        manifest_bytes_digest=str(v_ok.pack.manifest_bytes_digest),
        content_digest=str(v_ok.pack.computed_content_digest),
        evidence_digest=str(v_ok.pack.computed_evidence_digest),
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "1" * 64,
    )
    v_rev = verify_and_resolve_pack(
        signed_dir,
        workspace_root=tmp_path,
        trusted_publishers_path=tp,
        decision_log_path=log_p,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_rev.resolution_status == "REVOKED"
    assert pinnable_digests(v_rev) == ()
    assert pinnable_digests(v_rev, allow_unsigned_candidate=True) == ()

    # 4. Tampered content -> INVALID -> ()
    bad_dir = tmp_path / "bad_pack"
    shutil.copytree(signed_dir, bad_dir)
    chk = next(f for f in sorted((bad_dir / "content").rglob("*")) if f.is_file())
    chk.write_bytes(chk.read_bytes() + b" ")
    v_inv = verify_and_resolve_pack(
        bad_dir,
        workspace_root=tmp_path / "other_ws",
        trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_inv.resolution_status == "INVALID"
    assert pinnable_digests(v_inv) == ()
    assert pinnable_digests(v_inv, allow_unsigned_candidate=True) == ()

    # 5. PD-CH6-012 producer honours verdict via pinnable_digests
    auth = test_only_registry_authority()
    from types import SimpleNamespace
    fake_sp = SimpleNamespace(
        anchors={"selected_skill_pack_digests": (str(v_ok.pack.computed_content_digest),)},
        compiler_digest=sha256_prefixed(b"compiler-test"),
    )
    out_012, _rec_012 = produce_pd_ch6_012_steppack_digest_pinning(
        [fake_sp],  # type: ignore[list-item]
        [str(v_ok.pack.computed_content_digest)],
        verdict=v_rev,
        authority=auth,
    )
    assert out_012.state.value == "MISSING"


def test_sd12_migration_projection_revocation_and_cli_readback(tmp_path: pathlib.Path) -> None:
    d_old = "sha256:" + "a" * 64
    d_new = "sha256:" + "b" * 64
    d_other = "sha256:" + "c" * 64
    step_packs = [
        {"task_ref": "T-zeta", "phase": "P7", "pinned_skill_digests": [d_old]},
        {"task_ref": "T-alpha", "phase": "P2", "pinned_skill_digests": [d_old, d_other]},
        {"task_ref": "T-unrelated", "phase": "P0", "pinned_skill_digests": [d_other]},
    ]
    proj = project_pack_migration(old_digest=d_old, new_digest=d_new, step_packs=step_packs)
    assert proj == {
        "old_digest": d_old,
        "new_digest": d_new,
        "affected_tasks": ["T-alpha", "T-zeta"],
        "replay_point": "P2",
        "requires_approval": True,
    }
    inv = project_revocation_invalidation(revoked_digest=d_old, step_packs=step_packs)
    assert inv == {
        "revoked_digest": d_old,
        "affected_tasks": ["T-alpha", "T-zeta"],
        "replay_point": "P2",
        "requires_approval": True,
    }

    with pytest.raises(PackMigrationError, match="old_digest"):
        project_pack_migration(old_digest="bad", new_digest=d_new, step_packs=[])
    with pytest.raises(PackMigrationError, match="must differ"):
        project_pack_migration(old_digest=d_old, new_digest=d_old, step_packs=[])
    with pytest.raises(PackMigrationError, match="phase"):
        project_pack_migration(old_digest=d_old, new_digest=d_new, step_packs=[{"task_ref": "T1", "phase": "P99", "pinned_skill_digests": [d_old]}])

    # Producer wiring check for PD-CH6-013 / PD-CH6-014
    auth = test_only_registry_authority()
    from sclass.knowledge.playbook import StackPackCheckResult
    stack_res = StackPackCheckResult(
        declared_families=("unit",),
        qualified_families=(),
        blocked_families=("unit",),
        unblocked_unqualified_families=(),
        explicitly_blocks_applicable_checks=True,
        stack_pack={},
        valid=True,
        reasons=(),
    )
    _o13, r13 = produce_pd_ch6_013_stack_pack_adapters(
        stack_res, revoked_digest=d_old, step_packs=step_packs, authority=auth
    )
    assert "revocation_invalidates_from:P2" in r13["reasons"]
    _o14, r14 = produce_pd_ch6_014_oss_qualification_record(
        {}, migration_old_digest=d_old, migration_new_digest=d_new, step_packs=step_packs, authority=auth
    )
    assert "migration_requires_approval:P2" in r14["reasons"]

    # CLI dry-run writes nothing; --confirm writes MIGRATE visible in pack list
    ws = tmp_path / "ws"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    sp_file = tmp_path / "sp.json"
    sp_file.write_text(json.dumps(step_packs), encoding="utf-8")

    dry = _pack_cli(ws, "pack", "migrate", "--old", d_old, "--new", d_new, "--step-packs", str(sp_file))
    assert dry.returncode == 0, dry.stderr
    dry_doc = json.loads(dry.stdout)
    assert dry_doc["status"] == "PROJECTION_ONLY"
    assert dry_doc["projection"] == proj
    assert default_decision_log_path(ws).exists() is False

    bp = _write_rehearsal_bundle(ws / "auth", authority_mode="REHEARSAL")
    conf = _pack_cli(
        ws, "pack", "migrate", "--old", d_old, "--new", d_new,
        "--step-packs", str(sp_file), "--confirm", "--authority", str(bp), "--rehearsal",
    )
    assert conf.returncode == 0, conf.stderr
    conf_doc = json.loads(conf.stdout)
    assert conf_doc["status"] == "DECISION_RECORDED"
    assert conf_doc["projection"] == proj

    listed = _pack_cli(ws, "pack", "list", "--packs-dir", str(ws / "packs"))
    assert listed.returncode == 0, listed.stderr
    list_doc = json.loads(listed.stdout)
    migs = list_doc["migration_decisions"]
    assert len(migs) == 1
    assert migs[0]["action"] == "MIGRATE"
    assert migs[0]["manifest_bytes_digest"] == d_old
    assert migs[0]["content_digest"] == d_new
    assert migs[0]["record_digest"] == conf_doc["record_digest"]

    # MIGRATE must NOT activate or revoke the pack
    log_state = load_decision_log(default_decision_log_path(ws))
    assert log_state.valid is True
    assert list_doc["packs"][0]["revoked"] is False
    assert list_doc["packs"][0]["resolution_status"] == "UNSIGNED_CANDIDATE"


def test_sd13_transformation_digest_and_third_party_material_quarantine(tmp_path: pathlib.Path) -> None:
    base = _REPO_ROOT / "packs" / "python-backend"
    # Baseline pack verifies and recomputes transformation_digest identically
    p0 = tmp_path / "p0"
    shutil.copytree(base, p0)
    src0 = json.loads((p0 / "provenance" / "source.json").read_text(encoding="utf-8"))
    assert src0["transformation_digest"] == compute_pack_transformation_digest(p0)
    assert src0["third_party_material"] == []
    o0 = verify_pack_provenance_and_license(load_pack_manifest(p0))
    assert o0.provenance_verified is True
    assert o0.license_verified is True

    # Tamper content file -> transformation_digest mismatch + file hash mismatch
    p_tamper = tmp_path / "p_tamper"
    shutil.copytree(base, p_tamper)
    chk = p_tamper / "content" / "checks.json"
    chk.write_bytes(chk.read_bytes() + b"\n")
    o_tamper = verify_pack_provenance_and_license(load_pack_manifest(p_tamper))
    assert o_tamper.provenance_verified is False
    assert any(r.startswith("provenance_transformation_digest_mismatch:") for r in o_tamper.reasons)

    # Disallowed / unclear SPDX in third_party_material -> QUARANTINED
    p_tp_bad = tmp_path / "p_tp_bad"
    shutil.copytree(base, p_tp_bad)
    src_bad = json.loads((p_tp_bad / "provenance" / "source.json").read_text(encoding="utf-8"))
    src_bad["third_party_material"] = [
        {
            "source_url": "https://example.invalid/lib",
            "spdx": "GPL-3.0-only",
            "sha256": sha256_prefixed(b"sample-bytes"),
        }
    ]
    (p_tp_bad / "provenance" / "source.json").write_text(json.dumps(src_bad, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    import sys as _sys
    if str(_REPO_ROOT / "tools") not in _sys.path:
        _sys.path.insert(0, str(_REPO_ROOT / "tools"))
    import b7_build_pack as _bp
    _bp.build_pack(p_tp_bad, write=True)
    v_tp_bad = verify_and_resolve_pack(p_tp_bad, workspace_root=tmp_path, known_check_ids=KNOWN_CHECK_IDS)
    assert v_tp_bad.provenance.provenance_verified is False
    assert v_tp_bad.provenance.license_verified is False
    assert any(r.startswith("third_party_license_not_allowed:") for r in v_tp_bad.reasons)
    assert v_tp_bad.resolution_status == "QUARANTINED"

    # Malformed third_party_material entry -> QUARANTINED
    p_tp_inv = tmp_path / "p_tp_inv"
    shutil.copytree(base, p_tp_inv)
    src_inv = json.loads((p_tp_inv / "provenance" / "source.json").read_text(encoding="utf-8"))
    src_inv["third_party_material"] = [{"source_url": "", "spdx": "MIT", "sha256": "nope"}]
    (p_tp_inv / "provenance" / "source.json").write_text(json.dumps(src_inv, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _bp.build_pack(p_tp_inv, write=True)
    v_tp_inv = verify_and_resolve_pack(p_tp_inv, workspace_root=tmp_path, known_check_ids=KNOWN_CHECK_IDS)
    assert v_tp_inv.provenance.provenance_verified is False
    assert any(r.startswith("third_party_material_invalid:") for r in v_tp_inv.reasons)
    assert v_tp_inv.resolution_status == "QUARANTINED"


def test_sd10_populated_t0_mcp_all_ok_and_session_resource_pack_state(tmp_path: pathlib.Path) -> None:
    """CL ruling Option A: populated T0 emits 4 OK/error=None envelopes and session resource carries pack state."""
    from sclass.guidance.provenance import resolve_state_binding_provenance
    from sclass.lifecycle.run import run_t0_product_flow
    from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
    from sclass.mcp import SClassMCPServer
    from sclass_runtime_v6_0_1 import SQLiteEventStore

    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    db = tmp_path / "t0.sqlite"
    ev = ws / ".sclass" / "evidence"
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    res = run_t0_product_flow(
        workspace_root=ws,
        db_path=db,
        evidence_dir=ev,
        bundle_path=ws / ".sclass" / "t0_audit_bundle.json",
        workspace_id="ws-sd10-ok",
        authority=auth,
    )
    assert res.mcp_responses_ok is True
    assert res.replays_equal is True
    assert res.mcp_methods_called == ("session_open", "next_step", "patch_validate", "status")
    tx_hex = res.raw_artifact_digests["mcp_transcript"].replace("sha256:", "")
    tx = json.loads((ev / tx_hex).read_text(encoding="utf-8"))
    resps = tx["responses"]
    assert len(resps) == 4
    for idx, r in enumerate(resps, start=1):
        assert r["id"] == idx
        assert r["result"]["result"] == "OK"
        assert r["result"]["error"] is None
        assert r["result"]["gate_output"]["state"] == "SATISFIED"

    # Real SClassMCPServer session_open resource carries unsigned candidate state with trusted=False
    store = SQLiteEventStore(str(db))
    try:
        st = store._load_canonical_state("ws-sd10-ok")
    finally:
        store.close()
    prov = resolve_state_binding_provenance(st)
    assert prov.status == "SOURCED" and prov.binding is not None
    srv = SClassMCPServer(workspace_root=ws, db_path=str(db), workspace_id="ws-sd10-ok")
    req = _build_wire_request_envelope(
        method="session_open",
        request_id="sd10-open-1",
        principal_ref="dev-sd10",
        task_ref="task-sd10",
        session_binding_ref="pending-open",
        payload={
            "task_ref": "task-sd10",
            "principal_ref": "dev-sd10",
            "target_snapshot_ref": prov.binding.workspace_snapshot_id,
            "requested_capabilities": [],
        },
    )
    out = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "session_open", "params": req})
    assert out is not None
    assert out["result"]["result"] == "OK"
    assert out["result"]["error"] is None
    res_ref = out["result"]["resource_refs"][0]
    res_data = srv.wire_router._resources[res_ref]
    assert res_data["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
    assert res_data["pack_trusted"] is False
