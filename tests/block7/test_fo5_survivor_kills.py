"""Public-path, zero-mock survivor kill tests for FO5 (9 touched modules).

Targets the FO5 survivors reported in CI sharded sweep run 53124034169
without monkeypatching or mocking kernel/runtime/registry internals (L1).
"""

from __future__ import annotations

import dataclasses
import json
import pathlib
import shutil
from typing import Any

import pytest

from sclass.config.canonical import sha256_prefixed
from sclass.guidance.steppack import DEFAULT_COMPILER_VERSION, CompiledStepPackResult, compute_compiler_digest
from sclass.knowledge.digest import compute_manifest_signing_bytes
from sclass.knowledge.lint import lint_knowledge_pack, load_allowed_capabilities
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.normalize import normalize_process_source
from sclass.knowledge.pinning import pinnable_digests
from sclass.knowledge.playbook import verify_playbook_content
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.qualification import resolve_qualification_evidence_ref
from sclass.knowledge.resolve import resolve_knowledge_packs
from sclass.knowledge.trust import verify_pack_signature
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    evaluate_all_knowledge_gates,
    produce_pd_ch6_006_playbook_content,
    produce_pd_ch6_007_package_metadata,
    produce_pd_ch6_010_quarantine_conditions,
    produce_pd_ch6_012_steppack_digest_pinning,
)
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_PY_PACK = _REPO_ROOT / "packs" / "python-backend"
_EGM_PACK = _REPO_ROOT / "packs" / "egm-review"


def _copy_signed_pack(tmp_path: pathlib.Path, name: str = "signed", mutate: dict[str, Any] | None = None):
    d = tmp_path / name
    priv, tp = generate_rehearsal_publisher(d / "keys")
    pd = d / "pack"
    shutil.copytree(_PY_PACK, pd)
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    if mutate:
        for k, v in mutate.items():
            if v is _DELETE:
                m.pop(k, None)
            else:
                m[k] = v
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    ws = d / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    shutil.copytree(_EGM_PACK, ws / "packs" / "egm-review")
    return pd, tp, ws


_DELETE = object()


def _record_for(records: list[dict[str, Any]], must_id: str) -> dict[str, Any]:
    for r in records:
        if r.get("must_id") == must_id:
            return r
    raise AssertionError(f"missing record for {must_id}")


# --- lint.py kills ---


def test_lint_load_allowed_capabilities_and_manifest_reasons(tmp_path: pathlib.Path) -> None:
    # M0007: missing file
    assert load_allowed_capabilities(tmp_path / "nope.json") == frozenset()
    # M0012 / M0014: non-mapping JSON
    p_arr = tmp_path / "arr.json"
    p_arr.write_text('["a"]', encoding="utf-8")
    assert load_allowed_capabilities(p_arr) == frozenset()
    # M0017 / M0019: non-list allowed_capabilities
    p_bad = tmp_path / "bad.json"
    p_bad.write_text('{"allowed_capabilities": "not-a-list"}', encoding="utf-8")
    assert load_allowed_capabilities(p_bad) == frozenset()
    # M0020: non-str and whitespace-only entries ignored
    p_mix = tmp_path / "mix.json"
    p_mix.write_text('{"allowed_capabilities": ["valid-cap", "   ", 123, ""]}', encoding="utf-8")
    assert load_allowed_capabilities(p_mix) == frozenset({"valid-cap"})

    # M0193-M0196, M0200: non-list, non-None capabilities
    pd_bad_caps, tp_bc, ws_bc = _copy_signed_pack(tmp_path, "bad_caps", {"capabilities": "not-a-list"})
    pack_bc = load_pack_manifest(pd_bad_caps)
    sig_bc = verify_pack_signature(pack_bc, trusted_publishers_path=tp_bc)
    lint_bc = lint_knowledge_pack(pack_bc, signature_outcome=sig_bc, known_check_ids=KNOWN_CHECK_IDS)
    assert lint_bc.quarantined is True
    assert "unknown_capabilities:<invalid_capabilities_type>" in lint_bc.reasons

    # None capabilities does NOT trigger <invalid_capabilities_type>
    pd_none_caps, tp_nc, _ = _copy_signed_pack(tmp_path, "none_caps", {"capabilities": None})
    pack_nc = load_pack_manifest(pd_none_caps)
    sig_nc = verify_pack_signature(pack_nc, trusted_publishers_path=tp_nc)
    lint_nc = lint_knowledge_pack(pack_nc, signature_outcome=sig_nc, known_check_ids=KNOWN_CHECK_IDS)
    assert not any("invalid_capabilities_type" in r for r in lint_nc.reasons)

    # M0208: manifest trust_tier=REVOKED / QUARANTINED exact reason
    pd_rev, tp_rev, _ = _copy_signed_pack(tmp_path, "tt_rev", {"trust_tier": "REVOKED"})
    pack_rev = load_pack_manifest(pd_rev)
    sig_rev = verify_pack_signature(pack_rev, trusted_publishers_path=tp_rev)
    lint_rev = lint_knowledge_pack(pack_rev, signature_outcome=sig_rev, known_check_ids=KNOWN_CHECK_IDS)
    assert "manifest_trust_tier:REVOKED" in lint_rev.reasons

    pd_q, tp_q, _ = _copy_signed_pack(tmp_path, "tt_q", {"trust_tier": "QUARANTINED"})
    pack_q = load_pack_manifest(pd_q)
    sig_q = verify_pack_signature(pack_q, trusted_publishers_path=tp_q)
    lint_q = lint_knowledge_pack(pack_q, signature_outcome=sig_q, known_check_ids=KNOWN_CHECK_IDS)
    assert "manifest_trust_tier:QUARANTINED" in lint_q.reasons

    # M0214: manifest revocation_ref exact reason
    pd_rr, tp_rr, _ = _copy_signed_pack(tmp_path, "rev_ref", {"revocation_ref": "rev-42"})
    pack_rr = load_pack_manifest(pd_rr)
    sig_rr = verify_pack_signature(pack_rr, trusted_publishers_path=tp_rr)
    lint_rr = lint_knowledge_pack(pack_rr, signature_outcome=sig_rr, known_check_ids=KNOWN_CHECK_IDS)
    assert "manifest_revocation_ref_present" in lint_rr.reasons


