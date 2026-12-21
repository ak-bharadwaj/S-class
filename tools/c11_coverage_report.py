#!/usr/bin/env python3
"""C11 Branch Coverage Summary & Uncovered Branch Extractor (stdlib only)."""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
from typing import List


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coverage-json", required=True)
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--out-summary", required=True)
    args = ap.parse_args()

    data = json.loads(pathlib.Path(args.coverage_json).read_text(encoding="utf-8"))
    files = data.get("files", {})

    rows: List[dict] = []
    mod_lines: List[str] = []
    tot_br = 0
    tot_cov_br = 0
    tot_stmt = 0
    tot_cov_stmt = 0

    for fpath in sorted(files):
        info = files[fpath]
        s = info.get("summary", {})
        nb = int(s.get("num_branches", 0))
        cb = int(s.get("covered_branches", 0))
        ns = int(s.get("num_statements", 0))
        cs = int(s.get("covered_lines", 0))
        tot_br += nb
        tot_cov_br += cb
        tot_stmt += ns
        tot_cov_stmt += cs
        pct_b = (100.0 * cb / nb) if nb else 100.0
        pct_s = (100.0 * cs / ns) if ns else 100.0
        mod_lines.append(f"{fpath:<60} | stmt={cs:>4}/{ns:>4} ({pct_s:5.1f}%) | branch={cb:>4}/{nb:>4} ({pct_b:5.1f}%)")
        for src_ln, dst_ln in info.get("missing_branches", []):
            rows.append({
                "module": fpath.replace("\\", "/"),
                "from_line": src_ln,
                "to_line": dst_ln,
                "disposition": "UNCLASSIFIED",
                "reason": "",
            })

    out_csv = pathlib.Path(args.out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(fh, fieldnames=["module", "from_line", "to_line", "disposition", "reason"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    pct_tb = (100.0 * tot_cov_br / tot_br) if tot_br else 100.0
    pct_ts = (100.0 * tot_cov_stmt / tot_stmt) if tot_stmt else 100.0
    header = (
        f"C11_BRANCH_COVERAGE_SUMMARY\n"
        f"MODULES={len(files)}\n"
        f"STATEMENTS={tot_cov_stmt}/{tot_stmt} ({pct_ts:.2f}%)\n"
        f"BRANCHES={tot_cov_br}/{tot_br} ({pct_tb:.2f}%)\n"
        f"MISSING_BRANCH_EDGES={len(rows)}\n"
        + "-" * 100 + "\n"
    )
    summary_text = header + "\n".join(mod_lines) + "\n"
    pathlib.Path(args.out_summary).write_text(summary_text, encoding="utf-8", newline="\n")
    print(header.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
