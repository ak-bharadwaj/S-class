#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l2003 = lines[2002]
l10323 = lines[10322]
l10540 = lines[10539]
bad = ("CH2-T48" in l2003 and "CH4-T12" in l2003 and "MISSING[PD-CH2-048]" in l10323)
print(f"SD-05 L2003_crossed_fixtures={bad} L10323={l10323.strip()} L10540={l10540.strip()}")
sys.exit(1 if bad else 0)

