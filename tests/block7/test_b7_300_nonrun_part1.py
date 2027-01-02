"""Targeted behavioural kills for remaining unexplained survivors: knowledge, phases/p7, t0_inputs, handlers."""
from __future__ import annotations

import json
import pathlib
import shutil
from types import SimpleNamespace

import pytest

from sclass.knowledge.digest import compute_pack_content_digest, compute_pack_evidence_digest
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.playbook import verify_playbook_content
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle import t0_inputs as t0i
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS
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
_DIG2 = "sha256:" + "b" * 64


def _copy_pack(dst: pathlib.Path) -> pathlib.Path:
    shutil.copytree(_TRACKED_PACK, dst)
    return dst


def test_playbook_missing_feature_checks_invalid() -> None:
    loaded = load_pack_manifest(_TRACKED_PACK)
    doc = json.loads((_TRACKED_PACK / "content" / "checks.json").read_text(encoding="utf-8"))
    doc.pop("feature_checks", None)
    pb = verify_playbook_content(
        loaded, known_check_ids=KNOWN_CHECK_IDS, qualified_adapter_ids=frozenset(), checks_doc=doc,
    )
    assert pb.valid is False
    assert "feature_checks_missing" in pb.reasons


def test_provenance_two_record_all_ok_kills_and_uppercase_prefix(tmp_path: pathlib.Path) -> None:
    # With 2 provenance refs where ref 2 covers ALL content/ files, ref 1 errors MUST still set prov_ok=False!
    def _case(mutate_bad) -> None:
        p = _copy_pack(tmp_path / f"case_{mutate_bad.__name__}")
        m = json.loads((p / "pack.json").read_text(encoding="utf-8"))
        m["provenance_refs"] = ["provenance/bad.json", "provenance/source.json"]
        (p / "pack.json").write_text(json.dumps(m), encoding="utf-8")
        mutate_bad(p)
        o = verify_pack_provenance_and_license(load_pack_manifest(p))
        assert o.provenance_verified is False, f"missed {mutate_bad.__name__}: {o}"

    def bad_json(p: pathlib.Path) -> None:
        (p / "provenance" / "bad.json").write_text("{not json", encoding="utf-8")

    def bad_not_obj(p: pathlib.Path) -> None:
        (p / "provenance" / "bad.json").write_text("[]", encoding="utf-8")

    def bad_url_only(p: pathlib.Path) -> None:
        (p / "provenance" / "bad.json").write_text(json.dumps({"source_url": "https://x.invalid"}), encoding="utf-8")

    def bad_incomplete(p: pathlib.Path) -> None:
        (p / "provenance" / "bad.json").write_text(json.dumps({"revision": "abc"}), encoding="utf-8")

    def bad_hash_mismatch(p: pathlib.Path) -> None:
        doc = json.loads((p / "provenance" / "source.json").read_text(encoding="utf-8"))
        k = next(iter(doc["file_sha256"]))
        doc["file_sha256"][k] = "sha256:" + "f" * 64
        (p / "provenance" / "bad.json").write_text(json.dumps(doc), encoding="utf-8")

    def bad_upper_hex(p: pathlib.Path) -> None:
        doc = json.loads((p / "provenance" / "source.json").read_text(encoding="utf-8"))
        k = next(iter(doc["file_sha256"]))
        doc["file_sha256"][k] = "sha256:" + "A" * 64
        (p / "provenance" / "bad.json").write_text(json.dumps(doc), encoding="utf-8")

    for fn in (bad_json, bad_not_obj, bad_url_only, bad_incomplete, bad_hash_mismatch, bad_upper_hex):
        _case(fn)

    # Missing content/ dir -> provenance_incomplete:<msg>
    p_noct = _copy_pack(tmp_path / "no_content")
    shutil.rmtree(p_noct / "content")
    o_noct = verify_pack_provenance_and_license(load_pack_manifest(p_noct))
    assert o_noct.provenance_verified is False
    assert any(r.startswith("provenance_incomplete:") and "content" in r for r in o_noct.reasons)


