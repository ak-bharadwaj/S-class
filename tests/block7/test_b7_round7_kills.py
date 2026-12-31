"""Round 7 targeted behavioural kills for remaining Block 7 survivors (zero mocks, real APIs)."""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
from types import SimpleNamespace

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle import run as lrun
from sclass.lifecycle import t0_inputs as t0i
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.product import gate_evaluator as ge
from sclass.product import lifecycle_p3a as lp3a
from sclass.product import lifecycle_p3c_p8_p10 as lp3c
from sclass.product import lifecycle_p5 as lp5
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateState
from sclass.product.producers import b2_f4_f8 as b2
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.block7.test_7e_real_path import _env, _make_canonical_state
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_AUTH = ra.QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64
_DIG2 = "sha256:" + "b" * 64


def test_r7_handlers_revoked_status_and_compiler_branch(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-hr7")
    so_pl = {
        "task_ref": "TASK-1", "principal_ref": "human:alice",
        "target_snapshot_ref": state.workspace_snapshot_id, "requested_capabilities": ["guidance.read"],
    }
    r = MCPWireRouter(db_path=tmp_path / "hr7.sqlite", workspace_id="ws-hr7")
    try:
        # M0096: revoked=False with resolution_status="REVOKED" -> pins["revoked"] is True
        r.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "REVOKED", "trusted": False, "revoked": False})
        assert r._resolve_current_pins()["revoked"] is True

        # M0415: attach steppack_compiler so _handle_next_step executes line 755
        r2 = MCPWireRouter(db_path=tmp_path / "hr7b.sqlite", workspace_id="ws-hr7b", step_pack_compiler=lambda **_kw: {"gate_output": "SATISFIED", "step_pack_digest": _DIG, "phase": "P5"})
        try:
            (tmp_path / "b").mkdir(exist_ok=True)
            st2, lin2 = _make_canonical_state(tmp_path / "b", ws_id="ws-hr7b")
            r2.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "UNSIGNED_CANDIDATE", "trusted": False, "revoked": False})
            so2 = {**so_pl, "target_snapshot_ref": st2.workspace_snapshot_id}
            oc1 = r2.handle_request(_env("session_open", so2, req_id="c1", idem="ic1"), canonical_state=st2, governing_budget_lineage_id=lin2.lineage_id)
            assert oc1.envelope["result"] == "OK"
            oc2 = r2.handle_request(_env("next_step", {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": _DIG}, req_id="c2", idem="ic2"), canonical_state=st2, governing_budget_lineage_id=lin2.lineage_id)
            assert oc2.envelope["result"] == "OK"
            assert oc2.resource_data is not None and oc2.resource_data["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
        finally:
            r2.close()
    finally:
        r.close()


def test_r7_t0_inputs_sources_and_profile_digest_kills() -> None:
    fake_state = SimpleNamespace(
        workspace_id="ws-t7", workspace_snapshot_id=_DIG, policy_digest=_DIG2,
        policy_version="1.0", active_policy=None, requirements={}, obligations={},
        waivers={}, release_evaluations={},
        retry_budgets={"a": SimpleNamespace(remaining=3), "b": SimpleNamespace(version=2, remaining=7)},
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
        derived=derived, state=fake_state,
        events=[SimpleNamespace(event_type="EVT", event_hash=_DIG)],
        workspace_id="ws-t7", target_snapshot_digest=_DIG,
        import_graph=None, ruff_res=None, mypy_res=None,
        egm_manifest_digest=None, egm_manifest_valid=None,
        plan=plan_ok, pre_delta_symbols=set(),
        target_impl_source="def fn(x: int) -> int:\n    return x\n",
        authority=None,
    )
    # M1161, M1163: exact profile_digest hash preimage
    assert full["profile_digest"] == digest_bytes(b"ws-t7:D2:src/target.py")
    # M1181, M1182: budget with missing version defaults to 0 (< 2)
    assert full["p8_retry_budget_remaining"] == 7
    # M1189: missing event.sequence defaults to 0
    assert full["p11_source_event_ref"] == "event:0:EVT"

    # M1401..M1521: exact sources dicts for every MUST
    empty_pr = PhaseResult(phase="P6", state=GateState.SATISFIED, gate_outputs=(), artifacts={})
    meta = t0i.build_t0_full_gate_meta(derived, full, empty_pr, empty_pr, empty_pr)
    assert "domain_entities" in meta["PD-CH2-014"]["sources"]
    assert "architecture_elements" in meta["PD-CH2-015"]["sources"]
    assert "domain_model" in meta["PD-CH2-017"]["sources"]
    assert "architecture_record" in meta["PD-CH2-018"]["sources"]
    assert "invariants" in meta["PD-CH2-020"]["sources"]
    assert "data_flows" in meta["PD-CH2-023"]["sources"]
    assert "interfaces" in meta["PD-CH2-024"]["sources"]
    assert "has_unknown_contradiction" in meta["PD-CH2-025"]["sources"]
    assert meta["PD-CH2-051"]["sources"]["retry_budget_remaining"] == "state:retry_budgets"


def test_r7_product_exact_details_kills() -> None:
    # gate_evaluator M0049: unhashable non-str raises TypeError if type(value) is str guard is dropped
    assert ge._classify_kernel_value([]) is None

    # lifecycle_p3a M0028: invalid first tuple element with valid second element
    assert lp3a.evaluate_pd_ch2_014_domain_invariants([{"name": "U", "invariants": [("", "valid")]}], authority=_AUTH).state is GateState.MISSING

    # lifecycle_p3c_p8_p10 M0133/0137, M0140/0144, M0147/0151: assert EXACT detail messages!
    o52_r = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1", ""], ["t1", ""], [], authority=_AUTH)
    assert o52_r.detail == "required_p7_tasks items must be non-empty strings"
    o52_a = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], ["t1", ""], [], authority=_AUTH)
    assert o52_a.detail == "aggregated_p7_tasks items must be non-empty strings"
    o52_f = lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], ["t1"], [""], authority=_AUTH)
    assert o52_f.detail == "open_mandatory_findings items must be non-empty strings"

    # lifecycle_p5 M0170, M0199/0200/0209/0214/0219/0225: assert EXACT detail messages!
    o46 = lp5.evaluate_pd_ch2_046_test_input_set_binding("d1", {"k": "  "}, authority=_AUTH)
    assert o46.detail == "primary_test_digest must be a non-empty string and bound_test_input_set a non-empty str->str mapping"
    o47_d = lp5.evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("  ", "r"), agent_assertion_used=False, authority=_AUTH)
    assert o47_d.detail == "designed_test_tuple must be a 2-element (test_id, failure_reason) sequence of non-empty strings"
    o47_s = lp5.evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": " "}, ("t", "r"), agent_assertion_used=False, authority=_AUTH)
    assert o47_s.detail == "adapter_structured_result must provide non-empty str failed_test and failure_reason"

    # registry_adapters M1655, M1661: matching expected/release target snapshot returns SATISFIED
    o53_ok = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": "s1", "release_target_snapshot": "s1"},
        authority=_AUTH,
    )
    assert o53_ok.state is GateState.SATISFIED

    # b2_f4_f8 M0178, M0179: valid claim record passes schema validation (does not return INVALID_CLAIM_RECORD_SCHEMA)
    valid_rec = {
        "claim_id": "c-1",
        "type": "reference",
        "reference_kind": "symbol",
        "subject": "fn",
        "created_by_delta": False,
        "evidence_refs": ["ev-1"],
        "target_snapshot_ref": _DIG,
        "dependency_digest": _DIG,
        "content_digest": _DIG,
    }
    o_cl = b2.produce_pd_f7_001(
        b2.ClaimLedgerInputs(
            claim={"claim_id": "c-1"}, evidence_resolver=None, repo_index=None,
            dependency_resolver=None, obligation_resolver=None, full_claim_record=valid_rec,
        ),
        authority=_REG_AUTH,
    )
    assert o_cl.failures != ("INVALID_CLAIM_RECORD_SCHEMA",)


