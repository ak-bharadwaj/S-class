"""X3 Session S3: Exact-outcome mutation-kill & branch-closure tests for sclass.qualification.conformance_runner."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

from sclass.config.canonical import PROTOCOL_VERSION
from sclass.qualification import conformance_runner as cr

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = REPO_ROOT / "src" / "sclass" / "qualification" / "conformance_runner.py"
DIG_A = "a" * 64
DIG_B = "b" * 64


def _make_resp(req: dict[str, object], *, verdict: str = "PASS", result_id: str | None = None, **overrides: object) -> dict[str, object]:
    rid = result_id or f"res-{req['request_id']}"
    resp: dict[str, object] = {
        "protocol_version": PROTOCOL_VERSION,
        "request_id": req["request_id"],
        "result_id": rid,
        "adapter_id": req["adapter_id"],
        "adapter_version": "1.0.0",
        "adapter_digest": DIG_A,
        "category": req["category"],
        "input_digest": req["input_digest"],
        "verdict": verdict,
        "capabilities": [req["category"]],
        "canonical_output": {"ok": True},
        "resource_usage": {"latency_s": 0.05, "cpu_s": 0.1, "memory_bytes": 100, "tokens": 10},
    }
    resp.update(overrides)
    return resp


def _write_fixture_adapter(path: pathlib.Path, *, behavior: str = "ok") -> list[str]:
    script = f"""
import json, sys
raw = sys.stdin.read()
try:
    req = json.loads(raw)
except Exception:
    print(json.dumps({{
        "protocol_version": "1.0",
        "request_id": "bad",
        "result_id": "res-bad",
        "adapter_id": "adp",
        "adapter_version": "1.0.0",
        "adapter_digest": {DIG_A!r},
        "category": "schema validators",
        "input_digest": "{'0'*64}",
        "verdict": "FAIL",
        "capabilities": ["schema validators"],
        "canonical_output": {{}},
        "resource_usage": {{"cpu_s": 0.0, "memory_bytes": 0, "tokens": 0}},
    }}))
    sys.exit(0)
t = req.get("test_name")
p = req.get("payload") or {{}}
verdict = "PASS"
if req.get("protocol_version") != "1.0" or p.get("simulate_fault"):
    verdict = "FAIL"
if p.get("expect_fail"):
    verdict = "FAIL"
behavior = {behavior!r}
if behavior == "crash":
    sys.exit(3)
if behavior == "partial":
    print("line1")
    print("line2")
    sys.exit(0)
if behavior == "bad_json":
    print("{{not-json")
    sys.exit(0)
if behavior == "non_obj":
    print("[]")
    sys.exit(0)
if behavior == "req_mismatch":
    req_id = "WRONG"
else:
    req_id = req["request_id"]
