#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l585 = lines[584]
l9450 = lines[9449]
bad = ("PD-F4-003" in l585 and "MISSING[PD-F1-003]" in l585 and "MISSING[PD-F4-002]" in l9450)
print(f"SD-02 L585_has_MISSING_PD-F1-003={'MISSING[PD-F1-003]' in l585} F4-T3={l9450.strip()}")
sys.exit(1 if bad else 0)

