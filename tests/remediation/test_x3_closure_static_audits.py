"""Permanent static audits added in X3 Final Closure (2.6).

Covers:
(ii) Unsorted set/frozenset/dict-keys iteration across src/ feeding output/serialization
     (explicitly allowlisted only where proven order-independent).
(iii) Truncated parametrized pytest nodeids in product/MUTATION-SWEEP-RESULTS.csv.
"""
from __future__ import annotations

import ast
import csv
import pathlib
from typing import Dict, List, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
RESULTS_CSV = REPO_ROOT / "product" / "MUTATION-SWEEP-RESULTS.csv"

# Explicitly justified order-independent set/frozenset/dict-keys iterations.
# Key: (src-relative POSIX path, function name or "<module>", source snippet fragment).
UNSORTED_ITER_ALLOWLIST: Dict[Tuple[str, str, str], str] = {
    (
        "sclass/product/predicate_evaluator.py",
        "tokenize",
        "for kw in _TEMPORAL_KEYWORDS",
    ): "Early-exit returns identical [Token(TokenType.TEMPORAL, text)] regardless of matched keyword order.",
    (
        "sclass/product/registry.py",
        "evaluate",
        "for k in evidence.keys()",
    ): "Early-exit returns identical _missing(must_id, 'non_string_evidence_key') regardless of key order.",
    (
        "sclass/product/traceability.py",
        "detect_orphan_nodes",
        "for node in node_set",
    ): "Populates an unordered set `orphans`; downstream consumers sort before output.",
    (
        "sclass/product/traceability.py",
        "compute_chain_coverage",
        "for curr in current_frontier",
    ): "BFS frontier expansion into set `next_frontier`; purely set-membership union.",
    (
        "sclass/product/traceability.py",
        "compute_chain_coverage",
        "for obl in current_frontier",
    ): "Populates set `covered_obligations`; only cardinality is used for ratio.",
}


def scan_unsorted_set_or_keys_iterations(src_root: pathlib.Path = SRC_DIR) -> List[Tuple[str, str, int, str]]:
    """Return (relpath, fn_name, lineno, snippet) for un-sorted set/frozenset/.keys() iterations."""
    findings: List[Tuple[str, str, int, str]] = []
    for py in sorted(src_root.rglob("*.py")):
        rel = py.relative_to(src_root).as_posix()
        txt = py.read_text(encoding="utf-8")
        lines = txt.splitlines()
        tree = ast.parse(txt, filename=rel)

        # Module-level set/frozenset constant names.
        set_consts: Set[str] = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                val = stmt.value
                if isinstance(val, (ast.Set, ast.SetComp)) or (
                    isinstance(val, ast.Call)
                    and isinstance(val.func, ast.Name)
                    and val.func.id in ("set", "frozenset")
                ):
                    for tgt in stmt.targets:
                        if isinstance(tgt, ast.Name):
                            set_consts.add(tgt.id)
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                val = stmt.value
                if isinstance(val, (ast.Set, ast.SetComp)) or (
                    isinstance(val, ast.Call)
                    and isinstance(val.func, ast.Name)
                    and val.func.id in ("set", "frozenset")
                ):
                    if isinstance(stmt.target, ast.Name):
                        set_consts.add(stmt.target.id)

        def _visit_scope(node: ast.AST, fn_name: str, local_sets: Set[str]) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    fn_sets: Set[str] = set()
                    for sub in ast.walk(child):
                        if isinstance(sub, ast.Assign):
                            v = sub.value
                            if isinstance(v, (ast.Set, ast.SetComp)) or (
                                isinstance(v, ast.Call)
                                and isinstance(v.func, ast.Name)
                                and v.func.id in ("set", "frozenset")
                            ):
                                for tgt in sub.targets:
                                    if isinstance(tgt, ast.Name):
                                        fn_sets.add(tgt.id)
                    _visit_scope(child, child.name, fn_sets)
                    continue
                # Skip arguments directly wrapped in sorted(...).
                if (
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Name)
                    and child.func.id == "sorted"
                ):
                    continue
                it = None
                lineno = getattr(child, "lineno", 0)
                if isinstance(child, (ast.For, ast.AsyncFor)):
                    it = child.iter
                elif isinstance(child, ast.comprehension):
                    it = child.iter
                if it is not None:
                    is_unsorted = False
                    if isinstance(it, (ast.Set, ast.SetComp)):
                        is_unsorted = True
                    elif (
                        isinstance(it, ast.Call)
                        and isinstance(it.func, ast.Name)
                        and it.func.id in ("set", "frozenset")
                    ):
                        is_unsorted = True
                    elif (
                        isinstance(it, ast.Call)
                        and isinstance(it.func, ast.Attribute)
                        and it.func.attr == "keys"
                    ):
                        is_unsorted = True
                    elif isinstance(it, ast.Name) and (it.id in set_consts or it.id in local_sets):
                        is_unsorted = True
                    if is_unsorted and lineno > 0:
                        snippet = lines[lineno - 1].strip()
                        findings.append((rel, fn_name, lineno, snippet))
                # Also flag `sep.join(local_set)` directly.
                if (
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Attribute)
                    and child.func.attr == "join"
                    and child.args
                ):
                    arg = child.args[0]
                    if isinstance(arg, ast.Name) and (arg.id in set_consts or arg.id in local_sets):
                        findings.append((rel, fn_name, lineno, lines[lineno - 1].strip()))
                _visit_scope(child, fn_name, local_sets)

        _visit_scope(tree, "<module>", set())
    return findings


