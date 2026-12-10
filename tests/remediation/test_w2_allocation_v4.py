"""W2 Guard: product/MUST-ALLOCATION-V4.csv completeness and zero un-deferred Block 2-5 non-engine MUSTs."""
from __future__ import annotations

import csv
import pathlib
from collections import Counter

from sclass.guidance.producers import BLOCK5_MUST_PRODUCERS
from sclass.product.producers import B2_B3_PRODUCER_BINDINGS

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
V3_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V3.csv"
V4_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"


def test_allocation_v4_completeness_and_w2_invariants() -> None:
    assert V4_PATH.is_file(), "product/MUST-ALLOCATION-V4.csv missing"
    with V3_PATH.open(encoding="utf-8", newline="") as fh:
        v3_rows = list(csv.DictReader(fh))
    with V4_PATH.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        v4_rows = list(reader)

    for col in ("producer_present", "producer_ref", "wire_status", "deferred_to_wi", "reason"):
        assert col in fields

    assert len(v4_rows) == len(v3_rows) == 196
    assert [r["must_id"] for r in v4_rows] == [r["must_id"] for r in v3_rows]

    counts = Counter()
    for row in v4_rows:
        mid = row["must_id"]
        block = row["block"]
        pres = row["producer_present"]
        ws = row["wire_status"]
        assert pres in ("Y", "N")
        assert row["reason"].strip(), f"{mid}: empty reason"

        if pres == "Y":
            assert ws == "PRODUCER_WIRED", f"{mid}: producer_present=Y must have PRODUCER_WIRED, got {ws}"
            assert row["producer_ref"] and row["producer_ref"] != "NONE"
            counts["Y"] += 1
        else:
            assert ws.startswith("WIRE-DEFERRED:"), f"{mid}: expected WIRE-DEFERRED:<WI>:<reason>, got {ws}"
            parts = ws.split(":", 2)
            assert len(parts) == 3 and parts[1] and parts[2], f"{mid}: malformed {ws}"
            if block in ("Block 2", "Block 3", "Block 4", "Block 5"):
                assert row["needs_engine"].startswith("Y"), (
                    f"{mid} ({block}) is non-engine but deferred: {ws}"
                )
            counts["DEFERRED"] += 1

        if mid in B2_B3_PRODUCER_BINDINGS or mid in BLOCK5_MUST_PRODUCERS:
            assert pres == "Y"

    assert counts["Y"] == 115
    assert counts["DEFERRED"] == 81
