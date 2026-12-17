#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

notices = [p.name for p in REPO.iterdir() if p.is_file() and ("NOTICE" in p.name.upper() or "LICENSE" in p.name.upper())]
pyp = (REPO / "pyproject.toml").read_text(encoding="utf-8")
print(f"DEBT-01 root_license_notice={notices} apache_in_pyproject={'Apache-2.0' in pyp}")
sys.exit(1 if (not notices and "Apache-2.0" in pyp) else 0)
