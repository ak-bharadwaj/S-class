#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l1999 = lines[1998]
l10314 = lines[10313]
bad = ("PD-CH2-047" in l1999 and "CH2-T47" in l1999 and "MISSING[PD-CH2-034]" in l10314)
print(f"SD-04 L1999_expects_CH2-047_while_CH2-T47_L10314={l10314.strip()}")
sys.exit(1 if bad else 0)

