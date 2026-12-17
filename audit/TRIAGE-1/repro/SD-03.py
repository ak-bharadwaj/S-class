#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l1845 = lines[1844]
l9626 = lines[9625]
l10049 = lines[10048]
bad = ("CH2-T13" in l1845 and "F6-T2" in l1845 and "MISSING[PD-CH2-025]" in l1845)
print(f"SD-03 L1845_cross_fixtures={bad} L9626={l9626.strip()} L10049={l10049.strip()}")
sys.exit(1 if bad else 0)

