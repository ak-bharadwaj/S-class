#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ast
from collections import defaultdict
names = defaultdict(list)
for f in sorted((REPO / "src/sclass").rglob("*.py")):
    tree = ast.parse(f.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id.isupper() and not t.id.startswith("_") and "_" in t.id:
                    names[t.id].append(f.relative_to(REPO).as_posix())
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            nm = node.target.id
            if nm.isupper() and not nm.startswith("_") and "_" in nm:
                names[nm].append(f.relative_to(REPO).as_posix())
dups = {k: v for k, v in names.items() if len(v) > 1}
print(f"DEBT-05 dup_all_caps={dups}")
sys.exit(1 if len(dups) > 0 else 0)
