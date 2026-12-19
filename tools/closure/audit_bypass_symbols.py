#!/usr/bin/env python3
"""Closure Audit: Authority / Bypass Symbol Scan in src/sclass (W4)."""
from __future__ import annotations

import ast
import pathlib
from typing import Dict, List

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_SCLASS_DIR = REPO_ROOT / "src" / "sclass"
_FORBIDDEN_CAP_ATTRS = frozenset({"_gate_capability", "_run_from_gate"})


def _scan_ast_gate_capability_access(tree: ast.AST, rel: str) -> List[str]:
    found: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _FORBIDDEN_CAP_ATTRS:
            found.append(f"{rel}:{node.lineno}: AST attribute access .{node.attr}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("getattr", "hasattr", "setattr")
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in _FORBIDDEN_CAP_ATTRS
        ):
            found.append(f"{rel}:{node.lineno}: AST {node.func.id}(..., {node.args[1].value!r})")
    return found


def audit_bypass_symbols() -> Dict[str, object]:
    violations: List[str] = []
    for py in sorted(SRC_SCLASS_DIR.rglob("*.py")):
        rel = py.relative_to(REPO_ROOT).as_posix()
        txt = py.read_text(encoding="utf-8")
        if "_BOUNDARY_TEST_TOKEN" in txt:
            violations.append(f"{rel}: _BOUNDARY_TEST_TOKEN")
        if "Ed25519PrivateKey.generate" in txt:
            violations.append(f"{rel}: Ed25519PrivateKey.generate")
        if "_submit_internal" in txt:
            violations.append(f"{rel}: _submit_internal")
        if "_run_from_gate" in txt:
            violations.append(f"{rel}: _run_from_gate")
        tree = ast.parse(txt, filename=rel)
        violations.extend(_scan_ast_gate_capability_access(tree, rel))
        if "_gate_capability" in txt and rel != "src/sclass/workers/harness.py":
            violations.append(f"{rel}: _gate_capability")

    return {"ok": not violations, "violations": violations}


def main() -> int:
    res = audit_bypass_symbols()
    print(f"BYPASS_SCAN_OK={res['ok']} VIOLATIONS={res['violations']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
