#!/usr/bin/env python3
"""Build product/MUST-ALLOCATION-V5.csv alongside untouched V4 (160 wired, 36 deferred)."""
from __future__ import annotations

import csv
import pathlib
from collections import Counter

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
V4_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"
V5_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V5.csv"
MUST45_PATH = REPO_ROOT / "tools" / "b6_musts_grounding.csv"

PHASE_PRODUCER_MAP = {
    "PD-CH2-056": ("sclass.lifecycle.phases.p0:run_p0", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-057": ("sclass.lifecycle.phases.p0:run_p0", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-F1-004": ("sclass.lifecycle.phases.p1:run_p1", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-F7-003": ("sclass.lifecycle.phases.p1:run_p1", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-F7-004": ("sclass.lifecycle.phases.p1:run_p1", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-F7-006": ("sclass.lifecycle.phases.p1:run_p1", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-013": ("sclass.lifecycle.phases.p2:run_p2", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-014": ("sclass.lifecycle.phases.p2:run_p2", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-015": ("sclass.lifecycle.phases.p2:run_p2", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-016": ("sclass.lifecycle.phases.p2:run_p2", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-017": ("sclass.lifecycle.phases.p2:run_p2", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-018": ("sclass.lifecycle.phases.p2:run_p2", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-020": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-021": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-022": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-023": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-024": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-025": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-026": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-028": ("sclass.lifecycle.phases.p3:run_p3", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-029": ("sclass.lifecycle.phases.p4:run_p4", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-031": ("sclass.lifecycle.phases.p4:run_p4", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-032": ("sclass.lifecycle.phases.p4:run_p4", "tests/block6/test_6c_p0_p4_musts.py"),
    "PD-CH2-033": ("sclass.lifecycle.phases.p5:run_p5", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-034": ("sclass.lifecycle.phases.p5:run_p5", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-035": ("sclass.lifecycle.phases.p5:run_p5", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-036": ("sclass.lifecycle.phases.p5:run_p5", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-046": ("sclass.lifecycle.phases.p5:run_p5", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-047": ("sclass.lifecycle.phases.p5:run_p5", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-037": ("sclass.lifecycle.phases.p6:run_p6", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-038": ("sclass.lifecycle.phases.p6:run_p6", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-039": ("sclass.lifecycle.phases.p6:run_p6", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-040": ("sclass.lifecycle.phases.p6:run_p6", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-048": ("sclass.lifecycle.phases.p6:run_p6", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-041": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-042": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-043": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-044": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-045": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-050": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH4-002": ("sclass.lifecycle.phases.p7:run_p7", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-051": ("sclass.lifecycle.phases.p8:run_p8", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-052": ("sclass.lifecycle.phases.p9:run_p9", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-053": ("sclass.lifecycle.phases.p10:run_p10", "tests/block6/test_6d_p5_p11_musts.py"),
    "PD-CH2-054": ("sclass.lifecycle.phases.p11:run_p11", "tests/block6/test_6d_p5_p11_musts.py"),
}


def main() -> int:
    with MUST45_PATH.open(encoding="utf-8") as fh:
        ids45 = {r["must_id"] for r in csv.DictReader(fh)}
    assert ids45 == set(PHASE_PRODUCER_MAP.keys()), (ids45 ^ set(PHASE_PRODUCER_MAP.keys()))

    with V4_PATH.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    out_rows = []
    for row in rows:
        out = dict(row)
        mid = out["must_id"]
        if mid in PHASE_PRODUCER_MAP:
            prod, test_ref = PHASE_PRODUCER_MAP[mid]
            out["producer_present"] = "Y"
            out["producer_ref"] = prod
            out["wire_status"] = "PRODUCER_WIRED"
            out["deferred_to_wi"] = ""
            out["reason"] = f"Wired in Block 6 ({test_ref})."
        out_rows.append(out)

    with V5_PATH.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(out_rows)

    wired = sum(1 for r in out_rows if r["wire_status"] == "PRODUCER_WIRED")
    deferred = sum(1 for r in out_rows if r["wire_status"].startswith("WIRE-DEFERRED"))
    print(f"WROTE {V5_PATH.relative_to(REPO_ROOT)}: rows={len(out_rows)} wired={wired} deferred={deferred}")
    by_block = Counter((r["block"], r["producer_present"]) for r in out_rows)
    for (blk, pres), n in sorted(by_block.items()):
        print(f"  {blk} | producer_present={pres}: {n}")
    return 0 if len(out_rows) == 196 and wired == 160 and deferred == 36 else 1


if __name__ == "__main__":
    raise SystemExit(main())
