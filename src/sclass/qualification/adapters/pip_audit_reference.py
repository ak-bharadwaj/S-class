"""Independent pure reference oracle for pip-audit JSON (A2 differential testing)."""
from __future__ import annotations

import json
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("pip_audit_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    try:
        doc = json.loads(raw)
    except ValueError:
        return "MISSING"
    if not isinstance(doc, dict) or not isinstance(doc.get("dependencies"), list):
        return "MISSING"
    for dep in doc["dependencies"]:
        if isinstance(dep, dict) and dep.get("vulns"):
            return "FAIL"
    return "PASS"
