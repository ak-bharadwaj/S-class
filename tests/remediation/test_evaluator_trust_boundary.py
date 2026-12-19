"""AST Guard (B6-05 Threat Model): no wire/MCP/guidance/client/CLI caller bypasses registry.evaluate."""
from __future__ import annotations

import ast
import pathlib
import re
from typing import List

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

CALLER_SCAN_PATHS = (
    REPO_ROOT / "src" / "sclass" / "mcp",
    REPO_ROOT / "src" / "sclass" / "guidance",
    REPO_ROOT / "src" / "sclass" / "client.py",
    REPO_ROOT / "tools" / "cli",
)

DIRECT_EVALUATOR_RE = re.compile(r"^evaluate_(?:pd_|f\d+|p\d+_gate|b\d+)")


def _iter_python_files() -> List[pathlib.Path]:
    files: List[pathlib.Path] = []
    for root in CALLER_SCAN_PATHS:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts))
    return files


def find_direct_evaluator_bypasses() -> List[str]:
    """Return violations where wire/MCP/guidance/client/CLI calls or imports direct evaluators."""
    violations: List[str] = []
    for path in _iter_python_files():
        rel = path.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith("sclass.product") and mod != "sclass.product.registry":
                    for alias in node.names:
                        if DIRECT_EVALUATOR_RE.match(alias.name):
                            violations.append(f"{rel}:{node.lineno}: direct import {mod}.{alias.name}")
            elif isinstance(node, ast.Call):
                fn = node.func
                name = ""
                if isinstance(fn, ast.Name):
                    name = fn.id
                elif isinstance(fn, ast.Attribute):
                    name = fn.attr
                if DIRECT_EVALUATOR_RE.match(name):
                    violations.append(f"{rel}:{node.lineno}: direct call {name}()")
    return violations


def test_no_direct_evaluator_calls_outside_registry() -> None:
    files = _iter_python_files()
    assert files, "Expected wire/MCP/guidance/client/CLI files to scan"
    violations = find_direct_evaluator_bypasses()
    assert violations == [], f"Direct evaluator calls bypassing registry.evaluate: {violations}"
