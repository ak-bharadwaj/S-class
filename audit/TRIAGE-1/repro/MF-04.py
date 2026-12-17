#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import json, subprocess, tempfile, shutil
from sclass.config.canonical import canonical_json_bytes

nan_bytes = canonical_json_bytes({"x": float("nan")})
int_key = canonical_json_bytes({1: "a"})
ws = Path(tempfile.mkdtemp(prefix="repro_mf04_"))
try:
    p = subprocess.run(
        [sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "d.sqlite")],
        input='{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}\n',
        text=True, capture_output=True, cwd=str(REPO), timeout=20,
    )
    print(f"MF-04 canonical_nan={nan_bytes!r} int_key={int_key!r} stdio_dup_key_rc={p.returncode} out={p.stdout.strip()}")
    sys.exit(1 if (nan_bytes == b'{"x":NaN}' and p.returncode == 0 and '"id": 2' in p.stdout) else 0)
finally:
    shutil.rmtree(ws, ignore_errors=True)
