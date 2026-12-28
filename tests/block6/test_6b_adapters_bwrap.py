"""PR 6b-3 tests: real-bwrap execute_in_sandbox + independent *_reference.py oracles."""
from __future__ import annotations

import pathlib
import sys

import pytest

from sclass.qualification.adapters import (
    bandit_adapter_v1,
    bandit_reference,
    coverage_adapter_v1,
    coverage_reference,
    cyclonedx_adapter_v1,
    cyclonedx_reference,
    gitleaks_adapter_v1,
    gitleaks_reference,
    mypy_adapter_v1,
    mypy_reference,
    pip_audit_adapter_v1,
    pip_audit_reference,
    pytest_adapter_v1,
    pytest_reference,
    ripgrep_adapter_v1,
    ripgrep_reference,
    ruff_adapter_v1,
    ruff_reference,
)
from sclass.qualification.adapters.b6_common import execute_engine_in_bwrap, sha256_bytes

IN_DIG = "sha256:" + sha256_bytes(b"in-6b-bwrap")
SNAP_DIG = "sha256:" + sha256_bytes(b"snap-6b-bwrap")

ALL_ADAPTERS = [
    pytest_adapter_v1,
    coverage_adapter_v1,
    mypy_adapter_v1,
    ripgrep_adapter_v1,
    bandit_adapter_v1,
    pip_audit_adapter_v1,
    cyclonedx_adapter_v1,
    ruff_adapter_v1,
    gitleaks_adapter_v1,
]


def test_pytest_execute_in_bwrap_pass_and_fail(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "test_pass.py").write_text("def test_ok():\n    assert 2 + 2 == 4\n", encoding="utf-8")
    (ws / "test_fail.py").write_text("def test_bad():\n    assert 1 == 2\n", encoding="utf-8")
    py_wrapper = ws / "run_pytest.sh"
    py_wrapper.write_text(f"#!/bin/sh\nexec {sys.executable} -m pytest \"$@\"\n", encoding="utf-8")
    py_wrapper.chmod(0o755)

    r_pass = pytest_adapter_v1.execute_in_sandbox(
        ws, request_id="r-p", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        args=(str(ws / "test_pass.py"),), binary=str(py_wrapper), output_file=ws / "p.xml", require_sandbox=True,
    )
    assert r_pass["verdict"] == "PASS" and r_pass["gate_admissible"] is True

    r_fail = pytest_adapter_v1.execute_in_sandbox(
        ws, request_id="r-f", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        args=(str(ws / "test_fail.py"),), binary=str(py_wrapper), output_file=ws / "f.xml", require_sandbox=True,
    )
    assert r_fail["verdict"] == "FAIL" and r_fail["canonical_output"]["valid_red"] is True

    # Exit-0 tool that writes missing output file must fail closed -> MISSING
    no_out = tmp_path / "noop.sh"
    no_out.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    no_out.chmod(0o755)
    r_miss = execute_engine_in_bwrap(
        [str(no_out)], cwd=ws, request_id="r-no", input_digest=IN_DIG,
        target_snapshot_digest=SNAP_DIG, payload_key="junit_xml",
        handle_request=pytest_adapter_v1.handle_request_text,
        adapter_id="pytest", adapter_version="9.2.0", adapter_digest="d",
        category="contract testers", output_file=ws / "never_created.xml", require_sandbox=True,
    )
    assert r_miss["verdict"] == "MISSING" and r_miss["reason"] == "missing_structured_output"


def test_all_adapters_missing_binary_in_bwrap_fail_closed(tmp_path: pathlib.Path) -> None:
    for mod in ALL_ADAPTERS:
        res = mod.execute_in_sandbox(
            tmp_path,
            request_id="r-miss",
            input_digest=IN_DIG,
            target_snapshot_digest=SNAP_DIG,
            binary="nonexistent_sclass_engine_bin_xyz",
            require_sandbox=True,
        )
        assert res["verdict"] == "MISSING" and res["reason"] == "missing_binary"
        assert res["gate_admissible"] is False
        exp_cc = "L1_CLAIM" if mod in (ruff_adapter_v1, gitleaks_adapter_v1) else "EVIDENCE_CANDIDATE"
        assert res["claim_class"] == exp_cc, mod.__name__


