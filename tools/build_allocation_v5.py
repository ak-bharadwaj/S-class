#!/usr/bin/env python3
"""Build product/MUST-ALLOCATION-V5.csv alongside untouched V4 (160 wired, 36 deferred).

SD-04: producer_ref for all 45 Block 6 MUSTs is derived dynamically by AST-scanning
src/sclass/lifecycle/phases/p*.py so it cannot drift from the actual phase packs.
"""
from __future__ import annotations

import ast
import csv
import pathlib
from collections import Counter

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
V4_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"
V5_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V5.csv"
MUST45_PATH = REPO_ROOT / "tools" / "b6_musts_grounding.csv"
PHASES_DIR = REPO_ROOT / "src" / "sclass" / "lifecycle" / "phases"

TEST_REF_BY_PHASE = {
    "p0": "tests/block6/test_6c_p0_p4_musts.py",
    "p1": "tests/block6/test_6c_p0_p4_musts.py",
    "p2": "tests/block6/test_6c_p0_p4_musts.py",
    "p3": "tests/block6/test_6c_p0_p4_musts.py",
    "p4": "tests/block6/test_6c_p0_p4_musts.py",
    "p5": "tests/block6/test_6d_p5_p11_musts.py",
    "p6": "tests/block6/test_6d_p5_p11_musts.py",
    "p7": "tests/block6/test_6d_p5_p11_musts.py",
    "p8": "tests/block6/test_6d_p5_p11_musts.py",
    "p9": "tests/block6/test_6d_p5_p11_musts.py",
    "p10": "tests/block6/test_6d_p5_p11_musts.py",
    "p11": "tests/block6/test_6d_p5_p11_musts.py",
}


def discover_phase_producers() -> dict[str, tuple[str, str]]:
    """Scan src/sclass/lifecycle/phases/p*.py to map each MUST ID to (producer_ref, test_ref)."""
    found: dict[str, tuple[str, str]] = {}
    for pf in sorted(PHASES_DIR.glob("p*.py")):
        if not pf.stem[1:].isdigit():
            continue
        tree = ast.parse(pf.read_text(encoding="utf-8"), filename=pf.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("PD-"):
                mid = node.value
                prod_ref = f"sclass.lifecycle.phases.{pf.stem}:run_{pf.stem}"
                test_ref = TEST_REF_BY_PHASE[pf.stem]
                if mid in found and found[mid][0] != prod_ref:
                    raise RuntimeError(f"Duplicate phase owner for {mid}: {found[mid][0]} vs {prod_ref}")
                found[mid] = (prod_ref, test_ref)
    return found


def main() -> int:
    phase_map = discover_phase_producers()
    must45 = {r["must_id"] for r in csv.DictReader(MUST45_PATH.open(encoding="utf-8"))}
    missing = sorted(must45 - set(phase_map))
    if missing:
        raise RuntimeError(f"Block 6 MUSTs missing from phases/p*.py AST scan: {missing}")

    with V4_PATH.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    updated = 0
    for row in rows:
        mid = row["must_id"]
        if mid in must45:
            prod_ref, test_ref = phase_map[mid]
            row["wire_status"] = "PRODUCER_WIRED"
            if "producer_ref" in fieldnames:
                row["producer_ref"] = prod_ref
            if "producer_test_ref" in fieldnames:
                row["producer_test_ref"] = test_ref
            updated += 1

    with V5_PATH.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter(r["wire_status"] for r in rows)
    wired = counts.get("PRODUCER_WIRED", 0)
    deferred = sum(v for k, v in counts.items() if k.startswith("WIRE-DEFERRED"))
    print(f"Wrote {V5_PATH.relative_to(REPO_ROOT)}: updated={updated} wired={wired} deferred={deferred}")
    if updated != 45 or wired != 160 or deferred != 36:
        raise SystemExit(f"Unexpected V5 counts: updated={updated} wired={wired} deferred={deferred}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
