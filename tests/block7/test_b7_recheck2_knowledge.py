"""Surgical recheck2 survivor-kill tests for knowledge/verify/provenance/manifest/playbook/knowledge_gates/phases/handlers."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile

import pytest

from sclass.config.canonical import sha256_prefixed
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
from sclass.knowledge.digest import (
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_evidence_digest,
)
from sclass.knowledge.manifest import LoadedPack, load_pack_manifest
from sclass.knowledge.playbook import verify_playbook_content, verify_stack_pack_adapters
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    evaluate_all_knowledge_gates,
)
from sclass.lifecycle.phases.p1 import run_p1
from sclass.lifecycle.phases.p7 import run_p7
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.product.gate import GateState
from tests.block7.test_7e_real_path import _env, _make_canonical_state
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_TRACKED_PACK = _REPO_ROOT / "packs" / "python-backend"
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64


def _copy_pack(dst: pathlib.Path) -> pathlib.Path:
    shutil.copytree(_TRACKED_PACK, dst)
    return dst


def _write_manifest(pack_dir: pathlib.Path, m: dict, priv=None, *, remove_pending: bool = False) -> None:
    if remove_pending:
        (pack_dir / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = dict(m)
    m["content_digest"] = compute_pack_content_digest(pack_dir)
    m["evidence_digest"] = compute_pack_evidence_digest(pack_dir)
    m.pop("signature", None)
    if priv is not None:
        m["publisher_key_ref"] = "rehearsal-pub-1"
        m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pack_dir / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_verify_recomputed_evidence_and_all_status_branches(tmp_path: pathlib.Path) -> None:
    priv, tp = generate_rehearsal_publisher(tmp_path / "keys")

    # 1. Valid schema + matching content/evidence digests + unsigned + empty license policy -> INVALID via line 156!
    empty_lic_pol = tmp_path / "empty_lic.json"
    empty_lic_pol.write_text(json.dumps({"schema_version": "1.0", "allowed_spdx": []}), encoding="utf-8")
    p_lic = _copy_pack(tmp_path / "p_lic")
    v_lic = verify_and_resolve_pack(
        p_lic, trusted_publishers_path=tp, license_policy_path=empty_lic_pol, known_check_ids=KNOWN_CHECK_IDS,
    )
    assert v_lic.pack.ok_schema is True
    assert v_lic.pack.content_digest_matches is True
    assert v_lic.pack.evidence_digest_matches is True
    assert v_lic.provenance.license_verified is False
    assert v_lic.resolution_status == "INVALID"
    assert v_lic.trusted is False

    # 2. Signed pack with valid license + valid provenance + lint quarantine (unknown checks) -> QUARANTINED via line 160!
    p_q = _copy_pack(tmp_path / "p_q")
    m = json.loads((p_q / "pack.json").read_text(encoding="utf-8"))
    _write_manifest(p_q, m, priv=priv, remove_pending=True)
    v_q = verify_and_resolve_pack(p_q, trusted_publishers_path=tp, known_check_ids=frozenset())
    assert v_q.signature.valid is True
    assert v_q.provenance.license_verified is True
    assert v_q.provenance.provenance_verified is True
    assert v_q.lint.quarantined is True
    assert v_q.resolution_status == "QUARANTINED"
    assert v_q.trusted is False

    # 3. Signed pack, valid license/prov, no lint quarantine -> RESOLVED!
    v_ok = verify_and_resolve_pack(p_q, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_ok.resolution_status == "RESOLVED"
    assert v_ok.trusted is True

    # 4. Signed pack with invalid signature (same digests) -> sig.verdict in reasons, QUARANTINED
    p_bad = _copy_pack(tmp_path / "p_bad")
    mb = json.loads((p_bad / "pack.json").read_text(encoding="utf-8"))
    mb["supported_stack_ids"] = ["custom-stack"]
    _write_manifest(p_bad, mb, priv=priv, remove_pending=True)
    mb2 = json.loads((p_bad / "pack.json").read_text(encoding="utf-8"))
    mb2["signature"] = "ed25519:" + "00" * 64
    (p_bad / "pack.json").write_text(json.dumps(mb2, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_bad = verify_and_resolve_pack(p_bad, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_bad.resolution_status == "QUARANTINED"
    assert v_bad.signature.verdict in v_bad.reasons
    assert v_bad.trusted is False

    # 5. Unsigned pack with empty supported_stack_ids -> defaults to python-backend; workspace_root log used
    ws = tmp_path / "ws"
    p_ws = _copy_pack(ws / "packs" / "python-backend")
    m_ws = json.loads((p_ws / "pack.json").read_text(encoding="utf-8"))
    m_ws["supported_stack_ids"] = []
    _write_manifest(p_ws, m_ws, priv=None)
    loaded_ws = load_pack_manifest(p_ws)
    append_decision_record(
        default_decision_log_path(ws), action="REVOKE",
        pack_id=loaded_ws.pack_id, version=loaded_ws.version,
        manifest_bytes_digest=loaded_ws.manifest_bytes_digest,
        content_digest=loaded_ws.computed_content_digest,
        evidence_digest=loaded_ws.computed_evidence_digest,
        kernel_version="1.0.0", stack_id="python-backend",
        authority_bundle_digest="sha256:" + "11" * 32,
    )
    v_ws = verify_and_resolve_pack(p_ws, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_ws.revoked is True
    assert v_ws.resolution_status == "REVOKED"

    # 6. Empty pack dir (no pack.json) -> ok_schema=False forces QUARANTINED projection & INVALID status
    p_none = tmp_path / "my_fallback_pack"
    (p_none / "content").mkdir(parents=True)
    v_none = verify_and_resolve_pack(p_none, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v_none.resolution_status == "INVALID"
    assert v_none.projection_state == "QUARANTINED"
    assert v_none.pack.pack_id is None


def test_provenance_internal_symlink_and_non_regular_and_bad_shapes(tmp_path: pathlib.Path) -> None:
    # Internal symlink inside pack_dir pointing to a regular file ALSO inside pack_dir:
    # relative_to(pack_dir) would PASS, so ONLY stat.S_ISLNK rejects it!
    p1 = _copy_pack(tmp_path / "p1")
    target_real = p1 / "provenance" / "real_source.json"
    target_real.write_bytes((p1 / "provenance" / "source.json").read_bytes())
    (p1 / "provenance" / "source.json").unlink()
    os.symlink(target_real, p1 / "provenance" / "source.json")
    o1 = verify_pack_provenance_and_license(load_pack_manifest(p1))
    assert o1.provenance_verified is False
    assert "provenance_file_missing:provenance/source.json" in o1.reasons

    # Non-regular file (directory named provenance/source.json) -> S_ISREG rejects it!
    p2 = _copy_pack(tmp_path / "p2")
    (p2 / "provenance" / "source.json").unlink()
    (p2 / "provenance" / "source.json").mkdir()
    o2 = verify_pack_provenance_and_license(load_pack_manifest(p2))
    assert o2.provenance_verified is False
    assert "provenance_file_missing:provenance/source.json" in o2.reasons

    # Missing file named in file_sha256 -> exact provenance_incomplete:<rel> reason
    p3 = _copy_pack(tmp_path / "p3")
    src = json.loads((p3 / "provenance" / "source.json").read_text(encoding="utf-8"))
    src["file_sha256"]["content/ghost.md"] = "sha256:" + "ab" * 32
    (p3 / "provenance" / "source.json").write_text(json.dumps(src), encoding="utf-8")
    o3 = verify_pack_provenance_and_license(load_pack_manifest(p3))
    assert o3.provenance_verified is False
    assert "provenance_incomplete:content/ghost.md" in o3.reasons

    # Missing content/ directory -> exact provenance_incomplete:<msg> reason
    p4 = _copy_pack(tmp_path / "p4")
    shutil.rmtree(p4 / "content")
    o4 = verify_pack_provenance_and_license(load_pack_manifest(p4))
    assert o4.provenance_verified is False
    assert any(r.startswith("provenance_incomplete:") and "content" in r for r in o4.reasons)


def test_manifest_and_playbook_exact_defaults_and_reasons(tmp_path: pathlib.Path) -> None:
    lp = LoadedPack(
        pack_dir=tmp_path, manifest={}, manifest_bytes_digest=_DIG,
        computed_content_digest=_DIG, content_digest_matches=True, signature_present=False, errors=(),
    )
    assert lp.evidence_digest_matches is False

    pdir = _copy_pack(tmp_path / "p")
    m = json.loads((pdir / "pack.json").read_text(encoding="utf-8"))
    m["evidence_digest"] = "SHA256:" + "AB" * 32  # uppercase invalid
    m["supported_stack_ids"] = "not-a-list"
    (pdir / "pack.json").write_text(json.dumps(m), encoding="utf-8")
    loaded = load_pack_manifest(pdir)
    assert "invalid_evidence_digest_format" in loaded.errors
    assert "field_type_invalid:supported_stack_ids:expected_list" in loaded.errors

    # Unknown check ref & claimed_usable & unblocked family & missing feature_checks
    cpath = pdir / "content" / "checks.json"
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    doc["feature_checks"][0]["check_ref"] = "BAD-REF-XYZ"
    doc["feature_checks"][0]["required_adapter_family"] = "security"
    doc["feature_checks"][0]["claimed_usable"] = True
    doc["blocked_checks"] = [
        b for b in doc.get("blocked_checks", [])
        if not (isinstance(b, dict) and b.get("required_adapter_family") == "security")
    ]
    cpath.write_text(json.dumps(doc), encoding="utf-8")
    pb = verify_playbook_content(loaded, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    assert pb.valid is False
    assert any(r.startswith("unknown_check_refs:") and "BAD-REF-XYZ" in r for r in pb.reasons)
    assert any(r.startswith("unqualified_claimed_usable:") for r in pb.reasons)
    sp = verify_stack_pack_adapters(loaded, qualified_adapter_ids=frozenset(), checks_doc=doc)
    assert sp.valid is False
    assert any(r.startswith("unblocked_unqualified_families:") and "security" in r for r in sp.reasons)

    no_fc = dict(doc)
    no_fc.pop("feature_checks", None)
    pb_nofc = verify_playbook_content(loaded, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=no_fc)
    assert pb_nofc.valid is False
    assert "feature_checks_missing" in pb_nofc.reasons


def test_knowledge_gates_corrupt_log_and_egm_prov_whitespace(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    pdir = _copy_pack(ws / "packs" / "python-backend")
    shutil.copytree(_REPO_ROOT / "packs" / "egm-review", ws / "packs" / "egm-review")
    priv, tp = generate_rehearsal_publisher(tmp_path / "k")
    m = json.loads((pdir / "pack.json").read_text(encoding="utf-8"))
    _write_manifest(pdir, m, priv=priv, remove_pending=True)

    # Corrupt log (dec_revoked=False, qual_rev_present=False, log_state.valid=False) -> REVOKED
    lg = default_decision_log_path(ws)
    lg.parent.mkdir(parents=True, exist_ok=True)
    lg.write_text("CORRUPT\n", encoding="utf-8")
    outs, recs, sec = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pdir, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=_REG_AUTH,
    )
    assert sec["packs"][0]["projection_state"] == "REVOKED"
    assert outs["PD-CH6-003"].state is not GateState.SATISFIED

    # Clean log + whitespace pack_name / commit_sha in PROVENANCE.json -> PD-CH3-006 MISSING with empty tool/version
    lg.unlink()
    ep = ws / "packs" / "egm-review" / "PROVENANCE.json"
    ep.write_text(json.dumps({"pack_name": "   ", "commit_sha": "   "}), encoding="utf-8")
    outs2, recs2, _ = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pdir, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=_REG_AUTH,
    )
    assert outs2["PD-CH3-006"].state is GateState.MISSING
    r006 = [r for r in recs2 if r["must_id"] == "PD-CH3-006"][0]
    assert r006["inputs"]["tool_identity"] == ""

    # Missing PROVENANCE.json -> tool="" version=""
    ep.unlink()
    outs3, recs3, _ = evaluate_all_knowledge_gates(
        workspace_root=ws, pack_dir=pdir, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, authority=_REG_AUTH,
    )
    assert outs3["PD-CH3-006"].state is GateState.MISSING
    r006_3 = [r for r in recs3 if r["must_id"] == "PD-CH3-006"][0]
    assert r006_3["inputs"]["tool_identity"] == ""


def test_p1_single_pinned_skill_digest_and_p7_045_payload(tmp_path: pathlib.Path) -> None:
    # p1 M0037: len(pinned_skill_digests) == 1 must be > 0 (not > 1!)
    res_p1 = run_p1(
        discovery={
            "target_snapshot_digest": _DIG,
            "index_coverage_ratio": 1.0,
            "high_impact_unknowns_resolved": True,
            "policy_floor_respected": True,
            "change_surface_files": ["src/a.py"],
        },
        target_snapshot_resolved=True,
        skills_resolved=True,
        pinned_skill_digests=(_DIG,),
        target_snapshot_digest=_DIG,
        policy_digest=_DIG,
        evaluator_record_ref="ref1",
        profile_digest=_DIG,
        policy_floor_digest=_DIG,
        authority=_REG_AUTH,
    )
    assert dict(res_p1.gate_outputs)["PD-CH2-057"].state is GateState.SATISFIED

    # p7: trigger non-SATISFIED outputs + adapter_refs for PD-CH2-045 so pre_failures/blocked/closure_source/adapter_ref are exercised
    res_p7 = run_p7(
        evidence_identity_bound=True,
        current_target_bound=True,
        current_step_bound=True,
        adapter_name="pytest",
        independence_level=0,
        required_floor=2,
        depth="D2",
        evidence_digest=_DIG,
        current_code_digest=_DIG,
        recorded_evaluation_instant=100,
        evidence_recorded_at=100,
        rerun_results=("PASS",),
        rerun_cap=1,
        has_execution_claim=True,
        has_structured_results=True,
        raw_result_digest=_DIG,
        adapter_refs={"PD-CH2-045": {"adapter_id": "a1", "adapter_digest": _DIG, "category": "test-runner"}},
        authority=_REG_AUTH,
    )
    order = [mid for mid, _ in res_p7.gate_outputs]
    assert order.index("PD-CH2-045") < order.index("PD-CH2-050")
    assert dict(res_p7.gate_outputs)["PD-CH2-050"].state is GateState.MISSING
    assert dict(res_p7.gate_outputs)["PD-CH2-043"].state is GateState.MISSING


def test_handlers_exact_response_fields_and_pack_trusted(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-h2")
    so_pl = {
        "task_ref": "TASK-1",
        "principal_ref": "human:alice",
        "target_snapshot_ref": state.workspace_snapshot_id,
        "requested_capabilities": ["guidance.read"],
    }
    ns_pl = {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": _DIG}

    r = MCPWireRouter(db_path=tmp_path / "h2.sqlite", workspace_id="ws-h2")
    try:
        r.set_pack_resolver(lambda: {
            "skill_digests": (_DIG,), "pack_digests": (_DIG,),
            "resolution_status": "UNSIGNED_CANDIDATE",
            "projection_state": "CANDIDATE",
            "trusted": False,
            "revoked": False,
            "reasons": (),
        })
        oc_so = r.handle_request(
            _env("session_open", so_pl, req_id="h1", idem="ih1"),
            canonical_state=state, governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_so.envelope["result"] == "OK"
        ref_so = oc_so.envelope["resource_refs"][0]
        res_so = r.get_resource(ref_so)
        assert res_so is not None
        assert res_so["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
        assert res_so["pack_trusted"] is False

        oc_ns = r.handle_request(
            _env("next_step", ns_pl, req_id="h2", idem="ih2"),
            canonical_state=state, governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc_ns.envelope["result"] == "OK"
        ref_ns = oc_ns.envelope["resource_refs"][0]
        res_ns = r.get_resource(ref_ns)
        assert res_ns is not None
        assert res_ns["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
        assert res_ns["pack_trusted"] is False
    finally:
        r.close()
