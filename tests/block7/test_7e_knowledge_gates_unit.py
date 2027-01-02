"""Fast unit & real-registry tests for all 12 Block 7 MUST producers (knowledge_gates.py)."""
from __future__ import annotations

from dataclasses import replace
import json
import pathlib
import shutil
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.guidance.steppack import compute_compiler_digest
from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_content_digest, compute_pack_evidence_digest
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
from sclass.lifecycle.steppacks_b6 import build_phase_step_pack
from sclass.product.registry import evaluate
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
    (dst / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    manifest["content_digest"] = compute_pack_content_digest(dst)
    manifest["evidence_digest"] = compute_pack_evidence_digest(dst)
    manifest.pop("signature", None)
    sig_hex = priv.sign(compute_manifest_signing_bytes(manifest)).hex()
    manifest["signature"] = f"ed25519:{sig_hex}"
    (dst / "pack.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return packs_root, dst, tp


def test_7e_all_12_musts_producers_rehearsal_and_production_mode(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    _, signed_dir, tp = _signed_python_pack(tmp_path)
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-7e")
    prov = resolve_state_binding_provenance(state, governing_budget_lineage_id=lineage.lineage_id)
    lp = load_pack_manifest(signed_dir)
    sp = build_phase_step_pack(
        phase="P0",
        task_ref="TASK-1",
        provenance=prov,
        pinned_skill_digests=[str(lp.computed_content_digest)],
    )
    assert sp.compiler_digest == compute_compiler_digest()

    from sclass.knowledge.qualification import REQUIRED_16_FIELDS
    qual_rec = {
        **{f: f"ev-{f}" for f in REQUIRED_16_FIELDS},
        "install_digest": "sha256:" + "1" * 64,
        "record_digest": "sha256:" + "2" * 64,
        "pack_id": str(lp.pack_id),
        "version": str(lp.version),
        "kernel_version": get_kernel_baseline_version(),
        "stack_id": "python-backend",
        "adapter_families": list(verify_stack_pack_adapters(lp, qualified_adapter_ids=frozenset()).declared_families),
        "status": "QUALIFIED",
    }
    from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
    from sclass.knowledge.lint import get_kernel_baseline_version as _gkbv
    _dlog = tmp_path / "decisions.jsonl"
    append_decision_record(
        _dlog,
        action="ACTIVATE",
        pack_id=str(lp.pack_id),
        version=str(lp.version),
        manifest_bytes_digest=str(lp.manifest_bytes_digest),
        content_digest=str(lp.computed_content_digest),
        evidence_digest=str(lp.computed_evidence_digest),
        kernel_version=_gkbv(),
        stack_id="python-backend",
        authority_bundle_digest="sha256:" + "5" * 64,
    )
    outputs, records, ksec = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=signed_dir,
        trusted_publishers_path=tp,
        step_packs=[sp],
        qualification_records=[qual_rec],
        decision_log_path=_dlog,
        authority=auth,
    )
    assert BLOCK7_MUST_IDS == (
        "PD-CH3-006", "PD-CH6-003", "PD-CH6-006", "PD-CH6-007",
        "PD-CH6-008", "PD-CH6-009", "PD-CH6-010", "PD-CH6-011",
        "PD-CH6-012", "PD-CH6-013", "PD-CH6-014", "PD-CH7-015",
    )
    assert tuple(sorted(outputs.keys())) == BLOCK7_MUST_IDS
    assert len(records) == 12
    for r in records:
        assert r["must_id"] in BLOCK7_MUST_IDS
        assert r["output"]["state"] == outputs[r["must_id"]].state.value
        assert r["output"]["detail"] == outputs[r["must_id"]].detail
        assert r["state"] == outputs[r["must_id"]].state.value
        assert r["detail"] == outputs[r["must_id"]].detail
        assert r["inputs"]["_sources"] == {"source_ref": r["source_ref"]}
    for mid in BLOCK7_MUST_IDS:
        if mid == "PD-CH7-015":
            # FO4 A2: absent external_source_doc stays MISSING
            assert outputs[mid].state.value == "MISSING", f"{mid} expected MISSING: {outputs[mid].detail}"
        else:
            assert outputs[mid].state.value == "SATISFIED", f"{mid} failed: {outputs[mid].detail}"

    assert ksec["packs"][0] == {
        "pack_id": "python-backend",
        "version": "1.0.0",
        "content_digest": lp.computed_content_digest,
        "content_digest_matches": True,
        "evidence_digest": lp.computed_evidence_digest,
        "evidence_digest_matches": True,
        "manifest_bytes_digest": lp.manifest_bytes_digest,
        "signature_verdict": "valid",
        "signature_valid": True,
        "publisher_key_ref": "rehearsal-pub-1",
        "license_verified": True,
        "provenance_verified": True,
        "public_url_only": False,
        "quarantined": False,
        "lint_reasons": [],
        "projection_state": "ACTIVE",
        "trust_tier": "CANDIDATE",
    }
    assert ksec["resolution"]["precedence_deterministic"] is True
    assert ksec["resolution"]["lower_tier_removes_mandatory"] is False
    assert ksec["advisory_packs"][0]["pack_name"] == "egm-review"
    assert ksec["advisory_packs"][0]["qualification_status"] == "UNQUALIFIED"
    assert ksec["advisory_packs"][0]["manifest_valid"] is True
    assert ksec["advisory_packs"][0]["verified_files"] == 7
    assert ksec["advisory_packs"][0]["total_files"] == 7
    assert ksec["advisory_packs"][0]["provenance_record_present"] is True
    assert ksec["advisory_packs"][0]["licence_record_present"] is True
    assert ksec["advisory_packs"][0]["license_id"] == "Apache-2.0"
    assert ksec["advisory_packs"][0]["trust_level"] == "L1 advisory"

    # Honest production mode (tracked unsigned pack + empty TRUSTED-PUBLISHERS.json + no StepPacks + no qual)
    prod_out, prod_recs, prod_ksec = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=_REPO_ROOT / "packs" / "python-backend",
        authority=None,
    )
    assert prod_ksec["packs"][0]["signature_valid"] is False
    assert prod_ksec["packs"][0]["signature_verdict"] == "signature_missing"
    assert prod_ksec["packs"][0]["projection_state"] == "QUARANTINED"
    for mid in BLOCK7_MUST_IDS:
        assert prod_out[mid].state.value == "MISSING"
    assert len(prod_recs) == 12


def test_7e_producers_negatives_omission_type_enum_and_exact_reasons(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    _, signed_dir, tp = _signed_python_pack(tmp_path)
    lp = load_pack_manifest(signed_dir)
    sig = verify_pack_signature(lp, trusted_publishers_path=tp)
    prov = verify_pack_provenance_and_license(lp)
    lint_out = lint_knowledge_pack(lp, signature_outcome=sig, known_check_ids=KNOWN_CHECK_IDS, kernel_version=get_kernel_baseline_version())
    res = resolve_knowledge_packs(policy_checks=("check_a",), selected_pack_checks=("check_b",))
    pb = verify_playbook_content(lp, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    stack = verify_stack_pack_adapters(lp, qualified_adapter_ids=frozenset())

    o7, r7 = produce_pd_ch6_007_package_metadata(lp, sig, prov, authority=auth)
    assert o7.state.value == "SATISFIED" and r7["source_ref"] == f"pack:{lp.pack_id}@{lp.version}"
    assert r7["inputs"]["package_metadata"]["closed_schema"] is True
    assert r7["inputs"]["package_metadata"]["content_digest"] == lp.computed_content_digest
    assert r7["inputs"]["package_metadata"]["provenance"] == lp.manifest["provenance_refs"]
    assert r7["inputs"]["package_metadata"]["license_reference"] == lp.manifest["license_id"]
    assert r7["inputs"]["package_metadata"]["declared_capability_set"] == lp.manifest["capabilities"]
    assert r7["inputs"]["package_metadata"]["signature_binding"] == "rehearsal-pub-1"

    unsigned_lp = load_pack_manifest(_REPO_ROOT / "packs" / "python-backend")
    o7_u, r7_u = produce_pd_ch6_007_package_metadata(
        unsigned_lp, verify_pack_signature(unsigned_lp), verify_pack_provenance_and_license(unsigned_lp), authority=auth,
    )
    assert o7_u.state.value == "MISSING" and r7_u["reasons"] == ["signature_missing"]
    assert r7_u["inputs"]["package_metadata"]["signature_binding"] is None

    o8, r8 = produce_pd_ch6_008_precedence_and_conflicts(res, authority=auth)
    assert o8.state.value == "SATISFIED" and r8["source_ref"] == f"resolution:{res.resolution_digest}"
    o9, r9 = produce_pd_ch6_009_lifecycle_projection(authority=auth)
    assert o9.state.value == "SATISFIED" and r9["source_ref"] == "ast:sclass.knowledge.projection"
    o10, r10 = produce_pd_ch6_010_quarantine_conditions(lint_out, authority=auth)
    assert o10.state.value == "SATISFIED" and r10["source_ref"] == "sclass.knowledge.lint"
    assert r10["inputs"]["unknown_checks"] is False and r10["inputs"]["weakened_floors"] is False
    o11, r11 = produce_pd_ch6_011_license_provenance_verification(prov, authority=auth)
    assert o11.state.value == "SATISFIED" and r11["source_ref"] == "sclass.knowledge.provenance"

    # PD-CH6-012 (FO5 G6: verdict required, expected_content_digests removed)
    from sclass.knowledge.verify import verify_and_resolve_pack
    v_ok_12 = verify_and_resolve_pack(signed_dir, workspace_root=_REPO_ROOT, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    o12_empty, r12_empty = produce_pd_ch6_012_steppack_digest_pinning((), verdict=v_ok_12, authority=auth)
    assert o12_empty.state.value == "SATISFIED"
    assert r12_empty["source_ref"] == "steppacks:0"
    assert {k: v for k, v in r12_empty["inputs"].items() if k != "_sources"} == {
        "in_flight": False, "content_digest_pinned": None, "compiler_digest_pinned": None,
    }
    assert r12_empty["reasons"] == []

    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-neg")
    sprov = resolve_state_binding_provenance(state, governing_budget_lineage_id=lineage.lineage_id)
    sp = build_phase_step_pack(phase="P0", task_ref="T1", provenance=sprov, pinned_skill_digests=["sha256:" + "a" * 64])
    o12_bad, r12_bad = produce_pd_ch6_012_steppack_digest_pinning([sp], verdict=v_ok_12, authority=auth)
    assert o12_bad.state.value == "MISSING"
    assert r12_bad["source_ref"] == "steppacks:1"
    assert r12_bad["reasons"] == ["steppack_missing_expected_content_digest_pin"]

    sp_bad_comp = replace(sp, compiler_digest="not-a-digest")
    o12_bc, r12_bc = produce_pd_ch6_012_steppack_digest_pinning([sp_bad_comp], verdict=v_ok_12, authority=auth)
    assert o12_bc.state.value == "MISSING"
    assert "steppack_missing_canonical_compiler_digest" in r12_bc["reasons"]

    # PD-CH6-013
    o13, r13 = produce_pd_ch6_013_stack_pack_adapters(stack, authority=auth)
    assert o13.state.value == "SATISFIED" and r13["source_ref"] == "sclass.knowledge.playbook:stack_pack"
    assert r13["inputs"]["stack_pack"]["explicitly_blocks_applicable_checks"] is True
    assert "property" in r13["inputs"]["stack_pack"]["explicitly_blocked_checks"]
    assert r13["inputs"]["stack_pack"]["adapter_capability_families"]["property"] == {
        "qualified": False, "applicable_checks": ["property"],
    }

    # PD-CH6-014: honest UNVERIFIED envelope stays SATISFIED per CL FO4 L8 #1 Option A
    qrec = build_pack_qualification_record(pack_id=str(lp.pack_id), version=str(lp.version))
    o14, r14 = produce_pd_ch6_014_oss_qualification_record(qrec, authority=auth)
    assert o14.state.value == "SATISFIED" and r14["source_ref"] == "sclass.knowledge.qualification"
    assert r14["inputs"]["record"]["unsupported_verified_claims"] is False

    bad_q = json.loads(json.dumps(qrec))
    bad_q["fields"]["security_review"] = {"status": "VERIFIED", "evidence_ref": None}
    o14_bad, r14_bad = produce_pd_ch6_014_oss_qualification_record(bad_q, authority=auth)
    assert o14_bad.state.value == "MISSING"
    assert r14_bad["inputs"]["record"]["unsupported_verified_claims"] is True

    (tmp_path / "ev-ref-1").write_text("review evidence", encoding="utf-8")
    ev_q = json.loads(json.dumps(qrec))
    ev_q["fields"]["security_review"] = {"status": "VERIFIED", "evidence_ref": "  ev-ref-1  "}
    ev_q["fields"]["install_digest"] = {"status": "VERIFIED", "evidence_ref": "sha256:" + "1" * 64}
    ev_q["fields"]["record_digest"] = {"status": "VERIFIED", "evidence_ref": "sha256:" + "2" * 64}
    o14_ev, r14_ev = produce_pd_ch6_014_oss_qualification_record(
        ev_q,
        pack_dir=tmp_path,
        known_digests={"sha256:" + "1" * 64, "sha256:" + "2" * 64},
        authority=auth,
    )
    assert o14_ev.state.value == "SATISFIED"
    assert r14_ev["inputs"]["record"]["unsupported_verified_claims"] is False
    assert r14_ev["inputs"]["record"]["security_review"] == "  ev-ref-1  "

    o14_flat, r14_flat = produce_pd_ch6_014_oss_qualification_record({"reviewer_reference": "r"}, authority=auth)
    assert o14_flat.state.value == "MISSING"
    o14_nm, _ = produce_pd_ch6_014_oss_qualification_record("bad", authority=auth)  # type: ignore[arg-type]
    assert o14_nm.state.value == "MISSING"

    # PD-CH6-003
    o3_noq, r3_noq = produce_pd_ch6_003_pack_activation(
        pack_id="python-backend", version="1.0.0", kernel_version=get_kernel_baseline_version(),
        stack_id="python-backend", adapter_families=(), qualification_records=(), revocation_records=(),
        authority=auth,
    )
    assert o3_noq.state.value == "MISSING" and r3_noq["source_ref"] == "activation:python-backend@1.0.0"
    assert r3_noq["reasons"] == ["scope_specific_qualification_absent"]

    o3_rev, r3_rev = produce_pd_ch6_003_pack_activation(
        pack_id="python-backend", version="1.0.0", kernel_version=get_kernel_baseline_version(),
        stack_id="python-backend", adapter_families=(),
        qualification_records=[{**{f: f"ev-{f}" for f in __import__("sclass.knowledge.qualification", fromlist=["REQUIRED_16_FIELDS"]).REQUIRED_16_FIELDS}, "install_digest": "sha256:" + "1" * 64, "record_digest": "sha256:" + "2" * 64, "pack_id": "python-backend", "version": "1.0.0", "kernel_version": get_kernel_baseline_version(), "stack_id": "python-backend", "adapter_families": [], "status": "QUALIFIED"}],
        revocation_records=[{"pack_id": "python-backend", "version": "1.0.0", "effective": True}],
        authority=auth,
    )
    assert o3_rev.state.value == "MISSING" and r3_rev["reasons"] == ["effective_revocation_present"]

    o6, r6 = produce_pd_ch6_006_playbook_content(pb, authority=auth)
    assert o6.state.value == "SATISFIED" and r6["source_ref"] == "sclass.knowledge.playbook:content"
    assert r6["inputs"]["playbook_content"]["unqualified_adapter_claimed_usable"] is False
    norm_bad = normalize_process_source({"phases": ["x"], "items": []}, known_check_ids=KNOWN_CHECK_IDS)
    o15, r15 = produce_pd_ch7_015_external_skill_normalization(norm_bad, authority=auth)
    assert o15.state.value == "MISSING" and r15["source_ref"] == "sclass.knowledge.normalize"
    tt_bad = derive_external_tool_trust(tool="x", version="1", digest="sha256:" + "1" * 64, claim_class="AUTHORITATIVE", gate_admissible=True, qualified_identities=frozenset())
    o_t6, r_t6 = produce_pd_ch3_006_external_tool_candidate_trust(tt_bad, authority=auth)
    assert o_t6.state.value == "MISSING" and r_t6["source_ref"] == "sclass.knowledge.normalize:external_tool_trust"

    # Omission / wrong-type / invalid-enum matrix across registry.evaluate for all 12 MUSTs
    for mid in BLOCK7_MUST_IDS:
        assert evaluate(mid, {}, authority=auth).state.value == "MISSING"
        assert evaluate(mid, {"package_metadata": 123, "in_flight": "yes", "record": "bad", "playbook_content": [], "stack_pack": 99}, authority=auth).state.value == "MISSING"
        assert evaluate(mid, {"scope_specific_qualification": "INVALID_ENUM"}, authority=auth).state.value == "MISSING"


def test_7e_knowledge_gates_kill_remaining_survivors(tmp_path: pathlib.Path) -> None:
    from sclass.knowledge.manifest import LoadedPack
    from sclass.knowledge.provenance import ProvenanceLicenseOutcome
    from sclass.knowledge.trust import SignatureVerificationOutcome

    auth = test_only_registry_authority()
    _, signed_dir, tp_path = _signed_python_pack(tmp_path)
    lp = load_pack_manifest(signed_dir)
    sig = verify_pack_signature(lp, trusted_publishers_path=tp_path)
    prov = verify_pack_provenance_and_license(lp)

    # M0025 L89: content_digest_matches=False with non-empty computed_content_digest -> MISSING
    bad_lp = replace(lp, content_digest_matches=False)
    o7_bad, r7_bad = produce_pd_ch6_007_package_metadata(bad_lp, sig, prov, authority=auth)
    assert o7_bad.state.value == "MISSING"
    assert r7_bad["inputs"]["package_metadata"]["content_digest"] is None

    # M0035 L102: valid signature yields empty reasons list
    o7_ok, r7_ok = produce_pd_ch6_007_package_metadata(lp, sig, prov, authority=auth)
    assert o7_ok.state.value == "SATISFIED"
    assert r7_ok["reasons"] == []

    # M0062 L196: non-str entry in expected_content_digests must not raise & must fail closed
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-m62")
    sprov = resolve_state_binding_provenance(state, governing_budget_lineage_id=lineage.lineage_id)
    sp = build_phase_step_pack(phase="P0", task_ref="T1", provenance=sprov, pinned_skill_digests=["sha256:" + "a" * 64])
    # M0062 L196: non-canonical plain str digest MUST be rejected even if present in StepPack anchors
    sp_noncanon = replace(sp, anchors=(("selected_skill_pack_digests", ("not-a-digest",)),))
    from sclass.knowledge.verify import verify_and_resolve_pack
    v_ns = verify_and_resolve_pack(signed_dir, workspace_root=_REPO_ROOT, trusted_publishers_path=tp_path, known_check_ids=KNOWN_CHECK_IDS)
    o12_ns, r12_ns = produce_pd_ch6_012_steppack_digest_pinning([sp_noncanon], verdict=v_ns, active_sessions=[{"id": "s1"}], authority=auth)
    assert o12_ns.state.value == "MISSING"
    assert r12_ns["reasons"] == ["steppack_missing_expected_content_digest_pin"]

    # M0097 L261: non-mapping field value inside record["fields"] passes through directly
    qrec = build_pack_qualification_record(pack_id=str(lp.pack_id), version=str(lp.version))
    qrec_mixed = json.loads(json.dumps(qrec))
    qrec_mixed["fields"]["security_review"] = "UNVERIFIED"
    o14_m, r14_m = produce_pd_ch6_014_oss_qualification_record(qrec_mixed, authority=auth)
    assert o14_m.state.value == "SATISFIED"
    assert r14_m["inputs"]["record"]["security_review"] == "UNVERIFIED"

    # M0127/M0129 L327: exact adapter_families list forwarded into playbook_content
    pb = verify_playbook_content(lp, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    o6, r6 = produce_pd_ch6_006_playbook_content(pb, authority=auth)
    assert o6.state.value == "SATISFIED"
    assert r6["inputs"]["playbook_content"]["adapter_families"] == list(pb.playbook_content["adapter_families"])
    assert len(r6["inputs"]["playbook_content"]["adapter_families"]) > 0

    # M0142 L387: default activated=False yields QUALIFIED (not ACTIVE) when scope-qualified
    stack = verify_stack_pack_adapters(lp, qualified_adapter_ids=frozenset())
    from sclass.knowledge.qualification import REQUIRED_16_FIELDS
    qual_rec_py = {
        **{f: f"ev-{f}" for f in REQUIRED_16_FIELDS},
        "install_digest": "sha256:" + "1" * 64,
        "record_digest": "sha256:" + "2" * 64,
        "pack_id": str(lp.pack_id),
        "version": str(lp.version),
        "kernel_version": get_kernel_baseline_version(),
        "stack_id": "python-backend",
        "adapter_families": list(stack.declared_families),
        "status": "QUALIFIED",
    }
    _, _, ksec_def = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=signed_dir,
        trusted_publishers_path=tp_path,
        step_packs=[sp],
        qualification_records=[qual_rec_py],
        authority=auth,
    )
    assert ksec_def["packs"][0]["projection_state"] == "QUALIFIED"

    # M0144/M0181/M0184/M0185/M0187/M0196: exact ksec resolution and advisory_packs keys/values
    res_block = ksec_def["resolution"]
    assert set(res_block.keys()) == {
        "resolution_digest",
        "precedence_deterministic",
        "lower_tier_removes_mandatory",
        "effective_checks",
        "rejected_conflicts",
    }
    assert res_block["resolution_digest"].startswith("sha256:")
    assert len(res_block["effective_checks"]) > 0
    assert set(lp.manifest["check_refs"]).issubset(set(res_block["effective_checks"]))
    assert res_block["rejected_conflicts"] == []

    adv_block = ksec_def["advisory_packs"][0]
    assert adv_block["manifest_digest"] == "sha256:78494c0c5d7a2071b2de7c1d124eb4322e6f8d1d22d5d6dfc606c77cdbff6c91"
    assert adv_block["reasons"] == []

    # M0145/M0146/M0147 L409: pack with declared floors weakening policy_floors is rejected
    floor_dir = tmp_path / "floor_pack"
    shutil.copytree(signed_dir, floor_dir)
    fm = json.loads((floor_dir / "pack.json").read_text(encoding="utf-8"))
    fm["declared_floors"] = {"min_independence": 1}
    fm.pop("signature", None)
    (floor_dir / "pack.json").write_text(json.dumps(fm, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _, _, ksec_fl = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=floor_dir,
        trusted_publishers_path=tp_path,
        policy_floors={"min_independence": 3},
        authority=auth,
    )
    assert ksec_fl["packs"][0]["quarantined"] is True
    assert any("min_independence" in r for r in ksec_fl["packs"][0]["lint_reasons"])

    # Tightened declared_floors changes resolution_digest (kills M0145/M0146/M0147)
    tight_dir = tmp_path / "tight_pack"
    shutil.copytree(signed_dir, tight_dir)
    tm = json.loads((tight_dir / "pack.json").read_text(encoding="utf-8"))
    tm["declared_floors"] = {"min_independence": 5}
    tm.pop("signature", None)
    (tight_dir / "pack.json").write_text(json.dumps(tm, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _, _, ksec_base_fl = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=signed_dir,
        trusted_publishers_path=tp_path,
        policy_floors={"min_independence": 3},
        authority=auth,
    )
    _, _, ksec_tight_fl = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=tight_dir,
        trusted_publishers_path=tp_path,
        policy_floors={"min_independence": 3},
        authority=auth,
    )
    assert ksec_tight_fl["resolution"]["resolution_digest"] != ksec_base_fl["resolution"]["resolution_digest"]

    # M0150/M0151/M0153 L430/431: supported_stack_ids selects exact stack_id vs empty fallback "python-backend"
    custom_dir = tmp_path / "custom_stack_pack"
    shutil.copytree(signed_dir, custom_dir)
    cm = json.loads((custom_dir / "pack.json").read_text(encoding="utf-8"))
    cm["supported_stack_ids"] = ["custom-stack"]
    cm.pop("signature", None)
    (custom_dir / "pack.json").write_text(json.dumps(cm, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Qualification for python-backend must NOT satisfy custom-stack
    o_c, _, _ = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=custom_dir,
        trusted_publishers_path=tp_path,
        qualification_records=[qual_rec_py],
        authority=auth,
    )
    assert o_c["PD-CH6-003"].state.value == "MISSING"

    # FO5 G9: empty supported_stack_ids has no stack_id fallback and returns MISSING
    empty_dir = tmp_path / "empty_stack_pack"
    shutil.copytree(signed_dir, empty_dir)
    em = json.loads((empty_dir / "pack.json").read_text(encoding="utf-8"))
    em["supported_stack_ids"] = []
    em.pop("signature", None)
    (empty_dir / "pack.json").write_text(json.dumps(em, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    o_e, _ = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=empty_dir,
        trusted_publishers_path=tp_path,
        qualification_records=[qual_rec_py],
        authority=auth,
    )[:2]
    assert o_e["PD-CH6-003"].state.value == "MISSING"

    # M0145 L409: non-mapping declared_floors must be ignored cleanly (no AttributeError)
    bad_fl_dir = tmp_path / "bad_fl_pack"
    shutil.copytree(signed_dir, bad_fl_dir)
    bfm = json.loads((bad_fl_dir / "pack.json").read_text(encoding="utf-8"))
    bfm["declared_floors"] = ["not-a-mapping"]
    bfm.pop("signature", None)
    (bad_fl_dir / "pack.json").write_text(json.dumps(bfm, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _, _, ksec_bfl = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=bad_fl_dir,
        trusted_publishers_path=tp_path,
        policy_floors={"min_independence": 3},
        authority=auth,
    )
    assert ksec_bfl["resolution"]["resolution_digest"] == ksec_base_fl["resolution"]["resolution_digest"]
