"""PR-F3 Regression Tests: G3 README truth, G4 MUST-STATUS.csv cross-check, LF normalization, test-quality audit, LICENSE/NOTICE check."""
from __future__ import annotations

import csv
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import audit_test_quality  # noqa: E402
import gen_must_status  # noqa: E402

NORMALIZED_LF_FILES = (
    "B02-ACCOUNTING.md",
    "delivery-1-03/mutation_evidence.log",
    "delivery-1-04/mutation_evidence.log",
    "tests/vectors/golden_kernel_vectors.v6.0.1.json",
    "tools/run_full_suite_classified.py",
)


def test_g3_readme_truth_branch_and_scope() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "integration-r30-b1" in readme
    assert "04-INTELLIGENCE" not in readme
    assert "CI & Platform Scope" in readme
    assert "ubuntu-22.04" in readme and "ubuntu-24.04" in readme
    assert "NOT CI-TESTED" in readme
    assert "DEBT-01" in readme


def test_g4_must_status_csv_matches_v4_no_drift() -> None:
    rows = gen_must_status.build_must_status_rows()
    assert len(rows) == 196
    wired = sum(1 for r in rows if r["wire_status"] == "PRODUCER_WIRED")
    assert wired == 115
    rendered = gen_must_status.render_csv(rows)
    committed = (REPO_ROOT / "product" / "MUST-STATUS.csv").read_text(encoding="utf-8")
    assert committed == rendered
    v4_ids = [r["must_id"] for r in csv.DictReader((REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv").open(encoding="utf-8"))]
    assert [r["must_id"] for r in rows] == v4_ids


def test_debt03_five_non_protected_files_are_lf() -> None:
    for rel in NORMALIZED_LF_FILES:
        data = (REPO_ROOT / rel).read_bytes()
        assert b"\r" not in data, f"{rel} contains CR bytes"


def test_test_quality_audit_csv_matches_scan() -> None:
    rows = audit_test_quality.scan_test_quality()
    rendered = audit_test_quality.render_csv(rows)
    committed = (REPO_ROOT / "product" / "TEST-QUALITY-AUDIT.csv").read_text(encoding="utf-8")
    assert committed == rendered
    assert all(r["disposition"] and r["reason"] for r in rows)


def test_license_notice_gap_tracked_honestly() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "Apache-2.0" in pyproject
    ledger = {r["debt_id"]: r for r in csv.DictReader((REPO_ROOT / "product" / "DEBT-LEDGER.csv").open(encoding="utf-8"))}
    assert "DEBT-01" in ledger and ledger["DEBT-01"]["owner"] == "Ak"
