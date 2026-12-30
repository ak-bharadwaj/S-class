#!/usr/bin/env python3
"""Closure Audit: src/sclass Acyclic Package Import Graph & Lazy-Import Ledger Verification (W3)."""
from __future__ import annotations

import ast
import csv
import pathlib
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_SCLASS_DIR = REPO_ROOT / "src" / "sclass"
LAZY_LEDGER_PATH = REPO_ROOT / "product" / "LAZY-IMPORT-LEDGER.csv"

PACKAGE_LAYER_RANK: Dict[str, int] = {
    "reference_impl": 1,
    "config": 2,
    "version": 2,
    "adapters": 2,
    "security": 2,
    "workspace": 3,
    "workers": 4,
    "verification": 5,
    "qualification": 6,
    "product": 7,
    "knowledge": 7,
    "guidance": 8,
    "intelligence": 9,
    "lifecycle": 9,
    "mcp": 10,
    "diagnostics": 11,
    "integrations": 11,
    "plugins": 11,
    "<root>": 12,
    "cli": 13,
}


def _file_pkg(py_path: pathlib.Path, src_dir: pathlib.Path = SRC_SCLASS_DIR) -> str:
    rel = py_path.relative_to(src_dir)
    return "<root>" if len(rel.parts) == 1 else rel.parts[0]


def _target_pkg(mod: str, src_dir: pathlib.Path = SRC_SCLASS_DIR) -> Optional[str]:
    if not mod or not mod.startswith("sclass") or mod.startswith("sclass_"):
        return None
    if mod == "sclass":
        return "<root>"
    parts = mod.split(".")
    if len(parts) == 2:
        return parts[1] if (src_dir / parts[1]).is_dir() else "<root>"
    return parts[1]


def _tarjan_sccs(nodes: Set[str], edges: Dict[str, Set[str]]) -> List[List[str]]:
    index = 0
    indices: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    sccs: List[List[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = index
        lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(edges.get(v, set())):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: List[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1 or v in edges.get(v, set()):
                sccs.append(sorted(comp))

    for n in sorted(nodes):
        if n not in indices:
            strongconnect(n)
    return sccs


def audit_import_dag() -> Dict[str, object]:
    edges_imp: Dict[str, Set[str]] = defaultdict(set)
    edges_all: Dict[str, Set[str]] = defaultdict(set)
    lazy_imports: List[Tuple[str, str, str]] = []
    rank_violations: List[str] = []

    for py in sorted(SRC_SCLASS_DIR.rglob("*.py")):
        src_pkg = _file_pkg(py)
        rel = py.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        parents = {ch: par for par in ast.walk(tree) for ch in ast.iter_child_nodes(par)}

        def enclosing_func(node: ast.AST) -> Optional[str]:
            cur = node
            while cur in parents:
                cur = parents[cur]
                if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    return cur.name
            return None

        def in_type_checking(node: ast.AST) -> bool:
            cur = node
            while cur in parents:
                cur = parents[cur]
                if isinstance(cur, ast.If) and (
                    (isinstance(cur.test, ast.Name) and cur.test.id == "TYPE_CHECKING")
                    or (isinstance(cur.test, ast.Attribute) and cur.test.attr == "TYPE_CHECKING")
                ):
                    return True
            return False

        for node in ast.walk(tree):
            if in_type_checking(node):
                continue
            targets: List[str] = []
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                targets = [node.module]
            for mod in targets:
                dst = _target_pkg(mod)
                if not dst or dst == src_pkg:
                    continue
                fn = enclosing_func(node)
                edges_all[src_pkg].add(dst)
                if fn is None:
                    edges_imp[src_pkg].add(dst)
                    if PACKAGE_LAYER_RANK.get(src_pkg, -1) <= PACKAGE_LAYER_RANK.get(dst, -1):
                        rank_violations.append(f"{rel}:{node.lineno} {src_pkg}->{dst}")
                else:
                    lazy_imports.append((rel, fn, f"{mod}"))

    nodes = set(PACKAGE_LAYER_RANK.keys()) | set(edges_all.keys()) | {d for ds in edges_all.values() for d in ds}
    imp_sccs = _tarjan_sccs(nodes, edges_imp)
    all_sccs = _tarjan_sccs(nodes, edges_all)

    ledger_entries = set()
    if LAZY_LEDGER_PATH.is_file():
        with LAZY_LEDGER_PATH.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r.get("file") and r.get("reason"):
                    ledger_entries.add((r["file"], r["function"], r["target_module"]))

    unrecorded_lazy = [row for row in lazy_imports if row not in ledger_entries]
    ok = not imp_sccs and not all_sccs and not rank_violations and not unrecorded_lazy
    return {
        "ok": ok,
        "import_time_sccs": imp_sccs,
        "combined_sccs": all_sccs,
        "rank_violations": rank_violations,
        "lazy_import_count": len(lazy_imports),
        "ledger_count": len(ledger_entries),
        "unrecorded_lazy_imports": unrecorded_lazy,
    }


def main() -> int:
    res = audit_import_dag()
    print(f"IMPORT_DAG_OK={res['ok']} IMP_SCCS={res['import_time_sccs']} ALL_SCCS={res['combined_sccs']} "
          f"RANK_VIOLATIONS={len(res['rank_violations'])} LAZY={res['lazy_import_count']}/{res['ledger_count']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
