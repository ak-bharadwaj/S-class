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

    # activate / revoke with valid rehearsal authority bundle -> exit 0
    bp = write_rehearsal_authority_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    p_act = _cli("pack", "activate", "python-backend", "--authority", str(bp), "--rehearsal")
    assert p_act.returncode == 0 and json.loads(p_act.stdout)["status"] == "DECISION_RECORDED"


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
