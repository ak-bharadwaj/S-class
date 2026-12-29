"""Unit tests for src/sclass/lifecycle/run.py thin gate wrapper & _require_applied."""
from __future__ import annotations

import pathlib
import sys
from types import SimpleNamespace

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (_ROOT / "10-CONFORMANCE", _ROOT / "20-RUNTIME"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sclass_runtime_v6_0_1 as R  # noqa: E402
import sclass_semantics_v6_0_1 as S  # noqa: E402

from sclass.lifecycle.collectors.digests import digest_bytes
from sclass.lifecycle.t0_plan import load_t0_plan
from sclass.lifecycle.run import (
    _T0_DECISION_ID,
    _T0_EVIDENCE_ID,
    _T0_IMPL_DELTA_ID,
    _T0_LEASE_ID,
    _T0_OBLIGATION_ID,
    _T0_RELEASE_ID,
    _T0_TEST_DELTA_ID,
    _require_applied,
    evaluate_t0_gates_from_artifacts,
)


def test_require_applied_accepts_and_raises() -> None:
    ok = SimpleNamespace(disposition=R.RuntimeDisposition.APPLIED)
    assert _require_applied(ok, "op-ok") is ok
    bad = SimpleNamespace(disposition=R.RuntimeDisposition.DENIED)
    with pytest.raises(RuntimeError, match="op-bad"):
        _require_applied(bad, "op-bad")


def test_evaluate_t0_gates_distinguishes_digests_and_detects_green_test_change(tmp_path: pathlib.Path) -> None:
    test_f = tmp_path / "test_target.py"
    test_f.write_text("from t0_target import normalize_repo_relpath\ndef test_norm():\n    assert normalize_repo_relpath('a//b') == 'a/b'\n", encoding="utf-8")
    red_test_dig = digest_bytes(test_f.read_bytes())
    target_f = tmp_path / "t0_target.py"
    target_f.write_text("def normalize_repo_relpath(raw: str) -> str:\n    return raw.replace('//', '/')\n", encoding="utf-8")
    red_xml = b'<testsuite tests="1" failures="1"><testcase classname="test_target" name="test_norm"><failure type="AssertionError">x</failure></testcase></testsuite>'
    g1_out = {"total": 1, "failed_ids": [], "error_ids": [], "skipped": 0, "valid_red": False}
    raw_digs = {
        "pytest_red_junit": digest_bytes(red_xml),
        "pytest_green_junit_1": digest_bytes(b"green-xml-1"),
        "pytest_green_junit_2": digest_bytes(b"green-xml-2"),
        "t0_red_result": digest_bytes(b"red-res"),
        "t0_green_result_1": digest_bytes(b"g1-res"),
        "t0_green_result_2": digest_bytes(b"g2-res"),
        "t0_exec_outcome": digest_bytes(b"exec"),
    }
    st = SimpleNamespace(
        authorization_decisions={_T0_DECISION_ID: SimpleNamespace(decision=S.AuthorizationState.ALLOW)},
        leases={_T0_LEASE_ID: object()},
        verified_deltas={_T0_IMPL_DELTA_ID: SimpleNamespace(delta_digest=digest_bytes(b"delta"))},
        evidence={_T0_EVIDENCE_ID: SimpleNamespace(verdict="SATISFIED")},
        obligations=SimpleNamespace(_obligations={_T0_OBLIGATION_ID: SimpleNamespace(status="SATISFIED", satisfied_by=_T0_EVIDENCE_ID)}),
        release_evaluations={_T0_RELEASE_ID: SimpleNamespace(verdict="READY")},
        active_policy=None,
    )
    evs = [
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id=_T0_TEST_DELTA_ID, event_sequence=5),
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id=_T0_IMPL_DELTA_ID, event_sequence=6),
    ]
    phases_ok, recs_ok, _ = evaluate_t0_gates_from_artifacts(
        raw_digests=raw_digs,
        red_res={"verdict": "FAIL", "reason": "junit_failures"},
        green_res_1={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        green_res_2={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        red_junit_bytes=red_xml,
        test_file_path=test_f,
        red_test_digest=red_test_dig,
        target_impl_path=target_f,
        events=evs,
        state=st,
        exec_outcome=SimpleNamespace(gate_result="EXECUTED", observation_id="obs-1", work_result=None),
        authority_mode="REHEARSAL",
        workspace_id="ws-t0",
        target_snapshot_digest=digest_bytes(target_f.read_bytes()),
        plan=load_t0_plan(),
        recorded_evaluation_instant=1_000,
    )
    by_mid_ok = {r["must_id"]: r for r in recs_ok}
    d_code = by_mid_ok["PD-CH2-044"]["inputs"]["current_code_digest"]
    d_ev = by_mid_ok["PD-CH2-044"]["inputs"]["evidence_digest"]
    d_raw = by_mid_ok["PD-CH4-002"]["inputs"]["raw_result_digest"]
    assert len({d_code, d_ev, d_raw}) == 3
    assert by_mid_ok["PD-CH2-048"]["inputs"]["p6_modifies_test_input_set"] is False
    r7_ok = {p.phase: p for p in phases_ok}["P7"]
    assert r7_ok.artifacts["test_input_set_match"] is True

    # Mutate the green test file after the red run -> P6/P7 detect modification
    test_f.write_text("from t0_target import normalize_repo_relpath\ndef test_norm():\n    assert True\n", encoding="utf-8")
    phases_mod, recs_mod, _ = evaluate_t0_gates_from_artifacts(
        raw_digests=raw_digs,
        red_res={"verdict": "FAIL", "reason": "junit_failures"},
        green_res_1={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        green_res_2={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        red_junit_bytes=red_xml,
        test_file_path=test_f,
        red_test_digest=red_test_dig,
        target_impl_path=target_f,
        events=evs,
        state=st,
        exec_outcome=SimpleNamespace(gate_result="EXECUTED", observation_id="obs-1", work_result=None),
        authority_mode="REHEARSAL",
        workspace_id="ws-t0",
        target_snapshot_digest=digest_bytes(target_f.read_bytes()),
        plan=load_t0_plan(),
        recorded_evaluation_instant=1_000,
    )
    by_mid_mod = {r["must_id"]: r for r in recs_mod}
    assert by_mid_mod["PD-CH2-048"]["inputs"]["p6_modifies_test_input_set"] is True
    r7_mod = {p.phase: p for p in phases_mod}["P7"]
    assert r7_mod.artifacts["test_input_set_match"] is False


def test_evaluate_t0_gates_uses_supplied_import_graph(tmp_path: pathlib.Path) -> None:
    """Kill run.py M0085 (import_graph is not None)."""
    target_f = tmp_path / "t0_target.py"
    target_f.write_text("def normalize_repo_relpath(p: str) -> str:\n    return p.strip()\n", encoding="utf-8")
    test_f = tmp_path / "test_t0.py"
    test_src = "from t0_target import normalize_repo_relpath\ndef test_norm():\n    assert normalize_repo_relpath('a') == 'a'\n"
    test_f.write_text(test_src, encoding="utf-8")
    red_xml = b'<testsuite tests="1" failures="1" errors="0" skipped="0"><testcase classname="test_t0" name="test_norm"><failure type="AssertionError">bad</failure></testcase></testsuite>'
    g1_out = {"junit_xml": '<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase classname="test_t0" name="test_norm"/></testsuite>'}
    red_test_dig = digest_bytes(test_src.encode("utf-8"))
    raw_digs = {
        "pytest_red_junit": digest_bytes(red_xml),
        "pytest_green_junit_1": digest_bytes(g1_out["junit_xml"].encode("utf-8")),
        "pytest_green_junit_2": digest_bytes(g1_out["junit_xml"].encode("utf-8")),
        "t0_red_result": digest_bytes(b"r"),
        "t0_green_result_1": digest_bytes(b"g1"),
        "t0_green_result_2": digest_bytes(b"g2"),
        "t0_exec_outcome": digest_bytes(b"exec"),
    }
    st = SimpleNamespace(
        authorization_decisions={_T0_DECISION_ID: SimpleNamespace(decision=S.AuthorizationState.ALLOW)},
        leases={_T0_LEASE_ID: object()},
        verified_deltas={_T0_IMPL_DELTA_ID: SimpleNamespace(delta_digest=digest_bytes(b"delta"))},
        evidence={_T0_EVIDENCE_ID: SimpleNamespace(verdict="SATISFIED")},
        obligations=SimpleNamespace(_obligations={_T0_OBLIGATION_ID: SimpleNamespace(status="SATISFIED", satisfied_by=_T0_EVIDENCE_ID)}),
        release_evaluations={_T0_RELEASE_ID: SimpleNamespace(verdict="READY")},
        active_policy=None,
    )
    evs = [
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id=_T0_TEST_DELTA_ID, event_sequence=5),
        SimpleNamespace(event_type=R.EventType.VERIFIED_WORKSPACE_DELTA_RECORDED, aggregate_id=_T0_IMPL_DELTA_ID, event_sequence=6),
    ]
    custom_graph = SimpleNamespace(forward={"m1.py": ["m2.py"], "m2.py": [], "m3.py": []}, impacted_by=lambda _mods: ())
    _, recs, _ = evaluate_t0_gates_from_artifacts(
        raw_digests=raw_digs,
        red_res={"verdict": "FAIL", "reason": "junit_failures"},
        green_res_1={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        green_res_2={"verdict": "PASS", "adapter_digest": digest_bytes(b"ad"), "canonical_output": g1_out},
        red_junit_bytes=red_xml,
        test_file_path=test_f,
        red_test_digest=red_test_dig,
        target_impl_path=target_f,
        events=evs,
        state=st,
        exec_outcome=SimpleNamespace(gate_result="EXECUTED", observation_id="obs-1", work_result=None),
        authority_mode="REHEARSAL",
        workspace_id="ws-t0",
        target_snapshot_digest=digest_bytes(target_f.read_bytes()),
        plan=load_t0_plan(),
        import_graph=custom_graph,
        recorded_evaluation_instant=1_000,
    )
    by_mid = {r["must_id"]: r for r in recs}
    assert len(by_mid["PD-CH2-031"]["inputs"]["graph_edges"]) == 3