def test_all_adapters_stdout_in_bwrap(tmp_path: pathlib.Path) -> None:
    # Seeded liar printing "0 errors" while emitting real mypy JSON error line with exit 0
    liar_mypy = tmp_path / "liar_mypy.sh"
    liar_mypy.write_text(
        "#!/bin/sh\ncat <<'EOF'\n{\"file\":\"a.py\",\"line\":1,\"severity\":\"error\",\"message\":\"bad\"}\nEOF\nexit 0\n",
        encoding="utf-8",
    )
    liar_mypy.chmod(0o755)
    r_my = mypy_adapter_v1.execute_in_sandbox(
        tmp_path, request_id="r-my", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        binary=str(liar_mypy), require_sandbox=True,
    )
    assert r_my["verdict"] == "FAIL" and r_my["canonical_output"]["error_count"] == 1

    # ruff stdout JSON claim-only
    fake_ruff = tmp_path / "fake_ruff.sh"
    fake_ruff.write_text('#!/bin/sh\nprintf "[]"\nexit 0\n', encoding="utf-8")
    fake_ruff.chmod(0o755)
    r_rf = ruff_adapter_v1.execute_in_sandbox(
        tmp_path, request_id="r-rf", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
        binary=str(fake_ruff), require_sandbox=True,
    )
    assert r_rf["verdict"] == "PASS" and r_rf["claim_class"] == "L1_CLAIM" and r_rf["gate_admissible"] is False


def test_all_nine_reference_oracles_match_and_fail_closed() -> None:
    cases = [
        (pytest_reference, {"junit_xml": '<testsuite><testcase classname="m" name="t"/></testsuite>'}, {"junit_xml": '<testsuite><testcase classname="m" name="t"><failure/></testcase></testsuite>'}, {"junit_xml": "<bad"}),
        (coverage_reference, {"coverage_json": '{"totals":{"percent_covered":90}}', "min_percent": 80}, {"coverage_json": '{"totals":{"percent_covered":50}}', "min_percent": 80}, {"coverage_json": "{}"}),
        (mypy_reference, {"mypy_jsonl": '{"severity":"note"}\n'}, {"mypy_jsonl": '{"severity":"error"}\n'}, {"mypy_jsonl": "   "}),
        (ripgrep_reference, {"rg_jsonl": '{"type":"summary"}\n'}, {"rg_jsonl": '{"type":"match"}\n'}, {"rg_jsonl": "{bad"}),
        (bandit_reference, {"bandit_json": '{"results":[]}'}, {"bandit_json": '{"results":[{"test_id":"B101"}]}'}, {"bandit_json": "{}"}),
        (pip_audit_reference, {"pip_audit_json": '{"dependencies":[{"vulns":[]}]}'}, {"pip_audit_json": '{"dependencies":[{"vulns":[{"id":"CVE-1"}]}]}'}, {"pip_audit_json": "{}"}),
        (cyclonedx_reference, {"sbom_json": '{"bomFormat":"CycloneDX","components":[]}'}, {"sbom_json": '{"bomFormat":"Other","components":[]}'}, {"sbom_json": "{bad"}),
        (ruff_reference, {"ruff_json": "[]"}, {"ruff_json": '[{"code":"E"}]'}, {"ruff_json": "{}"}),
        (gitleaks_reference, {"gitleaks_json": "[]"}, {"gitleaks_json": '[{"RuleID":"k"}]'}, {"gitleaks_json": "{}"}),
    ]
    for mod, ok_p, bad_p, miss_p in cases:
        assert mod.reference_verdict(ok_p) == "PASS", mod.__name__
        assert mod.reference_verdict(bad_p) in ("FAIL", "MISSING"), mod.__name__
        assert mod.reference_verdict(miss_p) == "MISSING", mod.__name__
        assert mod.reference_verdict({}) == "MISSING", mod.__name__
        assert mod.reference_verdict({next(iter(ok_p)): "{bad-json"}) == "MISSING", mod.__name__
        if mod in (mypy_reference, ripgrep_reference):
            assert mod.reference_verdict({next(iter(ok_p)): "\n{}"}) == "MISSING", mod.__name__
        elif mod is pytest_reference:
            assert mod.reference_verdict({"junit_xml": "<testsuite/>"}) == "MISSING"
        elif mod is coverage_reference:
            assert mod.reference_verdict({"coverage_json": '{"totals":{"percent_covered":true}}'}) == "MISSING"
            assert mod.reference_verdict({"coverage_json": "{bad"}) == "MISSING"
        elif mod is pip_audit_reference:
            assert mod.reference_verdict({"pip_audit_json": "{bad"}) == "MISSING"
        elif mod is bandit_reference:
            assert mod.reference_verdict({"bandit_json": "{bad"}) == "MISSING"
        elif mod is ruff_reference:
            assert mod.reference_verdict({"ruff_json": "{bad"}) == "MISSING"
        elif mod is gitleaks_reference:
            assert mod.reference_verdict({"gitleaks_json": "{bad"}) == "MISSING"