# --- normalize.py kills ---


def test_normalize_exact_drop_reasons() -> None:
    known_id = sorted(KNOWN_CHECK_IDS)[0]
    # M0083 / M0086: exact unknown_item_keys reason string
    out_uk = normalize_process_source(
        {"items": [{"id": "i1", "phase": "P1", "sclass_check_ref": known_id, "blocking": False, "bogus": 1}]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert out_uk.dropped_items == ({"item_id": "i1", "reason": "unknown_item_keys:bogus"},)
    # M0116: exact invalid_phase reason string
    out_ip = normalize_process_source(
        {"items": [{"id": "i2", "phase": "P99", "sclass_check_ref": known_id, "blocking": False}]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert out_ip.dropped_items == ({"item_id": "i2", "reason": "invalid_phase:P99"},)


# --- pinning.py kills ---


@pytest.mark.parametrize(
    "mut",
    [
        {"trust_tier": "REVOKED"},
        {"trust_tier": "QUARANTINED"},
        {"revocation_ref": "rev-99"},
    ],
)
def test_pinning_blocks_manifest_revoked_or_quarantined(tmp_path: pathlib.Path, mut: dict[str, Any]) -> None:
    # M0022, M0023, M0025-M0027, M0029, M0030
    pd, tp, ws = _copy_signed_pack(tmp_path, "pin_blk", mut)
    v = verify_and_resolve_pack(
        pd, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS
    )
    assert pinnable_digests(v) == ()
    assert pinnable_digests(v, allow_unsigned_candidate=True) == ()


# --- playbook.py kills ---


def test_playbook_blocked_item_validity_and_invalid_type(tmp_path: pathlib.Path) -> None:
    # M0270: blocked_checks invalid type alone makes valid=False
    base_doc = json.loads((_PY_PACK / "content" / "checks.json").read_text(encoding="utf-8"))
    doc_type = dict(base_doc)
    doc_type["blocked_checks"] = "not-a-list"
    pd_t = tmp_path / "pb_type"
    shutil.copytree(_PY_PACK, pd_t)
    (pd_t / "content" / "checks.json").write_text(json.dumps(doc_type), encoding="utf-8")
    res_t = verify_playbook_content(load_pack_manifest(pd_t), known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    assert "blocked_checks_invalid_type" in res_t.reasons
    assert res_t.valid is False

    # M0137, M0147, M0160: blocked item with missing policy or missing reason must NOT enter blocked_fams
    known_id = sorted(KNOWN_CHECK_IDS)[0]
    for label, b_item, exp_reason in (
        ("miss_pol", {"id": "b1", "policy": "ALLOW", "reason": "r", "required_adapter_family": "schema"}, "blocked_item_missing_policy"),
        ("miss_rsn", {"id": "b2", "policy": "BLOCK_APPLICABLE_CHECKS", "reason": "  ", "required_adapter_family": "schema"}, "blocked_item_missing_reason"),
    ):
        d = tmp_path / label
        shutil.copytree(_PY_PACK, d)
        doc = json.loads((d / "content" / "checks.json").read_text(encoding="utf-8"))
        doc["blocked_checks"] = [
            b_item if x.get("required_adapter_family") == "schema" else x
            for x in doc["blocked_checks"]
        ]
        doc["feature_checks"][0]["required_adapter_family"] = "schema"
        (d / "content" / "checks.json").write_text(json.dumps(doc), encoding="utf-8")
        res = verify_playbook_content(load_pack_manifest(d), known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
        assert exp_reason in res.reasons
        assert res.valid is False
        assert any(x.endswith(":schema") for x in res.unqualified_claimed_usable)


# --- qualification.py kills ---


def test_resolve_qualification_evidence_ref_edge_cases(tmp_path: pathlib.Path) -> None:
    # M0002, M0003, M0006, M0007, M0014, M0015, M0017, M0019
    f = tmp_path / "ok.txt"
    f.write_text("evidence", encoding="utf-8")
    assert resolve_qualification_evidence_ref("", pack_dir=tmp_path) is False
    assert resolve_qualification_evidence_ref("   ", pack_dir=tmp_path) is False
    assert resolve_qualification_evidence_ref(123, pack_dir=tmp_path) is False  # type: ignore[arg-type]
    assert resolve_qualification_evidence_ref(str(f), pack_dir=tmp_path) is False
    assert resolve_qualification_evidence_ref("../ok.txt", pack_dir=tmp_path) is False
    assert resolve_qualification_evidence_ref("ok.txt", pack_dir=tmp_path) is True


# --- resolve.py kills ---


def test_resolve_independent_priority_map_cross_checks() -> None:
    # Covers M0076..M0133 in resolve.py via public resolve_pack_precedence
    c_def, c_sel, c_pol, c_org, c_proj = sorted(KNOWN_CHECK_IDS)[:5]
    # Defaults, selected_pack, policy, org_overlay, project_overlay with conflicts + unknown/invalid add + floors
    res = resolve_knowledge_packs(
        policy_checks=[c_pol],
        policy_floors={"f_pol": 5},
        selected_pack_checks=[c_sel],
        selected_pack_floors={"f_sel": 2},
        defaults_checks=[c_def],
        org_overlay={
            "add_checks": [c_org, "", 42, "PD-NO-SUCH-CHECK"],
            "remove_checks": [c_pol, c_sel, c_def],
            "floors": {"f_pol": 3, "f_sel": 4, "f_new": 1, "f_nonint": "x"},
        },
        project_overlay={
            "add_checks": [c_proj, "PD-NO-SUCH-2"],
            "remove_checks": [c_sel],
            "floors": {"f_new": 2},
        },
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert res.precedence_deterministic is True
    assert c_pol in res.effective_checks
    assert c_sel in res.effective_checks
    assert c_org in res.effective_checks
    assert c_proj in res.effective_checks
    assert c_def not in res.effective_checks
    assert any("org_overlay:unknown_check:PD-NO-SUCH-CHECK" in c for c in res.rejected_conflicts)
    assert any("org_overlay:invalid_check_id:''" in c for c in res.rejected_conflicts)
    assert res.effective_floors.get("f_sel") == 4
    assert res.effective_floors.get("f_new") == 2

    # Separate case without known_check_ids (M0112)
    res_no_known = resolve_knowledge_packs(
        policy_checks=[c_pol],
        policy_floors={},
        selected_pack_checks=[],
        selected_pack_floors={},
        defaults_checks=[],
        org_overlay={"add_checks": ["CUSTOM-ID"]},
        project_overlay=None,
        known_check_ids=None,
    )
    assert res_no_known.precedence_deterministic is True
    assert "CUSTOM-ID" in res_no_known.effective_checks


# --- verify.py kills ---


def test_verify_manifest_revocation_record_fields(tmp_path: pathlib.Path) -> None:
    # M0036-M0045
    pd_tt, tp_tt, ws_tt = _copy_signed_pack(tmp_path, "v_tt", {"trust_tier": "REVOKED"})
    v_tt = verify_and_resolve_pack(
        pd_tt, workspace_root=ws_tt, trusted_publishers_path=tp_tt, known_check_ids=KNOWN_CHECK_IDS
    )
    assert v_tt.resolution_status == "REVOKED"
    assert v_tt.pack.pack_id == "python-backend"
    assert v_tt.revocation_records
    man_recs = [r for r in v_tt.revocation_records if r.get("source") == "manifest"]
    assert len(man_recs) == 1
    assert man_recs[0]["pack_id"] == "python-backend"
    assert man_recs[0]["version"] == v_tt.pack.version
    assert man_recs[0]["effective"] is True
    assert man_recs[0]["revocation_ref"] == "trust_tier:REVOKED"

    pd_rr, tp_rr, ws_rr = _copy_signed_pack(tmp_path, "v_rr", {"revocation_ref": "rev-77"})
    v_rr = verify_and_resolve_pack(
        pd_rr, workspace_root=ws_rr, trusted_publishers_path=tp_rr, known_check_ids=KNOWN_CHECK_IDS
    )
    assert v_rr.resolution_status == "REVOKED"
    man_rr = [r for r in v_rr.revocation_records if r.get("source") == "manifest"]
    assert len(man_rr) == 1
    assert man_rr[0]["revocation_ref"] == "rev-77"


# --- knowledge_gates.py kills ---


def test_knowledge_gates_pd_ch6_007_006_010_012_reasons(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    # PD-CH6-007 manifest reasons (M0048, M0050, M0052, M0054, M0056)
    for label, mut, expected in (
        ("g007_rev", {"trust_tier": "REVOKED"}, "manifest_trust_tier:REVOKED"),
        ("g007_q", {"trust_tier": "QUARANTINED"}, "manifest_trust_tier:QUARANTINED"),
        ("g007_rr", {"revocation_ref": "rev-abc"}, "manifest_revocation_ref_present"),
    ):
        pd, tp, ws = _copy_signed_pack(tmp_path, label, mut)
        pack = load_pack_manifest(pd)
        sig = verify_pack_signature(pack, trusted_publishers_path=tp)
        prov = verify_pack_provenance_and_license(pack)
        out, rec = produce_pd_ch6_007_package_metadata(pack, sig, prov, authority=auth)
        assert out.state.value == "MISSING"
        assert expected in rec["reasons"]

    # PD-CH6-010 playbook defect forwarding (M0077-M0079, M0086)
    pd_ok, tp_ok, ws_ok = _copy_signed_pack(tmp_path, "g010_ok")
    pack_ok = load_pack_manifest(pd_ok)
    sig_ok = verify_pack_signature(pack_ok, trusted_publishers_path=tp_ok)
    lint_ok = lint_knowledge_pack(pack_ok, signature_outcome=sig_ok, known_check_ids=KNOWN_CHECK_IDS)
    d_bad_pb = tmp_path / "g010_bad_pb"
    shutil.copytree(_PY_PACK, d_bad_pb)
    pb_doc = json.loads((d_bad_pb / "content" / "checks.json").read_text(encoding="utf-8"))
    pb_doc["feature_checks"][0]["check_ref"] = "PD-NO-SUCH"
    pb_doc["feature_checks"][0]["note"] = "claude"
    (d_bad_pb / "content" / "checks.json").write_text(json.dumps(pb_doc), encoding="utf-8")
    pb_bad = verify_playbook_content(load_pack_manifest(d_bad_pb), known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    out10, rec10 = produce_pd_ch6_010_quarantine_conditions(lint_ok, playbook_result=pb_bad, authority=auth)
    assert out10.state.value == "MISSING"
    assert rec10["inputs"]["unknown_checks"] is True
    assert any("unknown_check" in r or "missing_phases" in r or "brand" in r for r in rec10["reasons"])

    # PD-CH6-006 payload carries valid, brand_violations, unknown_check_refs, invalid_items (M0218-M0220)
    out6, rec6 = produce_pd_ch6_006_playbook_content(pb_bad, authority=auth)
    assert out6.state.value == "MISSING"
    pb_in = rec6["inputs"]["playbook_content"]
    assert pb_in["unknown_check_refs"] == ["PD-NO-SUCH"]
    assert isinstance(pb_in["brand_violations"], list)
    assert isinstance(pb_in["invalid_items"], list)

    # PD-CH6-012 compiler_version fallback and non-canonical expected_set (M0101, M0114)
    v_ok = verify_and_resolve_pack(
        pd_ok, workspace_root=ws_ok, trusted_publishers_path=tp_ok, known_check_ids=KNOWN_CHECK_IDS
    )
    dig = v_ok.pack.computed_content_digest
    sp = CompiledStepPackResult(
        gate_output="SATISFIED",
        reason_code="OK",
        detail="ok",
        step_pack_digest=sha256_prefixed(b"sp1"),
        anchors=(
            ("state_binding_digest", sha256_prefixed(b"sb1")),
            ("selected_skill_pack_digests", (dig,)),
        ),
        compiler_digest=compute_compiler_digest(DEFAULT_COMPILER_VERSION),
    )
    out12, _ = produce_pd_ch6_012_steppack_digest_pinning([sp], verdict=v_ok, authority=auth)
    assert out12.state.value == "SATISFIED"


def test_knowledge_gates_manifest_rev_and_qual_ev_refs(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    # M0256-M0264: manifest revocation feeds PD-CH6-003 via evaluate_all_knowledge_gates
    pd_tt, tp_tt, ws_tt = _copy_signed_pack(tmp_path, "ev_tt", {"trust_tier": "REVOKED"})
    outs_tt, recs_tt, ksec_tt = evaluate_all_knowledge_gates(
        workspace_root=ws_tt,
        pack_dir=pd_tt,
        trusted_publishers_path=tp_tt,
        known_check_ids=KNOWN_CHECK_IDS,
        authority=auth,
    )
    assert outs_tt["PD-CH6-003"].state.value == "MISSING"
    assert ksec_tt["packs"][0]["projection_state"] == "REVOKED"
    r003 = _record_for(recs_tt, "PD-CH6-003")
    assert r003["inputs"]["effective_revocation_present"] is True

    # M0266, M0268-M0288: PD-CH6-014 derived evidence refs for present & missing provenance files
    pd_ok, tp_ok, ws_ok = _copy_signed_pack(tmp_path, "ev_ok")
    _, recs_ok, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok,
        pack_dir=pd_ok,
        trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS,
        authority=auth,
    )
    r014 = _record_for(recs_ok, "PD-CH6-014")
    r014_rec = r014["inputs"]["record"]
    assert r014_rec["install_digest"].startswith("sha256:")
    assert r014_rec["record_digest"].startswith("sha256:")
    assert r014_rec["license_obligations"] == "provenance/license.json"
    assert r014_rec["upstream_repository"] == "provenance/source.json"

    # Without provenance files, those optional keys stay UNVERIFIED
    pd_np, tp_np, ws_np = _copy_signed_pack(tmp_path, "ev_np")
    (pd_np / "provenance" / "license.json").unlink()
    (pd_np / "provenance" / "source.json").unlink()
    _, recs_np, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_np,
        pack_dir=pd_np,
        trusted_publishers_path=tp_np,
        known_check_ids=KNOWN_CHECK_IDS,
        authority=auth,
    )
    r014_np = _record_for(recs_np, "PD-CH6-014")["inputs"]["record"]
    assert r014_np["license_obligations"] == "UNVERIFIED"
    assert r014_np["upstream_repository"] == "UNVERIFIED"


def test_knowledge_gates_egm_claim_variants(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    # Covers M0296, M0299, M0305, M0319-M0348
    pd_base, tp_base, ws_base = _copy_signed_pack(tmp_path, "egm_var")
    egm_dir = ws_base / "packs" / "egm-review"
    man_path = egm_dir / "MANIFEST.json"
    prov_path = egm_dir / "PROVENANCE.json"

    # Variant 1: missing MANIFEST.json (still reads PROVENANCE.json)
    man_bak = man_path.read_text(encoding="utf-8")
    man_path.unlink()
    _, recs_nm, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_base, pack_dir=pd_base, trusted_publishers_path=tp_base,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert _record_for(recs_nm, "PD-CH3-006")["inputs"]["tool_identity"] is not None
    man_path.write_text(man_bak, encoding="utf-8")

    # Variant 2: qualification_status=UNVERIFIED + trust_level=L1_ADVISORY + gate_admissible=False
    man_doc = json.loads(man_bak)
    man_doc["qualification_status"] = "UNVERIFIED"
    man_doc["trust_level"] = "L1_ADVISORY"
    man_doc["gate_admissible"] = False
    man_path.write_text(json.dumps(man_doc), encoding="utf-8")
    _, recs_u, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_base, pack_dir=pd_base, trusted_publishers_path=tp_base,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    tt_u = _record_for(recs_u, "PD-CH3-006")["inputs"]
    assert tt_u["claimed_authoritative"] is False

    # Variant 3: trust_level=L2_AUTHORITATIVE + qualification_status=QUALIFIED + gate_admissible=True -> MISSING
    man_doc["qualification_status"] = "QUALIFIED"
    man_doc["trust_level"] = "L2_AUTHORITATIVE"
    man_doc["gate_admissible"] = True
    man_path.write_text(json.dumps(man_doc), encoding="utf-8")
    outs_q, recs_q, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_base, pack_dir=pd_base, trusted_publishers_path=tp_base,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert outs_q["PD-CH3-006"].state.value == "MISSING"
    assert _record_for(recs_q, "PD-CH3-006")["inputs"]["claimed_authoritative"] is True

    # Variant 4: trust_level=L2_AUTHORITATIVE with no qualification_status -> MISSING
    man_doc.pop("qualification_status", None)
    man_doc["trust_level"] = "L2_AUTHORITATIVE"
    man_doc["gate_admissible"] = "not-bool"
    man_path.write_text(json.dumps(man_doc), encoding="utf-8")
    outs_l2, recs_l2, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_base, pack_dir=pd_base, trusted_publishers_path=tp_base,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert outs_l2["PD-CH3-006"].state.value == "MISSING"
    assert _record_for(recs_l2, "PD-CH3-006")["inputs"]["claimed_authoritative"] is True

    # Variant 5: PROVENANCE.json invalid JSON -> still handles gracefully
    prov_path.write_text("{not json", encoding="utf-8")
    outs_bp, _, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_base, pack_dir=pd_base, trusted_publishers_path=tp_base,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert outs_bp["PD-CH3-006"].state.value == "MISSING"


# --- run.py kills (G8 policy.json / policy_floors.json branches, M0980-M1019) ---


def test_run_policy_json_and_policy_floors_variants(tmp_path: pathlib.Path) -> None:
    from sclass.lifecycle.run import run_t0_product_flow
    from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
    from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle

    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    t0_auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")

    def _run_case(label: str, pol_text: str | None = None, pf_text: str | None = None) -> dict[str, Any]:
        ws = tmp_path / label
        (ws / "packs").mkdir(parents=True)
        shutil.copytree(_PY_PACK, ws / "packs" / "python-backend")
        pol_dir = ws / ".sclass" / "knowledge"
        pol_dir.mkdir(parents=True, exist_ok=True)
        if pol_text is not None:
            (pol_dir / "policy.json").write_text(pol_text, encoding="utf-8")
        if pf_text is not None:
            (pol_dir / "policy_floors.json").write_text(pf_text, encoding="utf-8")
        bundle = ws / ".sclass" / "bundle.json"
        run_t0_product_flow(
            workspace_root=ws,
            db_path=tmp_path / f"{label}.sqlite",
            evidence_dir=ws / ".sclass" / "ev",
            bundle_path=bundle,
            workspace_id=f"ws-{label}",
            authority=t0_auth,
        )
        return json.loads(bundle.read_text(encoding="utf-8"))["knowledge"]

    # Non-mapping policy.json -> policy_file_missing (M0999, M1010)
    k_arr = _run_case("pol_arr", pol_text='["bad"]')
    assert "policy_file_missing" in k_arr["resolution"]["rejected_conflicts"]

    # Corrupt policy.json -> policy_file_missing (M1011)
    k_bad = _run_case("pol_bad", pol_text="{not json")
    assert "policy_file_missing" in k_bad["resolution"]["rejected_conflicts"]

    # Valid policy.json with non-str/blank check + non-list mandatory_checks / non-mapping floors (M1002-M1008)
    k_mix = _run_case("pol_mix", pol_text=json.dumps({"mandatory_checks": ["POL-X", "  ", 7], "floors": {"min_ind": 2}}))
    assert "POL-X" in k_mix["resolution"]["effective_checks"]
    assert "" not in k_mix["resolution"]["effective_checks"]
    assert k_mix["resolution"]["precedence_deterministic"] is True
    # M1006, M1008, M1009: policy.json floors propagate into pack lint (absent declared floor -> weakened_floors)
    assert "weakened_floors:min_ind:absent<2" in k_mix["packs"][0]["lint_reasons"]
    assert k_mix["packs"][0]["quarantined"] is True

    k_nl = _run_case("pol_nl", pol_text=json.dumps({"mandatory_checks": "bad", "floors": "bad"}))
    assert "policy_file_missing" not in k_nl["resolution"]["rejected_conflicts"]
    # M1002: non-list mandatory_checks must not be iterated as characters
    assert "b" not in k_nl["resolution"]["effective_checks"]
    assert "a" not in k_nl["resolution"]["effective_checks"]

    # policy_floors.json fallback valid / non-mapping / corrupt (M1012, M1015, M1019)
    k_pf_ok = _run_case("pf_ok", pf_text=json.dumps({"min_ind": 2}))
    assert "policy_file_missing" not in k_pf_ok["resolution"]["rejected_conflicts"]

    k_pf_arr = _run_case("pf_arr", pf_text='["bad"]')
    assert "policy_file_missing" in k_pf_arr["resolution"]["rejected_conflicts"]

    k_pf_bad = _run_case("pf_bad", pf_text="{bad")
    assert "policy_file_missing" in k_pf_bad["resolution"]["rejected_conflicts"]


# --- Round 2 surgical survivor kills (zero mocks, pure public API / dataclass values) ---


def test_fo5_round2_lint_normalize_resolve_kills(tmp_path: pathlib.Path) -> None:
    # lint M0200: two unknown capabilities preserve comma separator
    pd_2c, tp_2c, _ = _copy_signed_pack(tmp_path, "two_caps", {"capabilities": ["cap-a", "cap-b"]})
    pack_2c = load_pack_manifest(pd_2c)
    sig_2c = verify_pack_signature(pack_2c, trusted_publishers_path=tp_2c)
    lint_2c = lint_knowledge_pack(pack_2c, signature_outcome=sig_2c, known_check_ids=KNOWN_CHECK_IDS)
    assert "unknown_capabilities:cap-a,cap-b" in lint_2c.reasons

    # normalize M0086: two unknown item keys preserve comma separator
    known_id = sorted(KNOWN_CHECK_IDS)[0]
    out_2k = normalize_process_source(
        {"items": [{"id": "i1", "phase": "P1", "sclass_check_ref": known_id, "blocking": False, "bogus1": 1, "bogus2": 2}]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert out_2k.dropped_items == ({"item_id": "i1", "reason": "unknown_item_keys:bogus1,bogus2"},)

    # resolve M0076, M0077, M0081: project_overlay (rank 1) removes defaults_check (rank 0) & non-int selected_pack_floor ignored
    c_def, c_sel, c_pol = sorted(KNOWN_CHECK_IDS)[:3]
    res = resolve_knowledge_packs(
        policy_checks=[c_pol],
        policy_floors={},
        selected_pack_checks=[c_sel],
        selected_pack_floors={"g_bad": "not-int"},  # type: ignore[dict-item]
        defaults_checks=[c_def],
        org_overlay=None,
        project_overlay={"remove_checks": [c_def]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert res.precedence_deterministic is True
    assert c_def not in res.effective_checks
    assert "g_bad" not in res.effective_floors


def test_fo5_round2_pinning_direct_defense_in_depth_kills(tmp_path: pathlib.Path) -> None:
    # pinning M0022, M0023, M0025-M0027, M0029, M0030:
    # Test pinnable_digests directly against a RESOLVED/trusted verdict wrapping a revoked/quarantined manifest
    pd_ok, tp_ok, ws_ok = _copy_signed_pack(tmp_path, "pin_ok")
    v_ok = verify_and_resolve_pack(
        pd_ok, workspace_root=ws_ok, trusted_publishers_path=tp_ok, known_check_ids=KNOWN_CHECK_IDS
    )
    dig = v_ok.pack.computed_content_digest
    assert pinnable_digests(v_ok) == (dig,)

    for label, mut in (
        ("p_rev", {"trust_tier": "REVOKED"}),
        ("p_q", {"trust_tier": "QUARANTINED"}),
        ("p_rr", {"revocation_ref": "rev-99"}),
    ):
        pd_m, _, _ = _copy_signed_pack(tmp_path, label, mut)
        pack_m = load_pack_manifest(pd_m)
        v_forged = dataclasses.replace(
            v_ok,
            pack=pack_m,
            resolution_status="RESOLVED",
            trusted=True,
            lint=dataclasses.replace(v_ok.lint, quarantined=False),
        )
        assert pinnable_digests(v_forged) == ()
        assert pinnable_digests(v_forged, allow_unsigned_candidate=True) == ()


def test_fo5_round2_knowledge_gates_kills(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    pd_ok, tp_ok, ws_ok = _copy_signed_pack(tmp_path, "kg_r2")
    pack_ok = load_pack_manifest(pd_ok)
    sig_ok = verify_pack_signature(pack_ok, trusted_publishers_path=tp_ok)
    lint_ok = lint_knowledge_pack(pack_ok, signature_outcome=sig_ok, known_check_ids=KNOWN_CHECK_IDS)
    v_ok = verify_and_resolve_pack(
        pd_ok, workspace_root=ws_ok, trusted_publishers_path=tp_ok, known_check_ids=KNOWN_CHECK_IDS
    )
    dig = v_ok.pack.computed_content_digest

    # M0078: playbook_result=None must not crash PD-CH6-010
    out10_none, rec10_none = produce_pd_ch6_010_quarantine_conditions(lint_ok, playbook_result=None, authority=auth)
    assert out10_none.state.value == "SATISFIED"
    assert rec10_none["inputs"]["unknown_checks"] is False

    # M0217: PD-CH6-006 record carries exact boolean valid key
    pb_ok = verify_playbook_content(pack_ok, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    _, rec6_ok = produce_pd_ch6_006_playbook_content(pb_ok, authority=auth)
    assert rec6_ok["inputs"]["playbook_content"]["valid"] is True

    # M0099: StepPack without state_binding_digest -> not in_flight
    sp_no_sb = CompiledStepPackResult(
        gate_output="SATISFIED",
        reason_code="OK",
        detail="ok",
        step_pack_digest=sha256_prefixed(b"sp_no_sb"),
        anchors=(("selected_skill_pack_digests", (dig,)),),
        compiler_digest=compute_compiler_digest(DEFAULT_COMPILER_VERSION),
    )
    out12_no_sb, rec12_no_sb = produce_pd_ch6_012_steppack_digest_pinning([sp_no_sb], verdict=v_ok, authority=auth)
    assert out12_no_sb.state.value == "SATISFIED" or rec12_no_sb["inputs"]["in_flight"] is False
    assert rec12_no_sb["inputs"]["in_flight"] is False

    # M0114: non-default compiler_version anchor must be read by exact key "compiler_version"
    sp_v2 = CompiledStepPackResult(
        gate_output="SATISFIED",
        reason_code="OK",
        detail="ok",
        step_pack_digest=sha256_prefixed(b"sp_v2"),
        anchors=(
            ("state_binding_digest", sha256_prefixed(b"sb_v2")),
            ("selected_skill_pack_digests", (dig,)),
            ("compiler_version", "2.0.0"),
        ),
        compiler_digest=compute_compiler_digest("2.0.0"),
    )
    out12_v2, _ = produce_pd_ch6_012_steppack_digest_pinning([sp_v2], verdict=v_ok, authority=auth)
    assert out12_v2.state.value == "SATISFIED"

    # M0268, M0270, M0273, M0275: corrupt pack.json yields None digests (never crashes, UNVERIFIED in PD-CH6-014)
    pd_bad = tmp_path / "bad_manifest_pack"
    shutil.copytree(_PY_PACK, pd_bad)
    (pd_bad / "pack.json").write_text("{corrupt", encoding="utf-8")
    _, recs_bm, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_bad, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    r14_bm = _record_for(recs_bm, "PD-CH6-014")["inputs"]["record"]
    assert r14_bm["install_digest"] == "UNVERIFIED" or r14_bm["record_digest"] == "UNVERIFIED"

    # M0305, M0319, M0321, M0323, M0327, M0329, M0331, M0333, M0343, M0345-M0348: egm claim isolation
    egm_man = ws_ok / "packs" / "egm-review" / "MANIFEST.json"
    orig_man = json.loads(egm_man.read_text(encoding="utf-8"))
    orig_prov = json.loads((ws_ok / "packs" / "egm-review" / "PROVENANCE.json").read_text(encoding="utf-8"))

    # (a) M0305: MANIFEST pack_name/commit_sha must NEVER overwrite PROVENANCE identity
    m_a = dict(orig_man, pack_name="WRONG-TOOL", commit_sha="deadbeef")
    egm_man.write_text(json.dumps(m_a), encoding="utf-8")
    _, recs_a, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_ok, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    tid_a = _record_for(recs_a, "PD-CH3-006")["inputs"]["tool_identity"]
    assert orig_prov["pack_name"] in tid_a
    assert orig_prov["commit_sha"] in tid_a
    assert "WRONG-TOOL" not in tid_a
    assert "deadbeef" not in tid_a

    # (b) M0319, M0323, M0327, M0329: qualification_status=QUALIFIED with NO trust_level / gate_admissible
    m_b = {"pack_name": "egm-review", "qualification_status": "QUALIFIED"}
    egm_man.write_text(json.dumps(m_b), encoding="utf-8")
    outs_b, recs_b, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_ok, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert outs_b["PD-CH3-006"].state.value == "MISSING"
    assert _record_for(recs_b, "PD-CH3-006")["inputs"]["claimed_authoritative"] is True

    # (c) M0331, M0333: qualification_status=UNVERIFIED with NO trust_level / gate_admissible
    m_c = {"pack_name": "egm-review", "qualification_status": "UNVERIFIED"}
    egm_man.write_text(json.dumps(m_c), encoding="utf-8")
    _, recs_c, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_ok, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert _record_for(recs_c, "PD-CH3-006")["inputs"]["claimed_authoritative"] is False

    # (d) M0343, M0345: trust_level=L1_ADVISORY with NO qualification_status / gate_admissible
    m_d = {"pack_name": "egm-review", "trust_level": "L1_ADVISORY"}
    egm_man.write_text(json.dumps(m_d), encoding="utf-8")
    _, recs_d, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_ok, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert _record_for(recs_d, "PD-CH3-006")["inputs"]["claimed_authoritative"] is False

    # (e) M0321, M0346-M0348: gate_admissible=True alone -> claimed_authoritative True -> MISSING
    m_e = {"pack_name": "egm-review", "qualification_status": "UNVERIFIED", "gate_admissible": True}
    egm_man.write_text(json.dumps(m_e), encoding="utf-8")
    outs_e, recs_e, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_ok, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert outs_e["PD-CH3-006"].state.value == "MISSING"
    assert _record_for(recs_e, "PD-CH3-006")["inputs"]["claimed_authoritative"] is True

    # (f) M0346/M0348: non-bool gate_admissible with UNVERIFIED must NOT trigger claimed_authoritative via bool branch
    m_f = {"pack_name": "egm-review", "qualification_status": "UNVERIFIED", "gate_admissible": "yes"}
    egm_man.write_text(json.dumps(m_f), encoding="utf-8")
    _, recs_f, _ = evaluate_all_knowledge_gates(
        workspace_root=ws_ok, pack_dir=pd_ok, trusted_publishers_path=tp_ok,
        known_check_ids=KNOWN_CHECK_IDS, authority=auth,
    )
    assert _record_for(recs_f, "PD-CH3-006")["inputs"]["claimed_authoritative"] is False


def test_fo5_pytest_adapter_binary_override(tmp_path: pathlib.Path) -> None:
    # Deterministically kills src_sclass_qualification_adapters_pytest_adapter_v1-M0067 (line 78: `if binary is not None:`)
    # even when bare `pytest` is installed on PATH.
    from sclass.qualification.adapters import pytest_adapter_v1

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "test_pass.py").write_text("def test_ok():\n    assert 2 + 2 == 4\n", encoding="utf-8")
    out_xml = ws / "out.xml"
    custom_bin = ws / "custom_pytest.sh"
    custom_bin.write_text(
        f"#!/bin/sh\ncat <<'EOF' > {out_xml}\n"
        "<testsuite><testcase classname=\"m\" name=\"f\"><failure>boom</failure></testcase></testsuite>\n"
        "EOF\nexit 0\n",
        encoding="utf-8",
    )
    custom_bin.chmod(0o755)
    r = pytest_adapter_v1.execute_in_sandbox(
        ws,
        request_id="r-bin-override",
        input_digest=sha256_prefixed(b"in"),
        target_snapshot_digest=sha256_prefixed(b"snap"),
        args=(str(ws / "test_pass.py"),),
        binary=str(custom_bin),
        output_file=out_xml,
        require_sandbox=True,
    )
    assert r["verdict"] == "FAIL"
    assert r["canonical_output"]["failed_ids"] == ["m::f"]



