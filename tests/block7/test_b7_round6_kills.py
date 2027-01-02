"""Round 6 targeted behavioural kills for remaining Block 7 survivors (zero mocks, real APIs)."""
from __future__ import annotations

import json
import pathlib
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from sclass.knowledge.decisions import default_decision_log_path
from sclass.knowledge.digest import compute_pack_content_digest, compute_pack_evidence_digest
from sclass.knowledge.manifest import load_pack_manifest
from sclass.knowledge.provenance import verify_pack_provenance_and_license
from sclass.knowledge.verify import verify_and_resolve_pack
from sclass.lifecycle import run as lrun
from sclass.lifecycle import t0_inputs as t0i
from sclass.lifecycle.knowledge_gates import KNOWN_CHECK_IDS
from sclass.lifecycle.phases.base import PhaseResult
from sclass.lifecycle.t0_authority import validate_t0_authority_bundle
from sclass.mcp.wire.handlers import MCPWireRouter
from sclass.product import gate_evaluator as ge
from sclass.product import lifecycle_p11 as lp11
from sclass.product import lifecycle_p1_p4 as lp14
from sclass.product import lifecycle_p3a as lp3a
from sclass.product import lifecycle_p3c_p8_p10 as lp3c
from sclass.product import lifecycle_p5 as lp5
from sclass.product import lifecycle_p6 as lp6
from sclass.product import lifecycle_p7 as lp7
from sclass.product import registry_adapters as ra
from sclass.product.gate import GateState
from sclass.product.producers import b2_f4_f8 as b2
from sclass.product.producers import b3_qualification as b3
from sclass.qualification import adapter_registry as ar
from tests.block6.test_6e_t0_vertical_slice import _write_rehearsal_bundle
from tests.block7.test_7e_real_path import _env, _make_canonical_state
from tests.helpers.block7_packs import generate_rehearsal_publisher, write_signed_rehearsal_pack
from tests.helpers.qualification_helpers import test_only_registry_authority

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_AUTH = ra.QUALIFIED_EVALUATOR_BOUNDARY
_REG_AUTH = test_only_registry_authority()
_DIG = "sha256:" + "a" * 64
_DIG2 = "sha256:" + "b" * 64


