"""Kernel-owned stdlib-ast import graph for P11 change-impact analysis."""
from __future__ import annotations

import ast
from collections import deque
from dataclasses import dataclass
import pathlib
from typing import Dict, FrozenSet, List, Sequence, Set, Tuple


@dataclass(frozen=True)
class ImportGraph:
    modules: FrozenSet[str]
    forward: Dict[str, Tuple[str, ...]]
    reverse: Dict[str, Tuple[str, ...]]

    def impacted_by(self, changed_modules: Sequence[str]) -> Tuple[str, ...]:
        """Return deterministic sorted transitive closure of dependents of changed_modules."""
        seen: Set[str] = set()
        queue: deque[str] = deque()
        for mod in changed_modules:
            if type(mod) is not str or not mod.strip():
                raise ValueError("changed module name must be non-empty str")
            if mod in self.modules and mod not in seen:
                seen.add(mod)
                queue.append(mod)
        while queue:
            cur = queue.popleft()
            for dep in self.reverse.get(cur, ()):
                if dep not in seen:
                    seen.add(dep)
                    queue.append(dep)
        return tuple(sorted(seen))


def _module_name_for(rel_posix: str) -> str:
    if rel_posix.endswith("/__init__.py"):
        mod = rel_posix[: -len("/__init__.py")]
    elif rel_posix.endswith(".py"):
        mod = rel_posix[: -len(".py")]
    else:
        mod = rel_posix
    return mod.replace("/", ".")


def _resolve_relative(cur_mod: str, is_pkg: bool, level: int, target: str | None) -> str:
    parts = cur_mod.split(".")
    base = parts if is_pkg else parts[:-1]
    drop = level - 1
    if drop > 0:
        base = base[:-drop]
    if target:
        base.extend(target.split("."))
    return ".".join(p for p in base if p)


def build_import_graph(root: pathlib.Path) -> ImportGraph:
    """Parse Python files under root (excluding .git and symlinks) into an ImportGraph."""
    base = pathlib.Path(root).resolve()
    mod_to_file: Dict[str, pathlib.Path] = {}
    mod_is_pkg: Dict[str, bool] = {}
    for fp in sorted(base.rglob("*.py")):
        if ".git" in fp.parts or fp.is_symlink() or not fp.is_file():
            continue
        rel = fp.relative_to(base).as_posix()
        mod = _module_name_for(rel)
        mod_to_file[mod] = fp
        mod_is_pkg[mod] = rel.endswith("/__init__.py")
    known = frozenset(mod_to_file.keys())
    fwd_sets: Dict[str, Set[str]] = {m: set() for m in known}
    rev_sets: Dict[str, Set[str]] = {m: set() for m in known}
    for mod, fp in sorted(mod_to_file.items()):
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in ast.walk(tree):
            candidates: List[str] = []
            if isinstance(node, ast.Import):
                for alias in node.names:
                    candidates.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    resolved = _resolve_relative(mod, mod_is_pkg[mod], node.level, node.module)
                    candidates.append(resolved)
                    for alias in node.names:
                        candidates.append(f"{resolved}.{alias.name}" if resolved else alias.name)
                else:
                    candidates.append(node.module)
                    for alias in node.names:
                        candidates.append(f"{node.module}.{alias.name}")
            for cand in candidates:
                if cand in known and cand != mod:
                    fwd_sets[mod].add(cand)
                    rev_sets[cand].add(mod)
    return ImportGraph(
        modules=known,
        forward={m: tuple(sorted(fwd_sets[m])) for m in sorted(known)},
        reverse={m: tuple(sorted(rev_sets[m])) for m in sorted(known)},
    )
