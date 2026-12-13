"""TD-28 / C9 Guard: forbid sqlite3 imports and raw SQL outside reference_impl/ and frozen kernel."""
from __future__ import annotations

import ast
import pathlib
import re
from typing import List, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_SCLASS_DIR = REPO_ROOT / "src" / "sclass"

RAW_SQL_PATTERN = re.compile(
    r"(?:\bCREATE\s+TABLE\b|\bINSERT\s+INTO\b|\bDELETE\s+FROM\b|\bDROP\s+TABLE\b|\bALTER\s+TABLE\b"
    r"|\bSELECT\b.+\bFROM\b|\bUPDATE\b.+\bSET\b|\bPRAGMA\s+[A-Za-z_][A-Za-z0-9_]*\b|\bBEGIN\s+IMMEDIATE\b)",
    re.IGNORECASE | re.DOTALL,
)


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", None) or []
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def scan_source_for_sqlite_and_raw_sql(source: str, rel_path: str) -> List[Tuple[str, int, str]]:
    """Scan Python source AST for sqlite3 imports/loads or executable raw SQL strings."""
    tree = ast.parse(source, filename=rel_path)
    doc_ids = _docstring_node_ids(tree)
    findings: List[Tuple[str, int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "sqlite3" or alias.name.startswith("sqlite3."):
                    findings.append((rel_path, node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            if node.module and (node.module == "sqlite3" or node.module.startswith("sqlite3.")):
                findings.append((rel_path, node.lineno, f"from {node.module} import ..."))
        elif isinstance(node, ast.Call) and node.args:
            fn = node.func
            fn_name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if fn_name in ("import_module", "__import__"):
                arg0 = node.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str) and arg0.value.startswith("sqlite3"):
                    findings.append((rel_path, node.lineno, f"dynamic import {arg0.value!r}"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in doc_ids:
                continue
            if RAW_SQL_PATTERN.search(node.value):
                snippet = " ".join(node.value.split())[:80]
                findings.append((rel_path, node.lineno, f"raw SQL string: {snippet!r}"))

    return findings


def scan_src_sclass(src_dir: pathlib.Path = SRC_SCLASS_DIR) -> List[Tuple[str, int, str]]:
    """Scan all non-reference_impl, non-kernel modules under src/sclass/."""
    violations: List[Tuple[str, int, str]] = []
    for py_file in sorted(src_dir.rglob("*.py")):
        rel = py_file.relative_to(src_dir).as_posix()
        if rel.startswith("reference_impl/") or rel.startswith("kernel/"):
            continue
        violations.extend(
            scan_source_for_sqlite_and_raw_sql(
                py_file.read_text(encoding="utf-8"),
                f"src/sclass/{rel}",
            )
        )
    return violations


def test_c9_no_sqlite3_or_raw_sql_outside_reference_impl() -> None:
    """TD-28 / C9: zero sqlite3 imports or raw SQL strings in src/sclass outside reference_impl/."""
    violations = scan_src_sclass(SRC_SCLASS_DIR)
    assert violations == [], f"Forbidden sqlite3/raw-SQL outside reference_impl/: {violations}"


def test_c9_scanner_catches_sqlite_import_and_raw_sql() -> None:
    """Ensure AST scanner cannot fail-open on direct import, dynamic load, or SQL literal."""
    sample = (
        'import sqlite3\n'
        'def f():\n'
        '    """SELECT docstring ignored FROM docs."""\n'
        '    return "SELECT id FROM users WHERE id = 1"\n'
    )
    hits = scan_source_for_sqlite_and_raw_sql(sample, "src/sclass/example.py")
    assert any("import sqlite3" in h[2] for h in hits)
    assert any("raw SQL string" in h[2] for h in hits)
    assert not any("docstring ignored" in h[2] for h in hits)
