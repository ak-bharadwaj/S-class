"""Pure evidence projection for knowledge-pack lifecycle labels (Master 6.3, PD-CH6-009).

No stored state, no transition table, no transition/advance/set_state method, no EventType.
"""
from __future__ import annotations

import ast
import pathlib
from typing import Optional

_FORBIDDEN_METHOD_NAMES = frozenset({"transition", "advance", "set_state"})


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


def verify_projection_purity(module_path: Optional[pathlib.Path] = None) -> tuple[bool, bool]:
    """Derive ``(is_evidence_projection, independent_state_machine)`` via AST scan + check."""
    target = module_path if module_path is not None else pathlib.Path(__file__)
    tree = ast.parse(target.read_text(encoding="utf-8"), filename=str(target))
    has_state_machine = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in _FORBIDDEN_METHOD_NAMES:
            has_state_machine = True
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                if isinstance(base, ast.Name) and base.id in ("Enum", "IntEnum"):
                    has_state_machine = True
        if isinstance(node, ast.Attribute) and node.attr == "EventType":
            has_state_machine = True

    sample_flags = {
        k: (k in ("scope_qualified", "activated"))
        for k in ("quarantined", "scope_qualified", "revoked", "activated", "replaced")
    }
    lbl_a = project_pack_lifecycle(**sample_flags)
    lbl_b = project_pack_lifecycle(**{k: sample_flags[k] for k in reversed(list(sample_flags))})
    is_pure = (lbl_a == lbl_b == "ACTIVE") and not has_state_machine
    return is_pure, has_state_machine
