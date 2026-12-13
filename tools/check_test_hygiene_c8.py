#!/usr/bin/env python3
"""C8 (TD-27) Test Hygiene Scanner & Justification Enforcer.

Lists every test in `tests/` that:
  1. Imports or accesses a private `_name` from a module under test (`sclass*`, `tools*`, `10-CONFORMANCE*`), OR
  2. Patches (`monkeypatch.*` excluding `setenv`/`delenv`, or `mock.patch*`) a module/function under test or OS/subprocess boundary.

Verifies every detected `(test_id, target)` pair is either eliminated (using real objects/fixtures)
or explicitly justified in `tests/PATCH-JUSTIFICATIONS.csv` with zero unjustified or stale rows.
"""
from __future__ import annotations

import argparse
import ast
import csv
import pathlib
import sys
from collections import Counter
from typing import Dict, List, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "tests"
DEFAULT_CSV_PATH = TESTS_DIR / "PATCH-JUSTIFICATIONS.csv"

# Observed C8 baseline counts on PR #74 head before F3 refactoring (for before/after audit printing)
BASELINE_BEFORE_COUNTS: Dict[str, int] = {
    "priv_imports": 23,
    "mod_priv_attrs": 15,
    "patch_calls": 216,
    "total_occurrences": 254,
}


def is_sut_module(mod_name: str | None) -> bool:
    """Return True if `mod_name` belongs to the codebase under test."""
    if not mod_name:
        return False
    return (
        mod_name.startswith("sclass")
        or mod_name.startswith("tools")
        or mod_name.startswith("10-CONFORMANCE")
    )


def _enclosing_test(parents: List[ast.AST]) -> str:
    funcs = [n.name for n in parents if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    classes = [n.name for n in parents if isinstance(n, ast.ClassDef)]
    if classes and funcs:
        return f"{classes[-1]}::{funcs[-1]}"
    if funcs:
        return funcs[-1]
    return "<module>"


def collect_c8_items(tests_dir: pathlib.Path = TESTS_DIR, repo_root: pathlib.Path = REPO_ROOT) -> List[Tuple[str, str, str]]:
    """Return all `(test_id, target, kind)` entries found in `tests_dir` (`PRIV_IMPORT`, `PRIV_ATTR`, `PATCH`)."""
    items: List[Tuple[str, str, str]] = []
    for py_file in sorted(tests_dir.rglob("*.py")):
        rel = py_file.relative_to(repo_root).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)

        sut_aliases: Dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if is_sut_module(alias.name):
                        sut_aliases[alias.asname or alias.name.split(".")[0]] = alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if is_sut_module(mod):
                    for alias in node.names:
                        if alias.name.startswith("_") and alias.name != "__all__":
                            continue
                        sut_aliases[alias.asname or alias.name] = f"{mod}.{alias.name}"

        def visit(node: ast.AST, parents: List[ast.AST]) -> None:
            tid = f"{rel}::{_enclosing_test(parents)}"
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if is_sut_module(mod):
                    for alias in node.names:
                        if alias.name.startswith("_") and alias.name != "__all__":
                            items.append((tid, f"{mod}.{alias.name}", "PRIV_IMPORT"))
            elif isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__"):
                if isinstance(node.value, ast.Name) and node.value.id in sut_aliases:
                    items.append((tid, f"{sut_aliases[node.value.id]}.{node.attr}", "PRIV_ATTR"))
            elif isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Attribute):
                    owner = ast.unparse(fn.value)
                    if owner == "monkeypatch" or owner.endswith(".monkeypatch"):
                        if fn.attr not in ("setenv", "delenv"):
                            target = (
                                ast.unparse(node.args[0]) + "." + ast.unparse(node.args[1])
                                if len(node.args) >= 2
                                else ast.unparse(node)
                            )
                            items.append((tid, f"monkeypatch.{fn.attr}:{target}", "PATCH"))
                    elif fn.attr in ("patch", "object", "dict", "multiple") and ("patch" in owner or fn.attr == "patch"):
                        target = ".".join(ast.unparse(a) for a in node.args[:2])
                        items.append((tid, f"mock.{fn.attr}:{target}", "PATCH"))
                elif isinstance(fn, ast.Name) and fn.id == "patch":
                    target = ast.unparse(node.args[0]) if node.args else ast.unparse(node)
                    items.append((tid, f"mock.patch:{target}", "PATCH"))

            for child in ast.iter_child_nodes(node):
                visit(child, parents + [node])

        visit(tree, [])
    return items


