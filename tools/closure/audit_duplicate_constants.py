#!/usr/bin/env python3
"""Closure Audit: Single Canonical Definitions Scan (W6)."""
from __future__ import annotations

import ast
import pathlib
from typing import Dict, List

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_SCLASS_DIR = REPO_ROOT / "src" / "sclass"

TARGET_SINGLE_DEFS = (
    "AuthorityClass",
    "Phase",
    "STANDARD_LIFECYCLE_PHASES",
    "REGISTERED_WORK_TYPES",
    "DEFAULT_QUESTION_BATCH_CAP",
    "PROTOCOL_VERSION",
    "SUPPORTED_PROTOCOL_VERSIONS",
)


# Isolated sandbox adapter script executed standalone via bwrap without src/ on PYTHONPATH;
# modifying its source alters compute_jsonschema_adapter_digest().
JUSTIFIED_PROTOCOL_VERSION_EXEMPTIONS = frozenset({
    "src/sclass/qualification/adapters/jsonschema_adapter_v1.py",
})


def audit_duplicate_constants() -> Dict[str, object]:
    defs: Dict[str, List[str]] = {k: [] for k in TARGET_SINGLE_DEFS}
    boundary_values: Dict[str, str] = {}

    for py in sorted(SRC_SCLASS_DIR.rglob("*.py")):
        rel = py.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=rel)
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in defs:
                defs[node.name].append(rel)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        if t.id in defs:
                            if t.id == "PROTOCOL_VERSION" and rel in JUSTIFIED_PROTOCOL_VERSION_EXEMPTIONS:
                                continue
                            defs[t.id].append(rel)
                        if t.id == "QUALIFIED_EVALUATOR_BOUNDARY" and isinstance(node.value, ast.Constant):
                            boundary_values[rel] = str(node.value.value)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                name = node.target.id
                if name in defs:
                    if name == "PROTOCOL_VERSION" and rel in JUSTIFIED_PROTOCOL_VERSION_EXEMPTIONS:
                        continue
                    defs[name].append(rel)
                if name == "QUALIFIED_EVALUATOR_BOUNDARY" and isinstance(node.value, ast.Constant):
                    boundary_values[rel] = str(node.value.value)

    multi_defs = {k: v for k, v in defs.items() if len(v) != 1}
    bad_boundaries = {k: v for k, v in boundary_values.items() if v != "QUALIFIED_EVALUATOR"}
    ok = not multi_defs and not bad_boundaries
    return {
        "ok": ok,
        "multi_defs": multi_defs,
        "bad_boundaries": bad_boundaries,
    }


def main() -> int:
    res = audit_duplicate_constants()
    print(f"DUPLICATE_CONSTANTS_OK={res['ok']} MULTI={res['multi_defs']} BAD_BOUNDARIES={res['bad_boundaries']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
