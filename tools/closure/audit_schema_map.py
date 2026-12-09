#!/usr/bin/env python3
"""Closure Audit: Schema Validator Callers & product/SCHEMA-LEDGER.csv Map (W7)."""
from __future__ import annotations

import csv
import pathlib
from collections import Counter
from typing import Dict

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
LEDGER_PATH = REPO_ROOT / "product" / "SCHEMA-LEDGER.csv"


def audit_schema_map() -> Dict[str, object]:
    if not LEDGER_PATH.is_file():
        return {"ok": False, "error": "product/SCHEMA-LEDGER.csv missing"}
    on_disk = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in (
            list((REPO_ROOT / "src/sclass/product/schemas").glob("*.json"))
            + list((REPO_ROOT / "src/sclass/qualification/schemas").glob("*.json"))
        )
    )
    with LEDGER_PATH.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    counts = Counter()
    errors = []
    if sorted(r["schema_path"] for r in rows) != on_disk:
        errors.append("SCHEMA-LEDGER.csv inventory disagrees with disk schemas")
    for r in rows:
        st = r["status"]
        if st == "ACTIVE":
            counts["ACTIVE"] += 1
            callers = [c.strip() for c in r["src_callers"].split(";") if c.strip()]
            if not callers or any(not (REPO_ROOT / c).is_file() for c in callers):
                errors.append(f"{r['schema_path']}: invalid ACTIVE caller")
        elif st.startswith("DEFERRED:"):
            counts["DEFERRED"] += 1
        else:
            errors.append(f"{r['schema_path']}: invalid status {st}")

    return {
        "ok": len(on_disk) == 49 and not errors,
        "total": len(on_disk),
        "active": counts["ACTIVE"],
        "deferred": counts["DEFERRED"],
        "errors": errors,
    }


def main() -> int:
    res = audit_schema_map()
    print(f"SCHEMA_MAP_OK={res['ok']} TOTAL={res.get('total')} "
          f"ACTIVE={res.get('active')} DEFERRED={res.get('deferred')} ERRORS={res.get('errors')}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
