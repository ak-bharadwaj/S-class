"""CI Guard: strict global verification of X3 mutation sweep CSV, coverage JSON, and evidence SHA256SUMS."""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import sys
from typing import Mapping, Sequence

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.mutation_sweep import is_structural_guard  # noqa: E402

RESULTS_CSV = REPO_ROOT / "product" / "MUTATION-SWEEP-RESULTS.csv"
EQUIV_CSV = REPO_ROOT / "product" / "MUTATION-EQUIVALENTS.csv"
COV_EXC_CSV = REPO_ROOT / "product" / "COVERAGE-EXCEPTIONS.csv"
EVIDENCE_DIR = REPO_ROOT / "product" / "evidence"
VALID_STATUSES = frozenset({"KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT", "INVALID"})

NONTERMINATING_ALLOWLIST = frozenset({
    # Infinite loop: re.match('', text[pos:]) matches 0 chars forever so pos never advances in while pos < n:.
    ("src/sclass/product/predicate_evaluator.py", "src_sclass_product_predicate_evaluator-M0761"),
    ("src/sclass/lifecycle/import_graph.py", "src_sclass_lifecycle_import_graph-M0011"),
    ("src/sclass/lifecycle/t0_inputs.py", "src_sclass_lifecycle_t0_inputs-M0364"),
    ("src/sclass/lifecycle/run.py", "src_sclass_lifecycle_run-M0277"),
    ("src/sclass/lifecycle/run.py", "src_sclass_lifecycle_run-M0343"),
    ("src/sclass/lifecycle/run.py", "src_sclass_lifecycle_run-M0344"),
    ("src/sclass/knowledge/digest.py", "src_sclass_knowledge_digest-M0011"),
})


def _is_truncated_killing_test(nodeid: str) -> bool:
    s = (nodeid or "").strip()
    if not s:
        return False
    if s.endswith("...") or s.endswith("::") or "::" not in s:
        return True
    depth = 0
    for ch in s:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth < 0:
                return True
    if depth != 0:
        return True
    if "[" in s and not s.endswith("]"):
        return True
    return False


def _validate_mutation_sweep_results(
    results_rows: Sequence[Mapping[str, str]],
    equiv_rows: Sequence[Mapping[str, str]],
    cov_exc_rows: Sequence[Mapping[str, str]],
    *,
    expect_full_repo: bool = True,
) -> None:
    """Strictly validate mutation sweep rows against equivalents, allowlists, and structural-guard bans."""
    if expect_full_repo:
        assert len(results_rows) == 29664
        mods = {r["module"] for r in results_rows}
        assert len(mods) == 126

    assert all(r["status"] in VALID_STATUSES for r in results_rows) is True
    baseline_fails = [
        r for r in results_rows
        if r["status"] == "INVALID" and "baseline-fail" in r["description"]
    ]
    assert baseline_fails == []

    assert all(r["proof"].strip() != "" for r in equiv_rows) is True
    eq_keys = {(r["module"], r["mutant_id"]) for r in equiv_rows}
    res_by_key = {(r["module"], r["mutant_id"]): r for r in results_rows}

    # Global rule: zero unexplained SURVIVED/UNCOVERED/TIMEOUT/INVALID across ALL modules.
    unexplained = [
        (r["module"], r["mutant_id"], r["status"])
        for r in results_rows
        if r["status"] != "KILLED"
        and not (r["status"] == "SURVIVED" and (r["module"], r["mutant_id"]) in eq_keys)
        and not (
            r["status"] == "TIMEOUT"
            and (r["module"], r["mutant_id"]) in NONTERMINATING_ALLOWLIST
            and "TIMEOUT-NONTERMINATING" in r["description"]
        )
    ]
    assert unexplained == []

    # Strict bijection: every row in MUTATION-EQUIVALENTS.csv MUST be SURVIVED in results CSV (eq_minus_surv == 0).
    eq_not_survived = [
        (mod, mid, res_by_key[(mod, mid)]["status"] if (mod, mid) in res_by_key else "MISSING")
        for (mod, mid) in sorted(eq_keys)
        if (mod, mid) not in res_by_key or res_by_key[(mod, mid)]["status"] != "SURVIVED"
    ]
    assert eq_not_survived == []

    # Reject truncated parametrized nodeids in killing_test.
    truncated = [
        (r["module"], r["mutant_id"], r["killing_test"])
        for r in results_rows
        if (r.get("killing_test") or "").strip() and _is_truncated_killing_test(r["killing_test"])
    ]
    assert truncated == []

    # Reject any KILLED row whose killing_test is a designated structural/AST/byte-for-byte guard.
    structural_kills = [
        (r["module"], r["mutant_id"], r["killing_test"])
        for r in results_rows
        if r["status"] == "KILLED" and is_structural_guard(r.get("killing_test", ""))
    ]
    assert structural_kills == []

    # Zero OPEN-FOLLOWUP coverage exceptions across all 61 mutation-sweep modules.
    sweep_mods = {r["module"] for r in results_rows}
    open_exc = [
        (r["module"], r["from_line"], r["to_line"])
        for r in cov_exc_rows
        if r["module"] in sweep_mods and r["disposition"] == "OPEN-FOLLOWUP"
    ]
    assert open_exc == []


