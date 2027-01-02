"""PR 7e real-path integration tests: 12 MUST producers, CLI sclass pack, MCP resolver, T0 + export/replay."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.guidance.steppack import compute_compiler_digest
from sclass.knowledge.digest import compute_pack_content_digest
from sclass.knowledge.lint import get_kernel_baseline_version, lint_knowledge_pack
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.normalize import derive_external_tool_trust, normalize_process_source
from sclass.knowledge.playbook import verify_playbook_content, verify_stack_pack_adapters
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.qualification import build_pack_qualification_record
from sclass.knowledge.resolve import resolve_knowledge_packs
from sclass.knowledge.trust import verify_pack_signature
from sclass.lifecycle.knowledge_gates import (
    BLOCK7_MUST_IDS,
    KNOWN_CHECK_IDS,
    evaluate_all_knowledge_gates,
    produce_pd_ch3_006_external_tool_candidate_trust,
    produce_pd_ch6_003_pack_activation,
    produce_pd_ch6_006_playbook_content,
    produce_pd_ch6_007_package_metadata,
    produce_pd_ch6_008_precedence_and_conflicts,
    produce_pd_ch6_009_lifecycle_projection,
    produce_pd_ch6_010_quarantine_conditions,
    produce_pd_ch6_011_license_provenance_verification,
    produce_pd_ch6_012_steppack_digest_pinning,
    produce_pd_ch6_013_stack_pack_adapters,
    produce_pd_ch6_014_oss_qualification_record,
    produce_pd_ch7_015_external_skill_normalization,
)
from sclass.lifecycle.run import run_t0_product_flow
from sclass.lifecycle.steppacks_b6 import build_phase_step_pack
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.mcp.wire.schemas import compute_payload_digest
from sclass.product.audit_export import open_bundle_readonly, rerun_bundle_gates
from sclass.product.registry import evaluate
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle as write_rehearsal_authority_bundle
from sclass.knowledge.digest import compute_manifest_signing_bytes
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority
from tests.remediation.test_x3_s5b_guidance import _make_canonical_state


def _signed_python_pack(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    priv, tp = generate_rehearsal_publisher(tmp_path / "pub", publisher_key_ref="rehearsal-pub-1")
    packs_root = tmp_path / "packs"
    packs_root.mkdir(parents=True, exist_ok=True)
    dst = packs_root / "python-backend"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", dst)
    manifest = json.loads((dst / "pack.json").read_text(encoding="utf-8"))
    manifest["publisher_key_ref"] = "rehearsal-pub-1"
    manifest["content_digest"] = compute_pack_content_digest(dst)
    manifest.pop("signature", None)
    sig_hex = priv.sign(compute_manifest_signing_bytes(manifest)).hex()
    manifest["signature"] = f"ed25519:{sig_hex}"
    (dst / "pack.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return packs_root, dst, tp


def _env(method: str, payload: dict[str, object], *, req_id: str = "r1", idem: str = "i1") -> dict[str, object]:
    return {
        "protocol_version": "1.0",
        "request_id": req_id,
        "idempotency_key": idem,
        "method": method,
        "principal_ref": "human:alice",
        "task_ref": "TASK-1",
        "session_binding_ref": "sb-test",
        "authority_class": "GUIDANCE",
        "request_digest": compute_payload_digest(method, payload),
        "payload": payload,
    }


def test_7e_cli_pack_subprocesses_distinct_exit_codes(tmp_path: pathlib.Path) -> None:
    def _cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-m", "sclass.cli", *args], capture_output=True, text=True, cwd=_REPO_ROOT)

    # list
    p_list = _cli("pack", "list")
    assert p_list.returncode == 0
    listed = {p["pack_id"] for p in json.loads(p_list.stdout)["packs"]}
    assert "python-backend" in listed and "egm-review" in listed

    # verify unsigned tracked pack -> exit 2 (signature_missing)
    p_uns = _cli("pack", "verify", str(_REPO_ROOT / "packs" / "python-backend"))
    assert p_uns.returncode == 2
    assert "signature_missing" in json.loads(p_uns.stdout)["reasons"]

    # verify signed rehearsal pack -> exit 0
    _, signed_dir, tp = _signed_python_pack(tmp_path)
    p_ok = _cli("pack", "verify", str(signed_dir), "--trusted-publishers", str(tp))
    assert p_ok.returncode == 0, p_ok.stdout + p_ok.stderr

    # verify tampered content byte -> exit 1 (manifest/digest)
    tampered = tmp_path / "tampered"
    shutil.copytree(signed_dir, tampered)
    (tampered / "content" / "playbook-feature.md").write_text("tampered\n", encoding="utf-8")
    p_tamp = _cli("pack", "verify", str(tampered), "--trusted-publishers", str(tp))
    assert p_tamp.returncode == 1

    # resolve clean vs lower-tier removal -> exit 0 vs exit 5
    p_res_ok = _cli("pack", "resolve", "--policy-checks", "chk_pol", "--pack-dir", str(signed_dir))
    assert p_res_ok.returncode == 0
    ov = tmp_path / "bad_overlay.json"
    ov.write_text(json.dumps({"remove_checks": ["chk_pol"]}), encoding="utf-8")
    p_res_bad = _cli("pack", "resolve", "--policy-checks", "chk_pol", "--org-overlay", str(ov))
    assert p_res_bad.returncode == 5

    # activate / revoke without authority -> exit 6 BLOCKED_ON_HUMAN
    for cmd in ("activate", "revoke"):
        p_blk = _cli("pack", cmd, "python-backend")
        assert p_blk.returncode == 6
        assert json.loads(p_blk.stdout)["status"] == "BLOCKED_ON_HUMAN"

    # activate without scope qualification -> exit 7 MISSING[PD-CH6-003], writes nothing
    ws_cli = tmp_path / "cli_ws"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws_cli / "packs" / "python-backend")
    from sclass.knowledge.manifest import load_pack_manifest
    from sclass.knowledge.playbook import verify_stack_pack_adapters
    from sclass.knowledge.lint import get_kernel_baseline_version
    from sclass.knowledge.qualification import REQUIRED_16_FIELDS
    from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle as _wrb_scope
    lp_cli = load_pack_manifest(ws_cli / "packs" / "python-backend")
    _cd_cli = str(lp_cli.computed_content_digest)
    bp_act = _wrb_scope(tmp_path / "auth_act", authority_mode="REHEARSAL", scope=f"pack:activate:python-backend:{_cd_cli}")
    bp_rev = _wrb_scope(tmp_path / "auth_rev", authority_mode="REHEARSAL", scope=f"pack:revoke:python-backend:{_cd_cli}")
    p_act_noq = _cli("--workspace", str(ws_cli), "pack", "activate", "python-backend", "--authority", str(bp_act), "--rehearsal", "--packs-dir", str(ws_cli / "packs"))
    assert p_act_noq.returncode == 7 and json.loads(p_act_noq.stdout)["status"] == "MISSING[PD-CH6-003]"
    assert not (ws_cli / ".sclass" / "knowledge" / "decisions.jsonl").exists()

    # activate WITH full 16-field rehearsal qualification record -> exit 0 ACTIVATED_RECORDED & persisted
    fams_cli = list(verify_stack_pack_adapters(lp_cli, qualified_adapter_ids=frozenset()).declared_families)
    qfile = tmp_path / "qual_rec.json"
    _q16 = {f: f"ev_{f}" for f in REQUIRED_16_FIELDS}
    _q16["install_digest"] = "sha256:" + "1" * 63 + "a"
    _q16["record_digest"] = "sha256:" + "2" * 63 + "b"
    qfile.write_text(json.dumps([{**_q16, "pack_id": "python-backend", "version": "1.0.0", "kernel_version": get_kernel_baseline_version(), "stack_id": "python-backend", "adapter_families": fams_cli, "status": "QUALIFIED"}]), encoding="utf-8")
    p_act_ok = _cli("--workspace", str(ws_cli), "pack", "activate", "python-backend", "--authority", str(bp_act), "--rehearsal", "--packs-dir", str(ws_cli / "packs"), "--qualification-record", str(qfile))
    assert p_act_ok.returncode == 0 and json.loads(p_act_ok.stdout)["status"] == "ACTIVATED_RECORDED"
    assert (ws_cli / ".sclass" / "knowledge" / "decisions.jsonl").is_file()

    # revoke persists to log and flips subsequent pack list + MCP resolver to REVOKED
    p_rev = _cli("--workspace", str(ws_cli), "pack", "revoke", "python-backend", "--authority", str(bp_rev), "--rehearsal", "--packs-dir", str(ws_cli / "packs"))
    assert p_rev.returncode == 0 and json.loads(p_rev.stdout)["status"] == "REVOKED_RECORDED"
    p_list_rev = _cli("--workspace", str(ws_cli), "pack", "list", "--packs-dir", str(ws_cli / "packs"))
    assert p_list_rev.returncode == 0 and "REVOKED" in p_list_rev.stdout

    # In-flight MCP revocation via REAL SClassMCPServer reading REAL decision log (not holder dict!)
    from sclass.mcp import SClassMCPServer
    (ws_cli / "mod.py").write_text("x = 1\n", encoding="utf-8")
    st_cli, lin_cli = _make_canonical_state(ws_cli, ws_id="ws-cli-rev")
    srv_rev = SClassMCPServer(workspace_root=ws_cli, db_path=str(ws_cli / "srv.sqlite"))
    try:
        so_pl = {"task_ref": "TASK-1", "principal_ref": "human:alice", "target_snapshot_ref": st_cli.workspace_snapshot_id, "requested_capabilities": ["guidance.read"]}
        oc_rev = srv_rev.wire_router.handle_request(_env("session_open", so_pl, req_id="rr1", idem="ii1"), canonical_state=st_cli, governing_budget_lineage_id=lin_cli.lineage_id)
        assert oc_rev.envelope["result"] == "BLOCKED"
        assert oc_rev.envelope["gate_output"]["failures"][0]["check_id"] == "PACK_REVOKED"
    finally:
        srv_rev.wire_router.close()


def test_7e_mcp_dynamic_resolver_and_revocation(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-mcp-7e")
    so_pl = {
        "task_ref": "TASK-1",
        "principal_ref": "human:alice",
        "target_snapshot_ref": state.workspace_snapshot_id,
        "requested_capabilities": ["guidance.read"],
    }
    ns_pl = {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": "sha256:" + "a" * 64}

    # No resolver and no pins -> fail closed!
    r_none = MCPWireRouter(db_path=tmp_path / "none.sqlite", workspace_id="ws-mcp-7e")
    try:
        oc_so = r_none.handle_request(_env("session_open", so_pl, req_id="r1", idem="i1"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_so.envelope["result"] == "BLOCKED"
        assert oc_so.envelope["gate_output"]["failures"][0]["check_id"] == "PINNED_PACKS_UNAVAILABLE"
        oc_ns = r_none.handle_request(_env("next_step", ns_pl, req_id="r2", idem="i2"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_ns.envelope["result"] == "BLOCKED"
    finally:
        r_none.close()

    # Dynamic resolver transitions from active -> revoked mid-session
    holder = {"revoked": False, "dig": "sha256:" + "c" * 64}
    r_dyn = MCPWireRouter(
        db_path=tmp_path / "dyn.sqlite",
        workspace_id="ws-mcp-7e",
        pack_resolver=lambda: {
            "skill_digests": (holder["dig"],),
            "pack_digests": ("sha256:" + "d" * 64,),
            "resolution_status": "RESOLVED",
            "revoked": holder["revoked"],
        },
    )
    try:
        oc_ok = r_dyn.handle_request(_env("session_open", so_pl, req_id="r3", idem="i3"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_ok.envelope["result"] == "OK"
        assert oc_ok.resource_data is not None
        assert oc_ok.resource_data["pack_resolution_status"] == "RESOLVED"
        assert oc_ok.resource_data["pinned_skill_digests"] == [holder["dig"]]

        oc_ns1 = r_dyn.handle_request(_env("next_step", ns_pl, req_id="r4", idem="i4"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_ns1.envelope["result"] == "OK"
        assert oc_ns1.resource_data is not None and oc_ns1.resource_data["pinned_skills"] == [holder["dig"]]

        # Revoke mid-flight -> next_step immediately BLOCKED with PACK_REVOKED
        holder["revoked"] = True
        oc_ns2 = r_dyn.handle_request(_env("next_step", ns_pl, req_id="r5", idem="i5"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_ns2.envelope["result"] == "BLOCKED"
        assert oc_ns2.envelope["gate_output"]["failures"][0]["check_id"] == "PACK_REVOKED"
    finally:
        r_dyn.close()


def test_7e_t0_rehearsal_and_production_mode_export_replay(tmp_path: pathlib.Path) -> None:
    bp = write_rehearsal_authority_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    packs_root, _, tp = _signed_python_pack(tmp_path)

    # Rehearsal run with real Linux bwrap + signed pack
    ev_dir = tmp_path / "ev_reh"
    b_path = tmp_path / "b_reh.json"
    res = run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=tmp_path / "reh.sqlite",
        evidence_dir=ev_dir,
        bundle_path=b_path,
        workspace_id="ws-t0-7e",
        authority=auth,
        packs_root=packs_root,
        trusted_publishers_path=tp,
    )
    assert res.replays_equal is True
    assert res.live_digest == res.replay_1_digest == res.replay_2_digest
    assert res.mcp_responses_ok is True

    fd, loaded = open_bundle_readonly(b_path)
    import os
    try:
        assert "knowledge" in loaded
        assert loaded["knowledge"]["packs"][0]["pack_id"] == "python-backend"
        assert loaded["knowledge"]["packs"][0]["signature_valid"] is True
        assert loaded["knowledge"]["advisory_packs"][0]["pack_name"] == "egm-review"
        rerun_outs = rerun_bundle_gates(loaded, authority=None)
        assert len(rerun_outs) == len(loaded["gates"])
    finally:
        os.close(fd)

    nf = subprocess.run(
        [sys.executable, str(_REPO_ROOT / "tools" / "b6_no_fabrication_scan.py"), "--bundle", str(b_path), "--evidence-dir", str(ev_dir)],
        capture_output=True, text=True, cwd=_REPO_ROOT,
    )
    assert nf.returncode == 0, nf.stdout + nf.stderr
    assert "PASS unresolved=0" in nf.stdout

    # Production-mode run with tracked unsigned pack & empty TRUSTED-PUBLISHERS.json
    b_prod = tmp_path / "b_prod.json"
    res_prod = run_t0_product_flow(
        workspace_root=_REPO_ROOT,
        db_path=tmp_path / "prod.sqlite",
        evidence_dir=tmp_path / "ev_prod",
        bundle_path=b_prod,
        workspace_id="ws-t0-7e-prod",
        authority=auth,
    )
    assert res_prod.replays_equal is True
    prod_bundle = json.loads(b_prod.read_text(encoding="utf-8"))
    assert prod_bundle["knowledge"]["packs"][0]["signature_verdict"] == "signature_missing"
    assert prod_bundle["knowledge"]["packs"][0]["projection_state"] == "QUARANTINED"
    pack_gates = {g["must_id"]: g for g in prod_bundle["gates"] if g["must_id"] in BLOCK7_MUST_IDS}
    assert len(pack_gates) == 12
    assert all(g["output"]["state"] == "MISSING" for g in pack_gates.values())


def test_7e_mcp_blocks_invalid_pack_and_mid_session_log_revocation(tmp_path: pathlib.Path) -> None:
    """SD-2(d) & SD-3(b/c): real SClassMCPServer blocks INVALID pack and mid-session log revocation."""
    from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
    from sclass.knowledge.digest import compute_pack_content_digest, compute_pack_evidence_digest
    from sclass.mcp import SClassMCPServer

    # 1. Tampered content byte -> INVALID blocks session_open and next_step
    w_bad = tmp_path / "w_bad"
    pd_bad = w_bad / "packs" / "python-backend"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd_bad)
    (pd_bad / "content" / "checks.json").write_bytes((pd_bad / "content" / "checks.json").read_bytes() + b" ")
    (w_bad / "mod.py").write_text("x = 1\n", encoding="utf-8")
    st_b, lin_b = _make_canonical_state(w_bad, ws_id="ws-bad")
    s_bad = SClassMCPServer(workspace_root=w_bad, db_path=str(w_bad / "b.sqlite"))
    try:
        so_b = {"task_ref": "TASK-1", "principal_ref": "human:alice", "target_snapshot_ref": st_b.workspace_snapshot_id, "requested_capabilities": ["guidance.read"]}
        ns_b = {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": "sha256:" + "a" * 64}
        assert s_bad.wire_router.handle_request(_env("session_open", so_b, req_id="b1", idem="bi1"), canonical_state=st_b, governing_budget_lineage_id=lin_b.lineage_id).envelope["gate_output"]["failures"][0]["check_id"] == "INVALID_KNOWLEDGE_PACK"
        assert s_bad.wire_router.handle_request(_env("next_step", ns_b, req_id="b2", idem="bi2"), canonical_state=st_b, governing_budget_lineage_id=lin_b.lineage_id).envelope["gate_output"]["failures"][0]["check_id"] == "INVALID_KNOWLEDGE_PACK"
    finally:
        s_bad.wire_router.close()

    # 2. Unsigned pack opens with pack_trusted=False, then mid-session REVOKE in real log blocks next_step
    w_mid = tmp_path / "w_mid"
    pd_mid = w_mid / "packs" / "python-backend"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd_mid)
    (w_mid / "mod.py").write_text("x = 1\n", encoding="utf-8")
    st_m, lin_m = _make_canonical_state(w_mid, ws_id="ws-mid")
    s_mid = SClassMCPServer(workspace_root=w_mid, db_path=str(w_mid / "m.sqlite"))
    try:
        so_m = {"task_ref": "TASK-1", "principal_ref": "human:alice", "target_snapshot_ref": st_m.workspace_snapshot_id, "requested_capabilities": ["guidance.read"]}
        ns_m = {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": "sha256:" + "a" * 64}
        oc_open = s_mid.wire_router.handle_request(_env("session_open", so_m, req_id="m1", idem="mi1"), canonical_state=st_m, governing_budget_lineage_id=lin_m.lineage_id)
        assert oc_open.envelope["result"] == "OK"
        assert oc_open.resource_data is not None
        assert oc_open.resource_data["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
        assert oc_open.resource_data["pack_trusted"] is False
        oc_ns1 = s_mid.wire_router.handle_request(_env("next_step", ns_m, req_id="m2", idem="mi2"), canonical_state=st_m, governing_budget_lineage_id=lin_m.lineage_id)
        assert oc_ns1.envelope["result"] == "OK" and oc_ns1.resource_data["pack_trusted"] is False

        # Append real REVOKE record mid-session -> next next_step BLOCKED(PACK_REVOKED)
        append_decision_record(
            default_decision_log_path(w_mid),
            action="REVOKE", pack_id="python-backend", version="1.0.0",
            manifest_bytes_digest="sha256:" + "1" * 64,
            content_digest=compute_pack_content_digest(pd_mid),
            evidence_digest=compute_pack_evidence_digest(pd_mid),
            kernel_version="6.0.1", stack_id="python-backend",
            authority_bundle_digest="sha256:" + "9" * 64,
        )
        oc_ns2 = s_mid.wire_router.handle_request(_env("next_step", ns_m, req_id="m3", idem="mi3"), canonical_state=st_m, governing_budget_lineage_id=lin_m.lineage_id)
        assert oc_ns2.envelope["result"] == "BLOCKED"
        assert oc_ns2.envelope["gate_output"]["failures"][0]["check_id"] == "PACK_REVOKED"
    finally:
        s_mid.wire_router.close()


def test_7e_sd9_sticky_revoke_explicit_pin_untrusted_and_truncation_anchor(tmp_path: pathlib.Path) -> None:
    """SD-9: sticky REVOKE (P11), EXPLICIT_PIN trusted=False (P12), and truncation anchor diff (DEBT-33)."""
    from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
    from sclass.lifecycle.knowledge_gates import evaluate_all_knowledge_gates, KNOWN_CHECK_IDS
    from sclass.mcp import SClassMCPServer
    from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
    from tests.helpers.qualification_helpers import test_only_registry_authority

    ws = tmp_path / "ws_sd9"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    from sclass.knowledge.manifest import load_pack_manifest as _lpm
    _cd_sd9 = str(_lpm(ws / "packs" / "python-backend").computed_content_digest)
    bp = _write_rehearsal_bundle(ws / "auth", authority_mode="REHEARSAL", scope=f"pack:revoke:python-backend:{_cd_sd9}")
    env = {"PYTHONPATH": f"{_REPO_ROOT / 'src'}:{_REPO_ROOT}", "PATH": "/usr/bin:/bin"}

    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "sclass.cli", "--workspace", str(ws), *args],
            cwd=ws, capture_output=True, text=True, env=env,
        )

    # P11: real CLI revoke + later valid-chain ACTIVATE stays revoked=True
    r_rev = cli("pack", "revoke", "python-backend", "--authority", str(bp), "--rehearsal")
    assert r_rev.returncode == 0
    lg = default_decision_log_path(ws)
    first = json.loads(lg.read_text(encoding="utf-8").splitlines()[0])
    append_decision_record(
        lg,
        action="ACTIVATE",
        pack_id=first["pack_id"],
        version=first["version"],
        manifest_bytes_digest=first["manifest_bytes_digest"],
        content_digest=first["content_digest"],
        evidence_digest=first["evidence_digest"],
        kernel_version=first["kernel_version"],
        stack_id=first["stack_id"],
        authority_bundle_digest=first["authority_bundle_digest"],
    )
    srv = SClassMCPServer(workspace_root=ws, db_path=str(ws / "s.sqlite"))
    try:
        pins = srv.wire_router._resolve_current_pins()
        assert pins is not None and pins["revoked"] is True
        assert pins["resolution_status"] == "REVOKED"
    finally:
        srv.wire_router.close()

    # DEBT-33 mitigation: pack list and audit export expose head_digest and record_count; tail truncation changes both
    pl_before = json.loads(cli("pack", "list", "--packs-dir", str(ws / "packs")).stdout)
    _, _, sec_before = evaluate_all_knowledge_gates(
        workspace_root=ws,
        pack_dir=ws / "packs" / "python-backend",
        known_check_ids=KNOWN_CHECK_IDS,
        authority=test_only_registry_authority(),
    )
    assert pl_before["decision_log_record_count"] == 2
    assert sec_before["decision_log"]["record_count"] == 2
    assert pl_before["decision_log_head_digest"] == sec_before["decision_log"]["head_digest"]

    # Truncate tail record -> both head_digest and record_count differ
    lines = lg.read_text(encoding="utf-8").splitlines()
    lg.write_text(lines[0] + "\n", encoding="utf-8")
    pl_after = json.loads(cli("pack", "list", "--packs-dir", str(ws / "packs")).stdout)
    _, _, sec_after = evaluate_all_knowledge_gates(
        workspace_root=ws,
        pack_dir=ws / "packs" / "python-backend",
        known_check_ids=KNOWN_CHECK_IDS,
        authority=test_only_registry_authority(),
    )
    assert pl_after["decision_log_record_count"] == 1
    assert sec_after["decision_log"]["record_count"] == 1
    assert pl_after["decision_log_head_digest"] != pl_before["decision_log_head_digest"]
    assert sec_after["decision_log"]["head_digest"] != sec_before["decision_log"]["head_digest"]

    # P12: explicit caller pins stay EXPLICIT_PIN with trusted=False
    ws_pin = tmp_path / "ws_pin"
    ws_pin.mkdir()
    srv_pin = SClassMCPServer(
        workspace_root=ws_pin,
        db_path=str(ws_pin / "p.sqlite"),
        pinned_skill_digests=["sha256:" + "ab" * 32],
        pinned_pack_digests=["sha256:" + "cd" * 32],
    )
    try:
        ep = srv_pin.wire_router._resolve_current_pins()
        assert ep is not None
        assert ep["resolution_status"] == "EXPLICIT_PIN"
        assert ep["trusted"] is False
    finally:
        srv_pin.wire_router.close()
