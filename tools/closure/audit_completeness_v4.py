#!/usr/bin/env python3
"""Closure Audit: Completeness Verification from product/MUST-ALLOCATION-V4.csv (W2)."""
from __future__ import annotations

import csv
import pathlib
from collections import Counter
from typing import Dict

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
V4_PATH = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"


def audit_completeness_v4() -> Dict[str, object]:
    if not V4_PATH.is_file():
        return {"ok": False, "error": "product/MUST-ALLOCATION-V4.csv missing"}
    with V4_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    counts = Counter()
    errors = []
    for row in rows:
        mid = row["must_id"]
        block = row["block"]
        pres = row["producer_present"]
        ws = row["wire_status"]
        if pres == "Y" and ws == "PRODUCER_WIRED":
            counts["Y"] += 1
        elif pres == "N" and ws.startswith("WIRE-DEFERRED:"):
            counts["DEFERRED"] += 1
            if block in ("Block 2", "Block 3", "Block 4", "Block 5") and not row["needs_engine"].startswith("Y"):
                errors.append(f"{mid}: non-engine {block} MUST deferred")
        else:
            errors.append(f"{mid}: invalid status ({pres}, {ws})")

    ok = len(rows) == 196 and not errors and counts["Y"] + counts["DEFERRED"] == 196
    return {
        "ok": ok,
        "total_rows": len(rows),
        "wired_y": counts["Y"],
        "wire_deferred": counts["DEFERRED"],
        "errors": errors,
    }


def main() -> int:
    res = audit_completeness_v4()
    print(f"COMPLETENESS_V4_OK={res['ok']} TOTAL={res.get('total_rows')} "
          f"Y={res.get('wired_y')} DEFERRED={res.get('wire_deferred')} ERRORS={res.get('errors')}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