def test_verify_empty_version_custom_stack_and_unsigned_reasons(tmp_path: pathlib.Path) -> None:
    _, tp = generate_rehearsal_publisher(tmp_path / "k")
    # Pack with empty version & empty supported_stack_ids
    p1 = _copy_pack(tmp_path / "p1")
    m = json.loads((p1 / "pack.json").read_text(encoding="utf-8"))
    m["version"] = ""
    m["supported_stack_ids"] = []
    m["content_digest"] = compute_pack_content_digest(p1)
    m["evidence_digest"] = compute_pack_evidence_digest(p1)
    (p1 / "pack.json").write_text(json.dumps(m), encoding="utf-8")
    v1 = verify_and_resolve_pack(p1, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v1.resolution_status == "INVALID"
    assert "signature_missing" in v1.reasons
    assert v1.trusted is False

    # Pack with custom supported_stack_ids & bad signature (not signature_missing) -> QUARANTINED
    p2 = _copy_pack(tmp_path / "p2")
    m2 = json.loads((p2 / "pack.json").read_text(encoding="utf-8"))
    m2["supported_stack_ids"] = ["custom-stack"]
    m2["publisher_key_ref"] = "rehearsal-pub-1"
    m2["signature"] = "ed25519:" + "00" * 64
    m2["content_digest"] = compute_pack_content_digest(p2)
    m2["evidence_digest"] = compute_pack_evidence_digest(p2)
    (p2 / "pack.json").write_text(json.dumps(m2), encoding="utf-8")
    v2 = verify_and_resolve_pack(p2, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS)
    assert v2.resolution_status == "QUARANTINED"
    assert v2.trusted is False
    assert v2.signature.valid is False
    assert v2.signature.verdict in v2.reasons


def test_p7_rerun_cap_none_vs_zero_and_adapter_ref_order() -> None:
    # rerun_cap=None with 1 PASS -> MISSING; rerun_cap=0 with 1 PASS -> SATISFIED (kills cmp_flip and dict key kills)
    base_kw = dict(
        evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
        adapter_name="pytest", independence_level=2, required_floor=1, depth="D2",
        evidence_digest=_DIG, current_code_digest=_DIG,
        recorded_evaluation_instant=100, evidence_recorded_at=100,
        rerun_results=("PASS",), has_execution_claim=True, has_structured_results=True,
        raw_result_digest=_DIG, authority=_REG_AUTH,
    )
    r_none = run_p7(**base_kw, rerun_cap=None)
    r_zero = run_p7(**base_kw, rerun_cap=0)
    assert dict(r_none.gate_outputs)["PD-CH2-050"].state is GateState.MISSING
    assert dict(r_zero.gate_outputs)["PD-CH2-050"].state is GateState.SATISFIED

    # adapter_refs for PD-CH2-045 passed + order check PD-CH2-045 strictly before PD-CH2-050
    r_ref = run_p7(
        **base_kw, rerun_cap=0,
        adapter_refs={"PD-CH2-045": {"adapter_id": "a1", "adapter_digest": _DIG, "category": "test-runner"}},
    )
    order = [mid for mid, _ in r_ref.gate_outputs]
    assert order.index("PD-CH2-045") + 1 == order.index("PD-CH2-050")
    assert order.count("PD-CH2-045") == 1


def test_t0_inputs_empty_junit_and_full_lifecycle_meta_keys() -> None:
    # Empty JUnit bytes -> parse_ok=False
    ej = t0i.parse_junit_facts(b"")
    assert ej["parse_ok"] is False and ej["errors"] == 1

    # _derive_p1_f7_evidence with empty graph.forward -> index_cov=None
    class _EmptyG:
        forward: dict[str, tuple[str, ...]] = {}

    out_eg = t0i._derive_p1_f7_evidence(
        snap_dig_str=_DIG, policy_dig_str=_DIG2, egm_dig=None, egm_manifest_valid=None,
        target_rel="src/target.py", claimed_sym="fn", post_syms=["fn"], pre_syms=set(),
        import_graph=_EmptyG(), open_hiq=0, spec_id="s1",
        derived={"pack_policy_floor": None, "depth": "D1", "is_exec": True, "finite_dom": True},
    )
    assert out_eg["discovery"]["index_coverage_ratio"] is None

    # build_t0_full_gate_meta exact keys & source tags
    fake_state = SimpleNamespace(
        workspace_id="ws-meta",
        workspace_snapshot_id=_DIG,
        policy_version="1.0",
        active_policy=None,
        requirements={},
        obligations={},
        waivers={},
        release_evaluations={},
        retry_budgets={"rb1": SimpleNamespace(version=1, remaining=2)},
    )
    fake_ev = SimpleNamespace(sequence=7, event_type=SimpleNamespace(value="OBJECTIVE_CREATED"), event_hash=_DIG)
    derived = {
        "raw_digests": {"mypy_adapter_result": _DIG, "ruff_l1_claim_json": _DIG2, "target_impl_py": _DIG},
        "target_rel": "src/target.py",
        "test_delta_id": "d-test", "impl_delta_id": "d-impl",
        "evidence_id": "ev-1", "obligation_id": "obl-1", "release_id": "rel-1",
        "task_id": "t1", "claimed_symbol": "fn", "claimed_symbols": ["fn"],
        "post_delta_symbols": ["fn"], "pre_delta_symbols": [],
        "delta_files": ["src/target.py"], "declared_scope": ["src/target.py"],
        "is_out_of_scope": False, "has_gate_auth": True, "gate_auth_src": "state:auth",
        "floor_src": "state:floor", "depth": "D1",
        "red_test_digest": _DIG, "green_test_digest": _DIG,
        "current_code_digest": _DIG, "raw_result_digest": _DIG,
        "test_delta_seq": 1, "impl_delta_seq": 2,
        "red_valid": True, "red_failure_class": "AssertionError",
        "designed_class": "AssertionError", "harness_error": False,
        "skipped_or_xfail": False, "red_timeout": False, "unstable_flaky": False,
        "is_exec": True, "finite_dom": True, "is_prose": False,
        "adapter_name": "pytest", "adapter_digest": _DIG, "adapter_category": "test",
        "bound_test_input_set": {"k": _DIG},
        "adapter_structured_result": {"failed_test": "t", "failure_reason": "r"},
        "designed_test_tuple": ("t", "r"), "agent_assertion_used": False,
        "ind_level": 1, "req_floor": 1,
        "post_impl_test_digest": _DIG, "ev_identity_bound": True,
        "current_target_bound": True, "current_step_bound": True,
        "target_binding_digest": _DIG,
        "recorded_evaluation_instant": 100, "evidence_recorded_at": 100,
        "rerun_results": ("PASS", "PASS"),
        "has_exec_claim": True, "has_struct_results": True,
        "pack_policy_floor": 1, "all_green_pass": True,
        "p7_required_checks": [], "p7_observed_checks": [],
        "declared_write_set": ["src/target.py"],
    }
    plan_ok = {
        "task_id": "t1", "work_type": "BUGFIX", "lane": "MICRO", "risk_tier": "LOW",
        "spec_id": "s1", "target_rel": "src/target.py", "target_symbol": "fn",
        "requirement_ids": [], "p11_proposed_action": "CLOSE",
        "tasks": [{"task_id": "t1", "units": 1, "write_set": ["src/target.py"]}],
        "p3_must_ids": ["PD-CH2-013"],
    }
    full = t0i.derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=fake_state,
        events=[fake_ev],
        workspace_id="ws-meta",
        target_snapshot_digest=_DIG,
        import_graph=SimpleNamespace(forward={"target": ()}),
        ruff_res={"verdict": "PASS"},
        mypy_res={"verdict": "FAIL", "reason": "type_err"},
        egm_manifest_digest=None,
        egm_manifest_valid=None,
        plan=plan_ok,
        pre_delta_symbols=set(),
        target_impl_source="def fn(x: int) -> int:\n    return x\n",
        authority=None,
    )
    assert full["p8_retry_budget_remaining"] == 2
    assert "event:7:" in str(full["p11_source_event_ref"])
    assert any("mypy:FAIL:type_err" in f for f in full["p9_open_mandatory_findings"])
    # Check missing mypy_res/ruff_res defaults to "MISSING"
    full_miss = t0i.derive_t0_full_lifecycle_inputs(
        derived=derived,
        state=SimpleNamespace(workspace_id="ws-m2", active_policy=None, requirements={}, obligations={}, waivers={}, release_evaluations={}, retry_budgets={}),
        events=[],
        workspace_id="ws-m2",
        target_snapshot_digest=_DIG,
        import_graph=None,
        ruff_res=None,
        mypy_res=None,
        egm_manifest_digest=None,
        egm_manifest_valid=None,
        plan={**plan_ok, "p3_must_ids": []},
        pre_delta_symbols=set(),
        target_impl_source="def fn(x: int) -> int:\n    return x\n",
        authority=None,
    )
    assert any("mypy:MISSING:unavailable" in f for f in full_miss["p9_open_mandatory_findings"])

    from sclass.lifecycle.phases.base import PhaseResult
    from sclass.product.gate import GateState
    empty_pr = PhaseResult(phase="P6", state=GateState.SATISFIED, gate_outputs=(), artifacts={})
    meta = t0i.build_t0_full_gate_meta(derived, full, empty_pr, empty_pr, empty_pr)
    for k in (
        "PD-CH2-014", "PD-CH2-015", "PD-CH2-017", "PD-CH2-018", "PD-CH2-020",
        "PD-CH2-023", "PD-CH2-024", "PD-CH2-025", "PD-CH2-026", "PD-CH2-051",
    ):
        assert k in meta
    assert meta["PD-CH2-026"]["sources"]["adr_sources"].startswith("pack:packs/egm-review/MANIFEST.json")
    assert meta["PD-CH2-020"]["sources"]["invariants"].startswith("MISSING:")
    assert meta["PD-CH2-051"]["sources"]["retry_budget_remaining"] == "state:retry_budgets"