in_dig = "WRONG" if behavior == "dig_mismatch" else req["input_digest"]
cat = "type checkers" if behavior == "cat_mismatch" else req["category"]
cpu = 999.0 if behavior == "exhaust" else 0.1
res_id = "DUP" if behavior == "dup" else f"res-{{req['request_id']}}"
ver = "9.9.9" if behavior == "id_mismatch" else "1.0.0"
canon_out = {{"bad": 1}} if (behavior == "diff_fail" and t == "A2_differential_result_detection") else {{"ok": True}}
resp = {{
    "protocol_version": "1.0",
    "request_id": req_id,
    "result_id": res_id,
    "adapter_id": req["adapter_id"],
    "adapter_version": ver,
    "adapter_digest": {DIG_A!r},
    "category": cat,
    "input_digest": in_dig,
    "verdict": verdict,
    "capabilities": [req["category"]],
    "canonical_output": canon_out,
    "resource_usage": {{"cpu_s": cpu, "memory_bytes": 100, "tokens": 10}},
}}
print(json.dumps(resp))
"""
    path.write_text(script, encoding="utf-8")
    return [sys.executable, str(path)]


def test_conformance_runner_import_time_constants_and_probe() -> None:
    expected_schema = REPO_ROOT / "src/sclass/qualification/schemas/adapter_protocol_v1.json"
    assert cr.SCHEMA_PATH == expected_schema
    assert cr.ConformanceVerdict.QUALIFIED.value == "QUALIFIED"
    assert cr.ConformanceVerdict.UNQUALIFIED.value == "UNQUALIFIED"
    flags = cr.ConformanceCheckFlags()
    assert all(getattr(flags, f) is True for f in cr.ConformanceCheckFlags.__dataclass_fields__)

    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    code = (
        "import sclass.qualification.conformance_runner as cr\n"
        "assert cr.ConformanceVerdict.QUALIFIED.value == 'QUALIFIED'\n"
        "assert cr.ConformanceVerdict.UNQUALIFIED.value == 'UNQUALIFIED'\n"
        "f = cr.ConformanceCheckFlags()\n"
        "assert all(getattr(f, k) is True for k in cr.ConformanceCheckFlags.__dataclass_fields__)\n"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"

    probe_name = "_sclass_conformance_runner_cov_probe"
    spec = importlib.util.spec_from_file_location(probe_name, MOD_PATH)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    sys.modules[probe_name] = probe
    try:
        spec.loader.exec_module(probe)
        assert probe.SCHEMA_PATH == expected_schema
    finally:
        sys.modules.pop(probe_name, None)


def test_invoke_adapter_process_all_error_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    _, resp_val = cr._build_validators()
    limits = dict(cr.DEFAULT_RESOURCE_LIMITS)
    flags = cr.ConformanceCheckFlags()
    req = {
        "protocol_version": PROTOCOL_VERSION,
        "request_id": "req-1",
        "test_name": "capability_discovery",
        "adapter_id": "adp",
        "category": "schema validators",
        "input_digest": "a" * 64,
        "resource_limits": limits,
        "payload": {"query": "capabilities"},
    }

    # Timeout
    monkeypatch.setattr(
        cr.subprocess,
        "run",
        lambda *a, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd="x", timeout=1)),
    )
    r_tmo = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_tmo["status"], r_tmo["reason"], r_tmo["verdict"]) == ("MISSING", "TIMEOUT", "MISSING")

    # Generic invoke error
    monkeypatch.setattr(
        cr.subprocess,
        "run",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("boom")),
    )
    r_err = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_err["status"], r_err["reason"], r_err["verdict"]) == ("MISSING", "INVOKE_ERROR:OSError", "MISSING")

    # Crash rc!=0
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 7, "", ""))
    r_crash = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_crash["status"], r_crash["reason"], r_crash["verdict"]) == ("MISSING", "CRASH:rc=7", "MISSING")

    # Partial/duplicate frame
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, "a\nb\n", ""))
    r_part = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert r_part["reason"] == "PARTIAL_OR_DUPLICATE_FRAME"

    # Malformed JSON & non-object JSON
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, "{bad\n", ""))
    assert cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)["reason"] == "MALFORMED_RESPONSE_JSON"
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, "[]\n", ""))
    assert cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)["reason"] == "MALFORMED_RESPONSE_NON_OBJECT"

    # Schema failure, request_id/input_digest/category mismatch, resource exhaustion
    no_schema_flags = cr.ConformanceCheckFlags(enforce_strict_schema=False)
    for bad_kw, expected_reason in [
        ({"request_id": "WRONG"}, "REQUEST_ID_MISMATCH"),
        ({"input_digest": "b" * 64}, "INPUT_DIGEST_MISMATCH"),
        ({"category": "type checkers"}, "CATEGORY_MISMATCH"),
        ({"resource_usage": {"latency_s": 0.05, "cpu_s": 999.0, "memory_bytes": 1, "tokens": 1}}, "RESOURCE_EXHAUSTION"),
    ]:
        payload = json.dumps(_make_resp(req, **bad_kw)) + "\n"
        monkeypatch.setattr(cr.subprocess, "run", lambda *a, p=payload, **kw: subprocess.CompletedProcess(["x"], 0, p, ""))
        r = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
        assert r["reason"] == expected_reason

    bad_schema = json.dumps({"not_valid": True}) + "\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, bad_schema, ""))
    r_sch = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert r_sch["reason"].startswith("MALFORMED_RESPONSE_SCHEMA:")
    # With enforce_strict_schema=False it returns OK
    assert cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=no_schema_flags)["status"] == "OK"


def test_run_conformance_suite_all_paths(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fix = cr.ReferenceFixture("f1", {"x": 1}, "PASS", {"ok": True})
    fix_fail = cr.ReferenceFixture("f2", {"expect_fail": True}, "FAIL", {"ok": True})

    # Invalid category & invalid limits
    r_lim = cr.run_conformance_suite(
        command=[sys.executable],
        adapter_id="adp",
        adapter_version="1.0.0",
        adapter_digest=DIG_A,
        category="security/supply-chain",
        reference_fixtures=[],
        resource_limits={},
    )
    assert r_lim.verdict == cr.ConformanceVerdict.UNQUALIFIED
    assert any(f.startswith("UNDECLARED_OR_EXTENSION_CATEGORY:") for f in r_lim.failure_reasons)
    assert "MISSING_RESOURCE_LIMITS" in r_lim.failure_reasons

    # Helper mocked subprocess runner so suite runs in <10ms
    def _run_with_behavior(behavior: str, *, fixtures: list[cr.ReferenceFixture] | None = None, **extra: object) -> cr.ConformanceSuiteResult:
        def _fake_run(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
            if behavior == "crash":
                return subprocess.CompletedProcess(cmd, 2, "", "")
            if behavior == "partial":
                return subprocess.CompletedProcess(cmd, 0, "a\nb\n", "")
            if behavior == "exhaust":
                req = json.loads(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, resource_usage={"latency_s": 0.05, "cpu_s": 999.0, "memory_bytes": 1, "tokens": 1})) + "\n", "")
            if behavior == "timeout":
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)
            try:
                req = json.loads(input)
            except Exception:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({
                    "protocol_version": PROTOCOL_VERSION, "request_id": "bad", "result_id": "res-bad",
                    "adapter_id": "adp", "adapter_version": "1.0.0", "adapter_digest": DIG_A,
                    "category": "schema validators", "input_digest": "0" * 64, "verdict": "FAIL",
                    "capabilities": ["schema validators"], "canonical_output": {},
                    "resource_usage": {"latency_s": 0.0, "cpu_s": 0.0, "memory_bytes": 0, "tokens": 0},
                }) + "\n", "")
            t = req.get("test_name")
            p = req.get("payload") or {}
            verdict = "FAIL" if (req.get("protocol_version") != PROTOCOL_VERSION or p.get("simulate_fault") or p.get("expect_fail")) else "PASS"
            ov: dict[str, object] = {}
            if behavior == "diff_fail" and t == "A2_differential_result_detection":
                ov["canonical_output"] = {"ok": False}
            if behavior == "rep_fail" and req.get("request_id") == "req-replacement":
                verdict = "FAIL"
            return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, verdict=verdict, **ov)) + "\n", "")
        monkeypatch.setattr(cr.subprocess, "run", _fake_run)
        return cr.run_conformance_suite(
            command=["fake-adapter"],
            adapter_id="adp",
            adapter_version="1.0.0",
            adapter_digest=DIG_A,
            category="schema validators",
            reference_fixtures=[fix, fix_fail] if fixtures is None else fixtures,
            **extra,  # type: ignore[arg-type]
        )

    # Full QUALIFIED including replacement command and prior digest match
    r_ok = _run_with_behavior(
        "ok",
        prior_evidence_adapter_digest=DIG_A,
        replacement_command=["fake-rep"],
        replacement_adapter_id="adp2",
        replacement_adapter_version="2.0.0",
        replacement_adapter_digest=DIG_B,
    )
    assert r_ok.verdict == cr.ConformanceVerdict.QUALIFIED
    assert r_ok.frozen_results["replacement"] == {"result": "PASS"}
    assert r_ok.additional_results["A3_stale_evidence_invalidation_after_adapter_change"] == {"result": "PASS"}
    rep_dict = r_ok.to_report_dict()
    assert rep_dict["runner_id"] == "sclass.qualification.conformance_runner.v1"
    assert rep_dict["protocol_version"] == PROTOCOL_VERSION
    assert rep_dict["verdict"] == "QUALIFIED"

    # Empty fixtures -> NO_REFERENCE_FIXTURES + NO_A1_OUTPUT_FOR_DIFFERENTIAL
    r_empty = _run_with_behavior("ok", fixtures=[])
    assert r_empty.verdict == cr.ConformanceVerdict.UNQUALIFIED
    assert "NO_REFERENCE_FIXTURES" in r_empty.additional_results["A1_reference_fixture_conformance"]["detail"]
    assert "NO_A1_OUTPUT_FOR_DIFFERENTIAL" in r_empty.additional_results["A2_differential_result_detection"]["detail"]

    # Replacement failure
    r_rep_fail = _run_with_behavior(
        "rep_fail",
        replacement_command=["fake-rep"],
        replacement_adapter_id="adp2",
        replacement_adapter_version="2.0.0",
        replacement_adapter_digest=DIG_B,
    )
    assert r_rep_fail.frozen_results["replacement"]["result"] == "FAIL"

    # Differential disagreement
    r_diff = _run_with_behavior("diff_fail")
    assert "DIFFERENTIAL_DISAGREEMENT:" in r_diff.additional_results["A2_differential_result_detection"]["detail"]

    # Crash, partial, exhaust, timeout
    assert _run_with_behavior("crash").frozen_results["crash"]["result"] == "FAIL"
    assert _run_with_behavior("partial").frozen_results["partial_output"]["result"] == "FAIL"
    assert _run_with_behavior("exhaust").frozen_results["resource_exhaustion"]["result"] == "FAIL"
    assert _run_with_behavior("timeout").frozen_results["timeout"]["result"] == "FAIL"

    # Stale prior digest
    r_stale = _run_with_behavior("ok", prior_evidence_adapter_digest=DIG_B)
    assert r_stale.additional_results["A3_stale_evidence_invalidation_after_adapter_change"]["result"] == "FAIL"

    # Check A3 oracle when disabled
    r_no_a3 = _run_with_behavior("ok", check_flags=cr.ConformanceCheckFlags(enforce_a3_digest_pinning=False))
    assert r_no_a3.additional_results["A3_stale_evidence_invalidation_after_adapter_change"]["detail"] == "CHECK_DISABLED"

    # A2 secondary invoke failure (L432)
    def _fail_a2_run(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
        try:
            req = json.loads(input)
        except Exception:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        if req.get("test_name") == "A2_differential_result_detection":
            return subprocess.CompletedProcess(cmd, 1, "", "")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req)) + "\n", "")
    monkeypatch.setattr(cr.subprocess, "run", _fail_a2_run)
    r_a2_fail = cr.run_conformance_suite(
        command=["fake"], adapter_id="adp", adapter_version="1.0.0", adapter_digest=DIG_A,
        category="schema validators", reference_fixtures=[fix],
    )
    assert "SECONDARY_INVOKE_FAILED:" in r_a2_fail.additional_results["A2_differential_result_detection"]["detail"]

    # A2 synthetic oracle failure (L451) & A3 oracle failure (L472) via monkeypatch
    def _ok_run(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
        try:
            req = json.loads(input)
        except Exception:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req)) + "\n", "")
    monkeypatch.setattr(cr.subprocess, "run", _ok_run)
    monkeypatch.setattr(cr, "detect_differential_disagreement", lambda *a, **kw: (True, "forced"))
    monkeypatch.setattr(cr, "check_stale_evidence", lambda *a, **kw: (True, "forced"))
    r_oracles = cr.run_conformance_suite(
        command=["fake"], adapter_id="adp", adapter_version="1.0.0", adapter_digest=DIG_A,
        category="schema validators", reference_fixtures=[fix],
    )
    assert "DIFFERENTIAL_ORACLE_FAILED_TO_DETECT_MISMATCH" in r_oracles.additional_results["A2_differential_result_detection"]["detail"]
    assert r_oracles.additional_results["A3_stale_evidence_invalidation_after_adapter_change"]["detail"] == "A3_ORACLE_FAILED_TO_INVALIDATE"