def test_r7_run_py_exact_raw_artifacts_and_digests(tmp_path: pathlib.Path) -> None:
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    db_path = tmp_path / "t0.sqlite"
    lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT, db_path=db_path, evidence_dir=ev_dir,
        bundle_path=bpath, workspace_id="ws-r7-run", authority=auth,
    )
    b = json.loads(bpath.read_text(encoding="utf-8"))
    ruff_raw = json.loads(next(ev_dir.rglob(b["raw_artifacts"]["ruff_l1_claim_json"].split(":", 1)[1])).read_text(encoding="utf-8"))
    mypy_raw = json.loads(next(ev_dir.rglob(b["raw_artifacts"]["mypy_adapter_result"].split(":", 1)[1])).read_text(encoding="utf-8"))
    g1_raw = json.loads(next(ev_dir.rglob(b["raw_artifacts"]["t0_green_result_1"].split(":", 1)[1])).read_text(encoding="utf-8"))
    assert ruff_raw["request_id"] == "t0-ruff-l1"
    assert mypy_raw["request_id"] == "t0-mypy"
    assert g1_raw["request_id"] == "t0-green-1"

    # Check exact env_dig & tc_dig & base digests computed by run.py appear verbatim in canonical_events
    env_dig = digest_bytes(f"env:{sys.platform}:{sys.version_info[:2]}".encode("utf-8"))
    tc_dig = digest_bytes(f"tc:{sys.executable}:{sys.version.split()[0]}".encode("utf-8"))
    es_base = digest_bytes(b"sclass/t0/es-base")
    tests_before = digest_bytes(b"sclass/t0/tests-before")
    impl_before = digest_bytes(b"sclass/t0/impl-before")
    conn = sqlite3.connect(str(db_path))
    try:
        blobs = [r[0] for r in conn.execute("SELECT event_blob FROM canonical_events ORDER BY event_sequence").fetchall()]
    finally:
        conn.close()
    txt = "\n".join(x.decode("utf-8", errors="replace") if isinstance(x, bytes) else str(x) for x in blobs)
    for d_exp in (env_dig, tc_dig, es_base, tests_before, impl_before):
        assert d_exp in txt, f"missing exact digest {d_exp} in canonical_events"
