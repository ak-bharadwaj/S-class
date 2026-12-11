#!/usr/bin/env python3
"""Closure Audit: Strict AST Schema Validator Caller & product/SCHEMA-LEDGER.csv Audit (W7 / M4)."""
from __future__ import annotations

import ast
import csv
import json
import pathlib
from collections import Counter
from typing import Any, Dict, Iterable, List, Set

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
LEDGER_PATH = REPO_ROOT / "product" / "SCHEMA-LEDGER.csv"


def _collect_schema_refs(obj: Any) -> Set[str]:
    refs: Set[str] = set()
    if isinstance(obj, dict):
        if "$ref" in obj and isinstance(obj["$ref"], str):
            refs.add(obj["$ref"])
        for v in obj.values():
            refs.update(_collect_schema_refs(v))
    elif isinstance(obj, list):
        for v in obj:
            refs.update(_collect_schema_refs(v))
    return refs


def _build_parent_ref_map(schema_paths: Iterable[pathlib.Path]) -> Dict[str, Set[str]]:
    """Map target schema $id -> set of enclosing schema $ids that directly $ref it."""
    by_target: Dict[str, Set[str]] = {}
    for p in schema_paths:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        parent_id = data.get("$id")
        if not isinstance(parent_id, str):
            continue
        for ref in _collect_schema_refs(data):
            by_target.setdefault(ref, set()).add(parent_id)
    return by_target


def _extract_validated_schema_keys(py_path: pathlib.Path) -> Set[str]:
    """Return all schema keys passed to `.validate(..., schema_key)` or `Draft202012Validator`."""
    src = py_path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(py_path))
    validated: Set[str] = set()
    has_draft_validator = False
    string_literals: Set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            string_literals.add(node.value)
        elif isinstance(node, ast.Call):
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "validate"
            ):
                # Look for `.validate(instance, "urn:...")` or `.validate(payload=..., schema="...")`
                if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                    validated.add(node.args[1].value)
                for kw in node.keywords:
                    if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        validated.add(kw.value.value)
            elif (
                (isinstance(node.func, ast.Attribute) and node.func.attr == "Draft202012Validator")
                or (isinstance(node.func, ast.Name) and node.func.id == "Draft202012Validator")
            ):
                has_draft_validator = True

    if has_draft_validator:
        # Standalone Draft202012Validator callers (e.g. qualification/conformance_runner.py loading adapter_protocol_v1.json)
        for lit in string_literals:
            if lit.endswith(".json"):
                validated.add(pathlib.Path(lit).name)
                validated.add(pathlib.Path(lit).stem)
    return validated


def _caller_invokes_schema(
    caller_path: pathlib.Path,
    *,
    schema_id: str,
    schema_path: str,
    parent_refs: Dict[str, Set[str]],
) -> bool:
    keys = _extract_validated_schema_keys(caller_path)
    accepted_keys = {schema_id, pathlib.Path(schema_path).name, pathlib.Path(schema_path).stem}
    accepted_keys.update(parent_refs.get(schema_id, set()))
    return bool(keys & accepted_keys)


def audit_schema_map(
    *,
    repo_root: pathlib.Path = REPO_ROOT,
    ledger_path: pathlib.Path = LEDGER_PATH,
) -> Dict[str, object]:
    if not ledger_path.is_file():
        return {"ok": False, "error": f"{ledger_path} missing"}

    disk_paths = (
        list((repo_root / "src/sclass/product/schemas").glob("*.json"))
        + list((repo_root / "src/sclass/qualification/schemas").glob("*.json"))
    )
    on_disk = sorted(p.relative_to(repo_root).as_posix() for p in disk_paths)
    parent_refs = _build_parent_ref_map(disk_paths)

    with ledger_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    counts = Counter()
    errors: List[str] = []
    if sorted(r["schema_path"] for r in rows) != on_disk:
        errors.append("SCHEMA-LEDGER.csv inventory disagrees with disk schemas")
    for r in rows:
        st = r["status"]
        sp = r["schema_path"]
        sid = r["schema_id"]
        if st == "ACTIVE":
            counts["ACTIVE"] += 1
            callers = [c.strip() for c in r["src_callers"].split(";") if c.strip()]
            if not callers:
                errors.append(f"{sp}: ACTIVE row has empty src_callers")
                continue
            for c in callers:
                cpath = repo_root / c
                if not cpath.is_file():
                    errors.append(f"{sp}: missing ACTIVE caller {c}")
                elif not _caller_invokes_schema(
                    cpath,
                    schema_id=sid,
                    schema_path=sp,
                    parent_refs=parent_refs,
                ):
                    errors.append(
                        f"{sp}: ACTIVE caller {c} does not invoke .validate(..., {sid!r})"
                    )
        elif st.startswith("DEFERRED:"):
            counts["DEFERRED"] += 1
        else:
            errors.append(f"{sp}: invalid status {st}")

    return {
        "ok": len(on_disk) == 49 and not errors,
        "total": len(on_disk),
        "active": counts["ACTIVE"],
        "deferred": counts["DEFERRED"],
        "errors": errors,
    }


def main() -> int:
    res = audit_schema_map()
    print(
        f"SCHEMA_MAP_OK={res['ok']} TOTAL={res.get('total')} "
        f"ACTIVE={res.get('active')} DEFERRED={res.get('deferred')} ERRORS={res.get('errors')}"
    )
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
