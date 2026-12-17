#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

targets = [
    "B02-ACCOUNTING.md", "delivery-1-03/mutation_evidence.log", "delivery-1-04/mutation_evidence.log",
    "tests/guards/test_kernel_enum_guard.py", "tests/vectors/golden_kernel_vectors.v6.0.1.json",
    "tools/run_full_suite_classified.py",
]
crlf = [t for t in targets if b"\r\n" in (REPO / t).read_bytes()]
print(f"DEBT-03 crlf_count={len(crlf)} files={crlf}")
sys.exit(1 if len(crlf) > 0 else 0)
