"""Block 7 Fix Order 5 (G1-G10) real-path tests (zero kernel mocks, L1/L2/L3/L35)."""
from __future__ import annotations

import inspect
import json
import pathlib
import shutil
import sys
from dataclasses import replace

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_REPO_ROOT, _REPO_ROOT / "src", _REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.config.canonical import sha256_prefixed
from sclass.guidance.provenance import resolve_state_binding_provenance
from sclass.guidance.steppack import DEFAULT_COMPILER_VERSION, compute_compiler_digest
from sclass.knowledge.decisions import append_decision_record, default_decision_log_path
from sclass.knowledge.digest import (
    compute_manifest_signing_bytes,
    compute_pack_content_digest,
    compute_pack_evidence_digest,
    compute_pack_transformation_digest,
)
from sclass.knowledge.lint import get_kernel_baseline_version, lint_knowledge_pack
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.normalize import derive_external_tool_trust, normalize_process_source
from sclass.knowledge.pinning import pinnable_digests
from sclass.knowledge.playbook import (
    StackPackCheckResult,
    load_checks_document,
    verify_playbook_content,
)
from sclass.knowledge.qualification import (
    REQUIRED_16_FIELDS,
    build_pack_qualification_record,
    resolve_qualification_evidence_ref,
)
from sclass.knowledge.resolve import resolve_knowledge_packs
from sclass.knowledge.trust import verify_pack_signature
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle.knowledge_gates import (
    KNOWN_CHECK_IDS,
    evaluate_all_knowledge_gates,
    produce_pd_ch6_006_playbook_content,
    produce_pd_ch6_010_quarantine_conditions,
    produce_pd_ch6_012_steppack_digest_pinning,
    produce_pd_ch6_013_stack_pack_adapters,
    produce_pd_ch6_014_oss_qualification_record,
)
from sclass.lifecycle.run import run_t0_product_flow
from sclass.lifecycle.steppacks_b6 import build_phase_step_pack
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.block7.test_7e_knowledge_gates_unit import _make_canonical_state
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority


