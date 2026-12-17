#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l93 = lines[92]
l1814 = lines[1813]
bad = ("PD-CH2-013" in l1814 and "026" in l1814 and "019" in l93)
print(f"SD-08 L1814_range_013_026_includes_retired_019={bad}")
sys.exit(1 if bad else 0)

