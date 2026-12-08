"""T1 completeness, edge-case, and fail-closed tests for sclass.product.registry."""
from __future__ import annotations

import ast
import concurrent.futures
import pathlib
import sys

from sclass.product import (
    evaluate,
    list_musts,
    release_verdict,
)
from sclass.product.gate import GateOutput, GateState
from sclass.product.registry_table import REGISTRY_TABLE_ROWS
from tests.helpers.qualification_helpers import test_only_registry_authority

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_195_ids() -> list[str]:
    import csv

    ids = []
    with open(REPO_ROOT / "product/MUST-ALLOCATION-V3.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["class"] != "RETIRED":
                ids.append(r["must_id"])
    return ids


def _check_completeness(entries) -> None:
    expected = _load_195_ids()
    got = [e.must_id for e in entries]
    assert len(got) == 195, f"Expected 195, got {len(got)}"
    assert len(set(got)) == 195, "Duplicate MUST IDs in registry"
    assert set(got) == set(expected), f"Mismatch: {set(got) ^ set(expected)}"
    assert "PD-CH4-013" not in set(got)


def test_registry_completeness_195_and_no_retired() -> None:
    _check_completeness(list_musts())


def test_registry_completeness_fail_before_remove_and_duplicate() -> None:
    entries = list(list_musts())
    # Remove one
    try:
        _check_completeness(entries[:-1])
        raise AssertionError("Should fail when 1 ID removed")
    except AssertionError:
        pass
    # Duplicate one
    try:
        _check_completeness(entries[:-1] + [entries[0]])
        raise AssertionError("Should fail when 1 ID duplicated")
    except AssertionError:
        pass


def test_registry_table_reproducible_byte_for_byte() -> None:
    sys.path.insert(0, str(REPO_ROOT / "tools"))
    import generate_registry_table  # type: ignore

    generated = generate_registry_table.render_registry_table(
        REPO_ROOT / "product/MUST-ALLOCATION-V3.csv",
        REPO_ROOT / "src/sclass/product",
    )
    committed = (REPO_ROOT / "src/sclass/product/registry_table.py").read_text(
        encoding="utf-8"
    )
    assert generated == committed


def test_no_constant_lambda_and_no_except_satisfied() -> None:
    reg_src = (REPO_ROOT / "src/sclass/product/registry.py").read_text(encoding="utf-8")
    tree = ast.parse(reg_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            dump = ast.dump(node)
            assert "SATISFIED" not in dump
    for row in REGISTRY_TABLE_ROWS:
        assert not row["function_name"].startswith("<lambda>")


def test_all_195_fail_closed_on_missing_authority_and_none_evidence() -> None:
    for entry in list_musts():
        r_no_auth = evaluate(entry.must_id, {}, authority=None)
        assert r_no_auth.state == GateState.MISSING, f"{entry.must_id} passed without auth"

        test_auth = test_only_registry_authority()
        r_none_ev = evaluate(entry.must_id, None, authority=test_auth)
        assert r_none_ev.state == GateState.MISSING, f"{entry.must_id} passed with None evidence"

        r_empty = evaluate(entry.must_id, {}, authority=test_auth)
        assert r_empty.state != GateState.SATISFIED, f"{entry.must_id} SATISFIED on empty evidence"


def test_registry_never_raise_and_edge_cases() -> None:
    test_auth = test_only_registry_authority()
    assert evaluate("PD-XX-999", {}, authority=test_auth).state == GateState.MISSING
    assert evaluate("pd-ch1-001", {}, authority=test_auth).state == GateState.MISSING
    assert evaluate(" PD-CH1-001 ", {}, authority=test_auth).state == GateState.MISSING
    assert evaluate(None, {}, authority=test_auth).state == GateState.MISSING  # type: ignore
    assert evaluate("PD-CH1-001", ["not", "mapping"], authority=test_auth).state == GateState.MISSING  # type: ignore
    assert evaluate("PD-CH1-001", {1: "bad"}, authority=test_auth).state == GateState.MISSING  # type: ignore
    huge = {f"k{i}": i for i in range(10001)}
    assert evaluate("PD-CH1-001", huge, authority=test_auth).state == GateState.MISSING
    # Unexpected key on named-param function
    from tests.helpers.qualification_helpers import (
        test_adapter_ref_for,
        use_test_only_qualified_registry,
    )

    with use_test_only_qualified_registry():
        r_extra = evaluate(
            "PD-F10-002",
            {"adapter": {}, "unexpected_extra": 1, "adapter_ref": test_adapter_ref_for("PD-F10-002")},
            authority=test_auth,
        )
    assert r_extra.state == GateState.MISSING
    assert "unexpected evidence key" in (r_extra.detail or "")
    # Wrong authority type (strings & forged non-capability values rejected)
    assert evaluate("PD-CH1-001", {}, authority=123).state == GateState.MISSING
    assert evaluate("PD-CH1-001", {}, authority="sclass.product.registry").state == GateState.MISSING


def test_all_11_needs_engine_musts_never_satisfied_without_qualification() -> None:
    test_auth = test_only_registry_authority()
    needs_engine_rows = [r for r in REGISTRY_TABLE_ROWS if r["needs_engine"]]
    assert len(needs_engine_rows) == 11
    for r in needs_engine_rows:
        mid = r["must_id"]
        out = evaluate(mid, {"policy_floor": "D1", "profile_depth": "D2"}, authority=test_auth)
        assert out.state == GateState.MISSING, f"{mid} did not return MISSING"
        assert out.detail == "ENGINE_NOT_QUALIFIED", f"{mid} detail={out.detail}"
        out_bool = evaluate(
            mid,
            {"policy_floor": "D1", "profile_depth": "D2", "adapter_qualified": True},
            authority=test_auth,
        )
        assert out_bool.state == GateState.MISSING
        assert out_bool.detail == "ENGINE_NOT_QUALIFIED"


def test_concurrent_calls_thread_safe() -> None:
    test_auth = test_only_registry_authority()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [
            ex.submit(evaluate, "PD-CH1-001", {}, authority=test_auth)
            for _ in range(32)
        ]
        results = [f.result().state for f in futs]
    assert all(s == results[0] for s in results)


def test_release_verdict_semantics() -> None:
    test_auth = test_only_registry_authority()
    rv_empty = release_verdict({}, authority=test_auth, required=["PD-CH1-001"])
    assert rv_empty.verdict == "BLOCKED"
    assert "PD-CH1-001" in rv_empty.missing_musts

    rv_unk = release_verdict({}, authority=test_auth, required=["PD-UNKNOWN-999"])
    assert rv_unk.verdict == "BLOCKED"
    assert "PD-UNKNOWN-999" in rv_unk.missing_musts


def test_release_verdict_subset_never_ready() -> None:
    test_auth = test_only_registry_authority()
    ev = {
        "PD-CH1-001": {
            "component_role": "control_plane",
            "responsibilities": ["gate_evaluation"],
            "owns_ide_semantics": False,
            "owns_model_semantics": False,
            "owns_worker_semantics": False,
        }
    }
    rv = release_verdict(ev, authority=test_auth, required=["PD-CH1-001"])
    assert rv.complete is False
    assert rv.verdict == "PARTIAL"
    assert rv.verdict != "READY"
