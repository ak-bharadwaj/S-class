#!/usr/bin/env python3
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
for _p in reversed((REPO / "src", REPO / "10-CONFORMANCE", REPO / "20-RUNTIME", REPO, REPO / "tools", REPO / "tests/block2")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

mcp_contract = (REPO / "docs/design-notes/MCP-WIRE-CONTRACT-V1.md").read_text(encoding="utf-8")
adr1 = (REPO / "docs/ADR-1.md").read_text(encoding="utf-8")
exc_triage = (REPO / "docs/EXCEPTION-TRIAGE.md").read_text(encoding="utf-8")
mcp_init = (REPO / "src/sclass/mcp/__init__.py").read_text(encoding="utf-8")
bad_sym = ("MCPProtocolHandler" in exc_triage and "MCPProtocolHandler" not in mcp_init)
sclass_cli_exists = (REPO / "tools/cli/sclass.py").exists()
tools_list_is_rpc = ("tools/list" in mcp_contract and "SClassMCPServer" in mcp_contract)
print(f"DEBT-02 stale_MCPProtocolHandler={bad_sym} tools_cli_sclass_exists={sclass_cli_exists} tools_list_is_rpc={tools_list_is_rpc}")
sys.exit(1 if bad_sym else 0)
