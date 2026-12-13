"""C10 Regression Tests for SYNTHETIC Master Fixtures & Pair Coverage."""
from __future__ import annotations

import csv
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT, REPO_ROOT / "src", REPO_ROOT / "tools", REPO_ROOT / "tests/block2"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from tools.pair_evidence_inputs import verify_and_collect_synthetic_rows  # noqa: E402

CSV_PATH = REPO_ROOT / "product" / "SYNTHETIC-FIXTURES.csv"


def test_c10_synthetic_fixtures_complete_and_verified() -> None:
    counts, live_rows = verify_and_collect_synthetic_rows()
    assert counts["registry_musts"] == 195
    assert counts["v4_lacking_happy"] == 94
    assert counts["v4_lacking_happy_by_block"]["Block 2"] == 40
    assert counts["v4_lacking_happy_by_block"]["Block 5"] == 4
    assert counts["v4_lacking_gaming"] == 18
    assert counts["synthetic_happy_verified"] == 94
    assert counts["synthetic_gaming_verified"] == 18
    assert counts["covered_happy_after"] == 195
    assert counts["no_master_happy_pair_after"] == 0

    assert CSV_PATH.is_file(), "product/SYNTHETIC-FIXTURES.csv missing"
    assert b"\r" not in CSV_PATH.read_bytes()
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        committed_rows = list(csv.DictReader(fh))
    assert committed_rows == live_rows
    assert len(committed_rows) == 112
    for row in committed_rows:
        assert row["source"].startswith("SYNTHETIC:master:L"), row
