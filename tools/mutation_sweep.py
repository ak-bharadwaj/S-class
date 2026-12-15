#!/usr/bin/env python3
"""C3 Systematic AST Mutation Sweep (stdlib ast + subprocess, no new dependencies).

Scope (60 modules):
- src/sclass/product/*.py gate and evaluator modules (41 modules)
- src/sclass/guidance/*.py (excluding __init__.py) (6 modules)
- src/sclass/mcp/wire/*.py (excluding __init__.py) (5 modules)
- src/sclass/qualification/*.py (excluding __init__.py and adapters/vendor code) (8 modules)

Selection rule (printed):
- Default AST import selection (with transitive src/sclass + dynamic registry_adapters callers):
  select tests/**/test_*.py whose AST directly imports sclass.<pkg>.<mod>, imports a symbol
  re-exported via sclass.<pkg>.__init__, transitively imports a src/sclass module that imports
  sclass.<pkg>.<mod> (within the same package/layer), or invokes sclass.product.registry.evaluate
  when mutating registry_adapters.py.
- Coverage-guided selection (--cov-map <json>):
  run only test files/nodeids recorded in coverage dynamic contexts as executing the mutated
  line; any mutant on a line executed by 0 tests is immediately classified SURVIVED (uncovered).

Prose str_empty narrowing rule (printed):
- str_empty skips ONLY free-text human prose:
  (1) docstring: first Expr(Constant(str)) in Module/ClassDef/FunctionDef/AsyncFunctionDef
  (2) detail_kwarg: literal string arg to `detail=` or `message=` containing whitespace (' ')
      and not inside Compare, Subscript, Dict, Set, or hash/serialize/regex/path call
  (3) exception_message: literal string arg directly inside `raise Exc("...")` containing whitespace (' ')
- Reason codes, enum/status values, dict/evidence/schema keys, regex/pattern strings, path/id
  literals, digest prefixes, and any string compared, looked up, hashed, or serialized are NEVER skipped.

Baseline & kill contract (matches tools/run_hand_mutants_r6.py):
- Unmutated baseline must pass: rc == 0, passed > 0, failed == 0, errors == 0.
- Mutated run is KILLED iff rc == 1, failed > 0, errors == 0.
- Timeouts are classified TIMEOUT (never KILLED); other non-zero exits are INVALID.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import os
import pathlib
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import concurrent.futures
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_hand_mutants_r6 import (  # noqa: E402
    _parse_pytest_counts,
    _scratch_env,
    classify_mutated_run,
)

SWEEP_SCRATCH_DIRS: Tuple[str, ...] = (
    "src",
    "tests",
    "tools",
    "00-SPEC",
    "10-CONFORMANCE",
    "20-RUNTIME",
    "product",
    "docs",
    "governance",
    "packs",
    "ci",
    "delivery-1-03",
    "delivery-evidence",
)
SWEEP_SCRATCH_FILES: Tuple[str, ...] = (
    "pyproject.toml",
    "conftest.py",
    "sitecustomize.py",
    "README.md",
    "PRODUCT-STRUCTURE.md",
    "HASHES.txt",
    "FROZEN-HASHES-388c0b54.txt",
    "constraints.txt",
    "S-CLASS-RULES-FOR-BUILDERS.md",
)

EXCLUDED_PRODUCT_FILES: Set[str] = {
    "__init__.py",
    "registry_table.py",
    "audit_export.py",
    "check_registry.py",
    "workspace_producers.py",
}

SELECTION_RULE = (
    "Select tests/**/test_*.py whose AST directly imports sclass.<pkg>.<mod>, imports via "
    "sclass.<pkg>.__init__ re-export, transitively imports via a module in the same package "
    "(e.g. sclass.mcp.wire.handlers -> idempotency, qualification.* -> contract_constants), or "
    "calls sclass.product.registry.evaluate for registry_adapters; when --cov-map is active, "
    "narrow per-mutant to tests executing the mutated line (0 executing tests => SURVIVED/uncovered)."
)

PROSE_SKIP_RULE = (
    "Skip str_empty ONLY for free-text human prose: (1) docstring, (2) detail=/message= kwarg "
    "containing ' ' and not in Compare/Subscript/Dict/Set/hash/serialize/regex/path, "
    "(3) raise Exc('...') message containing ' '. Never skip reason codes, enums, keys, "
    "regexes, paths, ids, digest prefixes, or compared/looked-up/hashed/serialized strings."
)

_SENSITIVE_CALL_NAMES: Set[str] = {
    "compile",
    "match",
    "fullmatch",
    "search",
    "findall",
    "sub",
    "dumps",
    "canonical_json",
    "canonical_json_str",
    "canonical_json_bytes",
    "compute_sha256_json",
    "sha256",
    "sha256_hex_bytes",
    "sha256_prefixed",
    "Path",
    "PurePosixPath",
    "get",
    "setdefault",
    "startswith",
    "endswith",
    "encode",
    "format",
}


@dataclass(frozen=True)
class AstMutant:
    mutant_id: str
    rel_path: str
    line: int
    operator: str
    description: str
    mutated_source: str
    span_start: int = 0
    span_end: int = 0


@dataclass(frozen=True)
class SkippedProseSite:
    skipped_id: str
    rel_path: str
    line: int
    category: str
    preview: str


def discover_scope_modules(repo_root: pathlib.Path = REPO_ROOT) -> List[pathlib.Path]:
    """Return deterministically sorted list of C3 target modules."""
    targets: List[pathlib.Path] = []
    prod_dir = repo_root / "src" / "sclass" / "product"
    for f in sorted(prod_dir.glob("*.py")):
        if f.name not in EXCLUDED_PRODUCT_FILES:
            targets.append(f)
    for sub in ("guidance", "mcp/wire", "qualification"):
        sub_dir = repo_root / "src" / "sclass" / sub
        for f in sorted(sub_dir.glob("*.py")):
            if f.name != "__init__.py":
                targets.append(f)
    return targets


def _build_import_graph(repo_root: pathlib.Path) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Set[str]]]:
    """Map pkg -> {sym: submod} and src module -> set of imported sclass.* modules."""
    reexports: Dict[str, Dict[str, str]] = {}
    mod_imports: Dict[str, Set[str]] = {}
    src_root = repo_root / "src"

    for py in sorted((src_root / "sclass").rglob("*.py")):
        rel_parts = py.relative_to(src_root).with_suffix("").parts
        if rel_parts[-1] == "__init__":
            mod_dotted = ".".join(rel_parts[:-1])
        else:
            mod_dotted = ".".join(rel_parts)
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except SyntaxError:
            continue

        imported: Set[str] = set()
        sym_map: Dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("sclass."):
                        imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                base_mod = node.module
                if node.level > 0:
                    pkg_parts = rel_parts[:-node.level] if rel_parts[-1] != "__init__" else rel_parts[: -node.level + 1]
                    base_mod = ".".join(pkg_parts) + (f".{node.module}" if node.module else "")
                if base_mod.startswith("sclass."):
                    imported.add(base_mod)
                    for alias in node.names:
                        cand = f"{base_mod}.{alias.name}"
                        if (src_root / pathlib.Path(*cand.split("."))).with_suffix(".py").is_file():
                            imported.add(cand)
                        if rel_parts[-1] == "__init__":
                            sym_map[alias.asname or alias.name] = base_mod
        mod_imports[mod_dotted] = imported
        if rel_parts[-1] == "__init__":
            reexports[mod_dotted] = sym_map
    return reexports, mod_imports


def select_tests_for_module(
    mod_dotted: str,
    repo_root: pathlib.Path = REPO_ROOT,
    reexports: Optional[Dict[str, Dict[str, str]]] = None,
    mod_imports: Optional[Dict[str, Set[str]]] = None,
) -> List[str]:
    """Select test files under tests/ importing mod_dotted directly, via __init__, same-pkg transitive, or registry.evaluate."""
    if reexports is None or mod_imports is None:
        reexports, mod_imports = _build_import_graph(repo_root)
    pkg_dotted, mod_name = mod_dotted.rsplit(".", 1)
    pkg_syms = reexports.get(pkg_dotted, {})

    # Same-package transitive importers (e.g. handlers -> idempotency, qualification.* -> contract_constants)
    target_mods: Set[str] = {mod_dotted}
    for src_mod, imps in mod_imports.items():
        if src_mod.startswith(pkg_dotted + ".") and mod_dotted in imps:
            target_mods.add(src_mod)
    if mod_dotted == "sclass.product.registry_adapters":
        target_mods.add("sclass.product.registry")

    selected: List[str] = []
    for tpath in sorted((repo_root / "tests").rglob("test_*.py")):
        rel = tpath.relative_to(repo_root).as_posix()
        try:
            src = tpath.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
        except SyntaxError:
            continue
        matched = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(alias.name == tm or alias.name.startswith(tm + ".") for tm in target_mods):
                        matched = True
                        break
            elif isinstance(node, ast.ImportFrom) and node.module:
                if any(node.module == tm or node.module.startswith(tm + ".") for tm in target_mods):
                    matched = True
                elif node.module == pkg_dotted:
                    for alias in node.names:
                        if alias.name == mod_name or pkg_syms.get(alias.name) in target_mods:
                            matched = True
                            break
                elif mod_dotted == "sclass.product.registry_adapters" and node.module == "sclass.product":
                    for alias in node.names:
                        if alias.name in ("evaluate", "evaluate_phase_aggregate_gate"):
                            matched = True
                            break
            if matched:
                break
        if matched:
            selected.append(rel)
    return selected


def _collect_skip_and_prose_ids(
    tree: ast.AST,
) -> Tuple[Set[int], Set[int], Set[int], Dict[int, str]]:
    """Collect skipped subtrees, docstrings, bools handled by if/return, and prose str categories."""
    skip_subtree_ids: Set[int] = set()
    docstring_ids: Set[int] = set()
    handled_bool_ids: Set[int] = set()
    prose_str_cats: Dict[int, str] = {}

    def _mark_subtree(node: ast.AST) -> None:
        for sub in ast.walk(node):
            skip_subtree_ids.add(id(sub))

    # First mark subtrees where strings must NEVER be treated as skippable prose
    non_prose_str_ids: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Compare, ast.Subscript, ast.Dict, ast.Set)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and type(sub.value) is str:
                    non_prose_str_ids.add(id(sub))
        elif isinstance(node, ast.Call):
            fn = node.func
            fn_name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if fn_name in _SENSITIVE_CALL_NAMES:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Constant) and type(sub.value) is str:
                        non_prose_str_ids.add(id(sub))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", None)
            if body:
                s0 = body[0]
                if (
                    isinstance(s0, ast.Expr)
                    and isinstance(s0.value, ast.Constant)
                    and type(s0.value.value) is str
                ):
                    docstring_ids.add(id(s0.value))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.returns is not None:
                _mark_subtree(node.returns)
            for arg in (
                list(node.args.posonlyargs)
                + list(node.args.args)
                + list(node.args.kwonlyargs)
                + ([node.args.vararg] if node.args.vararg else [])
                + ([node.args.kwarg] if node.args.kwarg else [])
            ):
                if arg.annotation is not None:
                    _mark_subtree(arg.annotation)
        elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
            _mark_subtree(node.annotation)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                    _mark_subtree(node)
        elif isinstance(node, ast.If):
            test = node.test
            if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
                _mark_subtree(node)
            elif (
                isinstance(test, ast.Compare)
                and isinstance(test.left, ast.Name)
                and test.left.id == "__name__"
            ):
                _mark_subtree(node)
            elif isinstance(test, ast.Constant) and type(test.value) is bool:
                handled_bool_ids.add(id(test))
        elif isinstance(node, ast.Return) and node.value is not None:
            if isinstance(node.value, ast.Constant) and type(node.value.value) is bool:
                handled_bool_ids.add(id(node.value))
        elif isinstance(node, ast.keyword) and node.arg in ("detail", "message"):
            if (
                isinstance(node.value, ast.Constant)
                and type(node.value.value) is str
                and " " in node.value.value
                and id(node.value) not in non_prose_str_ids
            ):
                prose_str_cats[id(node.value)] = "detail_kwarg"
        elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            for arg in node.exc.args:
                if (
                    isinstance(arg, ast.Constant)
                    and type(arg.value) is str
                    and " " in arg.value
                    and id(arg) not in non_prose_str_ids
                ):
                    prose_str_cats[id(arg)] = "exception_message"

    return skip_subtree_ids, docstring_ids, handled_bool_ids, prose_str_cats


def _is_bool_returning_fn(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    if fn.returns is None:
        return False
    return ast.unparse(fn.returns) in ("bool", "Optional[bool]")


def _is_len_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "len"
        and len(node.args) == 1
        and not node.keywords
    )


def generate_mutants_for_file(
    rel_path: str,
    source: str,
    *,
    skip_prose: bool = True,
) -> Tuple[List[AstMutant], List[SkippedProseSite]]:
    """Deterministically generate AST mutants and skipped-prose records for a Python file."""
    tree = ast.parse(source, filename=rel_path)
    skip_ids, doc_ids, handled_bool_ids, prose_cats = _collect_skip_and_prose_ids(tree)

    mutants: List[AstMutant] = []
    skipped: List[SkippedProseSite] = []
    seen_sources: Set[str] = {source}
    slug = rel_path.replace("/", "_").replace(".py", "")
    counter = 0
    skip_counter = 0

    def _compute_span(
        node: ast.AST,
        parent_map: Dict[int, Optional[ast.AST]],
        cur_fn: Optional[ast.FunctionDef | ast.AsyncFunctionDef],
    ) -> Tuple[int, int]:
        ln = getattr(node, "lineno", 0)
        end_ln = getattr(node, "end_lineno", ln) or ln
        if isinstance(node, ast.If):
            t_ln = getattr(node.test, "lineno", ln)
            t_end = getattr(node.test, "end_lineno", t_ln) or t_ln
            return min(ln, t_ln), max(ln, t_end)
        if cur_fn is not None:
            sig_defaults = [d for d in (list(cur_fn.args.defaults) + [k for k in cur_fn.args.kw_defaults if k is not None])]
            for d in sig_defaults:
                for sub in ast.walk(d):
                    if sub is node:
                        fn_ln = getattr(cur_fn, "lineno", ln)
                        return min(fn_ln, ln), max(end_ln, ln)
        # Walk up non-short-circuiting single-statement expressions (e.g. return GateOutput(...))
        cur: ast.AST = node
        best = node
        while True:
            par = parent_map.get(id(cur))
            if par is None:
                break
            if isinstance(par, (ast.IfExp, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                break
            if isinstance(par, ast.BoolOp) and par.values and cur is not par.values[0]:
                break
            if isinstance(
                par,
                (
                    ast.keyword,
                    ast.Call,
                    ast.Tuple,
                    ast.List,
                    ast.Set,
                    ast.Dict,
                    ast.UnaryOp,
                    ast.BinOp,
                    ast.Compare,
                    ast.Subscript,
                    ast.Attribute,
                    ast.Return,
                    ast.Raise,
                    ast.Assign,
                    ast.AnnAssign,
                    ast.AugAssign,
                ),
            ):
                best = par
                cur = par
                if isinstance(par, (ast.Return, ast.Raise, ast.Assign, ast.AnnAssign, ast.AugAssign)):
                    break
            else:
                break
        b_ln = getattr(best, "lineno", ln)
        b_end = getattr(best, "end_lineno", b_ln) or b_ln
        return min(ln, b_ln), max(end_ln, b_end)

    parent_map: Dict[int, Optional[ast.AST]] = {id(tree): None}
    for _par in ast.walk(tree):
        for _child in ast.iter_child_nodes(_par):
            parent_map[id(_child)] = _par

    def _emit_current(line: int, op: str, desc: str, *, span: Optional[Tuple[int, int]] = None) -> None:
        nonlocal counter
        try:
            ast.fix_missing_locations(tree)
            mutated_src = ast.unparse(tree)
        except Exception:
            return
        if mutated_src in seen_sources:
            return
        seen_sources.add(mutated_src)
        counter += 1
        s0, s1 = span if span is not None else (line, line)
        mutants.append(
            AstMutant(
                mutant_id=f"{slug}-M{counter:04d}",
                rel_path=rel_path,
                line=line,
                operator=op,
                description=desc,
                mutated_source=mutated_src,
                span_start=s0,
                span_end=s1,
            )
        )

    def _record_skip(line: int, cat: str, val: str) -> None:
        nonlocal skip_counter
        skip_counter += 1
        preview = repr(val[:60])
        skipped.append(
            SkippedProseSite(
                skipped_id=f"{slug}-SKIP{skip_counter:04d}",
                rel_path=rel_path,
                line=line,
                category=cat,
                preview=preview,
            )
        )

    node_entries: List[
        Tuple[
            Optional[ast.AST],
            Optional[str],
            Optional[int],
            ast.AST,
            Optional[ast.FunctionDef | ast.AsyncFunctionDef],
            bool,
        ]
    ] = []

    def _walk_entries(
        node: ast.AST,
        parent: Optional[ast.AST],
        field_name: Optional[str],
        idx: Optional[int],
        cur_fn: Optional[ast.FunctionDef | ast.AsyncFunctionDef],
        inside_if: bool,
    ) -> None:
        if id(node) in skip_ids:
            return
        next_fn = node if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else cur_fn
        node_entries.append((parent, field_name, idx, node, next_fn, inside_if))
        child_inside_if = inside_if or isinstance(node, ast.If)
        for field, value in ast.iter_fields(node):
            if isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, ast.AST):
                        _walk_entries(item, node, field, i, next_fn, child_inside_if)
            elif isinstance(value, ast.AST):
                _walk_entries(value, node, field, None, next_fn, child_inside_if)

    _walk_entries(tree, None, None, None, None, False)

    def _replace_child(parent: Optional[ast.AST], field: Optional[str], idx: Optional[int], new_node: ast.AST) -> None:
        assert parent is not None and field is not None
        if idx is not None:
            getattr(parent, field)[idx] = new_node
        else:
            setattr(parent, field, new_node)

    cmp_flips = {
        ast.Eq: (ast.NotEq, "== -> !="),
        ast.NotEq: (ast.Eq, "!= -> =="),
        ast.Lt: (ast.GtE, "< -> >="),
        ast.GtE: (ast.Lt, ">= -> <"),
        ast.Gt: (ast.LtE, "> -> <="),
        ast.LtE: (ast.Gt, "<= -> >"),
        ast.Is: (ast.IsNot, "is -> is not"),
        ast.IsNot: (ast.Is, "is not -> is"),
        ast.In: (ast.NotIn, "in -> not in"),
        ast.NotIn: (ast.In, "not in -> in"),
    }

    for parent, field_name, idx, node, cur_fn, inside_if in node_entries:
        line = getattr(node, "lineno", 0)
        node_span = _compute_span(node, parent_map, cur_fn)

        if isinstance(node, ast.Compare):
            for op_idx, orig_op in enumerate(list(node.ops)):
                flip = cmp_flips.get(type(orig_op))
                if flip is not None:
                    new_op_cls, label = flip
                    node.ops[op_idx] = new_op_cls()
                    op_name = "in_swap" if type(orig_op) in (ast.In, ast.NotIn) else "cmp_flip"
                    try:
                        _emit_current(line, op_name, label, span=node_span)
                    finally:
                        node.ops[op_idx] = orig_op

            if _is_len_call(node.left):
                orig_left = node.left
                for delta, dlabel in ((1, "+1"), (-1, "-1")):
                    node.left = ast.BinOp(
                        left=orig_left,
                        op=ast.Add() if delta == 1 else ast.Sub(),
                        right=ast.Constant(value=1),
                    )
                    try:
                        _emit_current(line, "len_off_by_one", f"len() {dlabel}", span=node_span)
                    finally:
                        node.left = orig_left
            for c_idx, comp in enumerate(list(node.comparators)):
                if _is_len_call(comp):
                    orig_comp = comp
                    for delta, dlabel in ((1, "+1"), (-1, "-1")):
                        node.comparators[c_idx] = ast.BinOp(
                            left=orig_comp,
                            op=ast.Add() if delta == 1 else ast.Sub(),
                            right=ast.Constant(value=1),
                        )
                        try:
                            _emit_current(line, "len_off_by_one", f"len() {dlabel}", span=node_span)
                        finally:
                            node.comparators[c_idx] = orig_comp

        elif isinstance(node, ast.BoolOp):
            orig_op = node.op
            node.op = ast.Or() if isinstance(orig_op, ast.And) else ast.And()
            label = "and -> or" if isinstance(orig_op, ast.And) else "or -> and"
            try:
                _emit_current(line, "bool_op_swap", label, span=node_span)
            finally:
                node.op = orig_op

        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and parent is not None:
            _replace_child(parent, field_name, idx, node.operand)
            try:
                _emit_current(line, "not_drop", "drop not", span=node_span)
            finally:
                _replace_child(parent, field_name, idx, node)

        elif isinstance(node, ast.Constant):
            val = node.value
            if id(node) in doc_ids:
                if type(val) is str and val != "":
                    _record_skip(line, "docstring", val)
                continue
            if type(val) is bool and id(node) not in handled_bool_ids:
                node.value = not val
                try:
                    _emit_current(line, "bool_const_flip", f"{val} -> {not val}", span=node_span)
                finally:
                    node.value = val
            elif type(val) is int:
                node.value = val + 1
                try:
                    _emit_current(line, "int_inc", f"{val} -> {val + 1}", span=node_span)
                finally:
                    node.value = val
            elif type(val) is str and val != "":
                prose_cat = prose_cats.get(id(node))
                if skip_prose and prose_cat is not None:
                    _record_skip(line, prose_cat, val)
                    continue
                node.value = ""
                try:
                    _emit_current(line, "str_empty", "non-empty str -> ''", span=node_span)
                finally:
                    node.value = val

        elif isinstance(node, ast.Return) and node.value is not None:
            rv = node.value
            if isinstance(rv, ast.Constant) and type(rv.value) is bool:
                orig_val = rv.value
                rv.value = not orig_val
                try:
                    _emit_current(line, "bool_return_flip", f"return {orig_val} -> {not orig_val}", span=node_span)
                finally:
                    rv.value = orig_val
            elif cur_fn is not None and _is_bool_returning_fn(cur_fn):
                orig_rv = rv
                node.value = ast.UnaryOp(op=ast.Not(), operand=orig_rv)
                try:
                    _emit_current(line, "bool_return_flip", "return expr -> return not expr", span=node_span)
                finally:
                    node.value = orig_rv

        elif isinstance(node, ast.If):
            orig_test = node.test
            for bval in (True, False):
                node.test = ast.Constant(value=bval)
                try:
                    _emit_current(line, "branch_true_false", f"if cond -> if {bval}", span=node_span)
                finally:
                    node.test = orig_test

        if isinstance(node, ast.Return) and cur_fn is not None and parent is not None and inside_if:
            is_final_fn_stmt = parent is cur_fn and field_name == "body" and idx == len(cur_fn.body) - 1
            if not is_final_fn_stmt:
                pass_node = ast.Pass(lineno=node.lineno, col_offset=node.col_offset)
                _replace_child(parent, field_name, idx, pass_node)
                try:
                    _emit_current(line, "early_return_remove", "remove early return", span=node_span)
                finally:
                    _replace_child(parent, field_name, idx, node)

    return mutants, skipped


def _make_sweep_scratch_repo(tmp_dir: pathlib.Path) -> pathlib.Path:
    """Copy minimal runnable repo tree (including packs/00-SPEC/delivery-evidence) to scratch."""
    scratch = tmp_dir / "repo"
    scratch.mkdir(parents=True, exist_ok=True)
    for sub in SWEEP_SCRATCH_DIRS:
        src_sub = REPO_ROOT / sub
        if src_sub.exists():
            shutil.copytree(src_sub, scratch / sub, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for fname in SWEEP_SCRATCH_FILES:
        fsrc = REPO_ROOT / fname
        if fsrc.exists():
            shutil.copy2(fsrc, scratch / fname)
    return scratch


def _collect_pytest_context_lookup(repo_root: pathlib.Path = REPO_ROOT) -> Dict[str, List[str]]:
    """Map coverage dynamic_context dotted qualnames -> exact pytest nodeids (stripped of [...])."""
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "tests", "--collect-only", "-q", "-p", "no:randomly", "-p", "no:cacheprovider"],
        cwd=str(repo_root),
        env=_scratch_env(repo_root),
        capture_output=True,
        text=True,
    )
    if proc.returncode not in (0, 5):
        raise RuntimeError(f"pytest --collect-only failed rc={proc.returncode}: {proc.stderr[-300:]}")
    raw_lookup: Dict[str, Set[str]] = {}
    for line in proc.stdout.splitlines():
        nid = line.strip()
        if "::" not in nid:
            continue
        base_nid = nid.split("[", 1)[0]
        file_part, *rest_parts = base_nid.split("::")
        rel_no_py = file_part[:-3] if file_part.endswith(".py") else file_part
        parts = rel_no_py.split("/")
        for k in (
            ".".join(parts + rest_parts),
            ".".join(parts[1:] + rest_parts),
            ".".join([parts[-1]] + rest_parts),
        ):
            raw_lookup.setdefault(k, set()).add(base_nid)
    return {k: sorted(v) for k, v in raw_lookup.items()}


def _resolve_cov_map(
    cov_map: Dict[str, Dict[str, Any]],
    repo_root: pathlib.Path = REPO_ROOT,
) -> Dict[str, Dict[str, Any]]:
    """Ensure coverage map values use valid pytest nodeids (converting dotted qualnames if present)."""
    needs_lookup = any(
        "::" not in item
        for mod, lines in cov_map.items()
        if mod != "__durations__"
        for k, vals in lines.items()
        if k != "__import_lines__"
        for item in vals
    )
    if not needs_lookup:
        return cov_map
    lookup = _collect_pytest_context_lookup(repo_root)
    resolved: Dict[str, Dict[str, Any]] = {}
    for mod, lines in cov_map.items():
        if mod == "__durations__":
            resolved[mod] = lines
            continue
        mod_out: Dict[str, Any] = {}
        for k, vals in lines.items():
            if k == "__import_lines__":
                mod_out[k] = vals
                continue
            out_nids: Set[str] = set()
            for item in vals:
                if "::" in item:
                    out_nids.add(item)
                else:
                    for nid in lookup.get(item, ()):
                        out_nids.add(nid)
            if out_nids:
                mod_out[k] = sorted(out_nids)
        resolved[mod] = mod_out
    return resolved


def build_coverage_line_map(cov_map_out: pathlib.Path, modules: Sequence[pathlib.Path]) -> int:
    """Run pytest with coverage.py dynamic contexts and write line -> passing pytest nodeid map."""
    import xml.etree.ElementTree as ET
    import coverage  # lazy import: venv/dev tool only

    lookup = _collect_pytest_context_lookup(REPO_ROOT)
    with tempfile.TemporaryDirectory(prefix="sclass_covmap_") as td:
        cov_file = pathlib.Path(td) / ".coverage"
        rc_file = pathlib.Path(td) / ".coveragerc"
        xml_file = pathlib.Path(td) / "junit.xml"
        rc_file.write_text(
            "[run]\nsource = src/sclass\nbranch = False\ndynamic_context = test_function\n",
            encoding="utf-8",
        )
        env = _scratch_env(REPO_ROOT)
        env["COVERAGE_FILE"] = str(cov_file)
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "coverage",
                "run",
                f"--rcfile={rc_file}",
                "-m",
                "pytest",
                "tests",
                "-q",
                "--no-header",
                f"--junitxml={xml_file}",
                "-p",
                "no:randomly",
                "-p",
                "no:cacheprovider",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        print(f"COV_MAP_PYTEST_RC={proc.returncode}")
        non_passing_nids: Set[str] = set()
        node_durations: Dict[str, float] = {}
        if xml_file.is_file():
            root = ET.parse(xml_file).getroot()
            for tc in root.iter("testcase"):
                cls = (tc.get("classname") or "").strip()
                name = (tc.get("name") or "").split("[", 1)[0].strip()
                try:
                    t_sec = float(tc.get("time") or 0.0)
                except ValueError:
                    t_sec = 0.0
                matched_nids: Set[str] = set()
                for cand in (
                    f"{cls}.{name}" if cls else name,
                    f"{cls.split('.', 1)[-1]}.{name}" if "." in cls else name,
                    f"{cls.rsplit('.', 1)[-1]}.{name}" if cls else name,
                ):
                    matched_nids.update(lookup.get(cand, ()))
                for nid in matched_nids:
                    if t_sec > node_durations.get(nid, 0.0):
                        node_durations[nid] = t_sec
                if tc.find("failure") is not None or tc.find("error") is not None or tc.find("skipped") is not None:
                    non_passing_nids.update(matched_nids)
        if non_passing_nids:
            print(f"COV_MAP_EXCLUDED_NON_PASSING={len(non_passing_nids)}")
        cov = coverage.Coverage(data_file=str(cov_file))
        cov.load()
        data = cov.get_data()
        result: Dict[str, Dict[str, Any]] = {}
        unresolved: Set[str] = set()
        for mod in modules:
            rel = mod.relative_to(REPO_ROOT).as_posix()
            abs_p = str(mod.resolve())
            contexts_by_line = data.contexts_by_lineno(abs_p) or {}
            line_map: Dict[str, Any] = {}
            import_lines: List[int] = []
            for lineno, ctxs in sorted(contexts_by_line.items()):
                nids: Set[str] = set()
                has_empty_ctx = False
                for raw_c in ctxs:
                    if not raw_c or raw_c == "":
                        has_empty_ctx = True
                        continue
                    key = raw_c.split("|", 1)[0]
                    mapped = lookup.get(key)
                    if mapped:
                        nids.update(nid for nid in mapped if nid not in non_passing_nids)
                    else:
                        unresolved.add(key)
                if nids:
                    line_map[str(lineno)] = sorted(nids)
                elif has_empty_ctx:
                    import_lines.append(int(lineno))
            if import_lines:
                line_map["__import_lines__"] = sorted(import_lines)
            result[rel] = line_map
        if node_durations:
            result["__durations__"] = {k: round(v, 4) for k, v in sorted(node_durations.items()) if k not in non_passing_nids}
        cov_map_out.parent.mkdir(parents=True, exist_ok=True)
        cov_map_out.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
        print(f"WROTE_COV_MAP={cov_map_out} modules={len(result)} unresolved_ctx={len(unresolved)}")
    return 0


def _run_pytest_with_timeout(
    scratch: pathlib.Path,
    test_targets: Sequence[str],
    timeout_s: int,
    *,
    fail_fast: bool = False,
) -> Tuple[int, int, int, int, str]:
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "pytest",
        *test_targets,
        "-q",
        "--no-header",
        "--tb=no",
        "-p",
        "no:randomly",
        "-p",
        "no:cacheprovider",
    ]
    if fail_fast:
        cmd.append("-x")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(scratch),
            env=_scratch_env(scratch),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return -1, 0, 0, 1, "TIMEOUT"
    combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
    passed, failed, errors = _parse_pytest_counts(combined)
    tail = combined.splitlines()[-1] if combined else ""
    return proc.returncode, passed, failed, errors, tail


def _run_pytest_fork_worker(
    scratch: pathlib.Path,
    rel_path: str,
    chunk: List[Tuple[AstMutant, Tuple[str, ...]]],
    timeout_s: int,
) -> List[Tuple[AstMutant, str, int, int, int, int, str]]:
    """POSIX os.fork() Copy-On-Write worker: preloads heavy immutable deps once, isolates each mutant in child."""
    scratch_strs = [
        str(scratch),
        str(scratch / "src"),
        str(scratch / "10-CONFORMANCE"),
        str(scratch / "20-RUNTIME"),
        str(scratch / "tools"),
    ]
    repo_str = str(REPO_ROOT)
    sys.path[:] = [
        p for p in sys.path
        if p != repo_str and not p.startswith(repo_str + os.sep)
    ]
    os.chdir(str(scratch))
    for p in reversed(scratch_strs):
        sys.path.insert(0, p)
    env_upd = _scratch_env(scratch)
    env_upd["PYTHONPATH"] = os.pathsep.join(scratch_strs)
    os.environ.update(env_upd)

    # Pre-import heavy non-mutated deps (never sclass.* or tests.*!) so child fork inherits CoW pages.
    import pytest  # noqa: E402
    for heavy in (
        "cryptography",
        "jsonschema",
        "yaml",
        "sclass_semantics_v6_0_1",
        "sclass_runtime_v6_0_1",
        "sclass_kernel_v6_0_1",
    ):
        try:
            __import__(heavy)
        except Exception:
            pass

    if any(k == "sclass" or k.startswith(("sclass.", "tests.")) for k in sys.modules):
        raise RuntimeError("Pre-fork worker unexpectedly imported sclass.* or tests.*")

    results: List[Tuple[AstMutant, str, int, int, int, int, str]] = []
    fpath = scratch / rel_path
    out_file = scratch / f".fork_pytest_out_{os.getpid()}.txt"
    orig = fpath.read_text(encoding="utf-8")
    try:
        for m, targets in chunk:
            if not targets:
                results.append((m, "UNCOVERED", -2, 0, 0, 0, "0 executing tests"))
                continue
            fpath.write_text(m.mutated_source, encoding="utf-8")
            fd = os.open(out_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            sys.stdout.flush()
            sys.stderr.flush()
            pid = os.fork()
            if pid == 0:
                try:
                    if hasattr(os, "setpgrp"):
                        os.setpgrp()
                    os.dup2(fd, 1)
                    os.dup2(fd, 2)
                    os.close(fd)
                    rc_child = int(
                        pytest.main(
                            [
                                *targets,
                                "-q",
                                "--no-header",
                                "--tb=no",
                                "-p",
                                "no:randomly",
                                "-p",
                                "no:cacheprovider",
                                "-x",
                            ]
                        )
                    )
                except BaseException:
                    import traceback

                    traceback.print_exc()
                    rc_child = 2
                try:
                    sys.stdout.flush()
                    sys.stderr.flush()
                finally:
                    os._exit(rc_child)

            os.close(fd)
            deadline = time.monotonic() + float(timeout_s)
            timed_out = False
            status_raw = 0
            while True:
                wpid, st = os.waitpid(pid, os.WNOHANG)
                if wpid == pid:
                    status_raw = st
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    try:
                        if hasattr(os, "killpg"):
                            os.killpg(pid, signal.SIGKILL)
                        else:
                            os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    os.waitpid(pid, 0)
                    break
                time.sleep(0.005)

            if timed_out:
                results.append((m, "TIMEOUT", -1, 0, 0, 1, "TIMEOUT"))
                continue

            rc = os.waitstatus_to_exitcode(status_raw) if hasattr(os, "waitstatus_to_exitcode") else (status_raw >> 8)
            combined = out_file.read_text(encoding="utf-8", errors="replace").strip() if out_file.exists() else ""
            passed, failed, errors = _parse_pytest_counts(combined)
            tail = combined.splitlines()[-1] if combined else ""
            m_status = classify_mutated_run(rc, passed, failed, errors)
            results.append((m, m_status, rc, passed, failed, errors, tail))
    finally:
        fpath.write_text(orig, encoding="utf-8")
        if out_file.exists():
            try:
                out_file.unlink()
            except OSError:
                pass
    return results


def _worker_run_chunk(
    args: Tuple[str, List[Tuple[AstMutant, Tuple[str, ...]]], int, str]
) -> List[Tuple[AstMutant, str, int, int, int, int, str]]:
    rel_path, chunk, timeout_s, runner_mode = args
    use_fork = runner_mode == "fork" or (
        runner_mode == "auto" and hasattr(os, "fork") and sys.platform != "win32"
    )
    tmp_base = "/dev/shm" if (sys.platform != "win32" and os.path.isdir("/dev/shm")) else None
    with tempfile.TemporaryDirectory(prefix="sclass_msweep_", dir=tmp_base) as td:
        scratch = _make_sweep_scratch_repo(pathlib.Path(td))
        if use_fork and hasattr(os, "fork"):
            return _run_pytest_fork_worker(scratch, rel_path, chunk, timeout_s)
        results: List[Tuple[AstMutant, str, int, int, int, int, str]] = []
        fpath = scratch / rel_path
        orig = fpath.read_text(encoding="utf-8")
        try:
            for m, targets in chunk:
                if not targets:
                    results.append((m, "UNCOVERED", -2, 0, 0, 0, "0 executing tests"))
                    continue
                fpath.write_text(m.mutated_source, encoding="utf-8")
                rc, passed, failed, errors, tail = _run_pytest_with_timeout(
                    scratch, targets, timeout_s, fail_fast=True
                )
                status = "TIMEOUT" if tail == "TIMEOUT" else classify_mutated_run(rc, passed, failed, errors)
                results.append((m, status, rc, passed, failed, errors, tail))
        finally:
            fpath.write_text(orig, encoding="utf-8")
        return results


def estimate_sweep(
    modules: Sequence[pathlib.Path],
    *,
    skip_prose: bool = True,
    timeout_s: int = 120,
    run_baselines: bool = True,
    skipped_csv: str = "",
) -> int:
    print(f"SELECTION_RULE={SELECTION_RULE}")
    print(f"PROSE_SKIP_RULE={PROSE_SKIP_RULE}")
    reexports, mod_imports = _build_import_graph(REPO_ROOT)
    total_mutants = 0
    total_skipped: Dict[str, int] = {"docstring": 0, "detail_kwarg": 0, "exception_message": 0}
    all_skipped: List[SkippedProseSite] = []
    by_op: Dict[str, int] = {}
    baseline_cache: Dict[Tuple[str, ...], Tuple[int, float]] = {}
    baseline_times: List[float] = []
    total_est_sec = 0.0

    print(
        f"{'module':<55} | {'muts':>5} | {'skip':>4} | {'tests':>5} | {'base_rc':>7} | {'base_s':>6} | {'est_s':>8}"
    )
    print("-" * 106)

    scratch_ctx = tempfile.TemporaryDirectory(prefix="sclass_mest_") if run_baselines else None
    scratch = _make_sweep_scratch_repo(pathlib.Path(scratch_ctx.name)) if scratch_ctx else REPO_ROOT
    try:
        for mod_path in modules:
            rel = mod_path.relative_to(REPO_ROOT).as_posix()
            mod_dotted = ".".join(mod_path.relative_to(REPO_ROOT / "src").with_suffix("").parts)
            muts, skipped = generate_mutants_for_file(rel, mod_path.read_text(encoding="utf-8"), skip_prose=skip_prose)
            all_skipped.extend(skipped)
            for s in skipped:
                total_skipped[s.category] = total_skipped.get(s.category, 0) + 1
            for m in muts:
                by_op[m.operator] = by_op.get(m.operator, 0) + 1
            tests = tuple(select_tests_for_module(mod_dotted, REPO_ROOT, reexports, mod_imports))
            if not run_baselines:
                rc, dt = -3, 0.0
            elif not tests:
                rc, dt = -2, 0.0
            elif tests in baseline_cache:
                rc, dt = baseline_cache[tests]
            else:
                t0 = time.perf_counter()
                rc, _, _, _, _ = _run_pytest_with_timeout(scratch, tests, timeout_s, fail_fast=False)
                dt = time.perf_counter() - t0
                baseline_cache[tests] = (rc, dt)
            if rc == 0:
                baseline_times.append(dt)
            est = len(muts) * dt
            total_mutants += len(muts)
            total_est_sec += est
            print(
                f"{rel:<55} | {len(muts):>5} | {len(skipped):>4} | {len(tests):>5} | {rc:>7} | {dt:>6.2f} | {est:>8.1f}"
            )
    finally:
        if scratch_ctx is not None:
            scratch_ctx.cleanup()

    skip_sum = sum(total_skipped.values())
    med_dt = statistics.median(baseline_times) if baseline_times else 0.0
    print("-" * 106)
    print(f"BY_OPERATOR={by_op}")
    print(
        f"SKIPPED_PROSE | total={skip_sum} | docstring={total_skipped['docstring']} | "
        f"detail_kwarg={total_skipped['detail_kwarg']} | exception_message={total_skipped['exception_message']}"
    )
    assert skip_sum == len(all_skipped)
    print(
        f"ESTIMATE | modules={len(modules)} | total_mutants={total_mutants} | "
        f"median_baseline_s={med_dt:.2f} | seq_est_s={total_est_sec:.1f} ({total_est_sec/3600:.2f}h) | "
        f"med_x_count_s={total_mutants*med_dt:.1f} ({total_mutants*med_dt/3600:.2f}h)"
    )

    if skipped_csv:
        sp = pathlib.Path(skipped_csv)
        sp.parent.mkdir(parents=True, exist_ok=True)
        with sp.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(fh, fieldnames=["skipped_id", "module", "line", "category", "preview"], lineterminator="\n")
            w.writeheader()
            for s in all_skipped:
                w.writerow(
                    {
                        "skipped_id": s.skipped_id,
                        "module": s.rel_path,
                        "line": s.line,
                        "category": s.category,
                        "preview": s.preview,
                    }
                )
    return 0


def run_module_sweep(
    mod_path: pathlib.Path,
    *,
    workers: int = 8,
    timeout_s: int = 60,
    skip_prose: bool = True,
    reexports: Optional[Dict[str, Dict[str, str]]] = None,
    mod_imports: Optional[Dict[str, Set[str]]] = None,
    cov_map: Optional[Dict[str, Dict[str, List[str]]]] = None,
    baseline_cache: Optional[Dict[Tuple[str, ...], Tuple[bool, int, str]]] = None,
    runner_mode: str = "auto",
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[SkippedProseSite]]:
    rel = mod_path.relative_to(REPO_ROOT).as_posix()
    mod_dotted = ".".join(mod_path.relative_to(REPO_ROOT / "src").with_suffix("").parts)
    muts, skipped = generate_mutants_for_file(rel, mod_path.read_text(encoding="utf-8"), skip_prose=skip_prose)
    fallback_tests = tuple(select_tests_for_module(mod_dotted, REPO_ROOT, reexports, mod_imports))

    mod_cov = cov_map.get(rel) if cov_map else None
    node_durs: Mapping[str, float] = cov_map.get("__durations__", {}) if cov_map else {}
    mod_stem = mod_path.stem
    ordered_fallback = tuple(
        sorted(fallback_tests, key=lambda t: (0 if mod_stem in t else 1, t))
    )
    work_items: List[Tuple[AstMutant, Tuple[str, ...]]] = []
    if mod_cov is not None:
        import_lines: Set[int] = set(int(x) for x in mod_cov.get("__import_lines__", ()))
        node_freq: Dict[str, int] = {}
        for k, vals in mod_cov.items():
            if k == "__import_lines__":
                continue
            for nid in vals:
                node_freq[nid] = node_freq.get(nid, 0) + 1
        passing_mod_tests = tuple(
            sorted(node_freq.keys(), key=lambda t: (node_durs.get(t, 1.0), 0 if mod_stem in t else 1, t))
        )
        fallback_file_set = set(ordered_fallback)
        passing_fallback_nids = [
            nid for nid in node_durs.keys()
            if nid.split("::", 1)[0] in fallback_file_set
        ]
        seen_imp: Set[str] = set()
        merged_imp: List[str] = []
        for nid in (*passing_mod_tests, *sorted(passing_fallback_nids, key=lambda t: (node_durs.get(t, 1.0), 0 if mod_stem in t else 1, t))):
            if nid not in seen_imp:
                seen_imp.add(nid)
                merged_imp.append(nid)
        import_targets = tuple(merged_imp) if merged_imp else ordered_fallback
        for m in muts:
            s0 = m.span_start or m.line
            s1 = max(s0, m.span_end or m.line)
            line_tests: Set[str] = set()
            for ln in range(s0, s1 + 1):
                for nid in mod_cov.get(str(ln), ()):
                    line_tests.add(nid)
            if line_tests:
                ordered = tuple(
                    sorted(line_tests, key=lambda t: (node_durs.get(t, 1.0), 0 if mod_stem in t else 1, node_freq.get(t, 0), t))
                )
                work_items.append((m, ordered))
            elif any(ln in import_lines for ln in range(s0, s1 + 1)) and import_targets:
                work_items.append((m, import_targets))
            else:
                work_items.append((m, ()))
        baseline_tests = tuple(sorted({t for _, ts in work_items for t in ts})) or ordered_fallback
    else:
        for m in muts:
            work_items.append((m, ordered_fallback))
        baseline_tests = ordered_fallback

    if not baseline_tests:
        return {
            "module": rel,
            "tests": 0,
            "total": len(muts),
            "killed": 0,
            "survived": 0,
            "uncovered": 0,
            "timeouts": 0,
            "invalid": len(muts),
            "baseline_rc": -2,
        }, [], skipped

    # Verify baseline once for the module's active tests
    if baseline_cache is not None and baseline_tests in baseline_cache:
        base_ok, b_rc, b_tail = baseline_cache[baseline_tests]
    else:
        tmp_base = "/dev/shm" if (sys.platform != "win32" and os.path.isdir("/dev/shm")) else None
        with tempfile.TemporaryDirectory(prefix="sclass_mbase_", dir=tmp_base) as td:
            scratch = _make_sweep_scratch_repo(pathlib.Path(td))
            b_rc, b_p, b_f, b_e, b_tail = _run_pytest_with_timeout(scratch, baseline_tests, max(timeout_s * 4, 180), fail_fast=False)
            base_ok = b_rc == 0 and b_p > 0 and b_f == 0 and b_e == 0
        if baseline_cache is not None:
            baseline_cache[baseline_tests] = (base_ok, b_rc, b_tail)

    if not base_ok:
        return {
            "module": rel,
            "tests": len(baseline_tests),
            "total": len(muts),
            "killed": 0,
            "survived": 0,
            "uncovered": 0,
            "timeouts": 0,
            "invalid": len(muts),
            "baseline_rc": b_rc,
            "baseline_detail": b_tail,
        }, [], skipped

    killed = survived = uncovered = timeouts = invalid = 0
    survivor_rows: List[Dict[str, Any]] = []
    if workers <= 1 or len(work_items) <= 4:
        all_res = _worker_run_chunk((rel, work_items, timeout_s, runner_mode))
    else:
        n_workers = min(workers, len(work_items))
        chunks: List[List[Tuple[AstMutant, Tuple[str, ...]]]] = [[] for _ in range(n_workers)]
        for i, item in enumerate(work_items):
            chunks[i % n_workers].append(item)
        all_res = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
            for part in pool.map(_worker_run_chunk, [(rel, c, timeout_s, runner_mode) for c in chunks if c]):
                all_res.extend(part)

    for m, status, rc, p, f, e, tail in all_res:
        if status == "KILLED":
            killed += 1
        elif status == "UNCOVERED":
            uncovered += 1
            survived += 1
            survivor_rows.append(
                {
                    "mutant_id": m.mutant_id,
                    "module": m.rel_path,
                    "line": m.line,
                    "operator": m.operator,
                    "description": f"[uncovered] {m.description}",
                }
            )
        elif status == "SURVIVED":
            survived += 1
            survivor_rows.append(
                {
                    "mutant_id": m.mutant_id,
                    "module": m.rel_path,
                    "line": m.line,
                    "operator": m.operator,
                    "description": m.description,
                }
            )
        elif status == "TIMEOUT":
            timeouts += 1
        else:
            invalid += 1

    return {
        "module": rel,
        "tests": len(fallback_tests),
        "total": len(muts),
        "killed": killed,
        "survived": survived,
        "uncovered": uncovered,
        "timeouts": timeouts,
        "invalid": invalid,
        "baseline_rc": b_rc,
    }, survivor_rows, skipped


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="C3 Deterministic AST Mutation Sweep")
    parser.add_argument("--estimate", action="store_true", help="Count mutants and optionally measure baseline times")
    parser.add_argument("--no-baseline", action="store_true", help="With --estimate, skip running pytest baselines")
    parser.add_argument("--build-cov-map", default="", help="Build line->test coverage map JSON and exit")
    parser.add_argument("--cov-map", default="", help="Line->test coverage map JSON for per-line test selection")
    parser.add_argument("--no-skip-prose", action="store_true", help="Disable free-text prose str_empty narrowing")
    parser.add_argument("--module", action="append", default=[], help="Relative module path(s) to sweep")
    parser.add_argument("--workers", type=int, default=8, help="Parallel worker scratch processes")
    parser.add_argument("--timeout", type=int, default=60, help="Per-mutant pytest timeout seconds")
    parser.add_argument("--runner", choices=("auto", "subprocess", "fork"), default="auto", help="Mutant test runner mode")
    parser.add_argument("--csv", default="", help="Optional CSV path to write summary results")
    parser.add_argument("--survivors-csv", default="", help="Optional CSV path to write surviving mutants")
    parser.add_argument("--skipped-csv", default="", help="Optional CSV path to write skipped prose sites")
    args = parser.parse_args(argv)

    all_mods = discover_scope_modules(REPO_ROOT)
    if args.module:
        wanted = {m.replace("\\", "/") for m in args.module}
        mods = [m for m in all_mods if m.relative_to(REPO_ROOT).as_posix() in wanted]
    else:
        mods = all_mods

    if args.build_cov_map:
        return build_coverage_line_map(pathlib.Path(args.build_cov_map), mods)

    skip_prose = not args.no_skip_prose

    if args.estimate:
        return estimate_sweep(
            mods,
            skip_prose=skip_prose,
            timeout_s=max(args.timeout, 120),
            run_baselines=not args.no_baseline,
            skipped_csv=args.skipped_csv,
        )

    cov_map: Optional[Dict[str, Dict[str, Any]]] = None
    if args.cov_map:
        cov_map = _resolve_cov_map(json.loads(pathlib.Path(args.cov_map).read_text(encoding="utf-8")), REPO_ROOT)

    tool_sha = hashlib.sha256(pathlib.Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    cmd_str = " ".join(sys.argv)
    print(f"SELECTION_RULE={SELECTION_RULE}")
    print(f"PROSE_SKIP_RULE={PROSE_SKIP_RULE}")
    print(f"TOOL_SHA256={tool_sha}")
    print(f"COMMAND={cmd_str}")

    reexports, mod_imports = _build_import_graph(REPO_ROOT)
    baseline_cache: Dict[Tuple[str, ...], Tuple[bool, int, str]] = {}
    summaries: List[Dict[str, Any]] = []
    all_survivors: List[Dict[str, Any]] = []
    all_skipped: List[SkippedProseSite] = []
    skip_cats: Dict[str, int] = {"docstring": 0, "detail_kwarg": 0, "exception_message": 0}

    for mod in mods:
        summary, survs, skipped = run_module_sweep(
            mod,
            workers=args.workers,
            timeout_s=args.timeout,
            skip_prose=skip_prose,
            reexports=reexports,
            mod_imports=mod_imports,
            cov_map=cov_map,
            baseline_cache=baseline_cache,
            runner_mode=args.runner,
        )
        summaries.append(summary)
        all_survivors.extend(survs)
        all_skipped.extend(skipped)
        for s in skipped:
            skip_cats[s.category] = skip_cats.get(s.category, 0) + 1
        print(
            f"{summary['module']:<55} | total={summary['total']:>4} | killed={summary['killed']:>4} | "
            f"survived={summary['survived']:>4} (uncov={summary['uncovered']:>3}) | "
            f"timeouts={summary['timeouts']:>3} | invalid={summary['invalid']:>3} | base_rc={summary['baseline_rc']}"
            + (f" ({summary.get('baseline_detail')})" if summary.get("baseline_detail") and summary["baseline_rc"] != 0 else "")
        )

    tot = sum(s["total"] for s in summaries)
    kil = sum(s["killed"] for s in summaries)
    sur = sum(s["survived"] for s in summaries)
    unc = sum(s["uncovered"] for s in summaries)
    tmo = sum(s["timeouts"] for s in summaries)
    inv = sum(s["invalid"] for s in summaries)
    skip_sum = sum(skip_cats.values())
    print(
        f"SKIPPED_PROSE | total={skip_sum} | docstring={skip_cats['docstring']} | "
        f"detail_kwarg={skip_cats['detail_kwarg']} | exception_message={skip_cats['exception_message']}"
    )
    print(
        f"TOTAL | modules={len(summaries)} | total={tot} | killed={kil} | survived={sur} "
        f"(uncovered={unc}) | timeouts={tmo} | invalid={inv}"
    )

    if args.csv:
        out_p = pathlib.Path(args.csv)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with out_p.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"# command: {cmd_str}\n")
            fh.write(f"# tool_sha256: {tool_sha}\n")
            fh.write(f"# selection_rule: {SELECTION_RULE}\n")
            w = csv.DictWriter(
                fh,
                fieldnames=["module", "tests", "total", "killed", "survived", "uncovered", "timeouts", "invalid", "baseline_rc"],
                lineterminator="\n",
            )
            w.writeheader()
            for s in summaries:
                w.writerow({k: s[k] for k in w.fieldnames})

    if args.survivors_csv:
        sp = pathlib.Path(args.survivors_csv)
        sp.parent.mkdir(parents=True, exist_ok=True)
        with sp.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=["mutant_id", "module", "line", "operator", "description"],
                lineterminator="\n",
            )
            w.writeheader()
            for row in all_survivors:
                w.writerow(row)

    if args.skipped_csv:
        skp = pathlib.Path(args.skipped_csv)
        skp.parent.mkdir(parents=True, exist_ok=True)
        with skp.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=["skipped_id", "module", "line", "category", "preview"],
                lineterminator="\n",
            )
            w.writeheader()
            for s in all_skipped:
                w.writerow(
                    {
                        "skipped_id": s.skipped_id,
                        "module": s.rel_path,
                        "line": s.line,
                        "category": s.category,
                        "preview": s.preview,
                    }
                )

    return 0 if (sur == 0 and inv == 0 and tmo == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
