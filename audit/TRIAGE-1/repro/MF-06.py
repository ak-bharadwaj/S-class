#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import json, subprocess, tempfile, shutil
from sclass.client import SClassClient
from sclass.guidance.provenance import resolve_state_binding_provenance
from tests.helpers.client_helpers import submit_signed_test_intent

ws = Path(tempfile.mkdtemp(prefix="repro_mf06_"))
try:
    c = SClassClient.connect(str(ws / "sclass.sqlite"))
    try:
        submit_signed_test_intent(c, "implement x.py", workspace_id="ws-e2e")
        prov = resolve_state_binding_provenance(c.get_state("ws-e2e"))
    finally:
        c.close()
    p = subprocess.run([sys.executable, "-m", "sclass.mcp", "--workspace", str(ws), "--db", str(ws / "sclass.sqlite")],
        input='{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n', text=True, capture_output=True, cwd=str(REPO), timeout=20)
    tools = [t["name"] for t in json.loads(p.stdout)["result"]["tools"]]
    print(f"MF-06 bp1_status={prov.status} bp1_reason={prov.reason_code} bp4_default_tools={tools}")
    sys.exit(1 if (prov.status == "BLOCKED" and "session_open" not in tools) else 0)
finally:
    shutil.rmtree(ws, ignore_errors=True)