def is_truncated_killing_test(nodeid: str) -> bool:
    """Return True if a pytest nodeid appears truncated or malformed."""
    s = (nodeid or "").strip()
    if not s:
        return False
    if s.endswith("...") or s.endswith("::"):
        return True
    if "::" not in s:
        return True
    # Balanced bracket check for parametrized IDs.
    depth = 0
    for ch in s:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth < 0:
                return True
    if depth != 0:
        return True
    if "[" in s and not s.endswith("]"):
        return True
    return False


def test_src_no_new_unsorted_set_or_keys_iterations() -> None:
    findings = scan_unsorted_set_or_keys_iterations()
    unallowlisted = []
    for rel, fn_name, lineno, snippet in findings:
        matched = any(
            a_rel == rel and a_fn == fn_name and a_frag in snippet
            for (a_rel, a_fn, a_frag) in UNSORTED_ITER_ALLOWLIST
        )
        if not matched:
            unallowlisted.append(f"{rel}:{lineno} ({fn_name}): {snippet}")
    assert unallowlisted == [], "New unsorted set/frozenset/.keys() iterations found:\n" + "\n".join(unallowlisted)


def test_unsorted_scanner_catches_seeded_violation(tmp_path: pathlib.Path) -> None:
    bad = tmp_path / "pkg" / "bad.py"
    bad.parent.mkdir(parents=True)
    bad.write_text(
        "def emit(d):\n"
        "    s = {'a', 'b'}\n"
        "    return ','.join(s)\n",
        encoding="utf-8",
    )
    hits = scan_unsorted_set_or_keys_iterations(tmp_path)
    assert len(hits) == 1
    assert hits[0][0] == "pkg/bad.py"
    assert hits[0][1] == "emit"
    assert hits[0][3] == "return ','.join(s)"


def test_mutation_sweep_results_have_no_truncated_killing_tests() -> None:
    assert RESULTS_CSV.is_file() is True
    truncated = []
    with RESULTS_CSV.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            kt = (row.get("killing_test") or "").strip()
            if kt and is_truncated_killing_test(kt):
                truncated.append((row["mutant_id"], row["module"], kt))
    assert truncated == [], f"Truncated killing_test nodeids found: {truncated[:10]}"


def test_truncated_killing_test_detector_self_test() -> None:
    assert is_truncated_killing_test("tests/a.py::test_x[param-1]") is False
    assert is_truncated_killing_test("tests/a.py::test_x") is False
    assert is_truncated_killing_test("tests/a.py::test_x[param-1") is True
    assert is_truncated_killing_test("tests/a.py::test_x[a]extra") is True
    assert is_truncated_killing_test("tests/a.py::test_x...") is True
    assert is_truncated_killing_test("tests/a.py::") is True
    assert is_truncated_killing_test("tests/a.py") is True
