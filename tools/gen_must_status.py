#!/usr/bin/env python3
"""G4 Generator & Verifier: product/MUST-STATUS.csv cross-checked against MUST-ALLOCATION-V4.csv."""
from __future__ import annotations

import argparse
import csv
import pathlib
from typing import Dict, List

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
V4_CSV = REPO_ROOT / "product" / "MUST-ALLOCATION-V4.csv"
RESULT_CSV = REPO_ROOT / "product" / "MUST-RESULT-TABLE.csv"
GAMING_CSV = REPO_ROOT / "product" / "PUBLIC-GAMING-AUDIT.csv"
OUT_CSV = REPO_ROOT / "product" / "MUST-STATUS.csv"

FIELDNAMES = (
    "must_id",
    "block",
    "wi",
    "needs_engine",
    "wire_status",
    "deferred_to_wi",
    "evaluator_ref",
    "evidence_outcome",
    "public_gaming_fixed",
    "notes",
)


def build_must_status_rows() -> List[Dict[str, str]]:
    v4_rows = list(csv.DictReader(V4_CSV.open(encoding="utf-8")))
    result_by_id = {r["must_id"]: r for r in csv.DictReader(RESULT_CSV.open(encoding="utf-8"))}
    gaming_by_id: Dict[str, List[str]] = {}
    if GAMING_CSV.exists():
        for r in csv.DictReader(GAMING_CSV.open(encoding="utf-8")):
            gaming_by_id.setdefault(r["must_id"], []).append(r.get("offending_input", "fixed"))

    out: List[Dict[str, str]] = []
    for r in v4_rows:
        mid = r["must_id"]
        res = result_by_id.get(mid)
        pg = gaming_by_id.get(mid, [])
        if r.get("wire_status") == "RETIRED":
            notes = r.get("reason", "retired")
        elif res is None:
            notes = "no MUST-RESULT-TABLE entry (check retired status)"
        else:
            notes = r.get("reason", "")
        out.append(
            {
                "must_id": mid,
                "block": r.get("block", ""),
                "wi": r.get("wi", ""),
                "needs_engine": r.get("needs_engine", ""),
                "wire_status": r.get("wire_status", ""),
                "deferred_to_wi": r.get("deferred_to_wi", ""),
                "evaluator_ref": res.get("evaluator_ref", "") if res else "",
                "evidence_outcome": res.get("evidence_outcome", "RETIRED") if res else "RETIRED",
                "public_gaming_fixed": "Y" if pg else "N",
                "notes": notes,
            }
        )
    return out


def render_csv(rows: List[Dict[str, str]]) -> str:
    import io

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDNAMES, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    rows = build_must_status_rows()
    text = render_csv(rows)
    wired = sum(1 for r in rows if r["wire_status"] == "PRODUCER_WIRED")
    deferred = len(rows) - wired
    if args.check:
        current = OUT_CSV.read_text(encoding="utf-8") if OUT_CSV.exists() else ""
        if current != text:
            print("MUST_STATUS_DRIFT: run python tools/gen_must_status.py --write")
            return 1
        print(f"MUST_STATUS_OK: total={len(rows)} wired={wired} non_wired={deferred}")
        return 0
    OUT_CSV.write_text(text, encoding="utf-8", newline="\n")
    print(f"MUST_STATUS_WRITTEN: total={len(rows)} wired={wired} non_wired={deferred}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
