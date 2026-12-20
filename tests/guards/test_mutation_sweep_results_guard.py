"""CI Guard: verify X3 mutation sweep CSV, coverage JSON, and evidence SHA256SUMS integrity."""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RESULTS_CSV = REPO_ROOT / "product" / "MUTATION-SWEEP-RESULTS.csv"
EQUIV_CSV = REPO_ROOT / "product" / "MUTATION-EQUIVALENTS.csv"
COV_EXC_CSV = REPO_ROOT / "product" / "COVERAGE-EXCEPTIONS.csv"
EVIDENCE_DIR = REPO_ROOT / "product" / "evidence"
VALID_STATUSES = frozenset({"KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT", "INVALID"})


def test_x3_mutation_sweep_results_schema_and_zero_baseline_failures() -> None:
    assert RESULTS_CSV.is_file() is True
    assert EQUIV_CSV.is_file() is True
    rows = list(csv.DictReader(RESULTS_CSV.open(encoding="utf-8")))
    assert len(rows) == 20362
    mods = {r["module"] for r in rows}
    assert len(mods) == 60
    assert all(r["status"] in VALID_STATUSES for r in rows) is True
    baseline_fails = [r for r in rows if r["status"] == "INVALID" and "baseline-fail" in r["description"]]
    assert baseline_fails == []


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
