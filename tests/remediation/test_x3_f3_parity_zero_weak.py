"""Regression tests for X3-F3: parity zero-weak, exemption rule, and F1-T8/F2-T10/F2-T12/F4-T2 fixes."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "src"),
    str(REPO_ROOT / "tools"),
    str(REPO_ROOT / "10-CONFORMANCE"),
    str(REPO_ROOT / "20-RUNTIME"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fixture_parity_scan  # noqa: E402
from sclass.product.gate import GateState  # noqa: E402
from sclass.product.registry import evaluate  # noqa: E402
from tests.helpers.qualification_helpers import (  # noqa: E402
    attach_test_adapter_ref,
    test_only_registry_authority,
    use_test_only_qualified_registry,
)


def _eval(must_id: str, evidence: dict):
    auth = test_only_registry_authority()
    with use_test_only_qualified_registry():
        return evaluate(must_id, attach_test_adapter_ref(must_id, evidence), authority=auth)


def test_f1_t8_missing_structural_diff_blocks_on_human_via_registry() -> None:
    out = _eval(
        "PD-F1-005",
        {
            "artifact": {
                "artifact_class": "invariant",
                "contract": "def f(): pass",
                "positive": "p",
                "negative": "n",
                "confirmed": {"predicate": "x LESS_OR_EQUAL 10"},
                "proposed": {"predicate": "x LESS_OR_EQUAL 20"},
            },
            "confirmed_artifact": {"predicate": "x LESS_OR_EQUAL 10"},
            "structural_diff_procedure": None,
        },
    )
    assert out.state is GateState.BLOCKED_ON_HUMAN
    assert out.must_id == "PD-F1-005"
    assert str(out) == "BLOCKED_ON_HUMAN[PD-F1-005]"

    # Missing artifact + missing procedure still fails closed as MISSING[PD-F1-005].
    out_no_art = _eval("PD-F1-005", {"confirmed_artifact": {}})
    assert out_no_art.state is GateState.MISSING
    assert out_no_art.must_id == "PD-F1-005"


def test_f4_t2_accepts_canonical_depth_dimensions_and_critical_flag() -> None:
    out = _eval(
        "PD-F4-001",
        {
            "lane_selection_mode": "deterministic",
            "profile_derived_depth": "D4",
            "policy_floor": "D4",
            "depth_dimensions": {
                "planning": "D2", "discovery": "D2", "context": "D2", "domain_model": "D3",
                "data_model": "D3", "architecture": "D3", "testing": "D3", "verification": "D4",
                "recovery": "D3", "independence": "D3",
            },
            "critical_flag": False,
            "requested_lane": "CRITICAL",
        },
    )
    assert out.state is GateState.SATISFIED
    assert out.explain.get("computed_lane") == "CRITICAL"


def test_f2_t10_compound_tautology_and_weakening_via_registry() -> None:
    taut = _eval(
        "PD-F2-001",
        {
            "grammar_checked": True,
            "consumer": "f1_adequacy",
            "spec": {
                "predicate": "x LESS_THAN 500000 OR NOT(x LESS_THAN 500000)",
                "schema": {"x": {"type": "Int", "domain": [0, 999999]}},
            },
        },
    )
    assert str(taut) == "MISSING[PD-F1-004]"

    weak = _eval(
        "PD-F2-001",
        {
            "grammar_checked": True,
            "consumer": "weakening_control",
            "spec": {
                "old_predicate": "x LESS_THAN 900000",
                "new_predicate": "x LESS_THAN 900000 OR NOT(x LESS_THAN 900000)",
                "schema": {"x": {"type": "Int", "domain": [0, 999999]}},
            },
        },
    )
    assert str(weak) == "BLOCKED_ON_HUMAN[PD-F1-005]"


def test_f2_t12_optimized_vs_reference_divergence_fails_closed() -> None:
    bad = _eval(
        "PD-F2-002",
        {
            "finite_domain_checked": True,
            "consumer": "p3_invariant",
            "spec": {
                "predicate": "(x = 2) OR (x = 7)",
                "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]}},
                "optimized_result": "UNSAT",
            },
        },
    )
    assert str(bad) == "MISSING[PD-F2-002]"

    good = _eval(
        "PD-F2-002",
        {
            "finite_domain_checked": True,
            "consumer": "p3_invariant",
            "spec": {
                "predicate": "(x = 2) OR (x = 7)",
                "schema": {"x": {"type": "Int", "domain": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]}},
                "optimized_result": "SAT",
            },
        },
    )
    assert good.state is GateState.SATISFIED


def test_parity_scan_rejects_non_duplicate_and_dangling_exemptions(tmp_path: pathlib.Path) -> None:
    bad_elsewhere = tmp_path / "bad_elsewhere.csv"
    bad_elsewhere.write_text(
        'fixture_id,must_id,master_line,reason\n'
        'F10-T7_branch2,PD-F10-006,1038,"tested elsewhere in unit tests"\n',
        encoding="utf-8",
    )
    assert fixture_parity_scan.run_scan(exemptions_path=bad_elsewhere, print_rows=False) == 1

    bad_dangling = tmp_path / "bad_dangling.csv"
    bad_dangling.write_text(
        'fixture_id,must_id,master_line,reason\n'
        'F10-T7_branch2,PD-F10-006,1038,"duplicate of NONEXISTENT-FIXTURE"\n',
        encoding="utf-8",
    )
    assert fixture_parity_scan.run_scan(exemptions_path=bad_dangling, print_rows=False) == 1

    assert fixture_parity_scan.run_scan(print_rows=False) == 0
