"""FO4 survivor kill tests (zero mocks, public APIs, exact behavioural assertions)."""
from __future__ import annotations

import json
import pathlib
import shutil
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_REPO_ROOT, _REPO_ROOT / "src", _REPO_ROOT / "10-CONFORMANCE", _REPO_ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sclass.config.canonical import QUALIFIED_EVALUATOR_BOUNDARY, sha256_prefixed
from sclass.knowledge.decisions import append_decision_record, derive_pack_decision_state, load_decision_log
from sclass.knowledge.digest import compute_pack_content_digest, compute_pack_evidence_digest
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.normalize import inspect_advisory_egm_pack, normalize_process_source
from sclass.knowledge.playbook import load_checks_document, verify_playbook_content
from sclass.knowledge.qualification import REQUIRED_16_FIELDS, derive_activation_facts
from sclass.knowledge.resolve import resolve_knowledge_packs
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle import run as lifecycle_run
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS, produce_pd_ch7_015_external_skill_normalization
from sclass.lifecycle.t0_plan import load_t0_plan
from sclass.mcp import SClassMCPServer
from sclass.mcp.wire import WireErrorCode
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.product.oss_qualification_playbook import evaluate_pd_ch6_014_oss_qualification_record
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.block7.test_fo4_real_path import _build_wire_request_envelope
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack
from tests.helpers.qualification_helpers import test_only_registry_authority


def _d(ch: str) -> str:
    return "sha256:" + ch * 64


def test_fo4_kill_decisions_and_qualification(tmp_path: pathlib.Path) -> None:
    log = tmp_path / "decisions.jsonl"
    # M0110: non-MIGRATE action accepts non-sha256 evidence_digest (only MIGRATE rejects it)
    r_act = append_decision_record(
        log,
        action="ACTIVATE",
        pack_id="p",
        version="1.0.0",
        manifest_bytes_digest=_d("1"),
        content_digest=_d("2"),
        evidence_digest="not-a-sha256",
        kernel_version="6.0.1",
        stack_id="python-backend",
        authority_bundle_digest=_d("4"),
    )
    assert r_act["action"] == "ACTIVATE"
    # M0178/M0182: kernel_version and stack_id exact equality binding
    lstate = load_decision_log(log)
    act_ok, _, _, _ = derive_pack_decision_state(
        lstate,
        pack_id="p",
        version="1.0.0",
        manifest_bytes_digest=_d("1"),
        content_digest=_d("2"),
        evidence_digest="not-a-sha256",
        kernel_version="6.0.1",
        stack_id="python-backend",
    )
    assert act_ok is True
    act_bad_k, _, _, _ = derive_pack_decision_state(
        lstate,
        pack_id="p",
        version="1.0.0",
        manifest_bytes_digest=_d("1"),
        content_digest=_d("2"),
        evidence_digest="not-a-sha256",
        kernel_version="9.9.9",
        stack_id="python-backend",
    )
    assert act_bad_k is False
    act_bad_s, _, _, _ = derive_pack_decision_state(
        lstate,
        pack_id="p",
        version="1.0.0",
        manifest_bytes_digest=_d("1"),
        content_digest=_d("2"),
        evidence_digest="not-a-sha256",
        kernel_version="6.0.1",
        stack_id="other-stack",
    )
    assert act_bad_s is False

    # qualification.py M0025: non-QUALIFIED status never satisfies derive_activation_facts
    full_base = {
        **{f: f"ev-{f}" for f in REQUIRED_16_FIELDS},
        "install_digest": _d("1"),
        "record_digest": _d("2"),
        "pack_id": "p",
        "version": "1.0.0",
        "kernel_version": "6.0.1",
        "stack_id": "python-backend",
        "adapter_families": ["unit"],
        "status": "UNVERIFIED",
    }
    sq, _ = derive_activation_facts(
        pack_id="p",
        version="1.0.0",
        kernel_version="6.0.1",
        stack_id="python-backend",
        adapter_families=["unit"],
        qualification_records=[full_base],
        revocation_records=(),
    )
    assert sq is False


