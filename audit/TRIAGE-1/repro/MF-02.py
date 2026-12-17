#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tempfile, shutil
import sclass_runtime_v6_0_1 as R

ws = Path(tempfile.mkdtemp(prefix="repro_mf02_"))
try:
    b = R.LinuxExecutionBoundary(ws)
    res = b._run_from_gate(b._gate_capability, ["/bin/sh", "-c", "head -n 1 /etc/passwd"])
    out = res.stdout.decode(errors="replace").strip()
    leaked = (res.returncode == 0 and out.startswith("root:"))
    print(f"MF-02 etc_passwd_rc={res.returncode} line={out!r}")
    sys.exit(1 if leaked else 0)
finally:
    shutil.rmtree(ws, ignore_errors=True)
