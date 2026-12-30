"""W3 Guard: Acyclic src/sclass Package Import Graph & Lazy-Import Ledger Enforcement."""
from __future__ import annotations

import ast
import csv
import pathlib
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_SCLASS_DIR = REPO_ROOT / "src" / "sclass"
LAZY_LEDGER_PATH = REPO_ROOT / "product" / "LAZY-IMPORT-LEDGER.csv"

# Layer rank (bottom -> top): a package may only import packages of strictly lower rank.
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
        if (src_dir / parts[1]).is_dir():
            return parts[1]
        return "<root>"
    return parts[1]


def analyze_import_graph(src_dir: pathlib.Path = SRC_SCLASS_DIR, *, repo_root: pathlib.Path = REPO_ROOT):
    edges_imp: Dict[str, Set[str]] = defaultdict(set)
    edges_call: Dict[str, Set[str]] = defaultdict(set)
    call_time_rows: List[Tuple[str, str, str]] = []

    for py in sorted(src_dir.rglob("*.py")):
        src_pkg = _file_pkg(py, src_dir)
        rel = py.relative_to(repo_root).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        parents = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent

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
                if isinstance(cur, ast.If) and isinstance(cur.test, ast.Name) and cur.test.id == "TYPE_CHECKING":
                    return True
            return False

        for node in ast.walk(tree):
            mods: List[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            else:
                continue
            if in_type_checking(node):
                continue
            fn = enclosing_func(node)
            for mod in mods:
                dst = _target_pkg(mod, src_dir)
                if not dst:
                    continue
                if fn is not None:
                    call_time_rows.append((rel, fn, mod))
                    if dst != src_pkg:
                        edges_call[src_pkg].add(dst)
                else:
                    if dst != src_pkg:
                        edges_imp[src_pkg].add(dst)

    nodes = {_file_pkg(p, src_dir) for p in src_dir.rglob("*.py")}
    return nodes, edges_imp, edges_call, call_time_rows


def find_sccs(nodes: Set[str], adj: Dict[str, Set[str]]) -> List[List[str]]:
    index = 0
    indices: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    sccs: List[List[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(adj.get(v, ())):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1 or v in adj.get(v, ()):
                sccs.append(sorted(comp))

    for n in sorted(nodes):
        if n not in indices:
            strongconnect(n)
    return sccs


def test_w3_import_graph_acyclic_and_strictly_layered() -> None:
    nodes, edges_imp, edges_call, _ = analyze_import_graph()
    assert find_sccs(nodes, edges_imp) == [], "Import-time cycle detected"
    combined = {n: set(edges_imp[n]) | set(edges_call[n]) for n in nodes}
    assert find_sccs(nodes, combined) == [], "Combined import+call cycle detected"

    upward_violations = []
    for src_pkg, dsts in sorted(combined.items()):
        for dst_pkg in sorted(dsts):
            if PACKAGE_LAYER_RANK[dst_pkg] >= PACKAGE_LAYER_RANK[src_pkg]:
                upward_violations.append(f"{src_pkg}({PACKAGE_LAYER_RANK[src_pkg]}) -> {dst_pkg}({PACKAGE_LAYER_RANK[dst_pkg]})")
    assert not upward_violations, f"Layer violations: {upward_violations}"


def test_w3_call_time_lazy_imports_match_committed_ledger() -> None:
    assert LAZY_LEDGER_PATH.is_file(), f"Missing committed ledger {LAZY_LEDGER_PATH}"
    _, _, _, call_time_rows = analyze_import_graph()
    observed = set(call_time_rows)

    with LAZY_LEDGER_PATH.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows, "LAZY-IMPORT-LEDGER.csv must not be empty"
    ledger_set = set()
    for r in rows:
        assert r["reason"].strip(), f"Empty reason in ledger row: {r}"
        ledger_set.add((r["file"], r["function"], r["target_module"]))

    assert observed == ledger_set, (
        f"Call-time lazy imports drifted from ledger. Unlisted={sorted(observed - ledger_set)} "
        f"Stale={sorted(ledger_set - observed)}"
    )


def test_w3_detector_catches_seeded_cycle(tmp_path: pathlib.Path) -> None:
    pkg_a = tmp_path / "src" / "sclass" / "a"
    pkg_b = tmp_path / "src" / "sclass" / "b"
    pkg_a.mkdir(parents=True)
    pkg_b.mkdir(parents=True)
    (pkg_a / "__init__.py").write_text("import sclass.b\n", encoding="utf-8")
    (pkg_b / "__init__.py").write_text("import sclass.a\n", encoding="utf-8")
    nodes, edges_imp, _, _ = analyze_import_graph(tmp_path / "src" / "sclass", repo_root=tmp_path)
    assert find_sccs(nodes, edges_imp) == [["a", "b"]]
