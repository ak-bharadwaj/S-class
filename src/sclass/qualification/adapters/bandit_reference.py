"""Independent pure reference oracle for Bandit JSON (A2 differential testing)."""
from __future__ import annotations

import json
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("bandit_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    try:
        doc = json.loads(raw)
    except ValueError:
        return "MISSING"
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        return "MISSING"
    return "FAIL" if doc["results"] else "PASS"
