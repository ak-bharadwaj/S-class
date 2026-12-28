#!/usr/bin/env python3
"""Standalone Block 6 closure audit (CL Ruling 1: NOT added to tools/closure/run_all.py)."""
from __future__ import annotations

import csv
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sclass.product.check_registry import get_registry
from sclass.product.registry_table import REGISTRY_TABLE_ROWS


def main() -> int:
    errors: list[str] = []
    # 1. All 45 MUSTs wired in V5 (160/36)
    v5_rows = list(csv.DictReader((REPO_ROOT / "product/MUST-ALLOCATION-V5.csv").open(encoding="utf-8")))
    wired = sum(1 for r in v5_rows if r["wire_status"] == "PRODUCER_WIRED")
    deferred = sum(1 for r in v5_rows if r["wire_status"].startswith("WIRE-DEFERRED"))
    ids45 = [r["must_id"] for r in csv.DictReader((REPO_ROOT / "tools/b6_musts_grounding.csv").open(encoding="utf-8"))]
    by_id = {r["must_id"]: r for r in v5_rows}
    if wired != 160 or deferred != 36:
        errors.append(f"V5 counts wrong: wired={wired} deferred={deferred}")
    unwired = [m for m in ids45 if by_id[m]["wire_status"] != "PRODUCER_WIRED"]
    if unwired:
        errors.append(f"unwired among 45 MUSTs: {unwired}")

    # 2. Referenced from tests/block6/
    blob = "\n".join(p.read_text(encoding="utf-8") for p in (REPO_ROOT / "tests/block6").rglob("*.py"))
    untested = [m for m in ids45 if m not in blob]
    if untested:
        errors.append(f"unreferenced in tests/block6/: {untested}")

    # 3. Reachable in registry table
    reg_ids = {row["must_id"] for row in REGISTRY_TABLE_ROWS}
    unreach = [m for m in ids45 if m not in reg_ids]
    if unreach:
        errors.append(f"unreachable in REGISTRY_TABLE_ROWS: {unreach}")

    # 4. Zero _submit_internal imports inside src/sclass/lifecycle/
    internal_hits = []
    for fp in sorted((REPO_ROOT / "src/sclass/lifecycle").rglob("*.py")):
        if "_submit_internal" in fp.read_text(encoding="utf-8"):
            internal_hits.append(str(fp.relative_to(REPO_ROOT)))
    if internal_hits:
        errors.append(f"_submit_internal found in lifecycle: {internal_hits}")

    # 5. Check registry still returns exactly 72
    chk_count = len(get_registry())
    if chk_count != 72:
        errors.append(f"check_registry count={chk_count} (expected 72)")

    result = {
        "ok": len(errors) == 0,
        "v5_wired": wired,
        "v5_deferred": deferred,
        "must45_unwired": len(unwired),
        "must45_untested": len(untested),
        "must45_unreachable": len(unreach),
        "lifecycle_submit_internal_hits": len(internal_hits),
        "check_registry_count": chk_count,
        "errors": errors,
    }
    print(f"[closure:block6] {result}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
