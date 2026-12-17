#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import subprocess
p = subprocess.run([sys.executable, "-m", "pip_audit", "-r", str(REPO / "requirements-audit.txt"), "--no-deps"], capture_output=True, text=True, timeout=120)
filelock_lines = [ln for ln in p.stdout.splitlines() if ln.strip().startswith("filelock ")]
print(f"MF-07 pip_audit_rc={p.returncode} filelock_advisories={len(filelock_lines)}")
sys.exit(1 if (p.returncode != 0 and len(filelock_lines) > 0) else 0)