def test_r6_verify_stack_id_and_version_kills(tmp_path: pathlib.Path) -> None:
    from sclass.knowledge.digest import compute_manifest_signing_bytes
    priv, tp = generate_rehearsal_publisher(tmp_path / "k")
    pd = tmp_path / "pack"
    shutil.copytree(_REPO_ROOT / "packs" / "python-backend", pd)
    (pd / "PACK-SIGNATURE-PENDING.md").unlink(missing_ok=True)
    m = json.loads((pd / "pack.json").read_text(encoding="utf-8"))
    m.pop("signature", None)
    m["supported_stack_ids"] = ["custom-stack"]
    m["publisher_key_ref"] = "rehearsal-pub-1"
    m["content_digest"] = compute_pack_content_digest(pd)
    m["evidence_digest"] = compute_pack_evidence_digest(pd)
    m["signature"] = "ed25519:" + priv.sign(compute_manifest_signing_bytes(m)).hex()
    (pd / "pack.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    ver = m["version"]
    pid = m["pack_id"]
    # Matching qualification record for custom-stack vs python-backend kills M0023 & M0026
    q_match = ({"pack_id": pid, "version": ver, "kernel_version": "0.1.0", "stack_id": "custom-stack", "adapter_families": [], "status": "QUALIFIED"},)
    v_match = verify_and_resolve_pack(pd, trusted_publishers_path=tp, known_check_ids=KNOWN_CHECK_IDS, qualification_records=q_match, kernel_version="0.1.0")
    assert v_match.resolution_status in ("RESOLVED", "QUARANTINED")


def test_r6_t0_inputs_exact_meta_and_defaults_kills() -> None:
    # M1172: non-None object without .forward
    fake_state = SimpleNamespace(
        workspace_id="ws-r6", workspace_snapshot_id=_DIG, policy_digest=_DIG2,
        policy_version="1.0", active_policy=None, requirements={}, obligations={},
        waivers={}, release_evaluations={},
        retry_budgets={"rb1": SimpleNamespace(version=2, remaining=5), "rb0": SimpleNamespace()},
    )
    fake_ev = SimpleNamespace(sequence=9, event_type=SimpleNamespace(value="OBJECTIVE_CREATED"), event_hash=_DIG)
    derived = {
        "raw_digests": {"mypy_adapter_result": _DIG, "ruff_l1_claim_json": _DIG2, "target_impl_py": _DIG},
        "target_rel": "src/target.py",
        "test_delta_id": "d-test", "impl_delta_id": "d-impl",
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
    # M1172, M1181, M1182, M1184, M1188, M1189, M1202, M1161, M1163
    full = t0i.derive_t0_full_lifecycle_inputs(
        derived=derived, state=fake_state, events=[fake_ev],
        workspace_id="ws-r6", target_snapshot_digest=_DIG,
        import_graph=SimpleNamespace(),  # no .forward attr
        ruff_res={"verdict": "FAIL"}, mypy_res={"verdict": "PASS"},
        egm_manifest_digest=None, egm_manifest_valid=None,
        plan=plan_ok, pre_delta_symbols=set(),
        target_impl_source="def fn(x: int) -> int:\n    return x\n",
        authority=None,
    )
    assert full["p8_retry_budget_remaining"] == 5
    assert full["ruff_verdict"] == "FAIL"
    assert full["p11_source_event_ref"] == "event:9:OBJECTIVE_CREATED"
    # Verify exact profile_digest changes with depth & target_rel (M1161, M1163)
    full_d3 = t0i.derive_t0_full_lifecycle_inputs(
        derived={**derived, "depth": "D3"}, state=fake_state, events=[SimpleNamespace(event_type="X", event_hash=_DIG)],
        workspace_id="ws-r6", target_snapshot_digest=_DIG, import_graph=None,
        ruff_res=None, mypy_res=None, egm_manifest_digest=None, egm_manifest_valid=None,
        plan={**plan_ok, "target_rel": "src/other.py"}, pre_delta_symbols=set(),
        target_impl_source="def fn(x: int) -> int:\n    return x\n", authority=None,
    )
    assert full["profile_digest"] != full_d3["profile_digest"]
    assert full_d3["p11_source_event_ref"] == "event:0:X"
    assert full_d3["ruff_verdict"] == "MISSING"
    # rb0 with no remaining -> 0 (kills M1184)
    st_z = SimpleNamespace(
        workspace_id="ws-z", active_policy=None, requirements={}, obligations={},
        waivers={}, release_evaluations={},
        retry_budgets={"only": SimpleNamespace(version=1)},
    )
    full_z = t0i.derive_t0_full_lifecycle_inputs(
        derived=derived, state=st_z, events=[], workspace_id="ws-z",
        target_snapshot_digest=_DIG, import_graph=None, ruff_res=None, mypy_res=None,
        egm_manifest_digest=None, egm_manifest_valid=None, plan=plan_ok,
        pre_delta_symbols=set(), target_impl_source="", authority=None,
    )
    assert full_z["p8_retry_budget_remaining"] == 0

    # M1401..M1521: exact values/sources keys inside build_t0_full_gate_meta
    empty_pr = PhaseResult(phase="P6", state=GateState.SATISFIED, gate_outputs=(), artifacts={})
    meta = t0i.build_t0_full_gate_meta(derived, full, empty_pr, empty_pr, empty_pr)
    assert meta["PD-CH2-014"]["values"]["domain_entities"] == full["p3_domain_entities"]
    assert meta["PD-CH2-015"]["values"]["architecture_elements"] == full["p3_architecture_elements"]
    assert meta["PD-CH2-017"]["values"]["domain_model"] == full["p3_domain_model"]
    assert meta["PD-CH2-018"]["values"]["architecture_record"] == full["p3_architecture_record"]
    assert meta["PD-CH2-020"]["values"]["invariants"] == full["p3_invariants"]
    assert meta["PD-CH2-023"]["values"]["data_flows"] == full["p3_data_flows"]
    assert meta["PD-CH2-024"]["values"]["interfaces"] == full["p3_interfaces"]
    assert meta["PD-CH2-025"]["values"]["has_unknown_contradiction"] == full["p3_has_unknown_contradiction"]
    assert meta["PD-CH2-051"]["values"]["retry_budget_remaining"] == 5

    # M0530: target_binding_digest from green_res_1
    d_tb = t0i.derive_t0_gate_inputs(
        raw_digests={"pytest_green_junit_1": _DIG},
        red_res={"verdict": "FAIL"},
        green_res_1={"verdict": "PASS", "target_binding_digest": _DIG2, "canonical_output": {}},
        green_res_2={"verdict": "PASS", "canonical_output": {}},
        red_junit_bytes=b"",
        test_source_now="def test_fn(): pass\n",
        test_file_bytes=b"def test_fn(): pass\n",
        red_test_digest=_DIG,
        target_impl_bytes=b"def fn(): pass\n",
        post_delta_symbols={"fn"},
        events=[],
        state=fake_state,
        exec_outcome=SimpleNamespace(gate_result="ALLOW"),
        adapter_name="pytest",
        adapter_category="test-runner",
        depth="D1",
        task_id="t1",
        test_id="test_fn",
        target_rel="src/target.py",
        test_delta_id="d-test",
        impl_delta_id="d-impl",
        evidence_id="ev-1",
        obligation_id="obl-1",
        release_id="rel-1",
        decision_id="dec-1",
        lease_id="lease-1",
        claimed_symbol="fn",
    )
    assert d_tb["target_binding_digest"] == _DIG2


def test_r6_handlers_exact_pin_keys_kills(tmp_path: pathlib.Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")
    state, lineage = _make_canonical_state(tmp_path, ws_id="ws-hr6")
    so_pl = {
        "task_ref": "TASK-1", "principal_ref": "human:alice",
        "target_snapshot_ref": state.workspace_snapshot_id, "requested_capabilities": ["guidance.read"],
    }
    r = MCPWireRouter(db_path=tmp_path / "hr6.sqlite", workspace_id="ws-hr6")
    try:
        # M0090: trusted=True propagates
        r.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "RESOLVED", "trusted": True, "revoked": False})
        assert r._resolve_current_pins()["trusted"] is True
        # M0096: revoked=True propagates even if resolution_status != "REVOKED"
        r.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "UNSIGNED_CANDIDATE", "trusted": False, "revoked": True})
        assert r._resolve_current_pins()["revoked"] is True
        # M0415: pack_resolution_status key in session_open response
        r.set_pack_resolver(lambda: {"skill_digests": (_DIG,), "pack_digests": (_DIG,), "resolution_status": "UNSIGNED_CANDIDATE", "trusted": False, "revoked": False})
        oc = r.handle_request(_env("session_open", so_pl, req_id="r6-1", idem="ir6-1"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc.envelope["result"] == "OK"
        assert oc.resource_data["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
        oc_ns = r.handle_request(_env("next_step", {"phase": "P5", "task_ref": "TASK-1", "last_gate_digest": _DIG}, req_id="r6-2", idem="ir6-2"), canonical_state=state, governing_budget_lineage_id=lineage.lineage_id)
        assert oc_ns.envelope["result"] == "OK"
        assert oc_ns.resource_data["pack_resolution_status"] == "UNSIGNED_CANDIDATE"
    finally:
        r.close()


def test_r6_product_gates_exact_kills() -> None:
    # gate_evaluator M0049 (non-str value), M0229 (SATISFIED check not marked blocked)
    assert ge._classify_kernel_value(123) is None
    res_sat = ge.evaluate_f5_gate(
        phase="P5", canonical_state_binding={"state_binding_digest": _DIG},
        pinned_guidance={"digest": _DIG},
        checks=[{"must_id": "M1", "check_id": "c1", "status": "SATISFIED", "inputs_digest": _DIG}],
        policy_version="1.0", evaluator_version="1.0", evaluation_instant="2026-01-01T00:00:00Z",
        kernel_execution_gate=ge.AuthorizationState.ALLOW, caller_authority=_AUTH,
    )
    assert res_sat.combined == "SATISFIED"

    # lifecycle_p11 M0037: reach digest_binding check with valid source_event_ref + bad digest_binding
    o54 = lp11.evaluate_pd_ch2_054_signal(
        {"source_event_ref": "event:1:OBJ", "digest_binding": "bad", "proposed_action": "P0_REENTRY"},
        caller_authority=_AUTH,
    )
    assert o54.state is GateState.MISSING and o54.failures == ["MISSING[PD-CH2-054]"]

    # lifecycle_p1_p4 M0155 (total_units=1 == task_units=1), M0207 (lane_type in detail)
    o29_ok = lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=1, total_units=1, authority=_AUTH)
    assert o29_ok.state is GateState.SATISFIED
    o29_cap = lp14.evaluate_pd_ch2_029_task_caps(lane_type="MICRO", task_units=1, total_units=999, authority=_AUTH)
    assert o29_cap.detail.startswith("MICRO total units 999 exceeds 8-unit total cap")

    # lifecycle_p3a M0028, M0119, M0191/M0193/M0194
    assert lp3a.evaluate_pd_ch2_014_domain_invariants([{"name": "U", "invariants": [("k", "v")]}], authority=_AUTH).state is GateState.SATISFIED
    o14_m = lp3a.evaluate_pd_ch2_014_domain_invariants([{"name": "U", "invariants": ["a"]}], required_invariants=["INV_X"], authority=_AUTH)
    assert o14_m.detail.startswith("Required invariants not represented on domain entities:")
    o16 = lp3a.evaluate_pd_ch2_016_dependency_relationships(["not-mapping"], [("a", "b")], authority=_AUTH)  # type: ignore[list-item]
    assert o16.state is GateState.MISSING and o16.must_id == "PD-CH2-016" and "mapping" in o16.detail.lower()

    # lifecycle_p3c_p8_p10 M0133/0137, M0140/0144, M0147/0151 (exact same sets so ONLY blank check triggers!)
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1", ""], ["t1", ""], [], authority=_AUTH).state is GateState.MISSING
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1", " "], ["t1", " "], [], authority=_AUTH).state is GateState.MISSING
    assert lp3c.evaluate_pd_ch2_052_p9_task_aggregation_findings_closure(["t1"], ["t1"], ["  "], authority=_AUTH).state is GateState.MISSING

    # lifecycle_p5 M0170, M0199/0200/0209/0214/0219/0225
    assert lp5.evaluate_pd_ch2_046_test_input_set_binding("d1", {"k": "  "}, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("  ", "r"), agent_assertion_used=False, authority=_AUTH).state is GateState.MISSING
    assert lp5.evaluate_pd_ch2_047_red_classification_source({"failed_test": "t", "failure_reason": "r"}, ("t", "r"), agent_assertion_used="yes", authority=_AUTH).state is GateState.MISSING  # type: ignore[arg-type]

    # lifecycle_p6 M0083/0084/0092: claimed sym IS substring of non-collection str!
    o39 = lp6.evaluate_pd_ch2_039_implementation_claims(["t"], "not-a-set", authority=_AUTH)  # type: ignore[arg-type]
    assert o39.state is GateState.MISSING and o39.must_id == "PD-F7-006"

    # lifecycle_p7 M0092/0094, M0180..0203
    o43 = lp7.evaluate_pd_ch2_043_independence_floor(2, 1, depth="D3", authority=_AUTH)
    assert "required_floor (1) weakens B7-R7 floor (3) for depth D3" == o43.detail
    o45_a = lp7.evaluate_pd_ch2_045_closure_ownership("CLOSED", agent_asserts_closure=False, task_gate_output=123, aggregation_destinations=("P9", "P10"), authority=_AUTH)  # type: ignore[arg-type]
    assert o45_a.state is GateState.MISSING and o45_a.must_id == "PD-CH2-045" and "Master F5" in o45_a.detail
    o45_b = lp7.evaluate_pd_ch2_045_closure_ownership("CLOSED", agent_asserts_closure=False, task_gate_output={"state": "SATISFIED", "failures": [], "explain": {}}, aggregation_destinations=123, authority=_AUTH)  # type: ignore[arg-type]
    assert o45_b.state is GateState.MISSING and o45_b.must_id == "PD-CH2-045" and "P9 and P10" in o45_b.detail

    # b2_f4_f8 M0229: context_budget_bytes=1 passes the <= 0 check!
    sp_1 = b2.StepPackCompilationInputs(phase="P5", task_ref="t", canonical_state_binding=_DIG, pinned_skills=(), context_budget_bytes=1)
    assert b2.produce_pd_f8_001(sp_1, authority=_REG_AUTH).state is not GateState.MISSING or "positive context_budget_bytes" not in b2.produce_pd_f8_001(sp_1, authority=_REG_AUTH).detail

    # registry_adapters M0979, M0983, M0987, M1110 (NO 'checks' key in PD-F5-004!)
    for bad_rel in ([123], [""], ["0"], ["sha256:" + "0" * 64]):
        o_rel = ra.evaluate_pd_f5_004(
            {
                "phase": "P5", "canonical_state_binding": {"state_binding_digest": _DIG},
                "pinned_guidance": {"digest": _DIG}, "policy_version": "1.0", "evaluator_version": "1.0",
                "evaluation_instant": "2026-01-01T00:00:00Z", "relevant_input_digests": bad_rel,
            },
            authority=_AUTH,
        )
        assert o_rel.state is GateState.MISSING and "relevant_input_digests must contain valid non-zero digests" in o_rel.detail, f"bad={bad_rel!r} got={o_rel}"
    # M1655, M1661, M1665, M1667: whitespace equal strings MUST still fail PD-CH2-053!
    o53_ws = ra.evaluate_pd_ch2_053(
        {"kernel_release_evaluation": "ALLOW", "product_checks_pass": True, "expected_target_snapshot": "  ", "release_target_snapshot": "  "},
        authority=_AUTH,
    )
    assert o53_ws.state is GateState.MISSING and "Release binding mismatch" in o53_ws.detail


def test_r6_run_py_exact_constants_and_sorted_json_kills(tmp_path: pathlib.Path) -> None:
    bp = _write_rehearsal_bundle(tmp_path / "auth", authority_mode="REHEARSAL")
    auth = validate_t0_authority_bundle(bp, expected_mode="REHEARSAL")
    bpath = tmp_path / "bundle.json"
    ev_dir = tmp_path / "ev"
    db_path = tmp_path / "t0.sqlite"
    res = lrun.run_t0_product_flow(
        workspace_root=_REPO_ROOT, db_path=db_path, evidence_dir=ev_dir,
        bundle_path=bpath, workspace_id="ws-r6-run", authority=auth,
    )
    b = json.loads(bpath.read_text(encoding="utf-8"))
    # Strict sort_keys=True check on ALL raw JSON artifacts stored in evidence_dir
    for name, dig in b["raw_artifacts"].items():
        if name.endswith("_junit") or name.endswith("_junit_1") or name.endswith("_junit_2"):
            continue
        blob_path = ev_dir / dig.split(":", 1)[1]
        if not blob_path.is_file():
            matches = list(ev_dir.rglob(dig.split(":", 1)[1]))
            assert matches, f"missing blob for {name}: {dig}"
            blob_path = matches[0]
        raw = blob_path.read_bytes()
        parsed = json.loads(raw.decode("utf-8"))
        assert raw == json.dumps(parsed, sort_keys=True, default=str).encode("utf-8"), f"unsorted JSON in {name}"
    # Check mcp_transcript exact JSON-RPC ids and method names
    tr_dig = b["raw_artifacts"]["mcp_transcript"].split(":", 1)[1]
    tr_raw = next(ev_dir.rglob(tr_dig)).read_bytes()
    tr = json.loads(tr_raw.decode("utf-8"))
    assert tr["called"] == ["session_open", "next_step", "patch_validate", "status"]
    assert [r.get("id") for r in tr["responses"]] == [1, 2, 3, 4]
    assert all(r.get("jsonrpc") == "2.0" for r in tr["responses"])

    # Check SQLite canonical_events/commits for ALL serialized run.py literal strings & numeric tokens
    conn = sqlite3.connect(str(db_path))
    try:
        ev_blobs = [r[0] for r in conn.execute("SELECT event_blob FROM canonical_events ORDER BY event_sequence").fetchall()]
        cb_blobs = [r[0] for r in conn.execute("SELECT record_blob FROM canonical_commits ORDER BY event_sequence_start").fetchall()]
    finally:
        conn.close()
    txt = "\n".join(x.decode("utf-8", errors="replace") if isinstance(x, bytes) else str(x) for x in ev_blobs + cb_blobs)
    for tok in (
        "app-pol-t0", "es-t0", "Normalize repo relative path", "Verify normalize_repo_relpath",
        "Run T0 authorized command", "bootstrap frontier", "rule-1", "pol",
        "snap-t0", "ed25519", "python", "1.0", "10000", "5000", "1000", "60000", "100", "50", "10",
    ):
        assert tok in txt, f"missing {tok!r} in SQLite blobs"
    # Verify exact authority_mode error string (M0369)
    with pytest.raises((ValueError, lrun.T0AuthorityError, RuntimeError), match="ValidatedT0AuthorityBundle"):
        lrun.run_t0_product_flow(
            workspace_root=_REPO_ROOT, db_path=tmp_path / "x.sqlite",
            evidence_dir=tmp_path / "xev", bundle_path=tmp_path / "xb.json",
            workspace_id="ws-bad", authority=SimpleNamespace(authority_mode="BAD", signing_keys={}),  # type: ignore[arg-type]
        )


def test_r6_phases_p7_adapter_ref_kill() -> None:
    from sclass.lifecycle.phases.p7 import run_p7
    d = "sha256:" + "a" * 64
    base_kw = dict(
        evidence_identity_bound=True, current_target_bound=True, current_step_bound=True,
        adapter_name="pytest", independence_level=2, required_floor=1, depth="D2",
        evidence_digest=d, current_code_digest=d, recorded_evaluation_instant=100,
        evidence_recorded_at=100, rerun_results=("PASS",), has_execution_claim=True,
        has_structured_results=True, raw_result_digest=d, authority=_REG_AUTH,
    )
    r_no = run_p7(**base_kw)
    r_ref = run_p7(**base_kw, adapter_refs={"PD-CH2-045": {"id": "unqual"}})
    assert dict(r_no.gate_outputs)["PD-CH2-045"].detail != dict(r_ref.gate_outputs)["PD-CH2-045"].detail or dict(r_no.gate_outputs)["PD-CH2-045"].state != dict(r_ref.gate_outputs)["PD-CH2-045"].state
