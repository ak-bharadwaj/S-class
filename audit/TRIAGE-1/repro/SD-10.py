#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

lines = (REPO / "docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md").read_text(encoding="utf-8").splitlines()

l8866, l8880 = lines[8865], lines[8879]
l12451, l13125 = lines[12450], lines[13124]
bad = ("Repeat an unevidenced agent assertion" in l8866 and "launch_receipt_digest absent" in l12451 and "Repeat an unevidenced agent assertion" in l8880 and "owner omitted" in l13125)
print(f"SD-10 E2_boilerplate_vs_AppF_mismatch={bad}")
sys.exit(1 if bad else 0)

