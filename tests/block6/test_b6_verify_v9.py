"""Tests for tools/b6_verify.py V9 AST gate (CL D-1 ruling)."""
from __future__ import annotations

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_b6_verify():
    spec = importlib.util.spec_from_file_location("b6_verify_v9_mod", ROOT / "tools" / "b6_verify.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_b6_verify_v9_catches_string_bool_and_digest_literals() -> None:
    mod = _load_b6_verify()
    bad_src = (
        'run_p10(kernel_release_evaluation="DENIED", state=st)\n'
        'run_p7(is_f10_qualified=True, agent_asserts_closure=False, kernel_closure_result="CLOSED")\n'
        'run_p6(has_kernel_receipt=True, kernel_receipt_digest="sha256:" + "a" * 64)\n'
        'mod.run_p6(kernel_denied=False, kernel_receipt_digest="sha256:deadbeef")\n'
    )
    hits = mod._v9_scan_source(bad_src, "tests/block6/fake_real_path.py")
    caught = [h[2] for h in hits]
    assert caught == [
        "run_p10(kernel_release_evaluation='DENIED')",
        "run_p7(is_f10_qualified=True)",
        "run_p7(agent_asserts_closure=False)",
        "run_p7(kernel_closure_result='CLOSED')",
        "run_p6(has_kernel_receipt=True)",
        "run_p6(kernel_receipt_digest='sha256:' + 'a' * 64)",
        "run_p6(kernel_denied=False)",
        "run_p6(kernel_receipt_digest='sha256:deadbeef')",
    ], caught


def test_b6_verify_v9_allows_derived_values_and_non_pack_calls() -> None:
    mod = _load_b6_verify()
    good_src = (
        'run_p10(state=st, release_id="rel-1", authority=auth)\n'
        'run_p6(execution_outcome=outcome, state=st, delta_id=did, authority=auth)\n'
        'run_p7(state=st, evidence_id=ev_id, obligation_id=obl_id, kernel_closure_result=derived_closure, authority=auth)\n'
        'run_p5(is_f10_qualified=derived_qual, authority=auth)\n'
        'helper_fn(kernel_release_evaluation="DENIED", is_f10_qualified=True)\n'
    )
    hits = mod._v9_scan_source(good_src, "tests/block6/fake_real_path.py")
    assert hits == [], hits


def test_b6_verify_v9_passes_on_live_repo_targets() -> None:
    mod = _load_b6_verify()
    mod.fails.clear()
    mod.v9_no_kernel_fact_literals()
    assert mod.fails == [], mod.fails
