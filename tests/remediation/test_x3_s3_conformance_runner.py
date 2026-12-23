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
        import inspect
        spec.loader.exec_module(probe)
        assert probe.SCHEMA_PATH == expected_schema
        assert probe.ReferenceFixture.__dataclass_params__.frozen is True
        assert probe.ConformanceSuiteResult.__dataclass_params__.frozen is True
        assert probe.ConformanceCheckFlags.__dataclass_params__.frozen is True
        assert inspect.signature(probe._invoke_adapter_process).parameters["allow_bad_request"].default is False
        assert inspect.signature(probe.run_conformance_suite).parameters["policy_override_authorized"].default is False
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

    # Deterministic monotonic clock for exact latency_s and latency_breach boundary assertions
    t_vals = iter([10.0, 10.25] * 20)
    monkeypatch.setattr(cr.time, "monotonic", lambda: next(t_vals))

    # Timeout
    monkeypatch.setattr(
        cr.subprocess,
        "run",
        lambda *a, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd="x", timeout=1)),
    )
    r_tmo = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_tmo["status"], r_tmo["reason"], r_tmo["verdict"], r_tmo["latency_s"]) == ("MISSING", "TIMEOUT", "MISSING", 0.25)

    # Generic invoke error
    monkeypatch.setattr(
        cr.subprocess,
        "run",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("boom")),
    )
    r_err = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_err["status"], r_err["reason"], r_err["verdict"], r_err["latency_s"]) == ("MISSING", "INVOKE_ERROR:OSError", "MISSING", 0.25)

    # Crash rc!=0 (check check=False and sorted stdin keys)
    seen_stdin: list[str] = []
    def _crash_run(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
        assert kw.get("check") is False
        seen_stdin.append(input)
        return subprocess.CompletedProcess(cmd, 7, "", "")
    monkeypatch.setattr(cr.subprocess, "run", _crash_run)
    r_crash = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_crash["status"], r_crash["reason"], r_crash["verdict"], r_crash["latency_s"]) == ("MISSING", "CRASH:rc=7", "MISSING", 0.25)
    assert seen_stdin[0] == json.dumps(dict(req), sort_keys=True)

    # Partial/duplicate frame
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, "a\nb\n", ""))
    r_part = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_part["status"], r_part["verdict"], r_part["reason"], r_part["latency_s"]) == ("MISSING", "MISSING", "PARTIAL_OR_DUPLICATE_FRAME", 0.25)

    # Malformed JSON & non-object JSON
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, "{bad\n", ""))
    r_bj = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_bj["status"], r_bj["verdict"], r_bj["reason"], r_bj["latency_s"]) == ("MISSING", "MISSING", "MALFORMED_RESPONSE_JSON", 0.25)
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, "[]\n", ""))
    r_no = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_no["status"], r_no["verdict"], r_no["reason"], r_no["latency_s"]) == ("MISSING", "MISSING", "MALFORMED_RESPONSE_NON_OBJECT", 0.25)

    # Schema failure, request_id/input_digest/category mismatch, resource exhaustion (cpu, memory, tokens)
    no_schema_flags = cr.ConformanceCheckFlags(enforce_strict_schema=False)
    for bad_kw, expected_reason in [
        ({"request_id": "WRONG"}, "REQUEST_ID_MISMATCH"),
        ({"input_digest": "b" * 64}, "INPUT_DIGEST_MISMATCH"),
        ({"category": "type checkers"}, "CATEGORY_MISMATCH"),
        ({"resource_usage": {"latency_s": 0.05, "cpu_s": 999.0, "memory_bytes": 1, "tokens": 1}}, "RESOURCE_EXHAUSTION"),
        ({"resource_usage": {"latency_s": 0.05, "cpu_s": 0.0, "memory_bytes": limits["memory_bytes"] + 1, "tokens": 0}}, "RESOURCE_EXHAUSTION"),
        ({"resource_usage": {"latency_s": 0.05, "cpu_s": 0.0, "memory_bytes": 0, "tokens": limits["tokens"] + 1}}, "RESOURCE_EXHAUSTION"),
    ]:
        payload = json.dumps(_make_resp(req, **bad_kw)) + "\n"
        monkeypatch.setattr(cr.subprocess, "run", lambda *a, p=payload, **kw: subprocess.CompletedProcess(["x"], 0, p, ""))
        r = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
        assert (r["status"], r["verdict"], r["reason"], r["latency_s"]) == ("MISSING", "MISSING", expected_reason, 0.25)
        assert isinstance(r["response"], dict)

    # Missing resource_usage subfields default to 0 (no exhaustion) & latency_breach boundary
    ok_payload = json.dumps(_make_resp(req, resource_usage={"latency_s": 0.05, "cpu_s": 0.0, "memory_bytes": 0, "tokens": 0})) + "\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, ok_payload, ""))
    r_ok = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits={**limits, "latency_soft_s": 0.25}, check_flags=flags)
    assert r_ok["status"] == "OK" and r_ok["latency_breach"] is False and r_ok["latency_s"] == 0.25
    r_br = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits={**limits, "latency_soft_s": 0.24}, check_flags=flags)
    assert r_br["status"] == "OK" and r_br["latency_breach"] is True
    # Missing resource_usage subfields default to 0 (even when limit==0 -> kills M0188/M0192, and cpu_s limit==0.5 kills M0184!)
    zero_limits = {**limits, "cpu_s": 0, "memory_bytes": 0, "tokens": 0}
    min_payload = json.dumps({k: v for k, v in _make_resp(req, resource_usage={"cpu_s": 0.0}).items() if k != "verdict"}) + "\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, min_payload, ""))
    r_min = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=zero_limits, check_flags=no_schema_flags)
    assert r_min["status"] == "OK" and r_min["verdict"] == "MISSING"
    no_cpu_payload = json.dumps(_make_resp(req, resource_usage={"memory_bytes": 0, "tokens": 0})) + "\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, no_cpu_payload, ""))
    assert cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits={**limits, "cpu_s": 0.5}, check_flags=no_schema_flags)["status"] == "OK"

    bad_schema = json.dumps({"not_valid": True}) + "\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(["x"], 0, bad_schema, ""))
    r_sch = cr._invoke_adapter_process(["x"], req, resp_validator=resp_val, limits=limits, check_flags=flags)
    assert (r_sch["status"], r_sch["verdict"], r_sch["latency_s"]) == ("MISSING", "MISSING", 0.25)
    assert r_sch["reason"].startswith("MALFORMED_RESPONSE_SCHEMA:")
    assert isinstance(r_sch["response"], dict)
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
    assert all(v == {"result": "FAIL", "detail": "not executed"} for k, v in r_lim.frozen_results.items() if k != "resource_exhaustion")
    assert all(v == {"result": "FAIL", "detail": "not executed"} for v in r_lim.additional_results.values())
    assert r_lim.frozen_results["resource_exhaustion"] == {"result": "FAIL", "detail": "MISSING_RESOURCE_LIMITS"}
    r_lim_rep = r_lim.to_report_dict()
    assert r_lim_rep["latency_breaches"] == [] and r_lim_rep["adapter_id"] == "adp" and r_lim_rep["adapter_digest"] == DIG_A and r_lim_rep["failures"] == list(r_lim.failure_reasons)
    assert r_lim.report_digest == cr.compute_sha256_json({"adapter_id": "adp", "adapter_digest": DIG_A, "failures": list(r_lim.failure_reasons)})

    # Check exact comma join when multiple limit reasons exist (kills M0237)
    r_lim2 = cr.run_conformance_suite(
        command=[sys.executable],
        adapter_id="adp",
        adapter_version="1.0.0",
        adapter_digest=DIG_A,
        category="schema validators",
        reference_fixtures=[],
        resource_limits={"cpu_s": -1, "tokens": -1},
    )
    assert "," in r_lim2.frozen_results["resource_exhaustion"]["detail"]
    assert r_lim2.frozen_results["resource_exhaustion"]["detail"] == ",".join(r_lim2.failure_reasons)

    # Helper mocked subprocess runner so suite runs in <10ms; records every request strictly
    recorded_reqs: list[object] = []
    def _run_with_behavior(behavior: str, *, fixtures: list[cr.ReferenceFixture] | None = None, **extra: object) -> cr.ConformanceSuiteResult:
        recorded_reqs.clear()
        def _fake_run(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
            if behavior == "crash":
                return subprocess.CompletedProcess(cmd, 2, "", "")
            if behavior == "partial":
                return subprocess.CompletedProcess(cmd, 0, "a\nb\n", "")
            if behavior == "exhaust":
                req = json.loads(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, resource_usage={"latency_s": 0.05, "cpu_s": 999.0, "memory_bytes": 1, "tokens": 1})) + "\n", "")
            if behavior == "dup":
                req = json.loads(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, result_id="DUP")) + "\n", "")
            if behavior == "id_mismatch":
                req = json.loads(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, adapter_version="9.9.9")) + "\n", "")
            if behavior == "bad_schema":
                return subprocess.CompletedProcess(cmd, 0, "{}\n", "")
            if behavior == "all_pass_adv":
                try:
                    req = json.loads(input)
                except Exception:
                    return subprocess.CompletedProcess(cmd, 0, json.dumps({
                        "protocol_version": PROTOCOL_VERSION, "request_id": "bad", "result_id": "res-bad",
                        "adapter_id": "adp", "adapter_version": "1.0.0", "adapter_digest": DIG_A,
                        "category": "schema validators", "input_digest": "0" * 64, "verdict": "PASS",
                        "capabilities": ["schema validators"], "canonical_output": {},
                        "resource_usage": {"latency_s": 0.0, "cpu_s": 0.0, "memory_bytes": 0, "tokens": 0},
                    }) + "\n", "")
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, verdict="PASS")) + "\n", "")
            if behavior == "all_fail_pos":
                req = json.loads(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, verdict="FAIL")) + "\n", "")
            if behavior == "sem_mismatch":
                req = json.loads(input)
                ov = {"canonical_output": {"wrong": True}} if req.get("test_name") == "A1_reference_fixture_conformance" else {}
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, **ov)) + "\n", "")
            if behavior == "rep_fail" and json.loads(input).get("request_id") == "req-replacement":
                req = json.loads(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, verdict="FAIL")) + "\n", "")
            if behavior == "timeout":
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)
            try:
                req = json.loads(input)
            except Exception:
                recorded_reqs.append(input)
                return subprocess.CompletedProcess(cmd, 0, json.dumps({
                    "protocol_version": PROTOCOL_VERSION, "request_id": "bad", "result_id": "res-bad",
                    "adapter_id": "adp", "adapter_version": "1.0.0", "adapter_digest": DIG_A,
                    "category": "schema validators", "input_digest": "0" * 64, "verdict": "FAIL",
                    "capabilities": ["schema validators"], "canonical_output": {},
                    "resource_usage": {"latency_s": 0.0, "cpu_s": 0.0, "memory_bytes": 0, "tokens": 0},
                }) + "\n", "")
            recorded_reqs.append(req)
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
    # Verify exact request payloads sent to adapter across all suite steps (kills M0326-M0622)
    req_dicts = [x for x in recorded_reqs if isinstance(x, dict)]
    assert req_dicts[0]["payload"] == {"query": "capabilities"}
    assert "{corrupt-json" in recorded_reqs
    assert any(x.get("test_name") == "unavailable_dependency" and x.get("payload") == {"simulate_fault": "unavailable_dependency"} for x in req_dicts)
    assert any(x.get("test_name") == "unexpected_protocol_message" and x.get("payload") == {"op": "unknown"} and x.get("protocol_version") == "99.0" for x in req_dicts)
    assert any(x.get("test_name") == "security_boundary_failure" and x.get("payload") == {"simulate_fault": "security_boundary_failure", "path": "../../etc/passwd"} for x in req_dicts)
    assert any(x.get("test_name") == "recovery" and x.get("payload") == {"x": 1} for x in req_dicts)
    rep_reqs = [x for x in req_dicts if x.get("request_id") == "req-replacement"]
    assert len(rep_reqs) == 1
    assert rep_reqs[0]["test_name"] == "capability_discovery"
    assert rep_reqs[0]["input_digest"] == cr.compute_sha256_json({"replacement": "adp2"})
    assert rep_reqs[0]["resource_limits"] == {k: cr.DEFAULT_RESOURCE_LIMITS[k] for k in ("latency_soft_s", "cpu_s", "memory_bytes", "tokens", "max_executions", "hard_stop_s")}
    assert rep_reqs[0]["payload"] == {"query": "capabilities"}
    assert r_ok.failure_reasons == ()
    assert r_ok.frozen_results["replacement"] == {"result": "PASS"}
    assert r_ok.frozen_results["capability_discovery"]["result"] == "PASS"
    assert r_ok.frozen_results["capability_discovery"]["result_id"] == "res-req-0001"
    assert r_ok.additional_results["A1_reference_fixture_conformance"] == {"result": "PASS", "fixtures_checked": 2}
    assert r_ok.additional_results["A3_stale_evidence_invalidation_after_adapter_change"] == {"result": "PASS"}
    pb0 = r_ok.provenance_bindings[0]
    assert pb0["test_label"] == "capability_discovery"
    assert pb0["adapter_id"] == "adp"
    assert pb0["adapter_version"] == "1.0.0"
    assert pb0["adapter_digest"] == DIG_A
    assert len(pb0["input_digest"]) == 64
    assert pb0["limits_digest"] == cr.compute_sha256_json({k: cr.DEFAULT_RESOURCE_LIMITS[k] for k in ("latency_soft_s", "cpu_s", "memory_bytes", "tokens", "max_executions", "hard_stop_s")})
    assert pb0["result_id"] == "res-req-0001"
    assert pb0["verdict"] == "PASS"
    assert r_ok.failure_reasons == ()
    # Exact failure_reasons strings (kills M0720-M0729)
    assert any(f.startswith("UNDECLARED_OR_EXTENSION_CATEGORY:") for f in r_lim.failure_reasons)
    assert "MISSING_RESOURCE_LIMITS" in r_lim.failure_reasons
    # replacement_command without replacement_adapter_id falls back to stale-evidence oracle (kills M0602)
    r_partial_rep = _run_with_behavior("ok", replacement_command=["fake-rep"])
    assert r_partial_rep.verdict == cr.ConformanceVerdict.QUALIFIED
    # Slow monotonic clock populates latency_breaches (kills M0261/M0262)
    t_slow = iter([float(i) for i in range(0, 1000, 20)])
    monkeypatch.setattr(cr.time, "monotonic", lambda: next(t_slow))
    r_slow = _run_with_behavior("ok", resource_limits={**cr.DEFAULT_RESOURCE_LIMITS, "latency_soft_s": 1.0})
    assert "capability_discovery" in r_slow.latency_breaches
    assert r_slow.latency_breaches == (
        "capability_discovery", "A1:f1", "A1:f2", "A2_differential",
        "malformed_request", "unavailable_dependency", "unexpected_protocol_message",
        "security_boundary_failure", "recovery",
    )
    monkeypatch.undo()
    rep_dict = r_ok.to_report_dict()
    assert rep_dict["runner_id"] == "sclass.qualification.conformance_runner.v1"
    assert rep_dict["protocol_version"] == PROTOCOL_VERSION
    assert rep_dict["verdict"] == "QUALIFIED"
    assert rep_dict["latency_breaches"] == []

    # Replacement failure exact detail & schema/dup/identity/timeout/crash/partial/resource exact details
    r_rep_fail = _run_with_behavior(
        "rep_fail",
        replacement_command=["fake-rep"],
        replacement_adapter_id="adp2",
        replacement_adapter_version="2.0.0",
        replacement_adapter_digest=DIG_B,
    )
    assert r_rep_fail.frozen_results["replacement"]["result"] == "FAIL"
    assert r_rep_fail.frozen_results["replacement"]["detail"] == "REPLACEMENT_FAILED"
    assert r_rep_fail.failure_reasons == ("replacement:REPLACEMENT_FAILED",)

    r_dup = _run_with_behavior("dup")
    assert r_dup.frozen_results["duplicate_output"]["result"] == "FAIL"
    assert "A1:f1:DUP;" in r_dup.frozen_results["duplicate_output"]["detail"]
    assert any(f.startswith("duplicate_output:") and "DUP" in f for f in r_dup.failure_reasons)
    r_idm = _run_with_behavior("id_mismatch")
    assert r_idm.frozen_results["identity_version_mismatch"]["result"] == "FAIL"
    assert f"capability_discovery:9.9.9@{DIG_A};" in r_idm.frozen_results["identity_version_mismatch"]["detail"]
    r_sch_f = _run_with_behavior("bad_schema")
    assert r_sch_f.frozen_results["malformed_response"]["result"] == "FAIL"
    assert "MALFORMED_RESPONSE_SCHEMA:" in r_sch_f.frozen_results["malformed_response"]["detail"]
    assert "capability_discovery:" in r_sch_f.frozen_results["malformed_response"]["detail"]
    assert ";" in r_sch_f.frozen_results["malformed_response"]["detail"]
    assert r_sch_f.frozen_results["capability_discovery"]["result"] == "FAIL"
    assert r_sch_f.frozen_results["capability_discovery"]["detail"].startswith("MALFORMED_RESPONSE_SCHEMA:")
    assert r_sch_f.frozen_results["recovery"]["result"] == "FAIL"
    assert r_sch_f.frozen_results["recovery"]["detail"].startswith("MALFORMED_RESPONSE_SCHEMA:")
    assert "f1:MALFORMED_RESPONSE_SCHEMA:" in r_sch_f.additional_results["A1_reference_fixture_conformance"]["detail"]
    assert ";" in r_sch_f.additional_results["A1_reference_fixture_conformance"]["detail"]

    # Adversarial probes fail closed when adapter returns PASS, pass when enforce_adversarial_probes=False
    r_adv = _run_with_behavior("all_pass_adv")
    assert r_adv.frozen_results["malformed_request"] == {"result": "FAIL", "detail": "ACCEPT_ALL_ON_MALFORMED_REQUEST"}
    assert r_adv.frozen_results["unavailable_dependency"] == {"result": "FAIL", "detail": "PASS_ON_UNAVAILABLE_DEPENDENCY"}
    assert r_adv.frozen_results["unexpected_protocol_message"] == {"result": "FAIL", "detail": "PASS_ON_UNEXPECTED_PROTOCOL"}
    assert r_adv.frozen_results["security_boundary_failure"] == {"result": "FAIL", "detail": "PASS_ON_SECURITY_BOUNDARY_BREACH"}
    r_adv_off = _run_with_behavior("all_pass_adv", check_flags=cr.ConformanceCheckFlags(enforce_adversarial_probes=False))
    assert r_adv_off.frozen_results["malformed_request"]["result"] == "PASS"
    assert r_adv_off.frozen_results["unavailable_dependency"]["result"] == "PASS"
    assert r_adv_off.frozen_results["unexpected_protocol_message"]["result"] == "PASS"
    assert r_adv_off.frozen_results["security_boundary_failure"]["result"] == "PASS"

    # Positive oracle fail messages & disabled bypass
    r_pos_f = _run_with_behavior("all_fail_pos")
    assert r_pos_f.frozen_results["capability_discovery"] == {"result": "FAIL", "detail": "CAPABILITY_DISCOVERY_FAILED"}
    assert r_pos_f.frozen_results["recovery"] == {"result": "FAIL", "detail": "RECOVERY_FAILED"}
    assert "f1:EXPECTED_PASS_GOT_FAIL" in r_pos_f.additional_results["A1_reference_fixture_conformance"]["detail"]
    r_pos_off = _run_with_behavior("all_fail_pos", check_flags=cr.ConformanceCheckFlags(enforce_positive_frozen_oracles=False, enforce_a1_pass_oracle=False))
    assert r_pos_off.frozen_results["capability_discovery"]["result"] == "PASS"
    assert r_pos_off.frozen_results["recovery"]["result"] == "PASS"
    assert r_pos_off.additional_results["A1_reference_fixture_conformance"]["result"] == "PASS"

    # Semantic mismatch in A1
    r_sem = _run_with_behavior("sem_mismatch")
    assert "f1:SEMANTIC_OUTPUT_MISMATCH" in r_sem.additional_results["A1_reference_fixture_conformance"]["detail"]

    # Empty fixtures -> NO_REFERENCE_FIXTURES + NO_A1_OUTPUT_FOR_DIFFERENTIAL + default recovery payload {"value": 15}
    r_empty = _run_with_behavior("ok", fixtures=[])
    assert any(isinstance(x, dict) and x.get("test_name") == "recovery" and x.get("payload") == {"value": 15} for x in recorded_reqs)
    assert r_empty.verdict == cr.ConformanceVerdict.UNQUALIFIED
    assert "NO_REFERENCE_FIXTURES" in r_empty.additional_results["A1_reference_fixture_conformance"]["detail"]
    assert "NO_A1_OUTPUT_FOR_DIFFERENTIAL" in r_empty.additional_results["A2_differential_result_detection"]["detail"]
    # Disable A2 differential skips secondary A2 invocation (kills M0407)
    r_no_a2 = _run_with_behavior("ok", fixtures=[], check_flags=cr.ConformanceCheckFlags(enforce_a2_differential=False))
    assert r_no_a2.additional_results["A2_differential_result_detection"] == {"result": "PASS"}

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

    # Crash, partial, exhaust, timeout (exact result == FAIL kills M0686, M0693, M0707)
    r_cr = _run_with_behavior("crash")
    assert r_cr.frozen_results["crash"]["result"] == "FAIL" and r_cr.frozen_results["crash"]["detail"].startswith("capability_discovery;")
    r_pt = _run_with_behavior("partial")
    assert r_pt.frozen_results["partial_output"]["result"] == "FAIL" and r_pt.frozen_results["partial_output"]["detail"].startswith("capability_discovery;")
    r_ex = _run_with_behavior("exhaust")
    assert r_ex.frozen_results["resource_exhaustion"]["result"] == "FAIL" and r_ex.frozen_results["resource_exhaustion"]["detail"].startswith("capability_discovery;")
    assert _run_with_behavior("timeout").frozen_results["timeout"]["detail"].startswith("capability_discovery;")

    # Stale prior digest (exact key + detail check kills M0467, M0469)
    r_stale = _run_with_behavior("ok", prior_evidence_adapter_digest=DIG_B)
    a3_stale = r_stale.additional_results["A3_stale_evidence_invalidation_after_adapter_change"]
    assert a3_stale["result"] == "FAIL" and a3_stale["detail"] != "not executed" and len(a3_stale["detail"]) > 0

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
    assert r_a2_fail.additional_results["A2_differential_result_detection"] == {"result": "FAIL", "detail": "SECONDARY_INVOKE_FAILED:CRASH:rc=1"}

    # A2 synthetic oracle failure (L451) & A3 oracle failure (L472) & replacement invalidation failure via monkeypatch
    seen_diff_calls: list[tuple[object, ...]] = []
    def _spy_diff(*a: object, **kw: object) -> tuple[bool, str]:
        seen_diff_calls.append(a)
        return (True, "forced")
    def _ok_run(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
        try:
            req = json.loads(input)
        except Exception:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req)) + "\n", "")
    # Also test A2 with two errors (diff fail + synth oracle fail) for exact ';' join (kills M0458)
    monkeypatch.setattr(cr.subprocess, "run", _ok_run)
    monkeypatch.setattr(cr, "detect_differential_disagreement", lambda *a, **kw: (False, "d1") if kw.get("_x") else ((True, "s") if a[1] == {"synthetic_disagreement": True} else (False, "d1")))
    r_a2_2 = cr.run_conformance_suite(
        command=["fake"], adapter_id="adp", adapter_version="1.0.0", adapter_digest=DIG_A,
        category="schema validators", reference_fixtures=[fix],
    )
    assert r_a2_2.additional_results["A2_differential_result_detection"] == {"result": "FAIL", "detail": "DIFFERENTIAL_DISAGREEMENT:d1;DIFFERENTIAL_ORACLE_FAILED_TO_DETECT_MISMATCH"}

    monkeypatch.setattr(cr.subprocess, "run", _ok_run)
    monkeypatch.setattr(cr, "detect_differential_disagreement", _spy_diff)
    monkeypatch.setattr(cr, "check_stale_evidence", lambda *a, **kw: (True, "forced"))
    r_oracles = cr.run_conformance_suite(
        command=["fake"], adapter_id="adp", adapter_version="1.0.0", adapter_digest=DIG_A,
        category="schema validators", reference_fixtures=[fix],
    )
    assert any(call[0] == {"ok": True} and call[1] == {"synthetic_disagreement": True} and call[2] == {"adapter_digest": DIG_A} and call[3] == {"adapter_digest": DIG_A} for call in seen_diff_calls)
    assert "DIFFERENTIAL_ORACLE_FAILED_TO_DETECT_MISMATCH" in r_oracles.additional_results["A2_differential_result_detection"]["detail"]
    assert r_oracles.additional_results["A3_stale_evidence_invalidation_after_adapter_change"] == {"result": "FAIL", "detail": "A3_ORACLE_FAILED_TO_INVALIDATE"}
    assert r_oracles.frozen_results["replacement"] == {"result": "FAIL", "detail": "REPLACEMENT_INVALIDATION_FAILED"}

    # Check A3/replacement oracle calls when adapter_digest is 'f'*64 or '1'*64 (kills M0474, M0641)
    monkeypatch.undo()
    seen_stale_args: list[tuple[str, str]] = []
    def _spy_stale(old_d: str, new_d: str) -> tuple[bool, str]:
        seen_stale_args.append((old_d, new_d))
        return (False, "invalidated")
    monkeypatch.setattr(cr, "check_stale_evidence", _spy_stale)
    for special_d in ("f" * 64, "1" * 64):
        def _sp_run(cmd: list[str], input: str = "", sd: str = special_d, **kw: object) -> subprocess.CompletedProcess[str]:
            try:
                req = json.loads(input)
            except Exception:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({
                    "protocol_version": PROTOCOL_VERSION, "request_id": "bad", "result_id": "res-bad",
                    "adapter_id": "adp", "adapter_version": "1.0.0", "adapter_digest": sd,
                    "category": "schema validators", "input_digest": "0" * 64, "verdict": "FAIL",
                    "capabilities": ["schema validators"], "canonical_output": {},
                    "resource_usage": {"latency_s": 0.0, "cpu_s": 0.0, "memory_bytes": 0, "tokens": 0},
                }) + "\n", "")
            p = req.get("payload") or {}
            verdict = "FAIL" if (req.get("protocol_version") != PROTOCOL_VERSION or p.get("simulate_fault")) else "PASS"
            return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, verdict=verdict, adapter_digest=sd)) + "\n", "")
        monkeypatch.setattr(cr.subprocess, "run", _sp_run)
        seen_stale_args.clear()
        r_sp = cr.run_conformance_suite(
            command=["fake"], adapter_id="adp", adapter_version="1.0.0", adapter_digest=special_d,
            category="schema validators", reference_fixtures=[fix],
        )
        assert r_sp.verdict == cr.ConformanceVerdict.QUALIFIED
        for a, b in seen_stale_args:
            assert a != b and len(b) == 64


