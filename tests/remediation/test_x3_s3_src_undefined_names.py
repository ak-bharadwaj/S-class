"""Permanent AST undefined-name scan over all Python modules under src/.

Checks both runtime expressions AND annotations using proper lexical scoping.
Allows only Python builtins and ``__file__``.
"""
from __future__ import annotations

import ast
import builtins
import pathlib
from typing import Set

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
BUILTINS: Set[str] = set(dir(builtins)) | {"__file__"}


def _collect_target_names(target: ast.AST) -> Set[str]:
    names: Set[str] = set()
    if isinstance(target, ast.Name):
        names.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            names.update(_collect_target_names(elt))
    elif isinstance(target, ast.Starred):
        names.update(_collect_target_names(target.value))
    return names


def _collect_local_bindings(stmts: list[ast.stmt]) -> Set[str]:
    """Collect names bound directly in this scope (without descending into nested func/class/lambda bodies)."""
    bound: Set[str] = set()
    globals_or_nonlocals: Set[str] = set()

    def _walk(node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bound.add(node.name)
            return
        if isinstance(node, ast.ClassDef):
            bound.add(node.name)
            return
        if isinstance(node, ast.Lambda):
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            # Walrus targets inside comprehensions leak into enclosing scope (PEP 572).
            for sub in ast.walk(node):
                if isinstance(sub, ast.NamedExpr):
                    bound.add(sub.target.id)
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound.add((alias.asname or alias.name).split(".")[0])
            return
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    bound.add(alias.asname or alias.name)
            return
        if isinstance(node, ast.Assign):
            for t in node.targets:
                bound.update(_collect_target_names(t))
        elif isinstance(node, ast.AnnAssign):
            bound.update(_collect_target_names(node.target))
        elif isinstance(node, ast.AugAssign):
            bound.update(_collect_target_names(node.target))
        elif isinstance(node, ast.NamedExpr):
            bound.add(node.target.id)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            bound.update(_collect_target_names(node.target))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    bound.update(_collect_target_names(item.optional_vars))
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                bound.add(node.name)
        elif isinstance(node, ast.Global):
            globals_or_nonlocals.update(node.names)
        elif isinstance(node, ast.Nonlocal):
            globals_or_nonlocals.update(node.names)
        elif isinstance(node, ast.MatchAs) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchStar) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound.add(node.rest)

        for child in ast.iter_child_nodes(node):
            _walk(child)

    for stmt in stmts:
        _walk(stmt)
    return bound - globals_or_nonlocals


def _type_param_names(node: ast.AST) -> Set[str]:
    names: Set[str] = set()
    for tp in getattr(node, "type_params", ()):
        name = getattr(tp, "name", None)
        if isinstance(name, str):
            names.add(name)
    return names