def test_fo4_kill_normalize_inspect_egm(tmp_path: pathlib.Path) -> None:
    def _mk(name: str) -> tuple[pathlib.Path, pathlib.Path]:
        ws = tmp_path / name
        d = ws / "packs" / "egm-review"
        shutil.copytree(_REPO_ROOT / "packs" / "egm-review", d)
        return ws, d

    # Baseline clean egm-review copy (exercises sha256: prefix and no-prefix handling)
    ws_ok, d_ok = _mk("ok")
    v_ok = inspect_advisory_egm_pack(ws_ok)
    assert v_ok.manifest_valid is True and v_ok.licence_record_present is True and v_ok.reasons == ()

    # Notice file mismatch -> exact reason + manifest_valid=False + licence_record_present=False (M0278-M0288)
    ws_not, d_not = _mk("bad_notice")
    p_not = json.loads((d_not / "PROVENANCE.json").read_text(encoding="utf-8"))
    not_rel = p_not["license"].get("notice_file", "NOTICE")
    (d_not / not_rel).write_bytes(b"TAMPERED NOTICE\n")
    v_not = inspect_advisory_egm_pack(ws_not)
    assert v_not.manifest_valid is False and v_not.licence_record_present is False
    assert "provenance_notice_sha256_mismatch" in v_not.reasons

    # Notice file with bare hex (no sha256: prefix) and license_sha256 with bare hex (M0264/M0265/M0281/M0282)
    ws_bare, d_bare = _mk("bare_hex")
    p_bare = json.loads((d_bare / "PROVENANCE.json").read_text(encoding="utf-8"))
    p_bare["license"]["license_sha256"] = p_bare["license"]["license_sha256"].removeprefix("sha256:")
    p_bare["license"]["notice_sha256"] = p_bare["license"]["notice_sha256"].removeprefix("sha256:")
    if isinstance(p_bare.get("per_file_sha256"), dict):
        p_bare["per_file_sha256"] = {
            k: v.removeprefix("sha256:") for k, v in p_bare["per_file_sha256"].items()
        }
    (d_bare / "PROVENANCE.json").write_text(json.dumps(p_bare), encoding="utf-8")
    v_bare = inspect_advisory_egm_pack(ws_bare)
    assert v_bare.manifest_valid is True and v_bare.licence_record_present is True

    # Explicit license_sha256 mismatch -> lic_present=False (M0272)
    ws_lic, d_lic = _mk("bad_lic")
    p_lic = json.loads((d_lic / "PROVENANCE.json").read_text(encoding="utf-8"))
    p_lic["license"]["license_sha256"] = _d("f")
    (d_lic / "PROVENANCE.json").write_text(json.dumps(p_lic), encoding="utf-8")
    v_lic = inspect_advisory_egm_pack(ws_lic)
    assert v_lic.manifest_valid is False and v_lic.licence_record_present is False
    assert "provenance_license_sha256_mismatch" in v_lic.reasons

    # Default notice_file fallback ("NOTICE") when omitted (M0275/M0277)
    ws_dn, d_def_not = _mk("def_notice")
    p_dn = json.loads((d_def_not / "PROVENANCE.json").read_text(encoding="utf-8"))
    p_dn["license"].pop("notice_file", None)
    p_dn["license"]["notice_sha256"] = _d("e")
    (d_def_not / "NOTICE").write_bytes(b"root notice\n")
    (d_def_not / "PROVENANCE.json").write_text(json.dumps(p_dn), encoding="utf-8")
    v_dn = inspect_advisory_egm_pack(ws_dn)
    assert v_dn.manifest_valid is False and "provenance_notice_sha256_mismatch" in v_dn.reasons

    # Missing notice file does not fail notice check (M0278)
    ws_nn, d_no_not = _mk("no_notice")
    p_nn = json.loads((d_no_not / "PROVENANCE.json").read_text(encoding="utf-8"))
    p_nn["license"]["notice_file"] = "does_not_exist_notice.txt"
    (d_no_not / "PROVENANCE.json").write_text(json.dumps(p_nn), encoding="utf-8")
    v_nn = inspect_advisory_egm_pack(ws_nn)
    assert "provenance_notice_sha256_mismatch" not in v_nn.reasons

    # per_file_sha256: split into 4 separate calls so each manifest_valid=False mutation is killed individually (M0289-M0312)
    first_rel = next(iter(json.loads((d_ok / "PROVENANCE.json").read_text(encoding="utf-8"))["per_file_sha256"]))
    for label, pf_override, exp_reason in (
        ("pf_type", {"bad_type.txt": 123}, "provenance_per_file_invalid_type"),
        ("pf_esc", {"../escape.txt": _d("1")}, "provenance_per_file_escape:../escape.txt"),
        ("pf_miss", {"missing_file.txt": _d("2")}, "provenance_per_file_missing:missing_file.txt"),
        ("pf_mis", {first_rel: _d("9")}, f"provenance_per_file_mismatch:{first_rel}"),
    ):
        ws_pf, d_pf = _mk(label)
        p_pf = json.loads((d_pf / "PROVENANCE.json").read_text(encoding="utf-8"))
        p_pf["per_file_sha256"] = pf_override
        (d_pf / "PROVENANCE.json").write_text(json.dumps(p_pf), encoding="utf-8")
        v_pf = inspect_advisory_egm_pack(ws_pf)
        assert v_pf.manifest_valid is False, label
        assert exp_reason in v_pf.reasons, (label, v_pf.reasons)


