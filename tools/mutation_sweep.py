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
import collections
import concurrent.futures
import csv
import hashlib
import json
import math
import os
import pathlib
import random
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.run_hand_mutants_r6 import (  # noqa: E402
    _make_scratch_repo,
    _parse_pytest_counts,
    _scratch_env,
    classify_mutated_run,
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

    def _emit_current(line: int, op: str, desc: str) -> None:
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
        mutants.append(
            AstMutant(
                mutant_id=f"{slug}-M{counter:04d}",
                rel_path=rel_path,
                line=line,
                operator=op,
                description=desc,
                mutated_source=mutated_src,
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

        if isinstance(node, ast.Compare):
            for op_idx, orig_op in enumerate(list(node.ops)):
                flip = cmp_flips.get(type(orig_op))
                if flip is not None:
                    new_op_cls, label = flip
                    node.ops[op_idx] = new_op_cls()
                    op_name = "in_swap" if type(orig_op) in (ast.In, ast.NotIn) else "cmp_flip"
                    try:
                        _emit_current(line, op_name, label)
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
                        _emit_current(line, "len_off_by_one", f"len() {dlabel}")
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
                            _emit_current(line, "len_off_by_one", f"len() {dlabel}")
                        finally:
                            node.comparators[c_idx] = orig_comp

        elif isinstance(node, ast.BoolOp):
            orig_op = node.op
            node.op = ast.Or() if isinstance(orig_op, ast.And) else ast.And()
            label = "and -> or" if isinstance(orig_op, ast.And) else "or -> and"
            try:
                _emit_current(line, "bool_op_swap", label)
            finally:
                node.op = orig_op

        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and parent is not None:
            _replace_child(parent, field_name, idx, node.operand)
            try:
                _emit_current(line, "not_drop", "drop not")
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
                    _emit_current(line, "bool_const_flip", f"{val} -> {not val}")
                finally:
                    node.value = val
            elif type(val) is int:
                node.value = val + 1
                try:
                    _emit_current(line, "int_inc", f"{val} -> {val + 1}")
                finally:
                    node.value = val
            elif type(val) is str and val != "":
                prose_cat = prose_cats.get(id(node))
                if skip_prose and prose_cat is not None:
                    _record_skip(line, prose_cat, val)
                    continue
                node.value = ""
                try:
                    _emit_current(line, "str_empty", "non-empty str -> ''")
                finally:
                    node.value = val

        elif isinstance(node, ast.Return) and node.value is not None:
            rv = node.value
            if isinstance(rv, ast.Constant) and type(rv.value) is bool:
                orig_val = rv.value
                rv.value = not orig_val
                try:
                    _emit_current(line, "bool_return_flip", f"return {orig_val} -> {not orig_val}")
                finally:
                    rv.value = orig_val
            elif cur_fn is not None and _is_bool_returning_fn(cur_fn):
                orig_rv = rv
                node.value = ast.UnaryOp(op=ast.Not(), operand=orig_rv)
                try:
                    _emit_current(line, "bool_return_flip", "return expr -> return not expr")
                finally:
                    node.value = orig_rv

        elif isinstance(node, ast.If):
            orig_test = node.test
            for bval in (True, False):
                node.test = ast.Constant(value=bval)
                try:
                    _emit_current(line, "branch_true_false", f"if cond -> if {bval}")
                finally:
                    node.test = orig_test

        if isinstance(node, ast.Return) and cur_fn is not None and parent is not None and inside_if:
            is_final_fn_stmt = parent is cur_fn and field_name == "body" and idx == len(cur_fn.body) - 1
            if not is_final_fn_stmt:
                pass_node = ast.Pass(lineno=node.lineno, col_offset=node.col_offset)
                _replace_child(parent, field_name, idx, pass_node)
                try:
                    _emit_current(line, "early_return_remove", "remove early return")
                finally:
                    _replace_child(parent, field_name, idx, node)

    return mutants, skipped


DEFAULT_MAX_OUTPUT_BYTES = 65536
DEFAULT_STAGE_A_TOP_K = 5
DEFAULT_SHARD_TARGET_SECONDS = 1080  # 18 min (midpoint of 15-20 min target)
BASE_SWEEP_COMMIT = "92fd5399"

B1_MODULES: Tuple[str, ...] = (
    "src/sclass/product/gate.py",
    "src/sclass/product/gate_cache.py",
    "src/sclass/product/gate_evaluator.py",
    "src/sclass/product/registry.py",
    "src/sclass/product/registry_adapters.py",
    "src/sclass/product/registry_single_dict_keys.py",
    "src/sclass/guidance/zero_digest_guard.py",
    "src/sclass/reference_impl/gate.py",
    "src/sclass/product/f4_lane_selection.py",
)

IMPORT_TIME_PRIORITY_MODULES: Set[str] = {
    "src/sclass/product/registry_single_dict_keys.py",
    "src/sclass/mcp/wire/schemas.py",
}

# Structural/AST/byte-for-byte/source-scanning guard tests MUST NOT count as mutant killers.
STRUCTURAL_GUARDS: frozenset[str] = frozenset({
    "tests/block2/test_registry_completeness.py::test_registry_table_reproducible_byte_for_byte",
    "tests/block2/test_registry_completeness.py::test_no_constant_lambda_and_no_except_satisfied",
    "tests/block5/test_zero_digest_guard.py::test_repo_src_sclass_has_zero_unallowlisted_zero_digests",
    "tests/remediation/test_pr_g_state_truth_and_gate.py::test_prg_ast_bypass_guard_and_state_truth_audit",
    "tests/remediation/test_x3_f1_enum_depth_fix.py::test_str_enum_ast_audit_has_all_dispositions",
    "tests/remediation/test_x3_s3_src_undefined_names.py::test_src_has_no_undefined_names",
    "tests/remediation/test_evaluator_trust_boundary.py::test_no_direct_evaluator_calls_outside_registry",
    "tests/remediation/test_w3_import_dag.py::test_w3_import_graph_acyclic_and_strictly_layered",
    "tests/remediation/test_w3_import_dag.py::test_w3_call_time_lazy_imports_match_committed_ledger",
    "tests/remediation/test_w4_no_bypass_symbols.py::test_w4_zero_bypass_symbols_in_src",
    "tests/remediation/test_w6_single_defs_and_aggregates.py::test_w6_single_definitions_across_src_sclass",
    "tests/remediation/test_x1_kernel_erun2_esem3.py::test_x1_ast_guard_no_unconfirmed_cancel_mutation_in_src",
})

STRUCTURAL_GUARD_FILE_PREFIXES: Tuple[str, ...] = (
    "tests/guards/",
)

STRUCTURAL_GUARD_ONLY_FILES: frozenset[str] = frozenset({
    "tests/remediation/test_x3_s3_src_undefined_names.py",
    "tests/remediation/test_x3_closure_static_audits.py",
    "tests/remediation/test_evaluator_trust_boundary.py",
    "tests/remediation/test_w3_import_dag.py",
    "tests/remediation/test_w4_no_bypass_symbols.py",
})


def is_structural_guard(nodeid: str) -> bool:
    """Return True if a pytest nodeid or test file path is a designated structural guard."""
    s = (nodeid or "").strip().replace("\\", "/")
    if not s:
        return False
    base = s.split("[", 1)[0]
    if base in STRUCTURAL_GUARDS:
        return True
    file_part = base.split("::", 1)[0]
    if file_part in STRUCTURAL_GUARD_ONLY_FILES:
        return True
    if any(file_part.startswith(pref) for pref in STRUCTURAL_GUARD_FILE_PREFIXES):
        return True
    return False


def _filter_structural_guards(targets: Sequence[str]) -> Tuple[str, ...]:
    return tuple(t for t in targets if not is_structural_guard(t))


def _structural_deselect_args(targets: Sequence[str]) -> List[str]:
    """Return pytest --deselect args for structural guards inside file-level targets."""
    file_targets = {t.replace("\\", "/") for t in targets if "::" not in t}
    if not file_targets:
        return []
    args: List[str] = []
    for g in sorted(STRUCTURAL_GUARDS):
        if g.split("::", 1)[0] in file_targets:
            args.extend(["--deselect", g])
    return args


def _resolve_workers(workers: int) -> int:
    """Resolve --workers (0 => available vCPU count, fallback 4)."""
    if workers <= 0:
        return max(1, os.cpu_count() or 4)
    return workers


def _duration_lookup(target: str, durations: Optional[Dict[str, float]]) -> float:
    """Return recorded duration for a nodeid or test file, or +inf if unknown."""
    if not durations:
        return float("inf")
    if target in durations:
        return durations[target]
    file_part = target.split("::", 1)[0]
    if file_part in durations:
        return durations[file_part]
    return float("inf")


def _junit_classname_to_relpath(classname: str, repo_root: pathlib.Path) -> str:
    """Best-effort mapping of JUnit XML classname (dotted) to repo-relative test file path."""
    if not classname:
        return ""
    parts = classname.split(".")
    for n in range(len(parts), 0, -1):
        cand = pathlib.Path(*parts[:n]).with_suffix(".py")
        if (repo_root / cand).is_file():
            return cand.as_posix()
        if n < len(parts):
            cand_dir = pathlib.Path(*parts[:n])
            if cand_dir.is_dir():
                break
    return ""


def _parse_junit_durations(xml_path: pathlib.Path, repo_root: pathlib.Path = REPO_ROOT) -> Dict[str, float]:
    """Parse JUnit XML into {nodeid: seconds, file_relpath: total_seconds}."""
    durations: Dict[str, float] = {}
    file_totals: Dict[str, float] = {}
    tree = ET.parse(xml_path)
    root = tree.getroot()
    cls_cache: Dict[str, str] = {}
    for tc in root.iter("testcase"):
        raw_time = tc.attrib.get("time", "")
        try:
            dt = float(raw_time)
        except ValueError:
            continue
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        file_attr = tc.attrib.get("file", "")
        if file_attr:
            rel_file = file_attr.replace("\\", "/")
        else:
            if classname not in cls_cache:
                cls_cache[classname] = _junit_classname_to_relpath(classname, repo_root)
            rel_file = cls_cache[classname]
        if not rel_file:
            continue
        file_totals[rel_file] = file_totals.get(rel_file, 0.0) + dt
        if name:
            # Map both plain test name and ClassName::test_name forms
            nodeid = f"{rel_file}::{name}"
            durations[nodeid] = durations.get(nodeid, 0.0) + dt
            cls_leaf = classname.rsplit(".", 1)[-1] if "." in classname else ""
            if cls_leaf and not rel_file.endswith(f"/{cls_leaf}.py") and rel_file != f"{cls_leaf}.py":
                cls_nodeid = f"{rel_file}::{cls_leaf}::{name}"
                durations[cls_nodeid] = durations.get(cls_nodeid, 0.0) + dt
    for rel_file, total_dt in file_totals.items():
        durations[rel_file] = total_dt
    return durations


def _load_test_durations(path: Optional[pathlib.Path], repo_root: pathlib.Path = REPO_ROOT) -> Dict[str, float]:
    """Load test durations from either a JSON map or a JUnit XML file."""
    if path is None or not path.is_file():
        return {}
    if path.suffix.lower() == ".xml":
        return _parse_junit_durations(path, repo_root=repo_root)
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, float] = {}
    for k, v in raw.items():
        try:
            out[str(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Terminate a timed-out subprocess (and its process group on POSIX)."""
    if os.name != "nt":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            return
        except ProcessLookupError:
            return
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass


def _run_subprocess_capped(
    cmd: Sequence[str],
    *,
    cwd: pathlib.Path,
    env: Dict[str, str],
    timeout_s: int,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> Tuple[int, str, bool]:
    """Run cmd with merged stdout+stderr capped to max_output_bytes (head + tail) and timeout.

    Drains excess bytes continuously to prevent pipe deadlocks and OOM on large violation dumps.
    Returns (returncode, combined_text, timed_out).
    """
    cap = max(1024, int(max_output_bytes))
    head_cap = cap // 2
    tail_cap = cap - head_cap

    popen_kwargs: Dict[str, Any] = {
        "cwd": str(cwd),
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
    }
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(list(cmd), **popen_kwargs)
    head = bytearray()
    tail_chunks: collections.deque[bytes] = collections.deque()
    tail_len = 0
    truncated = False

    def _reader() -> None:
        nonlocal tail_len, truncated
        stream = proc.stdout
        if stream is None:
            return
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                if len(head) < head_cap:
                    take = min(len(chunk), head_cap - len(head))
                    head.extend(chunk[:take])
                    rem = chunk[take:]
                else:
                    rem = chunk
                if rem:
                    if tail_cap <= 0:
                        truncated = True
                        continue
                    tail_chunks.append(rem)
                    tail_len += len(rem)
                    while tail_len > tail_cap and tail_chunks:
                        truncated = True
                        drop = tail_len - tail_cap
                        first = tail_chunks[0]
                        if len(first) <= drop:
                            tail_chunks.popleft()
                            tail_len -= len(first)
                        else:
                            tail_chunks[0] = first[drop:]
                            tail_len -= drop
        finally:
            try:
                stream.close()
            except OSError:
                pass

    reader_thread = threading.Thread(target=_reader, daemon=True)
    reader_thread.start()

    timed_out = False
    try:
        rc = proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_tree(proc)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        rc = -1
    finally:
        reader_thread.join(timeout=5)

    if timed_out:
        return -1, "TIMEOUT", True

    tail_bytes = b"".join(tail_chunks)
    if truncated:
        raw = bytes(head) + b"\n...[output truncated to cap]...\n" + tail_bytes
    else:
        raw = bytes(head) + tail_bytes
    return rc, raw.decode("utf-8", errors="replace"), False


def _prewarm_collected_nodeids(
    scratch: pathlib.Path,
    test_targets: Sequence[str],
    timeout_s: int,
    max_output_bytes: int = 16 * 1024 * 1024,
) -> Optional[Set[str]]:
    """Collect valid pytest nodeids once per module so stale cov_map nodeids can be pruned safely."""
    if not test_targets:
        return None
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "pytest",
        *sorted(set(test_targets)),
        "--collect-only",
        "-q",
        "--no-header",
        "--disable-warnings",
        "-p",
        "no:randomly",
        "-p",
        "no:cacheprovider",
    ]
    rc, combined, timed_out = _run_subprocess_capped(
        cmd,
        cwd=scratch,
        env=_scratch_env(scratch),
        timeout_s=max(timeout_s, 60),
        max_output_bytes=max_output_bytes,
    )
    if timed_out or rc != 0:
        return None
    collected: Set[str] = set()
    for line in combined.splitlines():
        s = line.strip()
        if "::" in s and not s.startswith(("=", "-", "<", "ERROR", "WARNING")):
            collected.add(s)
    return collected if collected else None


def _build_stage_a_ranking(
    prior_results_csv: Optional[pathlib.Path],
    rel_path: str,
    fallback_tests: Sequence[str],
    durations: Optional[Dict[str, float]] = None,
    top_k: int = DEFAULT_STAGE_A_TOP_K,
) -> Tuple[str, ...]:
    """Derive Stage A ranked tests from prior KILLED killing_test records (never by hand).

    Every returned test must belong to a file inside fallback_tests (baseline-verified set).
    """
    if top_k <= 0 or prior_results_csv is None or not prior_results_csv.is_file():
        return ()
    allowed_files = {t.split("::", 1)[0] for t in fallback_tests}
    if not allowed_files:
        return ()
    counts: collections.Counter[str] = collections.Counter()
    with prior_results_csv.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("module") != rel_path or row.get("status") != "KILLED":
                continue
            kt = (row.get("killing_test") or "").strip()
            if not kt or is_structural_guard(kt):
                continue
            if kt.split("::", 1)[0] in allowed_files:
                counts[kt] += 1
    if not counts:
        return ()
    ranked = sorted(
        counts.keys(),
        key=lambda t: (-counts[t], _duration_lookup(t, durations), t),
    )
    chosen = tuple(ranked[:top_k])
    if len(chosen) >= len(fallback_tests) and all("::" not in c for c in chosen):
        return ()
    return chosen


def build_coverage_line_map(
    cov_map_out: pathlib.Path,
    modules: Sequence[pathlib.Path],
    cov_file_in: Optional[pathlib.Path] = None,
    *,
    junit_xml_in: Optional[pathlib.Path] = None,
    durations_out: Optional[pathlib.Path] = None,
) -> int:
    """Build line -> test nodeid map from coverage.py dynamic contexts (pytest-cov --cov-context=test)."""
    import coverage  # lazy import: venv/dev tool only

    def _export(cov_file: pathlib.Path) -> int:
        cov = coverage.Coverage(data_file=str(cov_file))
        cov.load()
        data = cov.get_data()
        result: Dict[str, Dict[str, List[str]]] = {}
        for mod in modules:
            rel = mod.relative_to(REPO_ROOT).as_posix()
            abs_p = str(mod.resolve())
            contexts_by_line = data.contexts_by_lineno(abs_p) or {}
            line_map: Dict[str, List[str]] = {}
            for lineno, ctxs in sorted(contexts_by_line.items()):
                tests = sorted(
                    {
                        c.split("|", 1)[0]
                        for c in ctxs
                        if c and c != "" and "::" in c.split("|", 1)[0]
                        and not is_structural_guard(c.split("|", 1)[0])
                    }
                )
                if tests:
                    line_map[str(lineno)] = tests
            result[rel] = line_map
        cov_map_out.parent.mkdir(parents=True, exist_ok=True)
        cov_map_out.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
        print(f"WROTE_COV_MAP={cov_map_out} modules={len(result)}")
        if junit_xml_in is not None and durations_out is not None and junit_xml_in.is_file():
            durs = _parse_junit_durations(junit_xml_in, repo_root=REPO_ROOT)
            durations_out.parent.mkdir(parents=True, exist_ok=True)
            durations_out.write_text(json.dumps(durs, indent=2, sort_keys=True), encoding="utf-8")
            print(f"WROTE_DURATIONS={durations_out} entries={len(durs)}")
        return 0

    if cov_file_in is not None:
        return _export(cov_file_in)

    with tempfile.TemporaryDirectory(prefix="sclass_covmap_") as td:
        cov_file = pathlib.Path(td) / ".coverage"
        env = _scratch_env(REPO_ROOT)
        env["COVERAGE_FILE"] = str(cov_file)
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "tests",
                "--cov=src/sclass",
                "--cov-branch",
                "--cov-context=test",
                "-q",
                "--no-header",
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
        return _export(cov_file)


_FAIL_LINE_RE = re.compile(r"^(?:FAILED|ERROR)\s+(.+?)(?:\s+-\s+.*)?$")


def _parse_first_killing_test(output: str) -> str:
    for line in output.splitlines():
        m = _FAIL_LINE_RE.match(line.strip())
        if m:
            return m.group(1)
    return ""


def _collapse_targets(
    test_targets: Sequence[str],
    max_nodeids: int = 40,
    durations: Optional[Dict[str, float]] = None,
) -> List[str]:
    """Order targets fastest-first; if >max_nodeids collapse to unique files (strict superset)."""
    uniq = sorted(set(test_targets))
    if len(uniq) <= max_nodeids:
        return sorted(uniq, key=lambda t: (_duration_lookup(t, durations), t))
    files = {t.split("::", 1)[0] for t in uniq}
    return sorted(files, key=lambda f: (_duration_lookup(f, durations), f))


def _run_pytest_with_timeout(
    scratch: pathlib.Path,
    test_targets: Sequence[str],
    timeout_s: int,
    *,
    fail_fast: bool = False,
    durations: Optional[Dict[str, float]] = None,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    exclude_structural: bool = True,
) -> Tuple[int, int, int, int, str, str]:
    filtered = _filter_structural_guards(test_targets) if exclude_structural else tuple(test_targets)
    if not filtered:
        return -2, 0, 0, 0, "0 executing tests (all structural guards excluded)", ""
    targets = _collapse_targets(filtered, durations=durations)
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "pytest",
        *targets,
        *(_structural_deselect_args(targets) if exclude_structural else []),
        "-q",
        "--no-header",
        "--disable-warnings",
        "--tb=no",
        "-r",
        "fE",
        "-p",
        "no:randomly",
        "-p",
        "no:cacheprovider",
    ]
    if fail_fast:
        cmd.append("-x")
    rc, combined, timed_out = _run_subprocess_capped(
        cmd,
        cwd=scratch,
        env=_scratch_env(scratch),
        timeout_s=timeout_s,
        max_output_bytes=max_output_bytes,
    )
    if timed_out:
        return -1, 0, 0, 1, "TIMEOUT", ""
    combined = combined.strip()
    passed, failed, errors = _parse_pytest_counts(combined)
    tail = combined.splitlines()[-1] if combined else ""
    killing_test = _parse_first_killing_test(combined) if failed > 0 else ""
    return rc, passed, failed, errors, tail, killing_test


def _worker_run_chunk(
    args: Tuple[Any, ...]
) -> List[Tuple[AstMutant, str, int, int, int, int, str, str]]:
    if len(args) == 3:
        rel_path, chunk, timeout_s = args
        durations: Optional[Dict[str, float]] = None
        max_output_bytes = DEFAULT_MAX_OUTPUT_BYTES
    else:
        rel_path, chunk, timeout_s, durations, max_output_bytes = args
    results: List[Tuple[AstMutant, str, int, int, int, int, str, str]] = []
    with tempfile.TemporaryDirectory(prefix="sclass_msweep_") as td:
        scratch = _make_scratch_repo(pathlib.Path(td))
        fpath = scratch / rel_path
        orig = fpath.read_text(encoding="utf-8")
        try:
            for item in chunk:
                if len(item) == 2:
                    m, targets = item
                    stage_a_targets: Tuple[str, ...] = ()
                else:
                    m, targets, stage_a_targets = item
                if not targets:
                    results.append((m, "UNCOVERED", -2, 0, 0, 0, "0 executing tests", ""))
                    continue
                targets = _filter_structural_guards(targets)
                if not targets:
                    results.append((m, "UNCOVERED", -2, 0, 0, 0, "0 non-structural tests", ""))
                    continue
                stage_a_targets = _filter_structural_guards(stage_a_targets)
                fpath.write_text(m.mutated_source, encoding="utf-8")
                if stage_a_targets:
                    rc_a, p_a, f_a, e_a, tail_a, kt_a = _run_pytest_with_timeout(
                        scratch,
                        stage_a_targets,
                        timeout_s,
                        fail_fast=True,
                        durations=durations,
                        max_output_bytes=max_output_bytes,
                    )
                    status_a = "TIMEOUT" if tail_a == "TIMEOUT" else classify_mutated_run(rc_a, p_a, f_a, e_a)
                    if status_a == "KILLED":
                        results.append((m, status_a, rc_a, p_a, f_a, e_a, f"[stage-a] {tail_a}", kt_a))
                        continue
                    # I2: never report SURVIVED/INVALID/TIMEOUT from Stage A; always escalate to full set.
                rc, passed, failed, errors, tail, killing_test = _run_pytest_with_timeout(
                    scratch,
                    targets,
                    timeout_s,
                    fail_fast=True,
                    durations=durations,
                    max_output_bytes=max_output_bytes,
                )
                status = "TIMEOUT" if tail == "TIMEOUT" else classify_mutated_run(rc, passed, failed, errors)
                if status == "INVALID" and len(targets) > 1:
                    # Retry per test file so an import-time collection error in one file
                    # does not mask a clean KILLED verdict (rc=1, failed>0, errors=0) in another.
                    by_file: Dict[str, List[str]] = {}
                    for t in targets:
                        by_file.setdefault(t.split("::", 1)[0], []).append(t)
                    if len(by_file) > 1:
                        for f_targets in by_file.values():
                            rc_f, p_f, f_f, e_f, tail_f, kt_f = _run_pytest_with_timeout(
                                scratch,
                                tuple(f_targets),
                                timeout_s,
                                fail_fast=True,
                                durations=durations,
                                max_output_bytes=max_output_bytes,
                            )
                            st_f = "TIMEOUT" if tail_f == "TIMEOUT" else classify_mutated_run(rc_f, p_f, f_f, e_f)
                            if st_f == "KILLED":
                                rc, passed, failed, errors, tail, killing_test, status = (
                                    rc_f, p_f, f_f, e_f, f"[per-file] {tail_f}", kt_f, st_f
                                )
                                break
                if stage_a_targets:
                    tail = f"[stage-b] {tail}"
                results.append((m, status, rc, passed, failed, errors, tail, killing_test))
        finally:
            fpath.write_text(orig, encoding="utf-8")
    return results


def _load_cost_map(path: Optional[pathlib.Path]) -> Dict[str, float]:
    """Load optional {module_rel: avg_sec_per_mutant} JSON map for balanced sharding."""
    if path is None or not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, float] = {}
    for k, v in raw.items():
        try:
            fv = float(v)
            if fv > 0:
                out[str(k)] = fv
        except (TypeError, ValueError):
            continue
    return out


def _plan_balanced_shards(
    modules: Sequence[pathlib.Path],
    shard_count: int,
    *,
    skip_prose: bool = True,
    cost_map: Optional[Dict[str, float]] = None,
    default_cost: float = 1.0,
) -> List[Tuple[int, float, int, List[str]]]:
    """Deterministic LPT bin-packing weighted by mutants * avg_sec_per_mutant."""
    weighted: List[Tuple[float, int, str, pathlib.Path]] = []
    for mod in modules:
        rel = mod.relative_to(REPO_ROOT).as_posix()
        muts, _ = generate_mutants_for_file(rel, mod.read_text(encoding="utf-8"), skip_prose=skip_prose)
        unit_cost = cost_map.get(rel, default_cost) if cost_map else 1.0
        weighted.append((len(muts) * unit_cost, len(muts), rel, mod))
    weighted.sort(key=lambda x: (-x[0], -x[1], x[2]))
    loads = [0.0] * shard_count
    mut_counts = [0] * shard_count
    buckets: List[List[str]] = [[] for _ in range(shard_count)]
    for weight, mcnt, rel, _mod in weighted:
        idx = min(range(shard_count), key=lambda i: (loads[i], mut_counts[i], i))
        buckets[idx].append(rel)
        loads[idx] += weight
        mut_counts[idx] += mcnt
    return [(i, loads[i], mut_counts[i], sorted(buckets[i])) for i in range(shard_count)]


def estimate_sweep(
    modules: Sequence[pathlib.Path],
    *,
    skip_prose: bool = True,
    timeout_s: int = 120,
    run_baselines: bool = True,
    skipped_csv: str = "",
    cost_map: Optional[Dict[str, float]] = None,
    plan_shards: int = 0,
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
        f"{'module':<55} | {'muts':>5} | {'skip':>4} | {'tests':>5} | {'base_rc':>7} | {'base_s':>6} | {'est_s':>8} | {'est_4w_s':>8} | {'shards':>6}"
    )
    print("-" * 124)

    scratch_ctx = tempfile.TemporaryDirectory(prefix="sclass_mest_") if run_baselines else None
    scratch = _make_scratch_repo(pathlib.Path(scratch_ctx.name)) if scratch_ctx else REPO_ROOT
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
                rc, dt = -3, (cost_map.get(rel, 0.0) if cost_map else 0.0)
            elif not tests:
                rc, dt = -2, 0.0
            elif tests in baseline_cache:
                rc, dt = baseline_cache[tests]
            else:
                t0 = time.perf_counter()
                rc, _, _, _, _, _ = _run_pytest_with_timeout(scratch, tests, timeout_s, fail_fast=False)
                dt = time.perf_counter() - t0
                baseline_cache[tests] = (rc, dt)
            if rc == 0:
                baseline_times.append(dt)
            est = len(muts) * dt
            est_4w = est / 4.0
            rec_shards = max(1, math.ceil(est_4w / DEFAULT_SHARD_TARGET_SECONDS)) if est_4w > 0 else 1
            total_mutants += len(muts)
            total_est_sec += est
            print(
                f"{rel:<55} | {len(muts):>5} | {len(skipped):>4} | {len(tests):>5} | {rc:>7} | {dt:>6.2f} | {est:>8.1f} | {est_4w:>8.1f} | {rec_shards:>6}"
            )
    finally:
        if scratch_ctx is not None:
            scratch_ctx.cleanup()

    skip_sum = sum(total_skipped.values())
    med_dt = statistics.median(baseline_times) if baseline_times else 0.0
    total_est_4w = total_est_sec / 4.0
    total_rec_shards = max(1, math.ceil(total_est_4w / DEFAULT_SHARD_TARGET_SECONDS)) if total_est_4w > 0 else 1
    print("-" * 124)
    print(f"BY_OPERATOR={by_op}")
    print(
        f"SKIPPED_PROSE | total={skip_sum} | docstring={total_skipped['docstring']} | "
        f"detail_kwarg={total_skipped['detail_kwarg']} | exception_message={total_skipped['exception_message']}"
    )
    assert skip_sum == len(all_skipped)
    print(
        f"ESTIMATE | modules={len(modules)} | total_mutants={total_mutants} | "
        f"median_baseline_s={med_dt:.2f} | seq_est_s={total_est_sec:.1f} ({total_est_sec/3600:.2f}h) | "
        f"est_4w_s={total_est_4w:.1f} ({total_est_4w/3600:.2f}h) | rec_shards_18m={total_rec_shards} | "
        f"med_x_count_s={total_mutants*med_dt:.1f} ({total_mutants*med_dt/3600:.2f}h)"
    )

    if plan_shards > 0:
        default_cost = (statistics.median(cost_map.values()) if cost_map else (med_dt or 1.0))
        plan = _plan_balanced_shards(
            modules, plan_shards, skip_prose=skip_prose, cost_map=cost_map, default_cost=default_cost
        )
        print(f"SHARD_PLAN count={plan_shards} cost_weighted={bool(cost_map)}")
        for s_idx, load, mcnt, rels in plan:
            print(f"  shard={s_idx} est_load={load:.1f} mutants={mcnt} modules={len(rels)} list={','.join(rels)}")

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
    workers: int = 0,
    timeout_s: int = 60,
    skip_prose: bool = True,
    reexports: Optional[Dict[str, Dict[str, str]]] = None,
    mod_imports: Optional[Dict[str, Set[str]]] = None,
    cov_map: Optional[Dict[str, Dict[str, List[str]]]] = None,
    baseline_cache: Optional[Dict[Tuple[str, ...], Tuple[bool, int, str]]] = None,
    collect_cache: Optional[Dict[Tuple[str, ...], Optional[Set[str]]]] = None,
    only_ids: Optional[Set[str]] = None,
    fallback_for_uncovered: bool = False,
    durations: Optional[Dict[str, float]] = None,
    prior_results_csv: Optional[pathlib.Path] = None,
    stage_a_top_k: int = DEFAULT_STAGE_A_TOP_K,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], List[SkippedProseSite]]:
    t_mod_start = time.perf_counter()
    resolved_workers = _resolve_workers(workers)
    rel = mod_path.relative_to(REPO_ROOT).as_posix()
    mod_dotted = ".".join(mod_path.relative_to(REPO_ROOT / "src").with_suffix("").parts)
    muts, skipped = generate_mutants_for_file(rel, mod_path.read_text(encoding="utf-8"), skip_prose=skip_prose)
    if only_ids is not None:
        muts = [m for m in muts if m.mutant_id in only_ids]
        if not muts:
            return {
                "module": rel, "tests": 0, "total": 0, "killed": 0, "survived": 0,
                "uncovered": 0, "timeouts": 0, "invalid": 0, "baseline_rc": 0,
                "elapsed_s": 0.0, "sec_per_mutant": 0.0, "stage_a_kills": 0, "stage_b_escalations": 0,
            }, [], [], []
    fallback_tests = _filter_structural_guards(
        select_tests_for_module(mod_dotted, REPO_ROOT, reexports, mod_imports)
    )

    if not fallback_tests and not (cov_map and cov_map.get(rel)):
        inv_rows = [
            {
                "mutant_id": m.mutant_id,
                "module": m.rel_path,
                "line": m.line,
                "operator": m.operator,
                "status": "INVALID",
                "killing_test": "",
                "description": f"[no-tests] {m.description}",
            }
            for m in muts
        ]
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
            "elapsed_s": round(time.perf_counter() - t_mod_start, 3),
            "sec_per_mutant": 0.0,
            "stage_a_kills": 0,
            "stage_b_escalations": 0,
        }, inv_rows, [], skipped

    stage_a_for_fallback = _build_stage_a_ranking(
        prior_results_csv, rel, fallback_tests, durations=durations, top_k=stage_a_top_k
    )

    collected_nodeids: Optional[Set[str]] = None
    if baseline_cache is not None and fallback_tests in baseline_cache:
        base_ok, b_rc, b_tail = baseline_cache[fallback_tests]
        if collect_cache is not None and fallback_tests in collect_cache:
            collected_nodeids = collect_cache[fallback_tests]
    else:
        with tempfile.TemporaryDirectory(prefix="sclass_mbase_") as td:
            scratch = _make_scratch_repo(pathlib.Path(td))
            b_rc, b_p, b_f, b_e, b_tail, _ = _run_pytest_with_timeout(
                scratch,
                fallback_tests,
                timeout_s * 2,
                fail_fast=False,
                durations=durations,
                max_output_bytes=max_output_bytes,
            )
            base_ok = b_rc == 0 and b_p > 0 and b_f == 0 and b_e == 0
            if base_ok and stage_a_for_fallback:
                collected_nodeids = _prewarm_collected_nodeids(scratch, fallback_tests, timeout_s)
        if baseline_cache is not None:
            baseline_cache[fallback_tests] = (base_ok, b_rc, b_tail)
        if collect_cache is not None and stage_a_for_fallback:
            collect_cache[fallback_tests] = collected_nodeids

    if not base_ok:
        inv_rows = [
            {
                "mutant_id": m.mutant_id,
                "module": m.rel_path,
                "line": m.line,
                "operator": m.operator,
                "status": "INVALID",
                "killing_test": "",
                "description": f"[baseline-fail rc={b_rc}] {m.description}",
            }
            for m in muts
        ]
        return {
            "module": rel,
            "tests": len(fallback_tests),
            "total": len(muts),
            "killed": 0,
            "survived": 0,
            "uncovered": 0,
            "timeouts": 0,
            "invalid": len(muts),
            "baseline_rc": b_rc,
            "baseline_detail": b_tail,
            "elapsed_s": round(time.perf_counter() - t_mod_start, 3),
            "sec_per_mutant": 0.0,
            "stage_a_kills": 0,
            "stage_b_escalations": 0,
        }, inv_rows, [], skipped

    if stage_a_for_fallback and collected_nodeids:
        stage_a_for_fallback = tuple(
            t for t in stage_a_for_fallback if "::" not in t or t in collected_nodeids
        )

    mod_cov = cov_map.get(rel) if cov_map else None
    work_items: List[Tuple[AstMutant, Tuple[str, ...], Tuple[str, ...]]] = []
    for m in muts:
        if mod_cov is not None:
            # Never prune cov_map nodeids against fallback_tests collection:
            # dynamically-dispatching test files appear in cov_map but not in AST-import fallback_tests.
            line_tests = _filter_structural_guards(mod_cov.get(str(m.line), ()))
            if not line_tests and fallback_for_uncovered:
                work_items.append((m, fallback_tests, stage_a_for_fallback))
            else:
                work_items.append((m, line_tests, ()))
        else:
            work_items.append((m, fallback_tests, stage_a_for_fallback))

    killed = survived = uncovered = timeouts = invalid = 0
    stage_a_kills = stage_b_escalations = 0
    result_rows: List[Dict[str, Any]] = []
    survivor_rows: List[Dict[str, Any]] = []
    if resolved_workers <= 1 or len(work_items) <= 4:
        all_res = _worker_run_chunk((rel, work_items, timeout_s, durations, max_output_bytes))
    else:
        n_workers = min(resolved_workers, len(work_items))
        chunks: List[List[Tuple[AstMutant, Tuple[str, ...], Tuple[str, ...]]]] = [[] for _ in range(n_workers)]
        for i, item in enumerate(work_items):
            chunks[i % n_workers].append(item)
        all_res = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
            for part in pool.map(
                _worker_run_chunk,
                [(rel, c, timeout_s, durations, max_output_bytes) for c in chunks if c],
            ):
                all_res.extend(part)

    for m, status, rc, p, f, e, tail, killing_test in all_res:
        if tail.startswith("[stage-a]"):
            stage_a_kills += 1
        elif tail.startswith("[stage-b]"):
            stage_b_escalations += 1
        result_rows.append(
            {
                "mutant_id": m.mutant_id,
                "module": m.rel_path,
                "line": m.line,
                "operator": m.operator,
                "status": status,
                "killing_test": killing_test,
                "description": m.description,
            }
        )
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

    elapsed_s = time.perf_counter() - t_mod_start
    sec_per_mutant = elapsed_s / len(muts) if muts else 0.0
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
        "elapsed_s": round(elapsed_s, 3),
        "sec_per_mutant": round(sec_per_mutant, 4),
        "stage_a_kills": stage_a_kills,
        "stage_b_escalations": stage_b_escalations,
    }, result_rows, survivor_rows, skipped


def _shard_modules_lpt(
    modules: Sequence[pathlib.Path],
    shard_index: int,
    shard_count: int,
    *,
    skip_prose: bool = True,
    cost_map: Optional[Dict[str, float]] = None,
) -> List[pathlib.Path]:
    """Deterministically assign modules to shards via LPT greedy bin-packing on mutant count or cost."""
    if not (0 <= shard_index < shard_count):
        raise ValueError(f"shard-index {shard_index} out of range [0, {shard_count})")
    default_cost = statistics.median(cost_map.values()) if cost_map else 1.0
    plan = _plan_balanced_shards(
        modules, shard_count, skip_prose=skip_prose, cost_map=cost_map, default_cost=default_cost
    )
    _idx, load, mcnt, chosen_rels = plan[shard_index]
    by_rel = {m.relative_to(REPO_ROOT).as_posix(): m for m in modules}
    chosen = [by_rel[r] for r in chosen_rels]
    print(
        f"SHARD={shard_index}/{shard_count} modules={len(chosen)} est_mutants={mcnt} "
        f"est_load={load:.1f} cost_weighted={bool(cost_map)}"
    )
    return chosen


def _changed_src_since(base_commit: str = BASE_SWEEP_COMMIT) -> Set[str]:
    """Return src/ paths changed between base_commit and HEAD via git diff; fail loudly on git error."""
    proc = subprocess.run(
        ["git", "diff", "--name-only", f"{base_commit}..HEAD", "--", "src/"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            f"git diff --name-only {base_commit}..HEAD -- src/ failed (rc={proc.returncode}): {err}"
        )
    return {ln.strip().replace("\\", "/") for ln in proc.stdout.splitlines() if ln.strip()}


def _last_commit_for(rel_path: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "log", "-n", "1", "--format=%h %s", "--", rel_path],
            cwd=str(REPO_ROOT),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def validate_v1_sample(
    results_csv: pathlib.Path,
    *,
    seed: int = 20261222,
    cov_map_path: Optional[pathlib.Path] = None,
    durations_path: Optional[pathlib.Path] = None,
    prior_results_path: Optional[pathlib.Path] = None,
    workers: int = 0,
    timeout_s: int = 90,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    stage_a_top_k: int = DEFAULT_STAGE_A_TOP_K,
    out_csv: str = "",
) -> int:
    """V1 validation: deterministically sample 300 eligible mutants and compare verdicts."""
    t_start = time.perf_counter()
    rows = list(csv.DictReader(results_csv.open(encoding="utf-8")))
    changed_src = _changed_src_since(BASE_SWEEP_COMMIT)
    b1_set = set(B1_MODULES)
    all_mods = {r["module"] for r in rows}
    eligible_mods = b1_set | (all_mods - changed_src)
    print(f"V1_SEED={seed}")
    print(f"V1_BASE_SWEEP_COMMIT={BASE_SWEEP_COMMIT}")
    print(f"V1_CHANGED_SRC_SINCE_BASE={sorted(changed_src)}")
    print(f"V1_ELIGIBLE_MODULES={len(eligible_mods)}/{len(all_mods)} (B1={len(b1_set)}, unchanged_non_B1={len(eligible_mods - b1_set)})")

    cov_map = json.loads(cov_map_path.read_text(encoding="utf-8")) if (cov_map_path and cov_map_path.is_file()) else None
    durations = _load_test_durations(durations_path) if durations_path else {}

    # Cache AST-generated mutants per eligible module and ensure 1:1 row identity
    mod_muts_cache: Dict[str, Dict[str, AstMutant]] = {}
    valid_rows: List[Dict[str, str]] = []
    skipped_stale = 0
    for r in rows:
        rel = r["module"]
        if rel not in eligible_mods:
            continue
        if rel not in mod_muts_cache:
            mp = REPO_ROOT / rel
            if not mp.is_file():
                mod_muts_cache[rel] = {}
            else:
                muts, _ = generate_mutants_for_file(rel, mp.read_text(encoding="utf-8"), skip_prose=True)
                mod_muts_cache[rel] = {m.mutant_id: m for m in muts}
        m = mod_muts_cache[rel].get(r["mutant_id"])
        if m is None or str(m.line) != str(r["line"]) or m.operator != r["operator"]:
            skipped_stale += 1
            continue
        valid_rows.append(r)
    print(f"V1_MATCHING_ELIGIBLE_ROWS={len(valid_rows)} skipped_stale_mismatch={skipped_stale}")

    def _is_import_time(r: Dict[str, str]) -> bool:
        if r["module"] in IMPORT_TIME_PRIORITY_MODULES:
            return True
        if cov_map is not None:
            return not cov_map.get(r["module"], {}).get(str(r["line"]), ())
        return False

    buckets: Dict[str, List[Dict[str, str]]] = {
        "IMPORT_TIME": [],
        "KILLED": [],
        "SURVIVED": [],
        "UNCOVERED": [],
        "TIMEOUT": [],
    }
    for r in valid_rows:
        st = r["status"]
        if _is_import_time(r) and st != "UNCOVERED" and st != "TIMEOUT":
            buckets["IMPORT_TIME"].append(r)
        elif st in ("KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT"):
            buckets[st].append(r)

    targets_quota = {
        "KILLED": 100,
        "SURVIVED": 100,
        "UNCOVERED": 50,
        "TIMEOUT": 25,
        "IMPORT_TIME": 25,
    }
    rng = random.Random(seed)
    sampled: List[Tuple[str, Dict[str, str]]] = []
    for cat in ("KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT", "IMPORT_TIME"):
        pool = sorted(buckets[cat], key=lambda x: x["mutant_id"])
        q = min(targets_quota[cat], len(pool))
        chosen = rng.sample(pool, q)
        print(f"V1_BUCKET {cat:<12} available={len(pool):>5} sampled={q:>3}")
        for r in chosen:
            sampled.append((cat, r))

    # Group by module and run through run_module_sweep with the exact new tool pipeline
    by_mod: Dict[str, List[Tuple[str, Dict[str, str]]]] = collections.defaultdict(list)
    for cat, r in sampled:
        by_mod[r["module"]].append((cat, r))

    reexports, mod_imports = _build_import_graph(REPO_ROOT)
    baseline_cache: Dict[Tuple[str, ...], Tuple[bool, int, str]] = {}
    collect_cache: Dict[Tuple[str, ...], Optional[Set[str]]] = {}
    actual_map: Dict[str, Dict[str, Any]] = {}
    for rel in sorted(by_mod.keys()):
        items = by_mod[rel]
        normal_ids = {r["mutant_id"] for cat, r in items if cat != "IMPORT_TIME"}
        imp_ids = {r["mutant_id"] for cat, r in items if cat == "IMPORT_TIME"}
        if normal_ids:
            _, res_rows, _, _ = run_module_sweep(
                REPO_ROOT / rel,
                workers=workers,
                timeout_s=timeout_s,
                skip_prose=True,
                reexports=reexports,
                mod_imports=mod_imports,
                cov_map=cov_map,
                baseline_cache=baseline_cache,
                collect_cache=collect_cache,
                only_ids=normal_ids,
                fallback_for_uncovered=False,
                durations=durations,
                prior_results_csv=prior_results_path,
                stage_a_top_k=stage_a_top_k,
                max_output_bytes=max_output_bytes,
            )
            for rr in res_rows:
                actual_map[rr["mutant_id"]] = rr
        if imp_ids:
            _, res_rows, _, _ = run_module_sweep(
                REPO_ROOT / rel,
                workers=workers,
                timeout_s=timeout_s,
                skip_prose=True,
                reexports=reexports,
                mod_imports=mod_imports,
                cov_map=cov_map,
                baseline_cache=baseline_cache,
                collect_cache=collect_cache,
                only_ids=imp_ids,
                fallback_for_uncovered=True,
                durations=durations,
                prior_results_csv=prior_results_path,
                stage_a_top_k=stage_a_top_k,
                max_output_bytes=max_output_bytes,
            )
            for rr in res_rows:
                actual_map[rr["mutant_id"]] = rr

    cat_stats: Dict[str, Dict[str, int]] = {
        c: {"total": 0, "match": 0, "diff": 0}
        for c in ("KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT", "IMPORT_TIME")
    }
    diffs: List[Dict[str, str]] = []
    out_rows: List[Dict[str, str]] = []
    for cat, r in sampled:
        mid = r["mutant_id"]
        old_st = r["status"]
        rr = actual_map.get(mid, {})
        new_st = rr.get("status", "MISSING")
        new_kt = rr.get("killing_test", "")
        matched = old_st == new_st
        cat_stats[cat]["total"] += 1
        if matched:
            cat_stats[cat]["match"] += 1
        else:
            cat_stats[cat]["diff"] += 1
            cause = _last_commit_for(r["module"])
            diffs.append(
                {
                    "category": cat,
                    "mutant_id": mid,
                    "module": r["module"],
                    "line": str(r["line"]),
                    "old_status": old_st,
                    "new_status": new_st,
                    "old_killing_test": r.get("killing_test", ""),
                    "new_killing_test": new_kt,
                    "module_last_commit": cause,
                }
            )
        out_rows.append(
            {
                "category": cat,
                "mutant_id": mid,
                "module": r["module"],
                "line": str(r["line"]),
                "old_status": old_st,
                "new_status": new_st,
                "match": "YES" if matched else "NO",
                "new_killing_test": new_kt,
            }
        )

    print(f"{'CATEGORY':<12} | {'SAMPLED':>7} | {'MATCH':>7} | {'DIFF':>7}")
    print("-" * 42)
    tot_s = tot_m = tot_d = 0
    for cat in ("KILLED", "SURVIVED", "UNCOVERED", "TIMEOUT", "IMPORT_TIME"):
        st = cat_stats[cat]
        tot_s += st["total"]
        tot_m += st["match"]
        tot_d += st["diff"]
        print(f"{cat:<12} | {st['total']:>7} | {st['match']:>7} | {st['diff']:>7}")
    print("-" * 42)
    print(f"{'TOTAL':<12} | {tot_s:>7} | {tot_m:>7} | {tot_d:>7}")
    print(f"V1_ELAPSED_S={time.perf_counter() - t_start:.1f}")
    if diffs:
        print("V1_DIFFERENCES:")
        for d in diffs:
            print(
                f"  DIFF [{d['category']}] {d['mutant_id']} {d['module']}:{d['line']} "
                f"old={d['old_status']} new={d['new_status']} "
                f"old_kt={d['old_killing_test']} new_kt={d['new_killing_test']} "
                f"last_commit={d['module_last_commit']}"
            )
    else:
        print("V1_DIFFERENCES: NONE")

    if out_csv:
        op = pathlib.Path(out_csv)
        op.parent.mkdir(parents=True, exist_ok=True)
        with op.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=["category", "mutant_id", "module", "line", "old_status", "new_status", "match", "new_killing_test"],
                lineterminator="\n",
            )
            w.writeheader()
            w.writerows(out_rows)
    return 0 if tot_d == 0 else 1


def validate_v1b_sample(
    results_csv: pathlib.Path,
    *,
    seed: int = 20261222,
    sample_size: int = 100,
    cov_map_path: Optional[pathlib.Path] = None,
    durations_path: Optional[pathlib.Path] = None,
    prior_results_path: Optional[pathlib.Path] = None,
    workers: int = 0,
    timeout_s: int = 90,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    stage_a_top_k: int = DEFAULT_STAGE_A_TOP_K,
    out_csv: str = "",
) -> int:
    """V1b validation: sample 100 eligible KILLED rows whose killing_test file is outside fallback_tests."""
    t_start = time.perf_counter()
    rows = list(csv.DictReader(results_csv.open(encoding="utf-8")))
    changed_src = _changed_src_since(BASE_SWEEP_COMMIT)
    b1_set = set(B1_MODULES)
    all_mods = {r["module"] for r in rows}
    eligible_mods = b1_set | (all_mods - changed_src)
    print(f"V1B_SEED={seed}")
    print(f"V1B_BASE_SWEEP_COMMIT={BASE_SWEEP_COMMIT}")
    print(f"V1B_CHANGED_SRC_SINCE_BASE={sorted(changed_src)}")
    print(f"V1B_ELIGIBLE_MODULES={len(eligible_mods)}/{len(all_mods)} (B1={len(b1_set)}, unchanged_non_B1={len(eligible_mods - b1_set)})")

    cov_map = json.loads(cov_map_path.read_text(encoding="utf-8")) if (cov_map_path and cov_map_path.is_file()) else None
    durations = _load_test_durations(durations_path) if durations_path else {}
    reexports, mod_imports = _build_import_graph(REPO_ROOT)

    fallback_cache: Dict[str, Set[str]] = {}
    mod_muts_cache: Dict[str, Dict[str, AstMutant]] = {}
    pool: List[Dict[str, str]] = []
    skipped_stale = 0
    for r in rows:
        rel = r["module"]
        if rel not in eligible_mods:
            continue
        if r["status"] != "KILLED":
            continue
        kt = (r.get("killing_test") or "").strip()
        if not kt:
            continue
        if rel not in mod_muts_cache:
            mp = REPO_ROOT / rel
            if not mp.is_file():
                mod_muts_cache[rel] = {}
            else:
                muts, _ = generate_mutants_for_file(rel, mp.read_text(encoding="utf-8"), skip_prose=True)
                mod_muts_cache[rel] = {m.mutant_id: m for m in muts}
        m = mod_muts_cache[rel].get(r["mutant_id"])
        if m is None or str(m.line) != str(r["line"]) or m.operator != r["operator"]:
            skipped_stale += 1
            continue
        if rel not in fallback_cache:
            mod_dotted = ".".join((REPO_ROOT / rel).relative_to(REPO_ROOT / "src").with_suffix("").parts)
            fallback_cache[rel] = set(select_tests_for_module(mod_dotted, REPO_ROOT, reexports, mod_imports))
        if kt.split("::", 1)[0] not in fallback_cache[rel]:
            pool.append(r)

    pool.sort(key=lambda x: x["mutant_id"])
    rng = random.Random(seed)
    q = min(sample_size, len(pool))
    sampled = rng.sample(pool, q)
    print(f"V1B_SKIPPED_STALE_MISMATCH={skipped_stale}")
    print(f"V1B_BUCKET NON_FALLBACK_KILLED available={len(pool):>5} sampled={q:>3}")

    by_mod: Dict[str, List[Dict[str, str]]] = collections.defaultdict(list)
    for r in sampled:
        by_mod[r["module"]].append(r)

    baseline_cache: Dict[Tuple[str, ...], Tuple[bool, int, str]] = {}
    collect_cache: Dict[Tuple[str, ...], Optional[Set[str]]] = {}
    actual_map: Dict[str, Dict[str, Any]] = {}
    for rel in sorted(by_mod.keys()):
        ids = {r["mutant_id"] for r in by_mod[rel]}
        _, res_rows, _, _ = run_module_sweep(
            REPO_ROOT / rel,
            workers=workers,
            timeout_s=timeout_s,
            skip_prose=True,
            reexports=reexports,
            mod_imports=mod_imports,
            cov_map=cov_map,
            baseline_cache=baseline_cache,
            collect_cache=collect_cache,
            only_ids=ids,
            fallback_for_uncovered=False,
            durations=durations,
            prior_results_csv=prior_results_path,
            stage_a_top_k=stage_a_top_k,
            max_output_bytes=max_output_bytes,
        )
        for rr in res_rows:
            actual_map[rr["mutant_id"]] = rr

    matched_cnt = diff_cnt = 0
    diffs: List[Dict[str, str]] = []
    out_rows: List[Dict[str, str]] = []
    for r in sampled:
        mid = r["mutant_id"]
        old_st = r["status"]
        rr = actual_map.get(mid, {})
        new_st = rr.get("status", "MISSING")
        new_kt = rr.get("killing_test", "")
        matched = old_st == new_st
        if matched:
            matched_cnt += 1
        else:
            diff_cnt += 1
            diffs.append(
                {
                    "mutant_id": mid,
                    "module": r["module"],
                    "line": str(r["line"]),
                    "old_status": old_st,
                    "new_status": new_st,
                    "old_killing_test": r.get("killing_test", ""),
                    "new_killing_test": new_kt,
                    "module_last_commit": _last_commit_for(r["module"]),
                }
            )
        out_rows.append(
            {
                "category": "NON_FALLBACK_KILLED",
                "mutant_id": mid,
                "module": r["module"],
                "line": str(r["line"]),
                "old_status": old_st,
                "new_status": new_st,
                "match": "YES" if matched else "NO",
                "old_killing_test": r.get("killing_test", ""),
                "new_killing_test": new_kt,
            }
        )

    print(f"{'CATEGORY':<20} | {'SAMPLED':>7} | {'MATCH':>7} | {'DIFF':>7}")
    print("-" * 50)
    print(f"{'NON_FALLBACK_KILLED':<20} | {q:>7} | {matched_cnt:>7} | {diff_cnt:>7}")
    print("-" * 50)
    print(f"V1B_ELAPSED_S={time.perf_counter() - t_start:.1f}")
    if diffs:
        print("V1B_DIFFERENCES:")
        for d in diffs:
            print(
                f"  DIFF [NON_FALLBACK_KILLED] {d['mutant_id']} {d['module']}:{d['line']} "
                f"old={d['old_status']} new={d['new_status']} "
                f"old_kt={d['old_killing_test']} new_kt={d['new_killing_test']} "
                f"last_commit={d['module_last_commit']}"
            )
    else:
        print("V1B_DIFFERENCES: NONE")

    if out_csv:
        op = pathlib.Path(out_csv)
        op.parent.mkdir(parents=True, exist_ok=True)
        with op.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=["category", "mutant_id", "module", "line", "old_status", "new_status", "match", "old_killing_test", "new_killing_test"],
                lineterminator="\n",
            )
            w.writeheader()
            w.writerows(out_rows)
    return 0 if diff_cnt == 0 else 1


def verify_results_csv(
    results_csv: pathlib.Path,
    *,
    equivalents_csv: Optional[pathlib.Path] = None,
    cov_map_path: Optional[pathlib.Path] = None,
    sample_size: int = 100,
    seed: int = 20261219,
    timeout_s: int = 90,
) -> int:
    """Cheap CI guard: deterministically sample mutants from results CSV and re-verify in scratch."""
    rows = list(csv.DictReader(results_csv.open(encoding="utf-8")))
    if not rows:
        print(f"VERIFY_RESULTS_FAIL: empty results CSV {results_csv}")
        return 1
    eq_map: Dict[str, str] = {}
    if equivalents_csv and equivalents_csv.exists():
        for r in csv.DictReader(equivalents_csv.open(encoding="utf-8")):
            proof = (r.get("proof") or r.get("reason") or "").strip()
            if proof:
                eq_map[r["mutant_id"]] = proof
    cov_map = json.loads(cov_map_path.read_text(encoding="utf-8")) if (cov_map_path and cov_map_path.exists()) else None
    rng = random.Random(seed)
    sample = rng.sample(rows, min(sample_size, len(rows)))
    reexports, mod_imports = _build_import_graph(REPO_ROOT)
    mod_muts_cache: Dict[str, Dict[str, AstMutant]] = {}
    mismatches = 0
    verified = 0
    print(f"VERIFY_RESULTS_START csv={results_csv} total={len(rows)} sample={len(sample)} seed={seed} equivalents={len(eq_map)}")
    with tempfile.TemporaryDirectory(prefix="sclass_mverify_") as td:
        scratch = _make_scratch_repo(pathlib.Path(td))
        for r in sample:
            mid = r["mutant_id"]
            rel = r["module"]
            expected = r["status"]
            if rel not in mod_muts_cache:
                src = (REPO_ROOT / rel).read_text(encoding="utf-8")
                muts, _ = generate_mutants_for_file(rel, src, skip_prose=True)
                mod_muts_cache[rel] = {m.mutant_id: m for m in muts}
            m = mod_muts_cache[rel].get(mid)
            if m is None:
                print(f"  MISMATCH {mid} {rel}: mutant no longer generated")
                mismatches += 1
                continue
            if expected == "KILLED" and r.get("killing_test"):
                if is_structural_guard(r["killing_test"]):
                    print(f"  MISMATCH {mid} {rel}:{m.line} killing_test is structural guard: {r['killing_test']}")
                    mismatches += 1
                    continue
                targets = (r["killing_test"],)
            elif cov_map and rel in cov_map:
                targets = _filter_structural_guards(cov_map[rel].get(str(m.line), ()))
            else:
                mod_dotted = ".".join(pathlib.Path(rel).relative_to("src").with_suffix("").parts)
                targets = _filter_structural_guards(select_tests_for_module(mod_dotted, REPO_ROOT, reexports, mod_imports))
            if not targets:
                actual = "UNCOVERED"
            else:
                fpath = scratch / rel
                orig = fpath.read_text(encoding="utf-8")
                try:
                    fpath.write_text(m.mutated_source, encoding="utf-8")
                    rc, p, f, e, tail, _ = _run_pytest_with_timeout(scratch, targets, timeout_s, fail_fast=True)
                    actual = "TIMEOUT" if tail == "TIMEOUT" else classify_mutated_run(rc, p, f, e)
                finally:
                    fpath.write_text(orig, encoding="utf-8")
            if actual == expected or (expected == "SURVIVED" and mid in eq_map and actual in ("SURVIVED", "UNCOVERED")):
                verified += 1
            else:
                print(f"  MISMATCH {mid} {rel}:{m.line} expected={expected} actual={actual}")
                mismatches += 1
    print(f"VERIFY_RESULTS_SUMMARY verified={verified} mismatches={mismatches} sample={len(sample)} seed={seed}")
    return 0 if mismatches == 0 else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="C3 Deterministic AST Mutation Sweep")
    parser.add_argument("--estimate", action="store_true", help="Count mutants and optionally measure baseline times")
    parser.add_argument("--no-baseline", action="store_true", help="With --estimate, skip running pytest baselines")
    parser.add_argument("--build-cov-map", default="", help="Build line->test coverage map JSON and exit")
    parser.add_argument("--cov-file", default="", help="Existing .coverage file for --build-cov-map")
    parser.add_argument("--junit-xml", default="", help="Optional JUnit XML for --build-cov-map to emit durations.json")
    parser.add_argument("--durations-out", default="", help="Optional output path for durations.json during --build-cov-map")
    parser.add_argument("--cov-map", default="", help="Line->test coverage map JSON for per-line test selection")
    parser.add_argument("--durations", default="", help="Optional test durations file (JSON or JUnit XML) for fastest-first ordering")
    parser.add_argument("--prior-results", default="", help="Optional prior MUTATION-SWEEP-RESULTS.csv for Stage A import-time ranking")
    parser.add_argument("--stage-a-top-k", type=int, default=DEFAULT_STAGE_A_TOP_K, help="Max tests in Stage A ranked set (0 disables Stage A)")
    parser.add_argument("--max-output-bytes", type=int, default=DEFAULT_MAX_OUTPUT_BYTES, help="Per-mutant stdout+stderr byte cap (head+tail)")
    parser.add_argument("--cost-map", default="", help="Optional JSON map {module_rel: avg_sec_per_mutant} for cost-balanced sharding")
    parser.add_argument("--plan-shards", type=int, default=0, help="With --estimate, print deterministic balanced shard plan for N shards")
    parser.add_argument("--validate-v1", default="", help="Run V1 300-mutant verdict-identity validation against a results CSV")
    parser.add_argument("--validate-v1b", default="", help="Run V1b 100-mutant validation on KILLED rows whose killing_test file is outside fallback_tests")
    parser.add_argument("--no-skip-prose", action="store_true", help="Disable free-text prose str_empty narrowing")
    parser.add_argument("--module", action="append", default=[], help="Relative module path(s) to sweep")
    parser.add_argument("--shard-index", type=int, default=-1, help="0-based shard index for parallel CI sweeps")
    parser.add_argument("--shard-count", type=int, default=1, help="Total shard count for parallel CI sweeps")
    parser.add_argument("--mutant-shard-index", type=int, default=-1, help="0-based per-mutant shard index (within selected modules)")
    parser.add_argument("--mutant-shard-count", type=int, default=1, help="Total per-mutant shard count")
    parser.add_argument("--workers", type=int, default=0, help="Parallel worker scratch processes (0 = available vCPU count)")
    parser.add_argument("--timeout", type=int, default=60, help="Per-mutant pytest timeout seconds")
    parser.add_argument("--csv", default="", help="Optional CSV path to write summary results")
    parser.add_argument("--results-csv", default="", help="Optional CSV path to write per-mutant results")
    parser.add_argument("--survivors-csv", default="", help="Optional CSV path to write surviving mutants")
    parser.add_argument("--skipped-csv", default="", help="Optional CSV path to write skipped prose sites")
    parser.add_argument("--verify-results", default="", help="Verify a committed MUTATION-SWEEP-RESULTS.csv sample")
    parser.add_argument("--equivalents-csv", default="", help="Optional MUTATION-EQUIVALENTS.csv for --verify-results")
    parser.add_argument("--sample-size", type=int, default=100, help="Sample size for --verify-results")
    parser.add_argument("--seed", type=int, default=20261219, help="Random seed for --verify-results / --validate-v1")
    parser.add_argument("--only-ids-file", default="", help="Optional newline-separated mutant_id filter file")
    parser.add_argument("--use-import-fallback", action="store_true", help="Ignore --cov-map and use AST import test selection")
    parser.add_argument("--fallback-for-uncovered", action="store_true", help="Use AST import fallback tests for lines with 0 dynamic cov_map hits (e.g. import-time constants)")
    args = parser.parse_args(argv)

    if args.validate_v1:
        return validate_v1_sample(
            pathlib.Path(args.validate_v1),
            seed=args.seed,
            cov_map_path=pathlib.Path(args.cov_map) if args.cov_map else None,
            durations_path=pathlib.Path(args.durations) if args.durations else None,
            prior_results_path=pathlib.Path(args.prior_results) if args.prior_results else None,
            workers=args.workers,
            timeout_s=args.timeout,
            max_output_bytes=args.max_output_bytes,
            stage_a_top_k=args.stage_a_top_k,
            out_csv=args.results_csv,
        )

    if args.validate_v1b:
        return validate_v1b_sample(
            pathlib.Path(args.validate_v1b),
            seed=args.seed,
            sample_size=args.sample_size,
            cov_map_path=pathlib.Path(args.cov_map) if args.cov_map else None,
            durations_path=pathlib.Path(args.durations) if args.durations else None,
            prior_results_path=pathlib.Path(args.prior_results) if args.prior_results else None,
            workers=args.workers,
            timeout_s=args.timeout,
            max_output_bytes=args.max_output_bytes,
            stage_a_top_k=args.stage_a_top_k,
            out_csv=args.results_csv,
        )

    if args.verify_results:
        return verify_results_csv(
            pathlib.Path(args.verify_results),
            equivalents_csv=pathlib.Path(args.equivalents_csv) if args.equivalents_csv else None,
            cov_map_path=pathlib.Path(args.cov_map) if args.cov_map else None,
            sample_size=args.sample_size,
            seed=args.seed,
            timeout_s=args.timeout,
        )

    all_mods = discover_scope_modules(REPO_ROOT)
    if args.module:
        wanted = {m.replace("\\", "/") for m in args.module}
        known = {m.relative_to(REPO_ROOT).as_posix(): m for m in all_mods}
        mods = []
        for rel in sorted(wanted):
            if rel in known:
                mods.append(known[rel])
            else:
                cand = (REPO_ROOT / rel).resolve()
                if not cand.is_file():
                    raise FileNotFoundError(f"--module path not found: {rel}")
                mods.append(cand)
    else:
        mods = all_mods

    if args.build_cov_map:
        return build_coverage_line_map(
            pathlib.Path(args.build_cov_map),
            mods,
            cov_file_in=pathlib.Path(args.cov_file) if args.cov_file else None,
            junit_xml_in=pathlib.Path(args.junit_xml) if args.junit_xml else None,
            durations_out=pathlib.Path(args.durations_out) if args.durations_out else None,
        )

    skip_prose = not args.no_skip_prose
    cost_map = _load_cost_map(pathlib.Path(args.cost_map)) if args.cost_map else {}

    if args.shard_index >= 0:
        mods = _shard_modules_lpt(
            mods, args.shard_index, args.shard_count, skip_prose=skip_prose, cost_map=cost_map
        )

    if args.estimate:
        return estimate_sweep(
            mods,
            skip_prose=skip_prose,
            timeout_s=max(args.timeout, 120),
            run_baselines=not args.no_baseline,
            skipped_csv=args.skipped_csv,
            cost_map=cost_map,
            plan_shards=args.plan_shards,
        )

    durations = _load_test_durations(pathlib.Path(args.durations)) if args.durations else {}
    prior_results_csv = pathlib.Path(args.prior_results) if args.prior_results else None
    resolved_workers = _resolve_workers(args.workers)

    cov_map: Optional[Dict[str, Dict[str, List[str]]]] = None
    if args.cov_map and not args.use_import_fallback:
        cov_map = json.loads(pathlib.Path(args.cov_map).read_text(encoding="utf-8"))
    only_ids: Optional[Set[str]] = None
    if args.only_ids_file:
        only_ids = {
            ln.strip()
            for ln in pathlib.Path(args.only_ids_file).read_text(encoding="utf-8").splitlines()
            if ln.strip()
        }
        print(f"ONLY_IDS_FILTER={len(only_ids)}")
    if args.mutant_shard_index >= 0:
        if not (0 <= args.mutant_shard_index < args.mutant_shard_count):
            raise ValueError(f"mutant-shard-index {args.mutant_shard_index} out of range [0, {args.mutant_shard_count})")
        shard_ids: Set[str] = set()
        for mod in mods:
            rel = mod.relative_to(REPO_ROOT).as_posix()
            gen_muts, _ = generate_mutants_for_file(rel, mod.read_text(encoding="utf-8"), skip_prose=skip_prose)
            for idx, m in enumerate(gen_muts):
                if idx % args.mutant_shard_count == args.mutant_shard_index:
                    if only_ids is None or m.mutant_id in only_ids:
                        shard_ids.add(m.mutant_id)
        only_ids = shard_ids
        print(f"MUTANT_SHARD={args.mutant_shard_index}/{args.mutant_shard_count} selected_mutants={len(only_ids)}")

    tool_sha = hashlib.sha256(pathlib.Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    cmd_str = " ".join(sys.argv)
    print(f"SELECTION_RULE={SELECTION_RULE}")
    print(f"PROSE_SKIP_RULE={PROSE_SKIP_RULE}")
    print(f"TOOL_SHA256={tool_sha}")
    print(f"COMMAND={cmd_str}")
    print(
        f"CONFIG | workers={resolved_workers} (arg={args.workers}) | timeout_s={args.timeout} | "
        f"max_output_bytes={args.max_output_bytes} | durations_entries={len(durations)} | "
        f"stage_a_top_k={args.stage_a_top_k} | prior_results={bool(prior_results_csv)}"
    )

    t_sweep_start = time.perf_counter()
    reexports, mod_imports = _build_import_graph(REPO_ROOT)
    baseline_cache: Dict[Tuple[str, ...], Tuple[bool, int, str]] = {}
    collect_cache: Dict[Tuple[str, ...], Optional[Set[str]]] = {}
    summaries: List[Dict[str, Any]] = []
    all_results: List[Dict[str, Any]] = []
    all_survivors: List[Dict[str, Any]] = []
    all_skipped: List[SkippedProseSite] = []
    skip_cats: Dict[str, int] = {"docstring": 0, "detail_kwarg": 0, "exception_message": 0}

    for mod in mods:
        summary, mod_results, survs, skipped = run_module_sweep(
            mod,
            workers=resolved_workers,
            timeout_s=args.timeout,
            skip_prose=skip_prose,
            reexports=reexports,
            mod_imports=mod_imports,
            cov_map=cov_map,
            baseline_cache=baseline_cache,
            collect_cache=collect_cache,
            only_ids=only_ids,
            fallback_for_uncovered=args.fallback_for_uncovered,
            durations=durations,
            prior_results_csv=prior_results_csv,
            stage_a_top_k=args.stage_a_top_k,
            max_output_bytes=args.max_output_bytes,
        )
        summaries.append(summary)
        all_results.extend(mod_results)
        all_survivors.extend(survs)
        all_skipped.extend(skipped)
        for s in skipped:
            skip_cats[s.category] = skip_cats.get(s.category, 0) + 1
        print(
            f"{summary['module']:<55} | total={summary['total']:>4} | killed={summary['killed']:>4} | "
            f"survived={summary['survived']:>4} (uncov={summary['uncovered']:>3}) | "
            f"timeouts={summary['timeouts']:>3} | invalid={summary['invalid']:>3} | base_rc={summary['baseline_rc']} | "
            f"elapsed_s={summary['elapsed_s']:.1f} | s/mut={summary['sec_per_mutant']:.3f} | "
            f"sa_kill={summary['stage_a_kills']} sb_esc={summary['stage_b_escalations']}"
        )
        if summary.get("baseline_detail"):
            print(f"  BASELINE_FAIL_DETAIL: {summary['baseline_detail']}")

    tot = sum(s["total"] for s in summaries)
    kil = sum(s["killed"] for s in summaries)
    sur = sum(s["survived"] for s in summaries)
    unc = sum(s["uncovered"] for s in summaries)
    tmo = sum(s["timeouts"] for s in summaries)
    inv = sum(s["invalid"] for s in summaries)
    sa_k = sum(s["stage_a_kills"] for s in summaries)
    sb_e = sum(s["stage_b_escalations"] for s in summaries)
    total_elapsed = time.perf_counter() - t_sweep_start
    total_spm = total_elapsed / tot if tot else 0.0
    skip_sum = sum(skip_cats.values())
    print(
        f"SKIPPED_PROSE | total={skip_sum} | docstring={skip_cats['docstring']} | "
        f"detail_kwarg={skip_cats['detail_kwarg']} | exception_message={skip_cats['exception_message']}"
    )
    print(
        f"TOTAL | modules={len(summaries)} | total={tot} | killed={kil} | survived={sur} "
        f"(uncovered={unc}) | timeouts={tmo} | invalid={inv} | "
        f"elapsed_s={total_elapsed:.1f} | s/mut={total_spm:.3f} | "
        f"stage_a_kills={sa_k} | stage_b_escalations={sb_e}"
    )

    if args.results_csv:
        rp = pathlib.Path(args.results_csv)
        rp.parent.mkdir(parents=True, exist_ok=True)
        with rp.open("w", encoding="utf-8", newline="\n") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=["mutant_id", "module", "line", "operator", "status", "killing_test", "description"],
                lineterminator="\n",
            )
            w.writeheader()
            for row in all_results:
                w.writerow(row)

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
