#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ast
p = REPO / "tests/product/test_a6_reference_impl.py"
tree = ast.parse(p.read_text(encoding="utf-8"))
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "test_a6_4_fault_injection_inert_when_none")
asserts = [n for n in ast.walk(fn) if isinstance(n, ast.Assert)]
print(f"DEBT-04 test_a6_4_fault_injection_inert_when_none_assert_count={len(asserts)}")
sys.exit(1 if len(asserts) == 0 else 0)
