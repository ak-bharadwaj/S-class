#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l2074 = lines[2073]
bad = ("PD-CH2-039" in l2074 and "MISSING[PD-F7-006]" in l2074)
print(f"SD-06 L2074_row_PD-CH2-039_cites_MISSING[PD-F7-006]={bad}")
sys.exit(1 if bad else 0)

