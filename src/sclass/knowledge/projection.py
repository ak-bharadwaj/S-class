"""Pure evidence projection & repo-wide AST state-purity scan (Master 6.3, PD-CH6-009, DEBT-32/36).

No stored pack state, no transition table, no EventType.
"""
from __future__ import annotations

import ast
import json
import pathlib
from typing import Mapping, Optional

_FORBIDDEN_METHOD_NAMES = frozenset({"transition", "advance", "set_state"})
_REPO_TRANSITION_NAMES = frozenset({"activate", "revoke", "quarantine", "promote"})
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_PURITY_ALLOWLIST_PATH = _REPO_ROOT / "product" / "knowledge" / "PURITY-ALLOWLIST.json"


def project_pack_lifecycle(
    *,
    quarantined: bool,
    scope_qualified: bool,
    revoked: bool,
    activated: bool,
    replaced: bool,
) -> str:
    """Compute lifecycle label purely from evidence booleans (CANDIDATE..REPLACED)."""
    if revoked:
        return "REVOKED"
    if quarantined:
        return "QUARANTINED"
    if replaced:
        return "REPLACED"
    if activated and scope_qualified:
        return "ACTIVE"
    if scope_qualified:
        return "QUALIFIED"
    return "CANDIDATE"


def _load_purity_allowlist(path: pathlib.Path) -> frozenset[tuple[str, str]]:
    if not path.is_file():
        return frozenset()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, Mapping) or data.get("schema_version") != "1.0":
        return frozenset()
    out: set[tuple[str, str]] = set()
    for ent in data.get("entries", ()):
        if isinstance(ent, Mapping) and type(ent.get("file")) is str and type(ent.get("symbol")) is str:
            if type(ent.get("reason")) is str and ent["reason"].strip():
                out.add((ent["file"], ent["symbol"]))
    return frozenset(out)


def _imports_knowledge(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("sclass.knowledge"):
            return True
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "sclass.knowledge" or alias.name.startswith("sclass.knowledge."):
                    return True
    return False


def _scan_file_purity(path: pathlib.Path, rel: str, allowlist: frozenset[tuple[str, str]]) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    hits: list[str] = []
    # Check module-level mutable pack-state globals
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Dict, ast.List, ast.Set)):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and "pack" in tgt.id.lower() and "state" in tgt.id.lower():
                    if (rel, tgt.id) not in allowlist:
                        hits.append(f"{rel}:{node.lineno}:mutable_pack_state_global:{tgt.id}")
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in (_FORBIDDEN_METHOD_NAMES | _REPO_TRANSITION_NAMES):
            if (rel, node.name) not in allowlist:
                # Flag transition-named methods that mutate state / write files
                mutates = any(
                    isinstance(sub, (ast.Assign, ast.AugAssign))
                    and isinstance(getattr(sub, "target", None) or (sub.targets[0] if getattr(sub, "targets", None) else None), ast.Attribute)
                    for sub in ast.walk(node)
                ) or any(
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr in ("write_text", "write_bytes", "open", "execute")
                    for sub in ast.walk(node)
                ) or node.name in ("transition", "advance", "set_state")
                if mutates:
                    hits.append(f"{rel}:{node.lineno}:forbidden_transition_method:{node.name}")
        if isinstance(node, ast.ClassDef) and (rel.startswith("src/sclass/knowledge/") or not rel.startswith("src/sclass/")):
            for base in node.bases:
                if isinstance(base, ast.Name) and base.id in ("Enum", "IntEnum"):
                    if (rel, node.name) not in allowlist:
                        hits.append(f"{rel}:{node.lineno}:forbidden_state_enum:{node.name}")
        if isinstance(node, ast.Attribute) and node.attr == "EventType":
            if (rel, "EventType") not in allowlist:
                hits.append(f"{rel}:{node.lineno}:forbidden_event_type_ref")
    return hits


def scan_repo_purity(
    repo_root: Optional[pathlib.Path] = None,
    *,
    allowlist_path: Optional[pathlib.Path] = None,
) -> list[str]:
    """Scan src/sclass/knowledge/, knowledge_gates.py, and all importers of sclass.knowledge."""
    root = repo_root if repo_root is not None else _REPO_ROOT
    al_path = allowlist_path if allowlist_path is not None else (root / "product" / "knowledge" / "PURITY-ALLOWLIST.json")
    allowlist = _load_purity_allowlist(al_path)
    src_root = root / "src" / "sclass"
    if not src_root.is_dir():
        return []
    hits: list[str] = []
    for p in sorted(src_root.rglob("*.py")):
        rel = p.relative_to(root).as_posix()
        in_scope = (
            rel.startswith("src/sclass/knowledge/")
            or rel == "src/sclass/lifecycle/knowledge_gates.py"
        )
        if not in_scope:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
            if not _imports_knowledge(tree):
                continue
        hits.extend(_scan_file_purity(p, rel, allowlist))
    return hits


def verify_projection_purity(
    module_path: Optional[pathlib.Path] = None,
    *,
    repo_root: Optional[pathlib.Path] = None,
    allowlist_path: Optional[pathlib.Path] = None,
) -> tuple[bool, bool]:
    """Derive ``(is_evidence_projection, independent_state_machine)`` via AST scan + check.

    When ``module_path`` is provided, scans that single file (used by mutation/unit tests).
    Otherwise performs the full repo-wide scan across knowledge/, knowledge_gates.py, and importers (DEBT-32/36).
    """
    al_path = allowlist_path if allowlist_path is not None else DEFAULT_PURITY_ALLOWLIST_PATH
    allowlist = _load_purity_allowlist(al_path)
    if module_path is not None:
        target = pathlib.Path(module_path)
        hits = _scan_file_purity(target, target.as_posix(), allowlist)
    else:
        hits = scan_repo_purity(repo_root, allowlist_path=al_path)
    has_state_machine = bool(hits)

    sample_flags = {
        k: (k in ("scope_qualified", "activated"))
        for k in ("quarantined", "scope_qualified", "revoked", "activated", "replaced")
    }
    lbl_a = project_pack_lifecycle(**sample_flags)
    lbl_b = project_pack_lifecycle(**{k: sample_flags[k] for k in reversed(list(sample_flags))})
    is_pure = (lbl_a == lbl_b == "ACTIVE") and not has_state_machine
    return is_pure, has_state_machine