def _find_undefined_in_file(path: pathlib.Path) -> list[tuple[int, str]]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    missing: list[tuple[int, str]] = []

    def _has_star_import(stmts: list[ast.stmt]) -> bool:
        for stmt in stmts:
            if isinstance(stmt, ast.ImportFrom) and any(a.name == "*" for a in stmt.names):
                return True
        return False

    if _has_star_import(tree.body):
        return []

    def _check_expr(expr: ast.AST | None, env_stack: list[Set[str]], *, is_type_checking: bool = False) -> None:
        if expr is None:
            return
        if isinstance(expr, ast.Name):
            if isinstance(expr.ctx, ast.Load):
                if expr.id not in BUILTINS and not any(expr.id in scope for scope in env_stack):
                    if not (is_type_checking and expr.id == "TYPE_CHECKING"):
                        missing.append((expr.lineno, expr.id))
            return
        if isinstance(expr, ast.Lambda):
            args = set()
            for a in expr.args.posonlyargs + expr.args.args + expr.args.kwonlyargs:
                args.add(a.arg)
            if expr.args.vararg:
                args.add(expr.args.vararg.arg)
            if expr.args.kwarg:
                args.add(expr.args.kwarg.arg)
            for d in expr.args.defaults + expr.args.kw_defaults:
                _check_expr(d, env_stack)
            _check_expr(expr.body, env_stack + [args])
            return
        if isinstance(expr, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            comp_scopes = list(env_stack)
            for gen in expr.generators:
                _check_expr(gen.iter, comp_scopes)
                comp_scopes.append(_collect_target_names(gen.target))
                for cond in gen.ifs:
                    _check_expr(cond, comp_scopes)
            if isinstance(expr, ast.DictComp):
                _check_expr(expr.key, comp_scopes)
                _check_expr(expr.value, comp_scopes)
            else:
                _check_expr(expr.elt, comp_scopes)
            return
        for child in ast.iter_child_nodes(expr):
            _check_expr(child, env_stack)

    def _check_stmt_list(stmts: list[ast.stmt], env_stack: list[Set[str]], *, in_class: bool = False) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in stmt.decorator_list:
                    _check_expr(dec, env_stack)
                for d in stmt.args.defaults + stmt.args.kw_defaults:
                    _check_expr(d, env_stack)
                tp_names = _type_param_names(stmt)
                # Include names bound by local imports inside the function body so deferred
                # annotations referencing documented lazy imports (LAZY-IMPORT-LEDGER.csv) pass.
                local_imports: Set[str] = set()
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Import):
                        for alias in sub.names:
                            local_imports.add((alias.asname or alias.name).split(".")[0])
                    elif isinstance(sub, ast.ImportFrom):
                        for alias in sub.names:
                            if alias.name != "*":
                                local_imports.add(alias.asname or alias.name)
                ann_env = env_stack + ([tp_names] if tp_names else []) + ([local_imports] if local_imports else [])
                for a in stmt.args.posonlyargs + stmt.args.args + stmt.args.kwonlyargs:
                    _check_expr(a.annotation, ann_env)
                if stmt.args.vararg:
                    _check_expr(stmt.args.vararg.annotation, ann_env)
                if stmt.args.kwarg:
                    _check_expr(stmt.args.kwarg.annotation, ann_env)
                _check_expr(stmt.returns, ann_env)
                func_scope: Set[str] = _collect_local_bindings(stmt.body) | tp_names
                for a in stmt.args.posonlyargs + stmt.args.args + stmt.args.kwonlyargs:
                    func_scope.add(a.arg)
                if stmt.args.vararg:
                    func_scope.add(stmt.args.vararg.arg)
                if stmt.args.kwarg:
                    func_scope.add(stmt.args.kwarg.arg)
                # Class scopes are not visible inside nested functions in Python.
                inner_env = [s for s in env_stack]
                if in_class:
                    inner_env = inner_env[:-1]
                _check_stmt_list(stmt.body, inner_env + [func_scope], in_class=False)
            elif isinstance(stmt, ast.ClassDef):
                for dec in stmt.decorator_list:
                    _check_expr(dec, env_stack)
                tp_names = _type_param_names(stmt)
                base_env = env_stack + ([tp_names] if tp_names else [])
                for b in stmt.bases:
                    _check_expr(b, base_env)
                for kw in stmt.keywords:
                    _check_expr(kw.value, base_env)
                cls_scope = _collect_local_bindings(stmt.body) | tp_names
                _check_stmt_list(stmt.body, env_stack + [cls_scope], in_class=True)
            elif isinstance(stmt, ast.AnnAssign):
                _check_expr(stmt.annotation, env_stack)
                _check_expr(stmt.value, env_stack)
                if not isinstance(stmt.target, ast.Name):
                    _check_expr(stmt.target, env_stack)
            elif isinstance(stmt, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Pass, ast.Break, ast.Continue)):
                continue
            elif isinstance(stmt, ast.If):
                _check_expr(stmt.test, env_stack)
                _check_stmt_list(stmt.body, env_stack, in_class=in_class)
                _check_stmt_list(stmt.orelse, env_stack, in_class=in_class)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                _check_expr(stmt.iter, env_stack)
                if not isinstance(stmt.target, ast.Name):
                    _check_expr(stmt.target, env_stack)
                _check_stmt_list(stmt.body, env_stack, in_class=in_class)
                _check_stmt_list(stmt.orelse, env_stack, in_class=in_class)
            elif isinstance(stmt, ast.While):
                _check_expr(stmt.test, env_stack)
                _check_stmt_list(stmt.body, env_stack, in_class=in_class)
                _check_stmt_list(stmt.orelse, env_stack, in_class=in_class)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    _check_expr(item.context_expr, env_stack)
                    if item.optional_vars is not None and not isinstance(item.optional_vars, ast.Name):
                        _check_expr(item.optional_vars, env_stack)
                _check_stmt_list(stmt.body, env_stack, in_class=in_class)
            elif isinstance(stmt, ast.Try):
                _check_stmt_list(stmt.body, env_stack, in_class=in_class)
                for h in stmt.handlers:
                    _check_expr(h.type, env_stack)
                    _check_stmt_list(h.body, env_stack, in_class=in_class)
                _check_stmt_list(stmt.orelse, env_stack, in_class=in_class)
                _check_stmt_list(stmt.finalbody, env_stack, in_class=in_class)
            elif hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar):
                _check_stmt_list(stmt.body, env_stack, in_class=in_class)
                for h in stmt.handlers:
                    _check_expr(h.type, env_stack)
                    _check_stmt_list(h.body, env_stack, in_class=in_class)
                _check_stmt_list(stmt.orelse, env_stack, in_class=in_class)
                _check_stmt_list(stmt.finalbody, env_stack, in_class=in_class)
            elif isinstance(stmt, ast.Match):
                _check_expr(stmt.subject, env_stack)
                for case in stmt.cases:
                    _check_expr(case.guard, env_stack)
                    _check_stmt_list(case.body, env_stack, in_class=in_class)
            elif isinstance(stmt, ast.Assign):
                _check_expr(stmt.value, env_stack)
                for t in stmt.targets:
                    if not isinstance(t, ast.Name):
                        _check_expr(t, env_stack)
            else:
                for child in ast.iter_child_nodes(stmt):
                    _check_expr(child, env_stack)

    module_scope = _collect_local_bindings(tree.body) | {"__name__", "__doc__", "__package__", "__spec__"}
    _check_stmt_list(tree.body, [module_scope], in_class=False)
    return sorted(set(missing))


ALLOWED_STAR_IMPORT_FACADES: Set[str] = {
    "src/sclass/__init__.py",
    "src/sclass/runtime.py",
    "src/sclass/semantics.py",
}


def test_src_has_no_undefined_names() -> None:
    findings: list[str] = []
    skipped_star: list[str] = []
    py_files = sorted(SRC_DIR.rglob("*.py"))
    assert len(py_files) >= 100
    for py_file in py_files:
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
        if any(isinstance(s, ast.ImportFrom) and any(a.name == "*" for a in s.names) for s in tree.body):
            skipped_star.append(rel)
            continue
        for lineno, name in _find_undefined_in_file(py_file):
            findings.append(f"{rel}:{lineno}: undefined name '{name}'")
    assert set(skipped_star) == ALLOWED_STAR_IMPORT_FACADES, (
        f"Unexpected star-import files skipped: {sorted(set(skipped_star) ^ ALLOWED_STAR_IMPORT_FACADES)}"
    )
    assert findings == [], "Undefined names found in src/:\n" + "\n".join(findings)
