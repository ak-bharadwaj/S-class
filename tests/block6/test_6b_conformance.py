"""PR 6b-3 / 6b-4 tests: A1, A2, A3, malformed, and >=10 negatives per Block 6 engine adapter."""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

from sclass.qualification.adapters import (
    bandit_adapter_v1,
    coverage_adapter_v1,
    cyclonedx_adapter_v1,
    gitleaks_adapter_v1,
    mypy_adapter_v1,
    pip_audit_adapter_v1,
    pytest_adapter_v1,
    ripgrep_adapter_v1,
    ruff_adapter_v1,
)
from sclass.qualification.adapters.b6_common import (
    check_freshness,
    compute_adapter_digest,
    compute_env_digest,
    detect_differential_disagreement,
    make_response,
    parse_strict_json,
    run_in_bwrap,
    sha256_bytes,
)

IN_DIG = "sha256:" + "a" * 64
SNAP_DIG = "sha256:" + "b" * 64
OTHER_SNAP = "sha256:" + "c" * 64


def _env(payload: dict, *, protocol_version: str = "1.0", req_id: str = "r-1", in_dig: str = IN_DIG, snap_dig: str = SNAP_DIG) -> str:
    return json.dumps({
        "protocol_version": protocol_version,
        "request_id": req_id,
        "input_digest": in_dig,
        "target_snapshot_digest": snap_dig,
        "payload": payload,
    })