def load_justifications(csv_path: pathlib.Path = DEFAULT_CSV_PATH) -> Dict[Tuple[str, str], str]:
    """Load `(test_id, target) -> reason` from CSV, rejecting duplicate or empty reasons."""
    if not csv_path.is_file():
        return {}
    mapping: Dict[Tuple[str, str], str] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            tid = (row.get("test_id") or "").strip()
            target = (row.get("target") or "").strip()
            reason = (row.get("why_real_object_impossible") or "").strip()
            if not tid or not target or not reason:
                raise ValueError(f"Malformed PATCH-JUSTIFICATIONS row: {row!r}")
            key = (tid, target)
            if key in mapping:
                raise ValueError(f"Duplicate PATCH-JUSTIFICATIONS key: {key!r}")
            mapping[key] = reason
    return mapping


def audit_test_hygiene(
    *,
    tests_dir: pathlib.Path = TESTS_DIR,
    csv_path: pathlib.Path = DEFAULT_CSV_PATH,
    repo_root: pathlib.Path = REPO_ROOT,
) -> Dict[str, object]:
    """Run C8 audit and return counts and unjustified/stale lists."""
    raw_items = collect_c8_items(tests_dir=tests_dir, repo_root=repo_root)
    by_kind = Counter(kind for _, _, kind in raw_items)
    unique_keys: Set[Tuple[str, str]] = {(tid, target) for tid, target, _ in raw_items}
    justifications = load_justifications(csv_path=csv_path)

    unjustified = sorted(unique_keys - set(justifications.keys()))
    stale = sorted(set(justifications.keys()) - unique_keys)
    protected_items = sum(1 for tid, _, _ in raw_items if tid.startswith("tests/guards/"))
    editable_items = len(raw_items) - protected_items

    return {
        "before": dict(BASELINE_BEFORE_COUNTS),
        "after": {
            "priv_imports": by_kind.get("PRIV_IMPORT", 0),
            "mod_priv_attrs": by_kind.get("PRIV_ATTR", 0),
            "patch_calls": by_kind.get("PATCH", 0),
            "total_occurrences": len(raw_items),
            "unique_pairs": len(unique_keys),
            "protected_occurrences": protected_items,
            "editable_occurrences": editable_items,
        },
        "justified_rows": len(justifications),
        "unjustified": unjustified,
        "stale": stale,
        "ok": len(unjustified) == 0 and len(stale) == 0,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify C8 test hygiene and patch justifications.")
    parser.add_argument("--csv", type=pathlib.Path, default=DEFAULT_CSV_PATH)
    args = parser.parse_args(argv)

    res = audit_test_hygiene(csv_path=args.csv)
    b = res["before"]
    a = res["after"]
    print(
        f"C8_BEFORE | priv_imports={b['priv_imports']} mod_priv_attrs={b['mod_priv_attrs']} "
        f"patch_calls={b['patch_calls']} total_occurrences={b['total_occurrences']}"
    )
    print(
        f"C8_AFTER | priv_imports={a['priv_imports']} mod_priv_attrs={a['mod_priv_attrs']} "
        f"patch_calls={a['patch_calls']} total_occurrences={a['total_occurrences']} "
        f"unique_pairs={a['unique_pairs']} editable={a['editable_occurrences']} protected={a['protected_occurrences']}"
    )
    print(
        f"C8_JUSTIFICATIONS | justified_rows={res['justified_rows']} "
        f"unjustified={len(res['unjustified'])} stale={len(res['stale'])}"
    )
    for tid, target in res["unjustified"]:
        print(f"  UNJUSTIFIED: {tid} :: {target}", file=sys.stderr)
    for tid, target in res["stale"]:
        print(f"  STALE_CSV_ROW: {tid} :: {target}", file=sys.stderr)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
