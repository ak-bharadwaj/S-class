"""Block 8 PR 8a repo-level tool & editor checks (DEBT-28, DEBT-30 static check).

Kept separate from module-importing unit tests because these inspect .git/ and editors/.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_debt28_gate_kernel_bytes_matches_trust_anchors() -> None:
    """8a-1: gate_kernel_bytes.py derives hashes from TRUST-ANCHORS.json (no stale H1b literal)."""
    gkb_src = (REPO_ROOT / "tools" / "gates" / "gate_kernel_bytes.py").read_text(encoding="utf-8")
    assert "629eae9d7c52be865dbc66a72f9359b5732bddfc90055464fa2ccfadabe6526a" not in gkb_src
    assert "TRUST-ANCHORS.json" in gkb_src
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "gates" / "gate_kernel_bytes.py")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "Gate 3 Result: PASS" in res.stdout
    assert "c408bbcc14714565" in res.stdout


def test_debt30_vscode_declared_commands_implemented() -> None:
    """8a-2: editors/vscode/extension.js implements every command declared in package.json."""
    pkg = json.loads((REPO_ROOT / "editors" / "vscode" / "package.json").read_text(encoding="utf-8"))
    ext_js = (REPO_ROOT / "editors" / "vscode" / "extension.js").read_text(encoding="utf-8")
    for cmd in pkg["contributes"]["commands"]:
        cid = cmd["command"]
        assert f"registerCommand('{cid}'" in ext_js, f"Missing command handler: {cid}"
