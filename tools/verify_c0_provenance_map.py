#!/usr/bin/env python3
"""Verify product/C0-PROVENANCE-MAP.json against repository files and symbols (WI-120)."""
from __future__ import annotations

import json
import pathlib
import sys
from typing import Any, Dict, List

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MAP_JSON_PATH = REPO_ROOT / "product" / "C0-PROVENANCE-MAP.json"


def verify_provenance_map(map_path: pathlib.Path = MAP_JSON_PATH, *, print_rows: bool = True) -> tuple[bool, Dict[str, Any]]:
    """Verify every provenance row's file, 1-based line number, symbol, and required metadata."""
    data = json.loads(map_path.read_text(encoding="utf-8"))
    rows: List[Dict[str, Any]] = data.get("rows", [])

    counts: Dict[str, int] = {}
    failures: List[str] = []
    results: List[str] = []

    required_keys = (
        "category",
        "field",
        "authoritative_source_file",
        "authoritative_source_line",
        "authoritative_symbol",
        "who_may_write",
        "consumed_by",
        "fail_closed_behaviour",
        "quoted_code",
        "test_name",
    )

    for idx, row in enumerate(rows, start=1):
        cat = str(row.get("category", ""))
        counts[cat] = counts.get(cat, 0) + 1
        fld = str(row.get("field", ""))
        rel_file = str(row.get("authoritative_source_file", ""))
        line_no = row.get("authoritative_source_line")
        sym = str(row.get("authoritative_symbol", ""))

        missing_keys = [k for k in required_keys if not row.get(k)]
        if missing_keys:
            msg = f"FAIL [{idx}] {cat}.{fld}: empty metadata keys {missing_keys}"
            failures.append(msg)
            results.append(msg)
            continue

        fpath = REPO_ROOT / rel_file
        if not fpath.is_file():
            msg = f"FAIL [{idx}] {cat}.{fld}: missing file {rel_file}"
            failures.append(msg)
            results.append(msg)
            continue

        lines = fpath.read_text(encoding="utf-8").splitlines()
        if not isinstance(line_no, int) or line_no < 1 or line_no > len(lines):
            msg = f"FAIL [{idx}] {cat}.{fld}: invalid line {line_no} for {rel_file} (total={len(lines)})"
            failures.append(msg)
            results.append(msg)
            continue

        actual_line = lines[line_no - 1]
        if sym not in actual_line:
            msg = f"FAIL [{idx}] {cat}.{fld}: symbol {sym!r} not found at {rel_file}:{line_no} ({actual_line.strip()!r})"
            failures.append(msg)
            results.append(msg)
            continue

        msg = f"OK   [{idx:02d}] {cat:<16} | {fld:<34} | {rel_file}:{line_no} ({sym})"
        results.append(msg)

    expected_counts = {
        "StateBinding": 11,
        "CausalFrontier": 13,
        "EventLineage": 3,
        "MCPSQLiteLineage": 3,
    }
    for cat, exp_n in expected_counts.items():
        if counts.get(cat, 0) != exp_n:
            failures.append(f"FAIL count mismatch for {cat}: expected {exp_n}, got {counts.get(cat, 0)}")

    if print_rows:
        for r in results:
            print(r)
        print(
            f"Summary: rows={len(rows)} counts={counts} failures={len(failures)}"
        )

    return len(failures) == 0, {
        "total_rows": len(rows),
        "counts": counts,
        "failures": failures,
        "results": results,
    }


def main() -> int:
    ok, _ = verify_provenance_map(print_rows=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