def test_mcp_handlers_retry_budgets_and_pin_keys(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-hk")
    so_pl = {
        "task_ref": "TASK-1", "principal_ref": "human:alice",
        "target_snapshot_ref": state.workspace_snapshot_id, "requested_capabilities": ["guidance.read"],
    }
    r = MCPWireRouter(db_path=tmp_path / "hk.sqlite", workspace_id="ws-hk")
    try:
        # Omitted trusted & revoked keys in resolver payload default strictly to False
        r.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "UNSIGNED_CANDIDATE"})
        pins = r._resolve_current_pins()
        assert pins is not None and pins["trusted"] is False and pins["revoked"] is False
        oc_so = r.handle_request(_env("session_open", so_pl, req_id="k1", idem="ik1"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_so.envelope["result"] == "OK"
        res_so = r.get_resource(oc_so.envelope["resource_refs"][0])
        assert res_so is not None and res_so["pack_resolution_status"] == "UNSIGNED_CANDIDATE"

        # Blocked session_open message contains exact reason
        r.set_pack_resolver(lambda: {"skill_digests": (), "pack_digests": (), "resolution_status": "INVALID"})
        oc_b = r.handle_request(_env("session_open", so_pl, req_id="k2", idem="ik2"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert "Knowledge pack pins unavailable, invalid, quarantined, or revoked: INVALID_KNOWLEDGE_PACK" in oc_b.envelope["error"]["message"]
        oc_n = r.handle_request(_env("next_step", {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": _DIG}, req_id="k3", idem="ik3"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert "Knowledge pack pins unavailable, invalid, quarantined, or revoked: INVALID_KNOWLEDGE_PACK" in oc_n.envelope["error"]["message"]

        # failure_report with empty retry_budgets
        oc_fr = r.handle_request(_env("failure_report", {"task_ref": "TASK-1"}, req_id="k4", idem="ik4"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_fr.envelope["result"] in ("OK", "BLOCKED", "REJECTED")
    finally:
        r.close()
