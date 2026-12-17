#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l121 = lines[120]
l10187 = lines[10186]
bad = ("T32b" not in l121 and "CH2-T32b" in l10187)
print(f"SD-07 CH2-T32b_in_L10187={'CH2-T32b' in l10187} in_TestRegistry_L121={'T32b' in l121}")
sys.exit(1 if bad else 0)