def test_fo4_kill_playbook_resolve_verify_and_kg(tmp_path: pathlib.Path) -> None:
    pk_dir = _REPO_ROOT / "packs" / "python-backend"
    pk = load_pack_manifest(pk_dir)
    doc = load_checks_document(pk_dir)

    # M0111/M0261: missing bugfix_checks exact reason
    d_nobf = json.loads(json.dumps(doc))
    d_nobf.pop("bugfix_checks", None)
    r_nobf = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_nobf)
    assert r_nobf.valid is False and "bugfix_checks_missing" in r_nobf.reasons

    # M0259: missing feature_checks exact reason
    d_nof = json.loads(json.dumps(doc))
    d_nof.pop("feature_checks", None)
    r_nof = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_nof)
    assert r_nof.valid is False and "feature_checks_missing" in r_nof.reasons

    # M0116-M0119/M0263: blocked_checks wrong type vs None
    d_bt = json.loads(json.dumps(doc))
    d_bt["blocked_checks"] = "not-a-list"
    r_bt = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_bt)
    assert r_bt.valid is False and "blocked_checks_invalid_type" in r_bt.reasons
    d_bn = json.loads(json.dumps(doc))
    d_bn["blocked_checks"] = None
    r_bn = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_bn)
    # FO5 G2: blocked_checks=None does not raise blocked_checks_invalid_type, and unqualified non-blocked families fail closed
    assert r_bn.valid is False and "blocked_checks_invalid_type" not in r_bn.reasons

    # M0120/M0121/M0138/M0139/M0141: non-bool claimed_usable on an item WITH an unqualified adapter family
    d_cu = json.loads(json.dumps(doc))
    f_idx = next(i for i, x in enumerate(d_cu["feature_checks"]) if x.get("required_adapter_family"))
    d_cu["feature_checks"][f_idx]["claimed_usable"] = "yes"
    d_cu["bugfix_checks"][0]["claimed_usable"] = 1
    r_cu = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_cu)
    assert r_cu.valid is False
    assert "invalid_claimed_usable_type" in r_cu.reasons
    assert r_cu.unqualified_claimed_usable == ()
    assert r_cu.playbook_content["claims_unqualified_usable"] is False

    # M0183/M0184/M0192-M0194/M0201-M0203/M0206/M0210/M0211/M0214: blocked_checks exact validations
    d_bobj = json.loads(json.dumps(doc))
    d_bobj["blocked_checks"] = [
        "bad",
        {"id": "b1", "check_ref": next(iter(KNOWN_CHECK_IDS)), "required_adapter_family": "test-runner", "reason": "r"},
        {"id": "b2", "check_ref": next(iter(KNOWN_CHECK_IDS)), "required_adapter_family": "test-runner", "policy": "p"},
        {"id": "b3", "check_ref": next(iter(KNOWN_CHECK_IDS)), "required_adapter_family": None, "policy": "p", "reason": "r"},
        {"id": "b4", "check_ref": next(iter(KNOWN_CHECK_IDS)), "required_adapter_family": "unknown_fam", "policy": "p", "reason": "r"},
    ]
    r_bobj = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_bobj)
    assert r_bobj.valid is False
    assert "blocked_item_not_object" in r_bobj.reasons
    assert "blocked_item_invalid_family" in r_bobj.reasons
    assert "" in r_bobj.brand_violations
    assert "unknown_fam" in r_bobj.brand_violations

    # M0221-M0223/M0227: 2 missing feature & bugfix phases so comma separator is verified
    d_mp = json.loads(json.dumps(doc))
    d_mp["feature_checks"] = [x for x in d_mp["feature_checks"] if x["phase"] not in ("P10", "P11")]
    d_mp["bugfix_checks"] = [x for x in d_mp["bugfix_checks"] if x["phase"] not in ("P9", "P10")]
    r_mp = verify_playbook_content(pk, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=d_mp)
    assert r_mp.valid is False
    assert "missing_feature_phases:P10,P11" in r_mp.reasons
    assert "missing_bugfix_phases:P9,P10" in r_mp.reasons

    # resolve.py M0032: invalid check_id in overlay exact conflict string
    res = resolve_knowledge_packs(
        policy_checks=["A"],
        org_overlay={"add_checks": [123]},
        known_check_ids=frozenset({"A"}),
    )
    assert "org_overlay:invalid_check_id:123" in res.rejected_conflicts

    # verify.py M0057/M0058: unsigned pack with clean provenance/lint + bad playbook -> QUARANTINED
    from sclass.knowledge.digest import compute_pack_transformation_digest
    bad_pb_dir = tmp_path / "unsigned_bad_pb"
    shutil.copytree(pk_dir, bad_pb_dir)
    chk = json.loads((bad_pb_dir / "content" / "checks.json").read_text(encoding="utf-8"))
    chk["bugfix_checks"] = []
    chk_bytes = json.dumps(chk, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    (bad_pb_dir / "content" / "checks.json").write_bytes(chk_bytes)
    src_p = json.loads((bad_pb_dir / "provenance" / "source.json").read_text(encoding="utf-8"))
    src_p["file_sha256"]["content/checks.json"] = sha256_prefixed(chk_bytes)
    src_p["transformation_digest"] = compute_pack_transformation_digest(bad_pb_dir)
    (bad_pb_dir / "provenance" / "source.json").write_text(json.dumps(src_p, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    m = json.loads((bad_pb_dir / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["content_digest"] = compute_pack_content_digest(bad_pb_dir)
    m["evidence_digest"] = compute_pack_evidence_digest(bad_pb_dir)
    (bad_pb_dir / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v_bp = verify_and_resolve_pack(bad_pb_dir, workspace_root=tmp_path, known_check_ids=KNOWN_CHECK_IDS)
    assert v_bp.resolution_status == "QUARANTINED", v_bp.reasons
    assert v_bp.reasons == ("signature_missing",)

    # knowledge_gates.py M0158/M0159/M0202
    from sclass.lifecycle.knowledge_gates import evaluate_all_knowledge_gates
    auth = test_only_registry_authority()
    norm = normalize_process_source(
        {"items": [{"id": "i1", "phase": "P0", "sclass_check_ref": next(iter(KNOWN_CHECK_IDS))}]},
        known_check_ids=KNOWN_CHECK_IDS,
    )
    _, r15 = produce_pd_ch7_015_external_skill_normalization(norm, authority=auth)
    assert r15["inputs"]["normalized_into_sclass_owned_checks"] is True
    assert r15["inputs"]["creates_alternate_lifecycle_or_loop"] is False
    outs_ext, _, _ = evaluate_all_knowledge_gates(
        workspace_root=_REPO_ROOT,
        pack_dir=pk_dir,
        known_check_ids=KNOWN_CHECK_IDS,
        external_source_doc={"items": [{"id": "i1", "phase": "P0", "sclass_check_ref": next(iter(KNOWN_CHECK_IDS))}]},
        authority=auth,
    )
    assert outs_ext["PD-CH7-015"].state.value == "SATISFIED"


def test_fo4_kill_oss_qualification_playbook_exact_detail() -> None:
    base = {
        **{f: f"ev-{f}" for f in REQUIRED_16_FIELDS},
        "qualification_status": "QUALIFIED",
        "install_digest": _d("1"),
        "record_digest": _d("2"),
    }
    # Valid QUALIFIED with qualification_status == "QUALIFIED" -> SATISFIED (M0134, M0137-M0141)
    assert evaluate_pd_ch6_014_oss_qualification_record(base, authority=QUALIFIED_EVALUATOR_BOUNDARY).state.value == "SATISFIED"
    # Valid QUALIFIED via top-level status == "QUALIFIED" (M0135)
    top_bad = {**base, "qualification_status": "UNVERIFIED", "status": "QUALIFIED", "record_digest": "bad"}
    out_tb = evaluate_pd_ch6_014_oss_qualification_record(top_bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out_tb.state.value == "MISSING"
    assert out_tb.must_id == "PD-CH6-014"
    assert out_tb.detail == "OSS qualification record field record_digest must be a non-zero lowercase sha256 digest"
    # install_digest bad exact detail (M0137/M0143/M0144/M0145)
    ins_bad = {**base, "install_digest": "bad"}
    out_ib = evaluate_pd_ch6_014_oss_qualification_record(ins_bad, authority=QUALIFIED_EVALUATOR_BOUNDARY)
    assert out_ib.state.value == "MISSING"
    assert out_ib.must_id == "PD-CH6-014"
    assert out_ib.detail == "OSS qualification record field install_digest must be a non-zero lowercase sha256 digest"


def test_fo4_kill_t0_plan_selected_packs_and_overlay_refs(tmp_path: pathlib.Path) -> None:
    base_plan = json.loads((_REPO_ROOT / "product" / "t0_plan.json").read_text(encoding="utf-8"))
    base_plan.pop("selected_packs", None)
    base_plan.pop("overlay_refs", None)
    def _load(extra: dict) -> dict:
        fp = tmp_path / "plan.json"
        fp.write_text(json.dumps({**base_plan, **extra}), encoding="utf-8")
        return load_t0_plan(fp)

    # Omitted -> []
    p_om = _load({})
    assert p_om["selected_packs"] == [] and p_om["overlay_refs"] == []
    # Explicit None -> []
    p_nn = _load({"selected_packs": None, "overlay_refs": None})
    assert p_nn["selected_packs"] == [] and p_nn["overlay_refs"] == []
    # Valid non-empty lists preserved
    p_ok = _load({"selected_packs": ["python-backend"], "overlay_refs": ["org.json", "proj.json"]})
    assert p_ok["selected_packs"] == ["python-backend"]
    assert p_ok["overlay_refs"] == ["org.json", "proj.json"]
    # Invalid types / empty elements rejected
    for bad in ("str", [123], ["   "]):
        with pytest.raises(ValueError, match="selected_packs"):
            _load({"selected_packs": bad})
        with pytest.raises(ValueError, match="overlay_refs"):
            _load({"overlay_refs": bad})


def test_fo4_kill_handlers_quarantined_and_stale_pin(tmp_path: pathlib.Path) -> None:
    from sclass.guidance.provenance import resolve_state_binding_provenance
    from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
    from sclass_runtime_v6_0_1 import SQLiteEventStore

    ws = tmp_path / "ws_h"
    ws.mkdir()
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "python-backend")
    db = tmp_path / "h.sqlite"
    bp = _write_rehearsal_bundle(tmp_path / "auth_h", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    lifecycle_run.run_t0_product_flow(
        workspace_root=ws,
        db_path=db,
        evidence_dir=ws / ".sclass" / "evidence",
        bundle_path=ws / ".sclass" / "t0_audit_bundle.json",
        workspace_id="ws-fo4-hk",
        authority=auth,
    )
    store = SQLiteEventStore(str(db))
    try:
        st = store._load_canonical_state("ws-fo4-hk")
    finally:
        store.close()
    prov = resolve_state_binding_provenance(st)
    assert prov.status == "SOURCED" and prov.binding is not None
    snap = prov.binding.workspace_snapshot_id

    dig_a, dig_b, dig_c = _d("1"), _d("2"), _d("3")
    holder = {"skill_digests": (dig_a,), "pack_digests": (dig_b,), "resolution_status": "QUARANTINED", "trusted": False, "revoked": False}
    srv = SClassMCPServer(workspace_root=ws, db_path=str(db), workspace_id="ws-fo4-hk")
    assert isinstance(srv.wire_router, MCPWireRouter)
    srv.wire_router.set_pack_resolver(lambda: dict(holder))

    def _call(mid: int, method: str, rid: str, sref: str, payload: dict) -> dict:
        out = srv.handle_jsonrpc({
            "jsonrpc": "2.0", "id": mid, "method": method,
            "params": _build_wire_request_envelope(
                method=method, request_id=rid, principal_ref="dev", task_ref="t1",
                session_binding_ref=sref, payload=payload,
            ),
        })
        assert out is not None
        return out["result"]

    # session_open: QUARANTINED / INVALID
    so_q = _call(1, "session_open", "hk-q-open", "pending-open", {"task_ref": "t1", "principal_ref": "dev", "target_snapshot_ref": snap, "requested_capabilities": []})
    assert so_q["result"] == "BLOCKED"
    assert so_q["gate_output"]["failures"][0]["check_id"] == "QUARANTINED_KNOWLEDGE_PACK"
    holder["resolution_status"] = "INVALID"
    so_i = _call(2, "session_open", "hk-i-open", "pending-open", {"task_ref": "t1", "principal_ref": "dev", "target_snapshot_ref": snap, "requested_capabilities": []})
    assert so_i["result"] == "BLOCKED"
    assert so_i["gate_output"]["failures"][0]["check_id"] == "INVALID_KNOWLEDGE_PACK"

    # session_open RESOLVED -> next_step QUARANTINED, INVALID, stale skill, stale pack
    holder["resolution_status"] = "RESOLVED"
    holder["trusted"] = True
    so_ok = _call(3, "session_open", "hk-ok-open", "pending-open", {"task_ref": "t1", "principal_ref": "dev", "target_snapshot_ref": snap, "requested_capabilities": []})
    assert so_ok["result"] == "OK"
    sref = so_ok["resource_refs"][0].split("sclass://session/", 1)[1]

    holder["resolution_status"] = "QUARANTINED"
    ns_q = _call(4, "next_step", "hk-q-next", sref, {"task_ref": "t1", "phase": "P0", "last_gate_digest": dig_c})
    assert ns_q["result"] == "BLOCKED" and ns_q["gate_output"]["failures"][0]["check_id"] == "QUARANTINED_KNOWLEDGE_PACK"

    holder["resolution_status"] = "INVALID"
    ns_i = _call(5, "next_step", "hk-i-next", sref, {"task_ref": "t1", "phase": "P0", "last_gate_digest": dig_c})
    assert ns_i["result"] == "BLOCKED" and ns_i["gate_output"]["failures"][0]["check_id"] == "INVALID_KNOWLEDGE_PACK"

    # Stale skill_digests only
    holder["resolution_status"] = "RESOLVED"
    holder["skill_digests"] = (_d("9"),)
    ns_ss = _call(6, "next_step", "hk-ss-next", sref, {"task_ref": "t1", "phase": "P0", "last_gate_digest": dig_c})
    assert ns_ss["result"] == "BLOCKED"
    assert ns_ss["next_action"] == "REFRESH_KNOWLEDGE_PACK_PINS"
    assert ns_ss["gate_output"]["state"] == "MISSING"
    assert ns_ss["error"]["code"] == WireErrorCode.STALE_BINDING.value
    assert ns_ss["error"]["retryable"] is False
    assert "STALE_PACK_PIN" in ns_ss["error"]["message"]
    assert ns_ss["gate_output"]["failures"][0]["check_id"] == "STALE_PACK_PIN"
    assert ns_ss["gate_output"]["failures"][0]["must_id"] == "PD-CH6-012"

    # Stale pack_digests only
    holder["skill_digests"] = (dig_a,)
    holder["pack_digests"] = (_d("8"),)
    ns_sp = _call(7, "next_step", "hk-sp-next", sref, {"task_ref": "t1", "phase": "P0", "last_gate_digest": dig_c})
    assert ns_sp["result"] == "BLOCKED" and ns_sp["gate_output"]["failures"][0]["check_id"] == "STALE_PACK_PIN"


def test_fo4_kill_run_repo_root_and_t0_plan_wiring(tmp_path: pathlib.Path) -> None:
    import sqlite3
    from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
    # M0001: exact _REPO_ROOT
    assert lifecycle_run._REPO_ROOT == _REPO_ROOT

    # M0964-M1013: drive run_t0_product_flow with custom selected_packs, 2 overlays,
    # workspace qualified_adapters.json (1 QUALIFIED, 1 UNVERIFIED), and policy_floors.json
    ws = tmp_path / "ws"
    (ws / "packs").mkdir(parents=True)
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws / "packs" / "custom-pack")
    (ws / "org.json").write_text(json.dumps({"add_checks": [next(iter(KNOWN_CHECK_IDS))], "remove_checks": [], "floors": {"min_ind": 11}}), encoding="utf-8")
    (ws / "proj.json").write_text(json.dumps({"add_checks": [], "remove_checks": [], "floors": {"min_ind": 22}}), encoding="utf-8")
    qa_dir = ws / "product" / "qualification"
    qa_dir.mkdir(parents=True)
    (qa_dir / "qualified_adapters.json").write_text(
        json.dumps({"adapters": {"unit": {"status": "QUALIFIED"}, "lint": {"status": "UNVERIFIED"}}}),
        encoding="utf-8",
    )
    pf_dir = ws / ".sclass" / "knowledge"
    pf_dir.mkdir(parents=True)
    (pf_dir / "policy_floors.json").write_text(
        json.dumps({"min_ind": 33, "ignored_non_int": "str"}),
        encoding="utf-8",
    )
    plan_file = ws / "t0_plan.json"
    base_plan = json.loads((_REPO_ROOT / "product" / "t0_plan.json").read_text(encoding="utf-8"))
    base_plan["selected_packs"] = ["custom-pack"]
    base_plan["overlay_refs"] = ["org.json", "proj.json"]
    plan_file.write_text(json.dumps(base_plan), encoding="utf-8")
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    db_file = tmp_path / "t0.sqlite"
    bundle_file = ws / ".sclass" / "t0_audit_bundle.json"
    res = lifecycle_run.run_t0_product_flow(
        workspace_root=ws,
        db_path=db_file,
        evidence_dir=ws / ".sclass" / "evidence",
        bundle_path=bundle_file,
        workspace_id="ws-fo4-kill",
        plan_path=plan_file,
        authority=auth,
    )
    assert res.replays_equal is True
    bdoc = json.loads(bundle_file.read_text(encoding="utf-8"))
    assert "knowledge" in bdoc
    ksec = bdoc["knowledge"]
    # org.json (11) and proj.json (22) are BOTH below policy_floors.json (33), proving all 3 files were loaded!
    assert ksec["resolution"]["lower_tier_removes_mandatory"] is True
    assert any("org_overlay" in c and "min_ind" in c for c in ksec["resolution"]["rejected_conflicts"])
    assert any("project_overlay" in c and "min_ind" in c for c in ksec["resolution"]["rejected_conflicts"])
    assert len(ksec["packs"]) >= 1
    assert ksec["packs"][0]["pack_id"] == "python-backend"
    assert ksec["resolution"]["effective_checks"]
    # Also run with qualified_adapters.json -> verify PD-CH6-006/013 see workspace qualified adapter
    # and distinct pack_id kills selected_packs & workspace packs/ mutations
    ws2 = tmp_path / "ws2"
    (ws2 / "packs").mkdir(parents=True)
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", ws2 / "packs" / "custom-pack")
    m_cp = json.loads((ws2 / "packs" / "custom-pack" / "pack.json").read_text(encoding="utf-8"))
    m_cp["pack_id"] = "custom-pack"
    (ws2 / "packs" / "custom-pack" / "pack.json").write_text(json.dumps(m_cp, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    plan2 = ws2 / "t0_plan.json"
    p2_doc = json.loads((_REPO_ROOT / "product" / "t0_plan.json").read_text(encoding="utf-8"))
    p2_doc["selected_packs"] = ["custom-pack"]
    plan2.write_text(json.dumps(p2_doc), encoding="utf-8")
    qa2 = ws2 / "product" / "qualification"
    qa2.mkdir(parents=True)
    (qa2 / "qualified_adapters.json").write_text(
        json.dumps({"adapters": {"pytest": {"status": "QUALIFIED"}, "ruff": {"status": "UNVERIFIED"}}}),
        encoding="utf-8",
    )
    b2 = ws2 / ".sclass" / "t0_audit_bundle.json"
    lifecycle_run.run_t0_product_flow(
        workspace_root=ws2,
        db_path=tmp_path / "t0_2.sqlite",
        evidence_dir=ws2 / ".sclass" / "evidence",
        bundle_path=b2,
        workspace_id="ws-fo4-kill2",
        plan_path=plan2,
        authority=auth,
    )
    ksec2 = json.loads(b2.read_text(encoding="utf-8"))["knowledge"]
    assert ksec2["packs"][0]["pack_id"] == "custom-pack"
    # FO5 G5: unsigned/unverified qualified_adapters.json is ignored by load_qualified_adapters
    g13 = next(g for g in json.loads(b2.read_text(encoding="utf-8"))["gates"] if g["must_id"] == "PD-CH6-013")
    acf = g13["inputs"]["stack_pack"]["adapter_capability_families"]
    assert acf["test-runner"]["qualified"] is False and acf["lint"]["qualified"] is False

    # M0966/M0972-M0976/M0984/M0986-M0994/M1007/M1013:
    # (a) 1 overlay only (kills >=1/-1/0->1 and len()+1>=2), no selected_packs (fallback python-backend),
    #     no workspace qualified_adapters.json (fallback _REPO_ROOT), list policy_floors.json
    ws3 = tmp_path / "ws3"
    ws3.mkdir()
    (ws3 / "org.json").write_text(json.dumps({"add_checks": [], "remove_checks": [], "floors": {"min_ind": 11}}), encoding="utf-8")
    pf3 = ws3 / ".sclass" / "knowledge"
    pf3.mkdir(parents=True)
    (pf3 / "policy_floors.json").write_text(json.dumps({"min_ind": 33}), encoding="utf-8")
    plan3 = ws3 / "t0_plan.json"
    p3_doc = json.loads((_REPO_ROOT / "product" / "t0_plan.json").read_text(encoding="utf-8"))
    p3_doc.pop("selected_packs", None)
    p3_doc["overlay_refs"] = ["org.json"]
    plan3.write_text(json.dumps(p3_doc), encoding="utf-8")
    b3 = ws3 / ".sclass" / "t0_audit_bundle.json"
    lifecycle_run.run_t0_product_flow(
        workspace_root=ws3,
        db_path=tmp_path / "t0_3.sqlite",
        evidence_dir=ws3 / ".sclass" / "evidence",
        bundle_path=b3,
        workspace_id="ws-fo4-kill3",
        plan_path=plan3,
        authority=auth,
    )
    b3_doc = json.loads(b3.read_text(encoding="utf-8"))
    assert b3_doc["knowledge"]["packs"][0]["pack_id"] == "python-backend"
    assert any("org_overlay" in c and "min_ind" in c for c in b3_doc["knowledge"]["resolution"]["rejected_conflicts"])
    assert not any("project_overlay" in c for c in b3_doc["knowledge"]["resolution"]["rejected_conflicts"])
    g13_3 = next(g for g in b3_doc["gates"] if g["must_id"] == "PD-CH6-013")
    assert g13_3["inputs"]["stack_pack"]["adapter_capability_families"]["test-runner"]["qualified"] is False
    # Also malformed qualified_adapters.json (list, not mapping; and {"adapters": "bad"})
    qa4 = ws3 / "product" / "qualification"
    qa4.mkdir(parents=True)
    (qa4 / "qualified_adapters.json").write_text('{"adapters": "bad"}', encoding="utf-8")
    b4 = ws3 / ".sclass" / "t0_audit_bundle4.json"
    lifecycle_run.run_t0_product_flow(
        workspace_root=ws3,
        db_path=tmp_path / "t0_4.sqlite",
        evidence_dir=ws3 / ".sclass" / "evidence4",
        bundle_path=b4,
        workspace_id="ws-fo4-kill4",
        plan_path=plan3,
        authority=auth,
    )
    b4_doc = json.loads(b4.read_text(encoding="utf-8"))
    g13_4 = next(g for g in b4_doc["gates"] if g["must_id"] == "PD-CH6-013")
    assert g13_4["inputs"]["stack_pack"]["adapter_capability_families"]["test-runner"]["qualified"] is False

    # M0350: replay_from_genesis_failed exact exception message format on tampered SQLite blob
    conn = sqlite3.connect(str(db_file))
    try:
        eid, blob = conn.execute(
            "SELECT event_id, event_blob FROM canonical_events WHERE workspace_id=? ORDER BY event_sequence LIMIT 1",
            ("ws-fo4-kill",),
        ).fetchone()
        tampered = bytearray(blob)
        tampered[len(tampered) // 2] ^= 0x01
        conn.execute("UPDATE canonical_events SET event_blob=? WHERE event_id=?", (bytes(tampered), eid))
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(RuntimeError, match=r"replay_from_genesis_failed: [A-Za-z_][A-Za-z0-9_]*: .+"):
        lifecycle_run.replay_from_genesis_twice(db_file, "ws-fo4-kill")