ENGINE_CASES = [
    (
        "pytest", "9.2.0", "contract testers", pytest_adapter_v1,
        {"junit_xml": '<testsuite><testcase classname="t" name="ok"/></testsuite>'}, "PASS", "junit_passed",
        {"junit_xml": '<testsuite><testcase classname="t" name="bad"><failure>boom</failure></testcase></testsuite>', "claimed_stdout": "all passed"}, "FAIL", "junit_failures",
        {"junit_xml": "<testsuite><broken"}, "malformed_junit_xml",
    ),
    (
        "coverage.py", "7.18.1", "contract testers", coverage_adapter_v1,
        {"coverage_json": json.dumps({"totals": {"percent_covered": 92.5}}), "min_percent_covered": 80}, "PASS", "coverage_evaluated",
        {"coverage_json": json.dumps({"totals": {"percent_covered": 40.0}}), "min_percent_covered": 80}, "FAIL", "coverage_evaluated",
        {"coverage_json": ""}, "empty_coverage_json",
    ),
    (
        "mypy", "2.5.0", "type checkers", mypy_adapter_v1,
        {"mypy_jsonl": json.dumps({"file": "a.py", "line": 1, "severity": "note", "message": "info"}) + "\n"}, "PASS", "mypy_clean",
        {"mypy_jsonl": json.dumps({"file": "a.py", "line": 2, "severity": "error", "message": "Incompatible types"}) + "\n", "claimed_stdout": "0 errors"}, "FAIL", "mypy_errors",
        {"mypy_jsonl": "{not-json"}, "malformed_mypy_json",
    ),
    (
        "ripgrep", "16.0.0", "repository-intelligence", ripgrep_adapter_v1,
        {"rg_jsonl": json.dumps({"type": "match", "data": {}}) + "\n" + json.dumps({"type": "summary", "data": {}}) + "\n"}, "PASS", "rg_summary_ok",
        {"rg_jsonl": json.dumps({"type": "match", "data": {}}) + "\n"}, "MISSING", "truncated_rg_output",
        {"rg_jsonl": "{bad"}, "malformed_rg_json",
    ),
    (
        "bandit", "1.9.4", "security/supply-chain", bandit_adapter_v1,
        {"bandit_json": json.dumps({"results": []})}, "PASS", "bandit_clean",
        {"bandit_json": json.dumps({"results": [{"test_id": "B101", "issue_severity": "LOW"}]})}, "FAIL", "bandit_findings",
        {"bandit_json": json.dumps({"no_results": True})}, "missing_bandit_results",
    ),
    (
        "pip-audit", "2.10.1", "security/supply-chain", pip_audit_adapter_v1,
        {"pip_audit_json": json.dumps({"dependencies": [{"name": "x", "vulns": []}]})}, "PASS", "pip_audit_clean",
        {"pip_audit_json": json.dumps({"dependencies": [{"name": "x", "vulns": [{"id": "CVE-2026-0001"}]}]})}, "FAIL", "vulnerabilities_found",
        {"pip_audit_json": json.dumps({"wrong": []})}, "missing_dependencies_list",
    ),
    (
        "cyclonedx-bom", "9.0.2", "security/supply-chain", cyclonedx_adapter_v1,
        {"sbom_json": json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.6", "components": [{"name": "x"}]})}, "PASS", "sbom_valid",
        {"sbom_json": json.dumps({"bomFormat": "Other", "components": []})}, "MISSING", "invalid_cyclonedx_sbom",
        {"sbom_json": "{truncated"}, "malformed_sbom_json",
    ),
    (
        "ruff", "0.17.8", "L1_CLAIM_ONLY", ruff_adapter_v1,
        {"ruff_json": json.dumps([])}, "PASS", "ruff_claim_recorded",
        {"ruff_json": json.dumps([{"code": "F401"}])}, "FAIL", "ruff_claim_recorded",
        {"ruff_json": json.dumps({"not": "list"})}, "ruff_output_not_list",
    ),
    (
        "gitleaks", "v8.30.1", "security/supply-chain", gitleaks_adapter_v1,
        {"gitleaks_json": json.dumps([])}, "PASS", "gitleaks_clean",
        {"gitleaks_json": json.dumps([{"RuleID": "generic-api-key"}])}, "FAIL", "gitleaks_findings",
        {"gitleaks_json": json.dumps({"not": "list"})}, "gitleaks_output_not_list",
    ),
]


@pytest.mark.parametrize("name,ver,cat,mod,pass_pl,pass_exp,pass_rsn,neg_pl,neg_exp,neg_rsn,mal_pl,mal_rsn", ENGINE_CASES)
def test_engine_a1_a2_a3_malformed_and_negatives(name, ver, cat, mod, pass_pl, pass_exp, pass_rsn, neg_pl, neg_exp, neg_rsn, mal_pl, mal_rsn) -> None:
    rp = mod.handle_request_text(_env(pass_pl))
    assert rp["protocol_version"] == "1.0"
    assert rp["request_id"] == "r-1"
    assert rp["result_id"].startswith(f"{name}-")
    assert rp["adapter_id"] == name
    assert rp["adapter_version"] == ver
    assert rp["category"] == cat
    assert rp["adapter_digest"] == compute_adapter_digest(mod.__file__, ver)
    assert rp["environment_digest"] == compute_env_digest()
    assert rp["binary_digest"] == "UNAVAILABLE"
    assert rp["verdict"] == pass_exp
    assert rp["reason"] == pass_rsn
    assert rp["input_digest"] == IN_DIG
    assert rp["target_snapshot_digest"] == SNAP_DIG
    if name in ("ruff", "gitleaks"):
        assert rp["claim_class"] == "L1_CLAIM"
        assert rp["gate_admissible"] is False
    else:
        assert rp["claim_class"] == "EVIDENCE_CANDIDATE"
        assert rp["gate_admissible"] is True

    rn = mod.handle_request_text(_env(neg_pl))
    assert rn["verdict"] == neg_exp
    assert rn["reason"] == neg_rsn
    if neg_exp == "FAIL":
        assert detect_differential_disagreement("PASS", rn["verdict"]) is True
    assert detect_differential_disagreement(rp["verdict"], pass_exp) is False

    assert check_freshness(rp, expected_input_digest=IN_DIG, expected_snapshot_digest=SNAP_DIG) is True
    assert check_freshness(rp, expected_input_digest=IN_DIG, expected_snapshot_digest=OTHER_SNAP) is False
    assert check_freshness(rp, expected_input_digest=OTHER_SNAP, expected_snapshot_digest=SNAP_DIG) is False

    rm = mod.handle_request_text(_env(mal_pl))
    assert rm["verdict"] == "MISSING" and mal_rsn in rm["reason"] and rm["gate_admissible"] is False
    assert mod.handle_request_text("")["reason"].startswith("malformed_request:")
    assert mod.handle_request_text("[]")["reason"] == "request_not_object"
    assert mod.handle_request_text("{bad")["verdict"] == "MISSING"
    assert mod.handle_request_text('{"a":1,"a":2}')["verdict"] == "MISSING"
    assert mod.handle_request_text('{"x":NaN}')["verdict"] == "MISSING"
    assert mod.handle_request_text(_env(pass_pl, protocol_version="9.9"))["reason"] == "unsupported_protocol_version"
    assert mod.handle_request_text(_env(pass_pl, req_id="  "))["reason"] == "invalid_identity_binding"
    assert mod.handle_request_text(_env(pass_pl, in_dig="sha256:" + "0" * 64))["reason"] == "invalid_identity_binding"
    assert mod.handle_request_text(json.dumps({"protocol_version": "1.0", "request_id": "r", "input_digest": IN_DIG, "target_snapshot_digest": SNAP_DIG, "payload": "bad"}))["reason"] == "missing_payload"
    assert mod.handle_request_text(_env({}))["verdict"] == "MISSING"


def test_engine_specific_branches() -> None:
    # pytest
    err_xml = '<testsuite><testcase classname="t" name="imp"><error>ModuleNotFoundError</error></testcase></testsuite>'
    r = pytest_adapter_v1.handle_request_text(_env({"junit_xml": err_xml}))
    assert r["verdict"] == "FAIL" and r["reason"] == "junit_errors"
    assert r["canonical_output"] == {"total": 1, "failed_ids": [], "error_ids": ["t::imp"], "skipped": 0, "valid_red": False, "exit_code_ignored": True}

    fail_xml = '<testsuite><testcase classname="t" name="fn"><failure>AssertionError</failure><skipped/></testcase></testsuite>'
    r2 = pytest_adapter_v1.handle_request_text(_env({"junit_xml": fail_xml}))
    assert r2["canonical_output"] == {"total": 1, "failed_ids": ["t::fn"], "error_ids": [], "skipped": 1, "valid_red": True, "exit_code_ignored": True}
    assert pytest_adapter_v1.handle_request_text(_env({"junit_xml": "<testsuite/>"}))["reason"] == "no_testcases_in_junit"
    assert pytest_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_junit_xml"

    # coverage
    r_cov = coverage_adapter_v1.handle_request_text(_env({"coverage_json": json.dumps({"totals": {"percent_covered": 92.5}})}))
    assert r_cov["verdict"] == "PASS" and r_cov["canonical_output"] == {"percent_covered": 92.5, "min_percent_covered": 0.0}
    assert coverage_adapter_v1.handle_request_text(_env({"coverage_json": json.dumps({"totals": {}})}))["reason"] == "missing_percent_covered"
    assert coverage_adapter_v1.handle_request_text(_env({"coverage_json": json.dumps({"totals": {"percent_covered": 90}}), "min_percent_covered": "bad"}))["reason"] == "invalid_threshold"
    assert coverage_adapter_v1.handle_request_text(_env({"coverage_json": "{bad"}))["reason"].startswith("malformed_coverage_json:")
    assert coverage_adapter_v1.handle_request_text(_env({"coverage_json": "{}"}))["reason"] == "missing_coverage_totals"

    # mypy
    r_my = mypy_adapter_v1.handle_request_text(_env({"mypy_jsonl": "\n" + json.dumps({"file": "a.py", "line": 3, "severity": "error", "message": "oops"}) + "\n"}))
    assert r_my["canonical_output"] == {"error_count": 1, "note_count": 0, "errors": [{"file": "a.py", "line": 3, "message": "oops"}]}
    assert mypy_adapter_v1.handle_request_text(_env({"mypy_jsonl": "   "}))["reason"] == "empty_mypy_output"
    assert mypy_adapter_v1.handle_request_text(_env({"mypy_jsonl": '{"line":1}\n'}))["reason"] == "invalid_mypy_record"
    assert mypy_adapter_v1.handle_request_text(_env({"mypy_jsonl": 123}))["reason"] == "missing_mypy_output"

    # ripgrep
    r_rg = ripgrep_adapter_v1.handle_request_text(_env({"rg_jsonl": "\n" + json.dumps({"type": "match"}) + "\n" + json.dumps({"type": "summary"}) + "\n"}))
    assert r_rg["canonical_output"] == {"match_count": 1}
    assert ripgrep_adapter_v1.handle_request_text(_env({"rg_jsonl": '{"x":1}\n'}))["reason"] == "invalid_rg_record"
    assert ripgrep_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_rg_output"

    # bandit
    r_ba = bandit_adapter_v1.handle_request_text(_env({"bandit_json": json.dumps({"results": [{"test_id": "B101", "issue_severity": "HIGH"}]})}))
    assert r_ba["canonical_output"] == {"finding_count": 1, "findings": [{"test_id": "B101", "severity": "HIGH"}]}
    assert bandit_adapter_v1.handle_request_text(_env({"bandit_json": "{bad"}))["reason"].startswith("malformed_bandit_json:")
    assert bandit_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_bandit_json"

    # pip-audit
    r_pa = pip_audit_adapter_v1.handle_request_text(_env({"pip_audit_json": json.dumps({"dependencies": [{"name": "p", "vulns": [{"id": "CVE-1"}]}]})}))
    assert r_pa["canonical_output"] == {"vuln_count": 1, "vulns": [{"name": "p", "id": "CVE-1"}]}
    assert pip_audit_adapter_v1.handle_request_text(_env({"pip_audit_json": "{bad"}))["reason"].startswith("malformed_pip_audit_json:")
    assert pip_audit_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_pip_audit_json"

    # cyclonedx
    r_cdx = cyclonedx_adapter_v1.handle_request_text(_env({"sbom_json": json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.6", "components": [{"name": "x"}]})}))
    assert r_cdx["canonical_output"] == {"component_count": 1, "spec_version": "1.6"}
    assert cyclonedx_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_sbom_json"

    # ruff & gitleaks
    r_rf = ruff_adapter_v1.handle_request_text(_env({"ruff_json": '[{"code":"E"}]'}))
    assert r_rf["canonical_output"] == {"diagnostic_count": 1, "claim_only": True}
    assert ruff_adapter_v1.handle_request_text(_env({"ruff_json": "{bad"}))["reason"].startswith("malformed_ruff_json:")
    assert ruff_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_ruff_json"
    r_gl = gitleaks_adapter_v1.handle_request_text(_env({"gitleaks_json": '[{"RuleID":"k"}]'}))
    assert r_gl["canonical_output"] == {"secret_count": 1}
    assert gitleaks_adapter_v1.handle_request_text(_env({"gitleaks_json": "{bad"}))["reason"].startswith("malformed_gitleaks_json:")
    assert gitleaks_adapter_v1.handle_request_text(_env({}))["reason"] == "missing_gitleaks_json"


def test_b6_common_helpers_and_bwrap(tmp_path: pathlib.Path) -> None:
    assert len(sha256_bytes(b"x")) == 64
    with pytest.raises(ValueError, match="invalid adapter verdict"):
        make_response(
            request_id="r", adapter_id="a", adapter_version="1", adapter_digest="d",
            category="c", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
            verdict="BOGUS", canonical_output={},
        )
    with pytest.raises(ValueError, match="duplicate JSON key"):
        parse_strict_json('{"k":1,"k":2}')
    with pytest.raises(ValueError, match="non-standard JSON constant"):
        parse_strict_json('{"k":Infinity}')
    with pytest.raises(ValueError, match="empty or non-string"):
        parse_strict_json("  ")
    miss = run_in_bwrap(["nonexistent_sclass_binary_xyz"], cwd=tmp_path, require_sandbox=True)
    assert miss["ok"] is False and miss["reason"] == "missing_binary"
    ok = run_in_bwrap([sys.executable, "-c", "print('bwrap-ok')"], cwd=tmp_path, require_sandbox=True)
    assert ok["ok"] is True and ok["returncode"] == 0 and "bwrap-ok" in ok["stdout"]
    tmo = run_in_bwrap([sys.executable, "-c", "import time; time.sleep(5)"], cwd=tmp_path, timeout_s=1, require_sandbox=True)
    assert tmo["ok"] is False and tmo["reason"] == "timeout"



def test_b6_survivor_kills_common_and_adapters(tmp_path: pathlib.Path) -> None:
    import hashlib
    import inspect
    import platform
    import subprocess
    from sclass.qualification.adapters.b6_common import (
        _is_hex64,
        handle_structured_request,
        missing_response,
    )

    # compute_adapter_digest exact formula (M0005, M0006)
    dummy = tmp_path / "ad.py"
    dummy.write_bytes(b"print(1)\r\n")
    expected_ad = hashlib.sha256(b"print(1)\n\nversion=1.2.3\n").hexdigest()
    assert compute_adapter_digest(str(dummy), "1.2.3") == expected_ad

    # compute_env_digest exact canonical formula (M0008..M0013)
    expected_env = hashlib.sha256(
        json.dumps(
            {"python": sys.version, "platform": platform.platform(), "machine": platform.machine()},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert compute_env_digest() == expected_env

    # _is_hex64 strict typing & prefix (M0026, M0028, M0029, M0030)
    assert _is_hex64(123) is False
    assert _is_hex64(None) is False
    assert _is_hex64("a" * 64) is True
    assert _is_hex64("sha256:" + "a" * 64) is True
    assert _is_hex64("sha256:" + "0" * 64) is False

    # make_response & missing_response defaults (M0042..M0044, M0067, M0069)
    mr = make_response(
        request_id="r", adapter_id="a", adapter_version="1", adapter_digest="d",
        category="c", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        verdict="PASS", canonical_output={},
    )
    assert mr["binary_digest"] == "UNAVAILABLE"
    assert mr["claim_class"] == "EVIDENCE_CANDIDATE"
    assert mr["gate_admissible"] is True

    mr_miss = make_response(
        request_id="r", adapter_id="a", adapter_version="1", adapter_digest="d",
        category="c", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        verdict="MISSING", canonical_output={}, gate_admissible=True,
    )
    assert mr_miss["gate_admissible"] is False

    miss_d = missing_response(
        request_id="r", adapter_id="a", adapter_version="1", adapter_digest="d",
        category="c", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        reason="why",
    )
    assert miss_d["claim_class"] == "EVIDENCE_CANDIDATE"
    assert miss_d["gate_admissible"] is False

    # handle_structured_request exact echo & MISSING branch (M0088, M0098..M0100, M0109, M0111, M0112, M0114)
    def _ok_payload(_p):
        return "PASS", {"ok": True}, "ok"

    def _miss_payload(_p):
        return "MISSING", {"should_drop": 1}, "nope"

    r_ver = handle_structured_request(
        json.dumps({"protocol_version": "9.9", "request_id": "req-9"}),
        adapter_id="a", adapter_version="1", adapter_digest="d", category="c",
        parse_payload=_ok_payload,
    )
    assert r_ver["request_id"] == "req-9"
    r_ver_non = handle_structured_request(
        json.dumps({"protocol_version": "9.9", "request_id": 7}),
        adapter_id="a", adapter_version="1", adapter_digest="d", category="c",
        parse_payload=_ok_payload,
    )
    assert r_ver_non["request_id"] == ""

    r_id_str = handle_structured_request(
        json.dumps({"protocol_version": "1.0", "request_id": "req-9", "input_digest": "bad-in", "target_snapshot_digest": "bad-snap"}),
        adapter_id="a", adapter_version="1", adapter_digest="d", category="c",
        parse_payload=_ok_payload,
    )
    assert r_id_str["request_id"] == "req-9"
    assert r_id_str["input_digest"] == "bad-in"
    assert r_id_str["target_snapshot_digest"] == "bad-snap"

    r_id_int = handle_structured_request(
        json.dumps({"protocol_version": "1.0", "request_id": 5, "input_digest": 6, "target_snapshot_digest": 7}),
        adapter_id="a", adapter_version="1", adapter_digest="d", category="c",
        parse_payload=_ok_payload,
    )
    assert r_id_int["request_id"] == ""
    assert r_id_int["input_digest"] == ""
    assert r_id_int["target_snapshot_digest"] == ""

    r_miss_p = handle_structured_request(
        json.dumps({"protocol_version": "1.0", "request_id": "req-m", "input_digest": IN_DIG, "target_snapshot_digest": SNAP_DIG, "payload": {"binary_digest": "sha256:" + "c" * 64}}),
        adapter_id="a", adapter_version="1", adapter_digest="d", category="c",
        parse_payload=_miss_payload,
    )
    assert r_miss_p["verdict"] == "MISSING"
    assert r_miss_p["gate_admissible"] is False
    assert r_miss_p["reason"] == "nope"
    assert r_miss_p["binary_digest"] == "UNAVAILABLE"
    assert r_miss_p["canonical_output"] == {}

    r_ok_p = handle_structured_request(
        json.dumps({"protocol_version": "1.0", "request_id": "req-o", "input_digest": IN_DIG, "target_snapshot_digest": SNAP_DIG, "payload": {"binary_digest": "sha256:" + "b" * 64}}),
        adapter_id="a", adapter_version="1", adapter_digest="d", category="c",
        parse_payload=_ok_payload,
    )
    assert r_ok_p["binary_digest"] == "sha256:" + "b" * 64

    # run_in_bwrap defaults (M0116, M0117, M0118)
    sig = inspect.signature(run_in_bwrap)
    assert sig.parameters["timeout_s"].default == 30
    assert sig.parameters["allow_network"].default is False
    assert sig.parameters["require_sandbox"].default is True

    # run_in_bwrap missing bwrap via empty PATH subprocess (M0121, M0124..M0126, M0128, M0130, M0150)
    src_root = str(pathlib.Path(__file__).resolve().parents[2] / "src")
    probe_env = {"PATH": "", "PYTHONPATH": src_root}
    sub_req = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, pathlib, sys; from sclass.qualification.adapters.b6_common import run_in_bwrap; "
            "print(json.dumps(run_in_bwrap([sys.executable, '-c', 'print(1)'], cwd=pathlib.Path('.'), require_sandbox=True)))",
        ],
        env=probe_env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(sub_req.stdout) == {
        "ok": False, "reason": "bwrap_unavailable", "stdout": "", "stderr": "", "returncode": None
    }

    # require_sandbox=False runs directly when bwrap absent AND resolves absolute file not in PATH (M0136, M0150)
    sub_noreq = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, pathlib, sys; from sclass.qualification.adapters.b6_common import run_in_bwrap; "
            "print(json.dumps(run_in_bwrap([sys.executable, '-c', 'print(42)'], cwd=pathlib.Path('.'), require_sandbox=False)))",
        ],
        env=probe_env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    nr = json.loads(sub_noreq.stdout)
    assert nr["ok"] is True and nr["returncode"] == 0 and nr["stdout"].strip() == "42"

    # empty argv (M0144, M0146)
    assert run_in_bwrap([], cwd=tmp_path, require_sandbox=True) == {
        "ok": False, "reason": "missing_binary", "stdout": "", "stderr": "", "returncode": None
    }

    # bwrap ro-bind, pid isolation, network isolation, non-zero exit, stderr, timeout, exec_error (M0154, M0166, M0172, M0176, M0180..M0186, M0188, M0190)
    r_no_net = run_in_bwrap(
        [sys.executable, "-c", "print([l.split(':')[0].strip() for l in open('/proc/net/dev') if ':' in l])"],
        cwd=tmp_path, allow_network=False, require_sandbox=True,
    )
    r_net = run_in_bwrap(
        [sys.executable, "-c", "print([l.split(':')[0].strip() for l in open('/proc/net/dev') if ':' in l])"],
        cwd=tmp_path, allow_network=True, require_sandbox=True,
    )
    assert r_no_net["ok"] is True and r_no_net["returncode"] == 0 and r_no_net["reason"] == ""
    assert r_no_net["stdout"].strip() == "['lo']"
    import ast
    assert r_net["ok"] is True and len(ast.literal_eval(r_net["stdout"].strip())) > 1
    assert r_no_net["stdout"] != r_net["stdout"]

    r_exit = run_in_bwrap(
        [sys.executable, "-c", "import sys; sys.stderr.write('err-xyz'); sys.exit(7)"],
        cwd=tmp_path, require_sandbox=True,
    )
    assert r_exit["ok"] is True and r_exit["returncode"] == 7
    assert r_exit["reason"] == "" and r_exit["stderr"] == "err-xyz"

    tmo_full = run_in_bwrap(
        [sys.executable, "-c", "import time; time.sleep(5)"],
        cwd=tmp_path, timeout_s=1, require_sandbox=True,
    )
    assert tmo_full == {"ok": False, "reason": "timeout", "stdout": "", "stderr": "", "returncode": None}

    non_exec = tmp_path / "non_exec_tool"
    non_exec.write_text("not executable\n", encoding="utf-8")
    non_exec.chmod(0o644)
    sub_ex = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, pathlib, sys; from sclass.qualification.adapters.b6_common import run_in_bwrap; "
            f"print(json.dumps(run_in_bwrap([{str(non_exec)!r}], cwd=pathlib.Path('.'), require_sandbox=False)))",
        ],
        env=probe_env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    ex_err = json.loads(sub_ex.stdout)
    assert ex_err["ok"] is False and ex_err["reason"].startswith("exec_error:")
    assert ex_err["stdout"] == "" and ex_err["stderr"] == "" and ex_err["returncode"] is None

    # mypy note_count (M0043)
    r_my_note = mypy_adapter_v1.handle_request_text(
        _env({"mypy_jsonl": json.dumps({"file": "a.py", "line": 1, "severity": "note", "message": "info"})})
    )
    assert r_my_note["verdict"] == "PASS" and r_my_note["canonical_output"]["note_count"] == 1

    # pip-audit non-dict entries (M0025, M0029)
    r_pa_nd = pip_audit_adapter_v1.handle_request_text(
        _env({"pip_audit_json": json.dumps({"dependencies": ["bad", {"name": "p", "vulns": ["bad"]}]})})
    )
    assert r_pa_nd["verdict"] == "PASS" and r_pa_nd["canonical_output"]["vuln_count"] == 0

    # pytest empty classname, single error+failure, clean pass valid_red (M0026, M0042, M0043, M0044)
    r_pt_err = pytest_adapter_v1.handle_request_text(
        _env({"junit_xml": '<testsuite><testcase classname="" name="t_err"><error message="imp"/></testcase><testcase classname="" name="t_fail"><failure message="bad"/></testcase></testsuite>'})
    )
    assert r_pt_err["verdict"] == "FAIL"
    assert r_pt_err["canonical_output"]["error_ids"] == ["t_err"]
    assert r_pt_err["canonical_output"]["failed_ids"] == ["t_fail"]
    assert r_pt_err["canonical_output"]["valid_red"] is False

    r_pt_ok = pytest_adapter_v1.handle_request_text(
        _env({"junit_xml": '<testsuite><testcase classname="m" name="t_ok"/></testsuite>'})
    )
    assert r_pt_ok["verdict"] == "PASS" and r_pt_ok["canonical_output"]["valid_red"] is False

    # ripgrep non-summary record without summary must be truncated (M0035)
    r_rg_ns = ripgrep_adapter_v1.handle_request_text(
        _env({"rg_jsonl": json.dumps({"type": "begin"}) + "\n"})
    )
    assert r_rg_ns["verdict"] == "MISSING" and r_rg_ns["reason"] == "truncated_rg_output"


def test_run_in_bwrap_preserves_tmp_venv(tmp_path: pathlib.Path) -> None:
    import subprocess
    import venv

    b6_common_path = pathlib.Path(__file__).resolve().parents[2] / "src/sclass/qualification/adapters/b6_common.py"
    vdir = tmp_path / "venv"
    ws = tmp_path / "ws"
    ws.mkdir()
    venv.create(vdir, with_pip=False, symlinks=True)
    vpy = str(vdir / "bin/python")
    script = (
        "import json, pathlib, sys, importlib.util; "
        f"spec = importlib.util.spec_from_file_location('b6_common', {str(b6_common_path)!r}); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        f"res = m.run_in_bwrap([sys.executable, '-c', 'print(123)'], cwd=pathlib.Path({str(ws)!r}), require_sandbox=True); "
        "print(json.dumps(res))"
    )
    sp = subprocess.run([vpy, "-c", script], capture_output=True, text=True, check=True)
    res = json.loads(sp.stdout)
    assert res["ok"] is True and res["returncode"] == 0 and res["stdout"].strip() == "123"