def test_x3_mutation_sweep_results_schema_and_zero_baseline_failures() -> None:
    assert RESULTS_CSV.is_file() is True
    assert EQUIV_CSV.is_file() is True
    assert COV_EXC_CSV.is_file() is True
    rows = list(csv.DictReader(RESULTS_CSV.open(encoding="utf-8")))
    eq_rows = list(csv.DictReader(EQUIV_CSV.open(encoding="utf-8")))
    exc_rows = list(csv.DictReader(COV_EXC_CSV.open(encoding="utf-8")))
    _validate_mutation_sweep_results(rows, eq_rows, exc_rows, expect_full_repo=True)


def test_x3_mutation_sweep_results_guard_self_test() -> None:
    """Synthetic self-test proving the strict guard rejects every forbidden condition."""
    good_res = [
        {
            "mutant_id": "m-K1",
            "module": "src/sclass/product/demo.py",
            "line": "1",
            "operator": "int_inc",
            "status": "KILLED",
            "killing_test": "tests/product/test_demo.py::test_beh[case-1]",
            "description": "1 -> 2",
        },
        {
            "mutant_id": "m-E1",
            "module": "src/sclass/product/demo.py",
            "line": "2",
            "operator": "branch_true_false",
            "status": "SURVIVED",
            "killing_test": "",
            "description": "if cond -> if False",
        },
    ]
    good_eq = [
        {
            "mutant_id": "m-E1",
            "module": "src/sclass/product/demo.py",
            "line": "2",
            "operator": "branch_true_false",
            "proof": "Proven equivalent by behavioural differential check.",
        }
    ]
    _validate_mutation_sweep_results(good_res, good_eq, [], expect_full_repo=False)

    # (a) Fake SURVIVED row not in equivalents must fail.
    bad_surv = good_res + [
        {
            "mutant_id": "m-FAKE",
            "module": "src/sclass/product/demo.py",
            "line": "3",
            "operator": "int_inc",
            "status": "SURVIVED",
            "killing_test": "",
            "description": "fake survivor",
        }
    ]
    with pytest.raises(AssertionError):
        _validate_mutation_sweep_results(bad_surv, good_eq, [], expect_full_repo=False)

    # (b) Stale equivalent row marked KILLED (eq_minus_surv > 0) must fail.
    stale_eq_res = [dict(good_res[0]), dict(good_res[1], status="KILLED", killing_test="tests/product/test_demo.py::test_x")]
    with pytest.raises(AssertionError):
        _validate_mutation_sweep_results(stale_eq_res, good_eq, [], expect_full_repo=False)

    # (c) Truncated parametrized nodeid must fail.
    trunc_res = [dict(good_res[0], killing_test="tests/product/test_demo.py::test_beh[case-1"), dict(good_res[1])]
    with pytest.raises(AssertionError):
        _validate_mutation_sweep_results(trunc_res, good_eq, [], expect_full_repo=False)

    # (d) Structural-guard killing_test must fail.
    sg_res = [
        dict(
            good_res[0],
            killing_test="tests/block2/test_registry_completeness.py::test_registry_table_reproducible_byte_for_byte",
        ),
        dict(good_res[1]),
    ]
    with pytest.raises(AssertionError):
        _validate_mutation_sweep_results(sg_res, good_eq, [], expect_full_repo=False)


def test_x3_coverage_json_and_exceptions_consistent() -> None:
    cov_path = EVIDENCE_DIR / "coverage.json"
    assert cov_path.is_file() is True
    assert COV_EXC_CSV.is_file() is True
    data = json.loads(cov_path.read_text(encoding="utf-8"))
    assert len(data["files"]) >= 130
    exc_rows = list(csv.DictReader(COV_EXC_CSV.open(encoding="utf-8")))
    assert len(exc_rows) >= 1
    assert all(r["disposition"] and r["reason"] for r in exc_rows) is True


def test_x3_evidence_sha256sums_match() -> None:
    sums_path = EVIDENCE_DIR / "SHA256SUMS"
    assert sums_path.is_file() is True
    checked = 0
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected_hex, rel_name = line.split(None, 1)
        target = EVIDENCE_DIR / rel_name
        assert target.is_file() is True, f"Missing evidence file: {rel_name}"
        actual_hex = hashlib.sha256(target.read_bytes()).hexdigest()
        assert actual_hex == expected_hex, f"SHA256 mismatch for {rel_name}"
        checked += 1
    assert checked >= 8
