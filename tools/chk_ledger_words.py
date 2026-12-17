#!/usr/bin/env python3
"""Master Product Design Status Ledger & Single-Card Word-Count Gate (Master L11/L15).

Reads docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md, computes whitespace-delimited
word counts between consecutive `<!-- SECTION ... -->` markers, verifies exact match
against every row in the §1 Status Ledger, and enforces the 1,200-word single-card
limit (respecting multi-card aggregates and ceilings listed in §0 Rule 6 / L11).
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
from typing import Dict, List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_MASTER = REPO_ROOT / "docs" / "design" / "S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md"

SEC_RE = re.compile(r"^<!--\s*SECTION\s+([A-Za-z0-9.\-]+)\s*\|\s*status:\s*([A-Z_]+)\s*-->$")
LEDGER_RE = re.compile(
    r"^([A-Za-z0-9.\-]+)\s+(ACCEPTED|DRAFT|FAILED|NOT_STARTED|ACCEPTED_WITH_DEFECTS)\s+(\d+)w\s+(.*)$"
)
SINGLE_CARD_LIMIT = 1200


def _parse_l11_authorized_ceilings(lines: List[str]) -> Dict[str, int]:
    """Parse authorized card ceilings (e.g. `F2 (2169w)` or `2.7 P1 (1320w)`) from §0 Rule 6 (L11)."""
    rule6_line = ""
    for line in lines[:40]:
        if line.startswith("6. Section card limit:"):
            rule6_line = line
            break
    if not rule6_line:
        return {}
    ceilings: Dict[str, int] = {}
    for m in re.finditer(r"\b(F\d+|2\.7)\b(?:\s+P1)?\s*\((\d+)w\)", rule6_line):
        ceilings[m.group(1)] = int(m.group(2))
    return ceilings


def _is_multi_card_aggregate(sid: str) -> bool:
    return "-" in sid or sid in {"A", "E", "F"}


def check_master_ledger_words(master_path: pathlib.Path = DEFAULT_MASTER) -> Tuple[bool, Dict[str, object]]:
    lines = master_path.read_text(encoding="utf-8").splitlines()
    markers: List[Tuple[int, str, str]] = []
    for idx, line in enumerate(lines, 1):
        m = SEC_RE.match(line.strip())
        if m:
            markers.append((idx, m.group(1), m.group(2)))

    actual_counts: Dict[str, Tuple[int, str]] = {}
    for i, (start, sid, st) in enumerate(markers):
        end = markers[i + 1][0] - 1 if i + 1 < len(markers) else len(lines)
        nw = sum(len(lines[k - 1].split()) for k in range(start, end + 1))
        actual_counts[sid] = (nw, st)

    ledger_rows: Dict[str, Tuple[int, str]] = {}
    in_ledger = False
    for line in lines:
        s = line.strip()
        if s.startswith("## 1. Status ledger"):
            in_ledger = True
            continue
        if in_ledger and s.startswith("## 2."):
            break
        if in_ledger:
            m = LEDGER_RE.match(s)
            if m:
                ledger_rows[m.group(1)] = (int(m.group(3)), m.group(2))

    mismatches: List[str] = []
    if set(actual_counts.keys()) != set(ledger_rows.keys()):
        missing_in_ledger = sorted(set(actual_counts) - set(ledger_rows))
        missing_in_markers = sorted(set(ledger_rows) - set(actual_counts))
        if missing_in_ledger:
            mismatches.append(f"Missing in Status Ledger: {missing_in_ledger}")
        if missing_in_markers:
            mismatches.append(f"Missing section markers: {missing_in_markers}")

    for sid in sorted(set(actual_counts) & set(ledger_rows)):
        act_w, act_st = actual_counts[sid]
        led_w, led_st = ledger_rows[sid]
        if act_w != led_w or act_st != led_st:
            mismatches.append(
                f"{sid}: ledger=({led_w}w, {led_st}) != actual=({act_w}w, {act_st})"
            )

    ceilings = _parse_l11_authorized_ceilings(lines)
    over_limit: List[str] = []
    for sid, (nw, _st) in actual_counts.items():
        if _is_multi_card_aggregate(sid):
            continue
        if nw > SINGLE_CARD_LIMIT:
            ceil = ceilings.get(sid)
            if ceil is None:
                over_limit.append(f"{sid}: {nw}w > {SINGLE_CARD_LIMIT}w with no L11 exception")
            elif nw > ceil:
                over_limit.append(f"{sid}: {nw}w > listed L11 ceiling {ceil}w")

    ok = (len(mismatches) == 0) and (len(over_limit) == 0)
    return ok, {
        "ok": ok,
        "markers": len(markers),
        "ledger_rows": len(ledger_rows),
        "mismatches": mismatches,
        "ceilings": ceilings,
        "over_limit": over_limit,
    }


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--master-path", type=pathlib.Path, default=DEFAULT_MASTER)
    args = ap.parse_args(argv)
    ok, report = check_master_ledger_words(args.master_path)
    print(
        f"CHK_LEDGER_WORDS ok={ok} markers={report['markers']} ledger_rows={report['ledger_rows']} "
        f"mismatches={len(report['mismatches'])} over_limit={len(report['over_limit'])} "
        f"ceilings={report['ceilings']}"
    )
    for err in report["mismatches"] + report["over_limit"]:
        print(f"  ERROR: {err}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