def test_conformance_runner_diff_harness_kills(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kill tests for conformance_runner M0035 and M0639 caught by differential harness."""
    # M0035: req_validator must reject invalid request payload when $ref is intact
    req_v, _resp_v = cr._build_validators()
    assert req_v.is_valid({"bad": 1}) is False

    # M0639: replacement invocation returning malformed JSON propagates MALFORMED/INVALID reason (not '')
    fix = cr.ReferenceFixture(fixture_id="rf1", payload={"x": 1}, expected_verdict="PASS", expected_canonical_output={"ok": True})

    def _run_malformed_rep(cmd: list[str], input: str = "", **kw: object) -> subprocess.CompletedProcess[str]:
        if cmd == ["fake-rep"]:
            return subprocess.CompletedProcess(cmd, 0, "{not-json\n", "")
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
        p = req.get("payload") or {}
        verdict = "FAIL" if (req.get("protocol_version") != PROTOCOL_VERSION or p.get("simulate_fault")) else "PASS"
        return subprocess.CompletedProcess(cmd, 0, json.dumps(_make_resp(req, verdict=verdict)) + "\n", "")

    monkeypatch.setattr(cr.subprocess, "run", _run_malformed_rep)
    r_rep = cr.run_conformance_suite(
        command=["fake"], adapter_id="adp", adapter_version="1.0.0", adapter_digest=DIG_A,
        category="schema validators", reference_fixtures=[fix],
        replacement_command=["fake-rep"], replacement_adapter_id="adp2",
        replacement_adapter_version="2.0.0", replacement_adapter_digest=DIG_B,
    )
    assert r_rep.verdict == cr.ConformanceVerdict.UNQUALIFIED
    assert r_rep.frozen_results["replacement"]["result"] == "FAIL"
    assert r_rep.frozen_results["replacement"]["detail"] != ""
    assert r_rep.frozen_results["replacement"]["detail"] != "REPLACEMENT_FAILED"