def test_b6_common_execute_engine_and_all_adapters_argv_in_bwrap(tmp_path: pathlib.Path) -> None:
    import inspect
    import os
    import subprocess
    from sclass.qualification.adapters.b6_common import execute_engine_in_bwrap

    # Defaults on execute_engine_in_bwrap
    csig = inspect.signature(execute_engine_in_bwrap)
    assert csig.parameters["timeout_s"].default == 30
    assert csig.parameters["require_sandbox"].default is True
    assert csig.parameters["claim_class"].default == "EVIDENCE_CANDIDATE"

    # Real allow_network=False + exact binary_digest + self-deleting script -> UNAVAILABLE
    net_sh = tmp_path / "net_check.sh"
    net_sh.write_text(
        "#!/bin/sh\n"
        "grep -c ':' /proc/net/dev > net_count.txt\n"
        "printf '[]'\n",
        encoding="utf-8",
    )
    net_sh.chmod(0o755)
    r_net = execute_engine_in_bwrap(
        [str(net_sh)], cwd=tmp_path, request_id="r-net", input_digest=IN_DIG,
        target_snapshot_digest=SNAP_DIG, payload_key="ruff_json",
        handle_request=ruff_adapter_v1.handle_request_text,
        adapter_id="ruff", adapter_version="0.17.8", adapter_digest="d",
        category="L1_CLAIM_ONLY", require_sandbox=True,
    )
    assert r_net["verdict"] == "PASS"
    assert r_net["binary_digest"] == "sha256:" + sha256_bytes(net_sh.read_bytes())
    assert int((tmp_path / "net_count.txt").read_text(encoding="utf-8").strip()) == 1  # lo only (isolated netns)

    # Self-deleting script inside bwrap -> bin_path.is_file() False -> UNAVAILABLE
    sd_dir = tmp_path / "sd"
    sd_dir.mkdir()
    sd_sh = sd_dir / "self_del.sh"
    sd_sh.write_text("#!/bin/sh\nrm -f \"$0\"\nprintf '[]'\n", encoding="utf-8")
    sd_sh.chmod(0o755)
    r_sd = execute_engine_in_bwrap(
        [str(sd_sh)], cwd=sd_dir, request_id="r-sd", input_digest=IN_DIG,
        target_snapshot_digest=SNAP_DIG, payload_key="ruff_json",
        handle_request=ruff_adapter_v1.handle_request_text,
        adapter_id="ruff", adapter_version="0.17.8", adapter_digest="d",
        category="L1_CLAIM_ONLY", require_sandbox=True,
    )
    assert r_sd["verdict"] == "PASS" and r_sd["binary_digest"] == "UNAVAILABLE"

    # Full argv + default output_file + binary=None PATH dispatch for all 9 adapters
    spec = [
        (pytest_adapter_v1, "pytest", "junit_xml", True, "EVIDENCE_CANDIDATE",
         '<testsuite><testcase classname="m" name="t"/></testsuite>',
         lambda of: ["-q", f"--junitxml={of}"]),
        (coverage_adapter_v1, "coverage", "coverage_json", True, "EVIDENCE_CANDIDATE",
         '{"totals":{"percent_covered":100}}',
         lambda of: ["json", "-o", str(of)]),
        (mypy_adapter_v1, "mypy", "mypy_jsonl", False, "EVIDENCE_CANDIDATE",
         '{"severity":"note"}\n',
         lambda _of: ["--output", "json"]),
        (ripgrep_adapter_v1, "rg", "rg_jsonl", False, "EVIDENCE_CANDIDATE",
         '{"type":"summary"}\n',
         lambda _of: ["--json"]),
        (bandit_adapter_v1, "bandit", "bandit_json", True, "EVIDENCE_CANDIDATE",
         '{"results":[]}',
         lambda of: ["-f", "json", "-o", str(of)]),
        (pip_audit_adapter_v1, "pip-audit", "pip_audit_json", True, "EVIDENCE_CANDIDATE",
         '{"dependencies":[]}',
         lambda of: ["-f", "json", "-o", str(of)]),
        (cyclonedx_adapter_v1, "cyclonedx-py", "sbom_json", True, "EVIDENCE_CANDIDATE",
         '{"bomFormat":"CycloneDX","specVersion":"1.6","components":[]}',
         lambda of: ["environment", "--of", "JSON", "-o", str(of)]),
        (ruff_adapter_v1, "ruff", "ruff_json", False, "L1_CLAIM",
         "[]",
         lambda _of: ["check", "--output-format", "json"]),
        (gitleaks_adapter_v1, "gitleaks", "gitleaks_json", True, "L1_CLAIM",
         "[]",
         lambda of: ["detect", "--report-format", "json", "--report-path", str(of)]),
    ]
    src_root = str(pathlib.Path(__file__).resolve().parents[2] / "src")
    for mod, bin_name, pkey, uses_out, cclass, content, exp_args_fn in spec:
        msig = inspect.signature(mod.execute_in_sandbox)
        assert msig.parameters["timeout_s"].default == 30, mod.__name__
        assert msig.parameters["require_sandbox"].default is True, mod.__name__

        ws = tmp_path / f"ws_{bin_name}"
        ws.mkdir()
        stub = ws / bin_name
        out_path = ws / f"{pkey}.out"
        payload_file = ws / "payload.dat"
        payload_file.write_text(content, encoding="utf-8")
        if uses_out:
            stub.write_text(
                "#!/bin/sh\n"
                "printf '%s\n' \"$@\" > args.txt\n"
                f"cp {payload_file} {out_path}\n",
                encoding="utf-8",
            )
        else:
            stub.write_text(
                "#!/bin/sh\n"
                "printf '%s\n' \"$@\" > args.txt\n"
                f"cat {payload_file}\n",
                encoding="utf-8",
            )
        stub.chmod(0o755)
        # Invoke with binary=None using a subprocess whose PATH starts with ws (real bwrap finds stub via PATH!)
        env = dict(os.environ, PATH=f"{ws}:{os.environ.get('PATH', '')}", PYTHONPATH=src_root)
        py_code = (
            "import json, pathlib; "
            f"import {mod.__name__} as m; "
            f"res = m.execute_in_sandbox(pathlib.Path({str(ws)!r}), request_id='req-stub', "
            f"input_digest={IN_DIG!r}, target_snapshot_digest={SNAP_DIG!r}, require_sandbox=True); "
            "print(json.dumps(res))"
        )
        sp = subprocess.run([sys.executable, "-c", py_code], env=env, capture_output=True, text=True, check=True)
        import json
        res = json.loads(sp.stdout)
        assert res["verdict"] == "PASS", (mod.__name__, res)
        assert res["claim_class"] == cclass, (mod.__name__, res)
        assert res["binary_digest"] == "sha256:" + sha256_bytes(stub.read_bytes()), mod.__name__
        got_args = (ws / "args.txt").read_text(encoding="utf-8").splitlines()
        assert got_args == exp_args_fn(out_path), (mod.__name__, got_args, exp_args_fn(out_path))
        # Explicit binary override kills `if binary is not None: argv[0] = binary`
        r_exp = mod.execute_in_sandbox(
            ws, request_id="req-exp", input_digest=IN_DIG, target_snapshot_digest=SNAP_DIG,
            binary=str(stub), require_sandbox=True,
        )
        assert r_exp["verdict"] == "PASS" and r_exp["claim_class"] == cclass


def test_kill_three_reference_oracle_survivors() -> None:
    assert mypy_reference.reference_verdict({"mypy_jsonl": '\n{"severity":"note"}\n'}) == "PASS"
    assert pytest_reference.reference_verdict({"junit_xml": '<testsuite><testcase classname="m" name="t"><error/></testcase></testsuite>'}) == "FAIL"
    assert ripgrep_reference.reference_verdict({"rg_jsonl": '\n{"type":"summary"}\n'}) == "PASS"
