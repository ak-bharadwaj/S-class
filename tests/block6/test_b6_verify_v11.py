"""Tests for tools/b6_verify.py V11 AST gate (CL D-3 ruling)."""
from __future__ import annotations

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_b6_verify():
    spec = importlib.util.spec_from_file_location("b6_verify_v11_mod", ROOT / "tools" / "b6_verify.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_b6_verify_v11_catches_literals_and_kernel_asserts() -> None:
    mod = _load_b6_verify()
    bad_src = (
        "run_p5(test_delta_seq=1, failure_class='AssertionError', harness_error=False)\n"
        "run_p6(delta_files=['src/a.py'], claimed_symbols=['foo'])\n"
        "run_p7(rerun_results=['PASS', 'PASS'], required_floor=0)\n"
        "assert cp.authorize_work_node(cmd).disposition is R.RuntimeDisposition.APPLIED\n"
    )
    hits = mod._v11_scan_source(bad_src, "src/sclass/lifecycle/fake_run.py")
    assert sorted(h[2] for h in hits) == sorted([
        "LITERAL_ARG:run_p5(test_delta_seq=1)",
        "LITERAL_ARG:run_p5(failure_class='AssertionError')",
        "LITERAL_ARG:run_p5(harness_error=False)",
        "LITERAL_ARG:run_p6(delta_files=['src/a.py'])",
        "LITERAL_ARG:run_p6(claimed_symbols=['foo'])",
        "LITERAL_ARG:run_p7(rerun_results=['PASS', 'PASS'])",
        "LITERAL_ARG:run_p7(required_floor=0)",
        "ASSERT_KERNEL_CMD:cp.authorize_work_node(cmd).disposition is R.RuntimeDisposition.APPLIED",
    ]), hits


def test_b6_verify_v11_allows_derived_vars_and_justified_allowlist() -> None:
    mod = _load_b6_verify()
    good_src = (
        "run_p5(test_delta_seq=t_seq, adapter_name='pytest', category='contract testers', authority=None)\n"
        "run_p6(delta_files=d_files, execution_outcome=outcome, authority=None)\n"
        "run_p7(rerun_results=reruns, depth='D1', authority=None)\n"
        "_require_applied(cp.authorize_work_node(cmd), 'authorize')\n"
    )
    hits = mod._v11_scan_source(good_src, "src/sclass/lifecycle/good_run.py")
    assert hits == [], hits


def test_b6_verify_v11_passes_on_live_repo_targets() -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    mod.v11_no_t0_literals_or_kernel_asserts()
    assert mod.fails == [], mod.fails
