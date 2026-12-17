#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l3212, l3214, l3215 = lines[3211], lines[3213], lines[3214]
l10497, l10504 = lines[10496], lines[10503]
bad = ("CH4-T6" in l3212 and "CH4-T8" in l3214 and "CH4-T9" in l3215 and "threat row missing fixture" in l10497 and "happy" in l10504)
print(f"SD-09 matrix_drift={bad} CH4-T8={l10497.strip()} CH4-T9={l10504.strip()}")
sys.exit(1 if bad else 0)

