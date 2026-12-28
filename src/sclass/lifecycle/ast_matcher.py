"""Kernel-owned stdlib-ast pattern matcher for P8 diagnosis (WI-014 memo overrides ast-grep)."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import pathlib
from typing import Dict, List, Mapping, Sequence, Tuple

from sclass.lifecycle.collectors.digests import digest_bytes


SUPPORTED_PATTERNS = frozenset({
    "call_name",
    "bare_except",
    "raise_node",
    "assert_node",
    "func_def",
})


@dataclass(frozen=True)
class AstMatch:
    rel_path: str
    line: int
    col: int
    pattern: str
    target: str
    snippet_digest: str


def _validate_pattern(pattern: str, target: str) -> None:
    if type(pattern) is not str or pattern not in SUPPORTED_PATTERNS:
        raise ValueError(f"unsupported AST pattern: {pattern!r}")
    if pattern in ("call_name", "func_def"):
        if type(target) is not str or not target.strip():
            raise ValueError(f"pattern {pattern!r} requires non-empty str target")
    elif type(target) is not str:
        raise ValueError("target must be exact str")


def _node_call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def match_python_source(
    source: str,
    *,
    rel_path: str,
    pattern: str,
    target: str = "",
) -> Tuple[AstMatch, ...]:
    """Match structural AST patterns inside Python source text."""
    if type(source) is not str:
        raise TypeError("source must be exact str")
    if type(rel_path) is not str or not rel_path.strip():
        raise ValueError("rel_path must be non-empty str")
    _validate_pattern(pattern, target)
    tree = ast.parse(source, filename=rel_path)
    lines = source.splitlines()
    hits: List[AstMatch] = []
    for node in ast.walk(tree):
        matched = False
        if pattern == "call_name" and isinstance(node, ast.Call):
            matched = _node_call_name(node) == target
        elif pattern == "bare_except" and isinstance(node, ast.ExceptHandler):
            matched = node.type is None
        elif pattern == "raise_node" and isinstance(node, ast.Raise):
            matched = True
        elif pattern == "assert_node" and isinstance(node, ast.Assert):
            matched = True
        elif pattern == "func_def" and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            matched = node.name == target
        if matched:
            lineno = node.lineno
            col = node.col_offset
            snippet = lines[lineno - 1]
            hits.append(AstMatch(
                rel_path=rel_path,
                line=lineno,
                col=col,
                pattern=pattern,
                target=target,
                snippet_digest=digest_bytes(snippet.encode("utf-8")),
            ))
    hits.sort(key=lambda m: (m.rel_path, m.line, m.col, m.pattern, m.target))
    return tuple(hits)


def scan_worktree(
    worktree: pathlib.Path,
    rules: Sequence[Mapping[str, str]],
    *,
    rel_paths: Sequence[str] | None = None,
) -> Dict[str, Tuple[AstMatch, ...]]:
    """Run AST pattern rules deterministically across a worktree (no symlink escape)."""
    root = pathlib.Path(worktree).resolve()
    if rel_paths is None:
        files = sorted(
            p for p in root.rglob("*.py")
            if ".git" not in p.parts and not p.is_symlink() and p.is_file()
        )
    else:
        files = []
        for rp in rel_paths:
            if type(rp) is not str or not rp.strip():
                raise ValueError("rel_path must be non-empty str")
            cand = root / rp
            if cand.is_symlink():
                raise ValueError(f"symlink rejected: {rp}")
            resolved = cand.resolve()
            if root not in resolved.parents and resolved != root:
                raise ValueError(f"path escapes worktree: {rp}")
            if resolved.is_file() and resolved.suffix == ".py":
                files.append(resolved)
    grouped: Dict[str, List[AstMatch]] = {}
    for rule in rules:
        pat = rule.get("pattern", "")
        tgt = rule.get("target", "")
        rid = rule.get("rule_id", pat)
        if type(rid) is not str or not rid.strip():
            raise ValueError("rule_id must be non-empty str")
        rule_hits: List[AstMatch] = []
        for fp in files:
            rel = fp.relative_to(root).as_posix()
            src = fp.read_text(encoding="utf-8")
            rule_hits.extend(match_python_source(src, rel_path=rel, pattern=pat, target=tgt))
        grouped[rid] = tuple(sorted(rule_hits, key=lambda m: (m.rel_path, m.line, m.col)))
    return grouped