def _signed_copy(
    tmp_path: pathlib.Path,
    name: str,
    *,
    manifest_override: dict | None = None,
    checks_mutator=None,
) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    """Create a temp workspace with a signed rehearsal copy of python-backend + egm-review."""
    ws = tmp_path / name
    (ws / "packs").mkdir(parents=True)
    pd = ws / "packs" / "python-backend"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd)
    shutil.copytree(_REPO_ROOT / "packs" / "egm-review", ws / "packs" / "egm-review")
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    if checks_mutator is not None:
        cp = pd / "content" / "checks.json"
        doc = json.loads(cp.read_text(encoding="utf-8"))
        checks_mutator(doc)
        raw = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
        cp.write_bytes(raw)
        sp = pd / "provenance" / "source.json"
        sdoc = json.loads(sp.read_text(encoding="utf-8"))
        sdoc["file_sha256"]["content/checks.json"] = sha256_prefixed(raw)
        sdoc["transformation_digest"] = compute_pack_transformation_digest(pd)
        sp.write_text(json.dumps(sdoc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    priv, tp = generate_rehearsal_publisher(tmp_path / f"keys_{name}")
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    if manifest_override:
        m.update(manifest_override)
    m["content_digest"] = compute_pack_content_digest(pd)
    m["evidence_digest"] = compute_pack_evidence_digest(pd)
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return ws, pd, tp


def test_fo5_g1_normalize_synonyms_closed_schema_and_phases() -> None:
    sample_check = sorted(KNOWN_CHECK_IDS)[0]
    base_item = {"id": "a", "phase": "P1", "sclass_check_ref": sample_check, "blocking": True}

    ok_res = normalize_process_source({"items": [base_item]}, known_check_ids=KNOWN_CHECK_IDS)
    assert ok_res.normalized_into_sclass_owned_checks is True
    assert ok_res.creates_alternate_lifecycle_or_loop is False

    for key in (
        "phaseOrder", "phase-order", "phase_order", "stateMachine", "agentLoop",
        "transitions", "stages", "workflow", "retry_policy", "retryPolicy",
        "lifecycle", "next", "on_fail", "onFail", "max_iterations", "retries",
        "orchestration", "pipeline",
    ):
        r = normalize_process_source({"items": [base_item], key: ["x"]}, known_check_ids=KNOWN_CHECK_IDS)
        assert r.creates_alternate_lifecycle_or_loop is True, key
        assert r.normalized_into_sclass_owned_checks is False, key

    r_phase = normalize_process_source(
        {"items": [{**base_item, "phase": "MY-CUSTOM-PHASE-7"}]}, known_check_ids=KNOWN_CHECK_IDS
    )
    assert r_phase.normalized_into_sclass_owned_checks is False
    assert r_phase.dropped_items[0]["reason"] == "invalid_phase:MY-CUSTOM-PHASE-7"

    r_chain = normalize_process_source(
        {"items": [{**base_item, "next": "b", "on_fail": "a", "max_iterations": 9}]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    assert r_chain.creates_alternate_lifecycle_or_loop is True
    assert r_chain.normalized_into_sclass_owned_checks is False
    assert r_chain.dropped_items[0]["reason"].startswith("unknown_item_keys:")

    r_unk = normalize_process_source(
        {"items": [{**base_item, "extra_field": 1}]}, known_check_ids=KNOWN_CHECK_IDS
    )
    assert r_unk.normalized_into_sclass_owned_checks is False
    assert r_unk.dropped_items[0]["reason"] == "unknown_item_keys:extra_field"


def test_fo5_g2_playbook_gate_agrees_with_verify_and_derives_usable(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()

    # Unqualified family referenced by a non-blocked check WITHOUT claimed_usable=True
    def _drop_block(doc: dict) -> None:
        doc["blocked_checks"] = [b for b in doc["blocked_checks"] if b.get("required_adapter_family") != "lint"]

    ws, pd, tp = _signed_copy(tmp_path, "g2_unblk", checks_mutator=_drop_block)
    lp = load_pack_manifest(pd)
    pb_res = verify_playbook_content(lp, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset())
    assert pb_res.valid is False
    assert any(":lint" in x for x in pb_res.unqualified_claimed_usable)
    o6, _ = produce_pd_ch6_006_playbook_content(pb_res, authority=auth)
    assert o6.state.value == "MISSING"

    # Brand family & unknown check_ref both fail PD-CH6-006 at the gate
    ws2, pd2, tp2 = _signed_copy(
        tmp_path, "g2_brand",
        checks_mutator=lambda d: d["feature_checks"][0].__setitem__("required_adapter_family", "pytest"),
    )
    outs2, _, _ = evaluate_all_knowledge_gates(workspace_root=ws2, pack_dir=pd2, trusted_publishers_path=tp2, authority=auth)
    assert outs2["PD-CH6-006"].state.value == "MISSING"
    assert outs2["PD-CH6-010"].state.value == "MISSING"

    ws3, pd3, tp3 = _signed_copy(
        tmp_path, "g2_unk",
        checks_mutator=lambda d: d["feature_checks"][0].__setitem__("check_ref", "NOT-A-CHECK"),
    )
    outs3, _, _ = evaluate_all_knowledge_gates(workspace_root=ws3, pack_dir=pd3, trusted_publishers_path=tp3, authority=auth)
    assert outs3["PD-CH6-006"].state.value == "MISSING"
    assert outs3["PD-CH6-010"].state.value == "MISSING"


def test_fo5_g3_egm_claims_and_tamper_fail_closed(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    ws, pd, tp = _signed_copy(tmp_path, "g3_prov")
    p = ws / "packs" / "egm-review" / "PROVENANCE.json"
    j = json.loads(p.read_text(encoding="utf-8"))
    j["qualification_status"] = "QUALIFIED"
    j["gate_admissible"] = True
    j["trust_level"] = "L4 authoritative"
    p.write_text(json.dumps(j), encoding="utf-8")
    outs, _, _ = evaluate_all_knowledge_gates(workspace_root=ws, pack_dir=pd, trusted_publishers_path=tp, authority=auth)
    assert outs["PD-CH3-006"].state.value == "MISSING"

    ws_t, pd_t, tp_t = _signed_copy(tmp_path, "g3_tamper")
    (ws_t / "packs" / "egm-review" / "upstream" / "agents" / "zoom_out.md").write_text("tampered", encoding="utf-8")
    outs_t, _, _ = evaluate_all_knowledge_gates(workspace_root=ws_t, pack_dir=pd_t, trusted_publishers_path=tp_t, authority=auth)
    assert outs_t["PD-CH3-006"].state.value == "MISSING"

    tt_inv = derive_external_tool_trust(
        tool="egm-review", version="abc", digest="sha256:" + "1" * 64,
        claim_class="L1_ADVISORY", gate_admissible=False,
        qualified_identities=frozenset(), manifest_valid=False,
    )
    assert tt_inv.trusted_for_authority is False
    assert tt_inv.tool_identity_ref == ""
    assert "advisory_manifest_invalid" in tt_inv.reasons


def test_fo5_g4_signed_pack_revoked_quarantined_and_revocation_ref(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    for name, override, exp_status, exp_proj in (
        ("g4_rev", {"trust_tier": "REVOKED"}, "REVOKED", "REVOKED"),
        ("g4_quar", {"trust_tier": "QUARANTINED"}, "QUARANTINED", "QUARANTINED"),
        ("g4_ref", {"revocation_ref": "rev-notice-2027-01"}, "REVOKED", "REVOKED"),
    ):
        ws, pd, tp = _signed_copy(tmp_path, name, manifest_override=override)
        lp = load_pack_manifest(pd)
        sig = verify_pack_signature(lp, trusted_publishers_path=tp)
        lint = lint_knowledge_pack(lp, signature_outcome=sig, known_check_ids=KNOWN_CHECK_IDS)
        assert lint.quarantined is True, name
        verdict = verify_and_resolve_pack(
            pd, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS
        )
        assert verdict.resolution_status == exp_status, (name, verdict.resolution_status)
        assert verdict.trusted is False
        assert pinnable_digests(verdict) == ()
        outs, _, ksec = evaluate_all_knowledge_gates(
            workspace_root=ws, pack_dir=pd, trusted_publishers_path=tp, authority=auth
        )
        assert outs["PD-CH6-007"].state.value == "MISSING", name
        assert outs["PD-CH6-003"].state.value == "MISSING", name
        assert outs["PD-CH6-010"].state.value == "MISSING", name
        assert ksec["packs"][0]["projection_state"] == exp_proj, name


def test_fo5_g5_run_uses_verified_qualified_adapters_and_013_requires_valid(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    # Invalid stack_result with declared families must yield MISSING PD-CH6-013
    bad_stack = StackPackCheckResult(
        declared_families=("property",),
        qualified_families=(),
        blocked_families=("property",),
        unblocked_unqualified_families=(),
        explicitly_blocks_applicable_checks=True,
        stack_pack={},
        valid=False,
        reasons=("checks_json_invalid",),
    )
    o13, r13 = produce_pd_ch6_013_stack_pack_adapters(bad_stack, authority=auth)
    assert o13.state.value == "MISSING"
    assert "stack_pack_invalid" in r13["reasons"]

    # Tampered/unverified qualified_adapters.json ignored by run_t0_product_flow (uses load_qualified_adapters)
    ws = tmp_path / "g5_ws"
    (ws / "packs").mkdir(parents=True)
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    qa_dir = ws / "product" / "qualification"
    qa_dir.mkdir(parents=True)
    (qa_dir / "qualified_adapters.json").write_text(
        json.dumps({"schema_version": "1.0", "registry_digest": "sha256:" + "1" * 64, "adapters": {"pytest": {"status": "QUALIFIED"}}}),
        encoding="utf-8",
    )
    bp = _write_rehearsal_bundle(tmp_path / "g5_auth", authority_mode="REHEARSAL")
    t0_auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = ws / ".sclass" / "bundle.json"
    run_t0_product_flow(
        workspace_root=ws, db_path=tmp_path / "g5.sqlite",
        evidence_dir=ws / ".sclass" / "ev", bundle_path=bpath,
        workspace_id="ws-fo5-g5", authority=t0_auth,
    )
    bdoc = json.loads(bpath.read_text(encoding="utf-8"))
    g13 = next(g for g in bdoc["gates"] if g["must_id"] == "PD-CH6-013")
    assert g13["inputs"]["stack_pack"]["adapter_capability_families"]["test-runner"]["qualified"] is False


def test_fo5_g6_pd_ch6_012_requires_verdict_and_recomputed_compiler(tmp_path: pathlib.Path) -> None:
    sig = inspect.signature(produce_pd_ch6_012_steppack_digest_pinning)
    assert "expected_content_digests" not in sig.parameters
    assert "verdict" in sig.parameters

    auth = test_only_registry_authority()
    ws, pd, tp = _signed_copy(tmp_path, "g6_ok")
    verdict = verify_and_resolve_pack(
        pd, workspace_root=ws, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS
    )
    assert verdict.resolution_status == "RESOLVED"
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-fo5-g6")
    sprov = resolve_state_binding_provenance(state, governing_budget_lineage_id=lineage.lineage_id)
    sp = build_phase_step_pack(
        phase="P0", task_ref="T1", provenance=sprov,
        pinned_skill_digests=[str(verdict.pack.computed_content_digest)],
    )
    assert sp.compiler_digest == compute_compiler_digest(DEFAULT_COMPILER_VERSION)

    # Happy: real verdict + SATISFIED StepPack + matching compiler digest + active session
    o_ok, _ = produce_pd_ch6_012_steppack_digest_pinning([sp], verdict=verdict, active_sessions=[{"id": "s1"}], authority=auth)
    assert o_ok.state.value == "SATISFIED"
    # Empty active_sessions => in_flight=False
    o_nf, r_nf = produce_pd_ch6_012_steppack_digest_pinning([sp], verdict=verdict, active_sessions=[], authority=auth)
    assert r_nf["inputs"]["in_flight"] is False and o_nf.state.value == "SATISFIED"
    # Non-SATISFIED StepPack => MISSING
    o_ns, r_ns = produce_pd_ch6_012_steppack_digest_pinning([replace(sp, gate_output="MISSING")], verdict=verdict, active_sessions=[{"id": "s1"}], authority=auth)
    assert o_ns.state.value == "MISSING" and "steppack_not_satisfied" in r_ns["reasons"]
    # Wrong compiler_digest (canonical sha256, but not compute_compiler_digest) => MISSING
    o_wc, r_wc = produce_pd_ch6_012_steppack_digest_pinning([replace(sp, compiler_digest="sha256:" + "9" * 64)], verdict=verdict, active_sessions=[{"id": "s1"}], authority=auth)
    assert o_wc.state.value == "MISSING" and "steppack_missing_canonical_compiler_digest" in r_wc["reasons"]


def test_fo5_g7_absent_policy_floor_and_unknown_capability(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    ws, pd, tp = _signed_copy(tmp_path, "g7_floor")
    lp = load_pack_manifest(pd)
    sig = verify_pack_signature(lp, trusted_publishers_path=tp)
    lint_abs = lint_knowledge_pack(lp, signature_outcome=sig, known_check_ids=KNOWN_CHECK_IDS, active_policy_floors={"min_ind": 2})
    assert lint_abs.quarantined is True
    assert "min_ind:absent<2" in lint_abs.weakened_floors
    o10, _ = produce_pd_ch6_010_quarantine_conditions(lint_abs, authority=auth)
    assert o10.state.value == "MISSING"

    ws_c, pd_c, tp_c = _signed_copy(tmp_path, "g7_cap", manifest_override={"capabilities": ["unapproved-cap"]})
    lp_c = load_pack_manifest(pd_c)
    sig_c = verify_pack_signature(lp_c, trusted_publishers_path=tp_c)
    lint_c = lint_knowledge_pack(lp_c, signature_outcome=sig_c, known_check_ids=KNOWN_CHECK_IDS)
    assert lint_c.quarantined is True
    assert "unknown_capabilities:unapproved-cap" in lint_c.reasons


def test_fo5_g8_workspace_policy_file_and_independent_resolver(tmp_path: pathlib.Path) -> None:
    # No policy file in workspace -> PD-CH6-008 reports MISSING (policy_file_missing)
    res_miss = resolve_knowledge_packs(policy_checks=[], policy_source_missing=True)
    assert res_miss.precedence_deterministic is False
    assert "policy_file_missing" in res_miss.rejected_conflicts

    # Independent algorithm agrees on clean multi-tier input
    res_ok = resolve_knowledge_packs(
        policy_checks=["P-1"], policy_floors={"min_ind": 2},
        selected_pack_checks=["K-1"], selected_pack_floors={"min_ind": 3},
        org_overlay={"add_checks": ["O-1"], "remove_checks": ["P-1", "D-1"], "floors": {"min_ind": 1}},
        project_overlay={"add_checks": ["PR-1"], "remove_checks": ["K-1", "D-2"]},
        defaults_checks=["D-1", "D-2"],
        known_check_ids=frozenset({"P-1", "K-1", "O-1", "PR-1", "D-1", "D-2"}),
    )
    assert res_ok.precedence_deterministic is True
    assert res_ok.lower_tier_removes_mandatory is True
    assert "P-1" in res_ok.effective_checks and "K-1" in res_ok.effective_checks
    assert "D-1" not in res_ok.effective_checks and "D-2" not in res_ok.effective_checks
    assert res_ok.effective_floors["min_ind"] == 3

    # run_t0_product_flow reads .sclass/knowledge/policy.json
    ws = tmp_path / "g8_ws"
    (ws / "packs").mkdir(parents=True)
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    bp = _write_rehearsal_bundle(tmp_path / "g8_auth", authority_mode="REHEARSAL")
    t0_auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    b_none = ws / ".sclass" / "bundle_none.json"
    run_t0_product_flow(
        workspace_root=ws, db_path=tmp_path / "g8a.sqlite",
        evidence_dir=ws / ".sclass" / "ev_a", bundle_path=b_none,
        workspace_id="ws-fo5-g8a", authority=t0_auth,
    )
    k_none = json.loads(b_none.read_text(encoding="utf-8"))["knowledge"]
    assert "policy_file_missing" in k_none["resolution"]["rejected_conflicts"]
    assert k_none["resolution"]["precedence_deterministic"] is False

    pol_dir = ws / ".sclass" / "knowledge"
    pol_dir.mkdir(parents=True, exist_ok=True)
    (pol_dir / "policy.json").write_text(
        json.dumps({"mandatory_checks": ["POL-M1"], "floors": {"min_ind": 2}}), encoding="utf-8"
    )
    b_pol = ws / ".sclass" / "bundle_pol.json"
    run_t0_product_flow(
        workspace_root=ws, db_path=tmp_path / "g8b.sqlite",
        evidence_dir=ws / ".sclass" / "ev_b", bundle_path=b_pol,
        workspace_id="ws-fo5-g8b", authority=t0_auth,
    )
    k_pol = json.loads(b_pol.read_text(encoding="utf-8"))["knowledge"]
    assert "POL-M1" in k_pol["resolution"]["effective_checks"]
    assert k_pol["resolution"]["precedence_deterministic"] is True


def test_fo5_g9_verify_kernel_stack_binding_and_no_activated_kwarg(tmp_path: pathlib.Path) -> None:
    assert "activated" not in inspect.signature(evaluate_all_knowledge_gates).parameters
    ws, pd, tp = _signed_copy(tmp_path, "g9_act")
    lp = load_pack_manifest(pd)
    log_p = default_decision_log_path(ws)
    append_decision_record(
        log_p, action="ACTIVATE", pack_id=str(lp.pack_id), version=str(lp.version),
        manifest_bytes_digest=str(lp.manifest_bytes_digest),
        content_digest=str(lp.computed_content_digest),
        evidence_digest=str(lp.computed_evidence_digest),
        kernel_version="9.9.9", stack_id="other-stack",
        authority_bundle_digest="sha256:" + "5" * 64,
    )
    v = verify_and_resolve_pack(
        pd, workspace_root=ws, trusted_publishers_path=tp,
        known_check_ids=KNOWN_CHECK_IDS, kernel_version=get_kernel_baseline_version(),
    )
    assert v.activated is False

    # Missing supported_stack_ids -> no "python-backend" fallback -> PD-CH6-003 MISSING
    ws2, pd2, tp2 = _signed_copy(tmp_path, "g9_nostack", manifest_override={"supported_stack_ids": []})
    lp2 = load_pack_manifest(pd2)
    qual_rec = {
        **{f: f"ev-{f}" for f in REQUIRED_16_FIELDS},
        "install_digest": "sha256:" + "1" * 64,
        "record_digest": "sha256:" + "2" * 64,
        "pack_id": str(lp2.pack_id),
        "version": str(lp2.version),
        "kernel_version": get_kernel_baseline_version(),
        "stack_id": "python-backend",
        "adapter_families": [],
        "status": "QUALIFIED",
    }
    outs2, _, _ = evaluate_all_knowledge_gates(
        workspace_root=ws2, pack_dir=pd2, trusted_publishers_path=tp2,
        qualification_records=[qual_rec], authority=test_only_registry_authority(),
    )
    assert outs2["PD-CH6-003"].state.value == "MISSING"


def test_fo5_g10_pd_ch6_014_verified_refs_must_resolve(tmp_path: pathlib.Path) -> None:
    auth = test_only_registry_authority()
    ws, pd, _ = _signed_copy(tmp_path, "g10_refs")
    lp = load_pack_manifest(pd)
    known = {str(lp.computed_content_digest), str(lp.manifest_bytes_digest)}

    assert resolve_qualification_evidence_ref("provenance/license.json", pack_dir=pd, known_digests=known) is True
    assert resolve_qualification_evidence_ref(str(lp.computed_content_digest), pack_dir=pd, known_digests=known) is True
    assert resolve_qualification_evidence_ref("looks-good", pack_dir=pd, known_digests=known) is False
    assert resolve_qualification_evidence_ref("../escape.json", pack_dir=pd, known_digests=known) is False
    assert resolve_qualification_evidence_ref("sha256:" + "f" * 64, pack_dir=pd, known_digests=known) is False

    # Honest UNVERIFIED stays SATISFIED (L8 #1 Option A)
    unv = build_pack_qualification_record(pack_id="python-backend", version="1.0.0")
    o_unv, _ = produce_pd_ch6_014_oss_qualification_record(unv, pack_dir=pd, known_digests=known, authority=auth)
    assert o_unv.state.value == "SATISFIED"

    # VERIFIED with junk ref -> MISSING
    junk = build_pack_qualification_record(
        pack_id="python-backend", version="1.0.0",
        evidence_refs={"security_review": "looks-good"},
        verified_fields={"security_review": "VERIFIED"},
    )
    o_junk, r_junk = produce_pd_ch6_014_oss_qualification_record(junk, pack_dir=pd, known_digests=known, authority=auth)
    assert o_junk.state.value == "MISSING"
    assert r_junk["inputs"]["record"]["unsupported_verified_claims"] is True

    # VERIFIED with real file ref -> SATISFIED
    real = build_pack_qualification_record(
        pack_id="python-backend", version="1.0.0",
        evidence_refs={"license_obligations": "provenance/license.json", "install_digest": str(lp.computed_content_digest)},
        verified_fields={"license_obligations": "VERIFIED", "install_digest": "VERIFIED"},
    )
    o_real, r_real = produce_pd_ch6_014_oss_qualification_record(real, pack_dir=pd, known_digests=known, authority=auth)
    assert o_real.state.value == "SATISFIED"
    assert r_real["inputs"]["record"]["unsupported_verified_claims"] is False
