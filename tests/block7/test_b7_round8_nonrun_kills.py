"""Round 8 surgical kills for the final 20 non-run.py survivors (zero mocks, real APIs)."""
from __future__ import annotations

import json
import pathlib
import shutil
from types import SimpleNamespace

from sclass.knowledge.digest import compute_manifest_signing_bytes, compute_pack_content_digest, compute_pack_evidence_digest
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle import t0_inputs as t0i
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.phases.p7 import run_p7
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateState
from tests.block7.test_7e_real_path import _env, _make_canonical_state
from tests.helpers.block7_packs import generate_rehearsal_publisher
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_AUTH = ra.QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64
_DIG2 = "sha256:" + "b" * 64


def test_r8_provenance_and_verify_exact_kills(tmp_path: pathlib.Path) -> None:
    # provenance M0145: missing content/ dir must append provenance_incomplete:<ValueError msg>
    p_noct = tmp_path / "no_content"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", p_noct)
    shutil.rmtree(p_noct / "content")
    o_noct = verify_pack_provenance_and_license(load_pack_manifest(p_noct))
    assert any(r.startswith("provenance_incomplete:") and "content" in r and "missing" in r.lower() for r in o_noct.reasons)

    # verify M0022 (pack.version=None/empty), M0023 (supported_stack_ids), M0026 (fallback "python-backend")
    priv, tp = generate_rehearsal_publisher(tmp_path / "k")
    p_custom = tmp_path / "custom"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", p_custom)
    (p_custom / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((p_custom / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["supported_stack_ids"] = ["custom-stack"]
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["content_digest"] = compute_pack_content_digest(p_custom)
    m["evidence_digest"] = compute_pack_evidence_digest(p_custom)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (p_custom / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    from sclass.knowledge.playbook import verify_stack_pack_adapters
    fams = list(verify_stack_pack_adapters(load_pack_manifest(p_custom), qualified_adapter_ids=frozenset()).declared_families)
    _q16 = {**{f: f"ev_{f}" for f in __import__("sclass.knowledge.qualification", fromlist=["REQUIRED_16_FIELDS"]).REQUIRED_16_FIELDS}, "install_digest": "sha256:" + "1" * 63 + "a", "record_digest": "sha256:" + "2" * 63 + "b"}
    q_custom = ({**_q16, "pack_id": m["pack_id"], "version": m["version"], "kernel_version": "6.0.1", "stack_id": "custom-stack", "adapter_families": fams, "status": "QUALIFIED"},)
    q_py = ({**_q16, "pack_id": m["pack_id"], "version": m["version"], "kernel_version": "6.0.1", "stack_id": "python-backend", "adapter_families": fams, "status": "QUALIFIED"},)
    v_c = verify_and_resolve_pack(p_custom, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS, qualification_records=q_custom, kernel_version="6.0.1")
    v_p = verify_and_resolve_pack(p_custom, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS, qualification_records=q_py, kernel_version="6.0.1")
    assert v_c.projection_state == "QUALIFIED" and v_p.projection_state == "CANDIDATE"


def test_r8_t0_inputs_exact_sources_and_rb_tie_kills() -> None:
    # M1182: budget a has NO version (defaults to 0), budget b has version=1 (remaining=9)
    # If default 0 -> 1, max ties and picks budget a (3) instead of budget b (9)!
    fake_state = SimpleNamespace(
        workspace_id="ws-r8t", workspace_snapshot_id=_DIG, policy_digest=_DIG2,
        policy_version="1.0", active_policy=None, requirements={}, obligations={},
        waivers={}, release_evaluations={},
        retry_budgets={"a": SimpleNamespace(remaining=3), "b": SimpleNamespace(version=1, remaining=9)},
    )
    derived = {
        "raw_digests": {"mypy_adapter_result": _DIG, "ruff_l1_claim_json": _DIG2, "target_impl_py": _DIG},
        "target_rel": "src/target.py", "test_delta_id": "d-test", "impl_delta_id": "d-impl",
        "evidence_id": "ev-1", "obligation_id": "obl-1", "release_id": "rel-1",
        "task_id": "t1", "claimed_symbol": "fn", "claimed_symbols": ["fn"],
        "post_delta_symbols": ["fn"], "pre_delta_symbols": [],
        "delta_files": ["src/target.py"], "declared_scope": ["src/target.py"],
        "is_out_of_scope": False, "has_gate_auth": True, "gate_auth_src": "state:auth",
        "floor_src": "state:floor", "depth": "D2",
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
    }
    plan_ok = {
        "task_id": "t1", "work_type": "BUGFIX", "lane": "MICRO", "risk_tier": "LOW",
        "spec_id": "s1", "target_rel": "src/target.py", "target_symbol": "fn",
        "requirement_ids": [], "p11_proposed_action": "CLOSE",
        "tasks": [{"task_id": "t1", "units": 1, "write_set": ["src/target.py"]}],
        "p3_must_ids": ["PD-CH2-013"],
    }
    full = t0i.derive_t0_full_lifecycle_inputs(
        derived=derived, state=fake_state, events=[],
        workspace_id="ws-r8t", target_snapshot_digest=_DIG,
        import_graph=None, ruff_res=None, mypy_res=None,
        egm_manifest_digest=None, egm_manifest_valid=None,
        plan=plan_ok, pre_delta_symbols=set(), target_impl_source="",
        authority=None,
    )
    assert full["p8_retry_budget_remaining"] == 9

    # M1431, M1468, M1521: exact MISSING source tags when params omitted
    empty_pr = PhaseResult(phase="P6", state=GateState.SATISFIED, gate_outputs=(), artifacts={})
    meta = t0i.build_t0_full_gate_meta(derived, full, empty_pr, empty_pr, empty_pr)
    assert meta["PD-CH2-020"]["sources"]["invariants"] == "MISSING:no_invariants_producer(DEBT-23)"
    assert meta["PD-CH2-025"]["sources"]["has_unknown_contradiction"] == "MISSING:no_contradictions_producer(DEBT-23)"
    assert meta["PD-CH2-051"]["sources"]["earliest_affected_phase"] == "MISSING:no_invalidation_phase_producer(DEBT-23)"

    # With params populated, exact param:* source tags
    full_p = t0i.derive_t0_full_lifecycle_inputs(
        derived=derived, state=fake_state, events=[],
        workspace_id="ws-r8t", target_snapshot_digest=_DIG,
        import_graph=None, ruff_res=None, mypy_res=None,
        egm_manifest_digest=None, egm_manifest_valid=None,
        plan=plan_ok, pre_delta_symbols=set(), target_impl_source="",
        invariants=[{"name": "I1", "fragment": "FIRST_ORDER_MONADIC", "supported": True, "claimed_pass": False}],
        contradictions=[], invalidation_phase="P5",
        authority=None,
    )
    meta_p = t0i.build_t0_full_gate_meta(derived, full_p, empty_pr, empty_pr, empty_pr)
    assert meta_p["PD-CH2-020"]["sources"]["invariants"] == "param:invariants"
    assert meta_p["PD-CH2-025"]["sources"]["has_unknown_contradiction"] == "param:contradictions"
    assert meta_p["PD-CH2-051"]["sources"]["earliest_affected_phase"] == "param:invalidation_phase"


def test_r8_registry_adapters_exact_detail_and_f5_005_reasons() -> None:
    # M0483, M0484: exact _eval_f2_must detail string
    for mid, req_k in ra._F2_DISCRIMINATORS.items():
        rk = req_k[0] if isinstance(req_k, tuple) else req_k
        o = ra._eval_f2_must(mid, {"dummy": 1}, _AUTH)
        assert o.detail == f"{mid} requires {rk}=True"

    # M0549, M0550: exact _eval_f3_claim_must detail string
    for mid, req_k in ra._F3_DISCRIMINATORS.items():
        rk = req_k[0] if isinstance(req_k, tuple) else req_k
        o = ra._eval_f3_claim_must(mid, {"dummy": 1}, _AUTH)
        assert o.detail == f"{mid} requires {rk}=True"

    # M1162, M1163: unreadable & conflicting kernel decisions -> exact MISSING[PD-F5-005]
    base_f5 = {
        "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
        "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
        "evaluation_instant": "2026-01-01T00:00:00Z", "skill_added_checks": [],
    }
    o_unr = ra.evaluate_pd_f5_005({**base_f5, "kernel_decision": "GARBAGE"}, authority=_AUTH)
    assert o_unr.state is GateState.MISSING and o_unr.explain["combined"] == "MISSING[PD-F5-005]" and o_unr.explain["reason"] == "unreadable_kernel_decision"
    o_conf = ra.evaluate_pd_f5_005({**base_f5, "kernel_decision": "ALLOW", "kernel_execution_gate": "DENY"}, authority=_AUTH)
    assert o_conf.state is GateState.MISSING and o_conf.explain["combined"] == "MISSING[PD-F5-005]" and o_conf.explain["reason"] == "conflicting_kernel_decisions"

    # M1110: PD-F5-004 requires relevant_input_digests (not satisfied when empty)
    o_f54 = ra.evaluate_pd_f5_004(
        {
            "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
            "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
            "evaluation_instant": "2026-01-01T00:00:00Z", "relevant_input_digests": [],
        },
        authority=_AUTH,
    )
    assert o_f54.state is GateState.MISSING and o_f54.must_id == "PD-F5-004"


def test_r8_handlers_failure_report_no_retry_budgets(tmp_path: pathlib.Path) -> None:
    # M0531, M0533: canonical_state with empty retry_budgets -> NOT_FOUND
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-fr8")
    r = MCPWireRouter(db_path=tmp_path / "fr8.sqlite", workspace_id="ws-fr8")
    try:
        r.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "UNSIGNED_CANDIDATE", "trusted": False, "revoked": False})
        r.handle_request(_env("session_open", {"task_ref": "TASK-1", "principal_ref": "human:alice", "target_snapshot_ref": state.workspace_snapshot_id, "requested_capabilities": ["guidance.read"]}, req_id="f1", idem="if1"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        oc = r.handle_request(
            _env("failure_report", {"task_ref": "TASK-1", "adapter_result_ref": "ar-1", "failure_fingerprint_inputs": ["fp-a"]}, req_id="f2", idem="if2"),
            canonical_state=state, governing_budget_lineage_id=lineage.lineage_id,
        )
        assert oc.envelope["result"] == "NOT_FOUND"
    finally:
        r.close()


def test_r8_phases_p7_adapter_ref_exact_key() -> None:
    d = "sha256:" + "a" * 64
    r_no = run_p7(
        evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
        adapter_name="pytest", independence_level=2, required_floor=1, depth="D2",
        evidence_digest=d, current_code_digest=d, recorded_evaluation_instant=100,
        evidence_recorded_at=100, rerun_results=("PASS",), has_execution_claim=True,
        has_structured_results=True, raw_result_digest=d, authority=_REG_AUTH,
    )
    r_bad = run_p7(
        evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
        adapter_name="pytest", independence_level=2, required_floor=1, depth="D2",
        evidence_digest=d, current_code_digest=d, recorded_evaluation_instant=100,
        evidence_recorded_at=100, rerun_results=("PASS",), has_execution_claim=True,
        has_structured_results=True, raw_result_digest=d, authority=_REG_AUTH,
        adapter_refs={"PD-CH2-045": {"id": "unqual"}},
    )
    assert dict(r_no.gate_outputs)["PD-CH2-045"].state is not dict(r_bad.gate_outputs)["PD-CH2-045"].state or dict(r_no.gate_outputs)["PD-CH2-045"].detail != dict(r_bad.gate_outputs)["PD-CH2-045"].detail
