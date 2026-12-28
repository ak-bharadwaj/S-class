"""Independent pure reference oracle for coverage.py JSON (A2 differential testing)."""
from __future__ import annotations

import json
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("coverage_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    try:
        doc = json.loads(raw)
    except ValueError:
        return "MISSING"
    totals = doc.get("totals") if isinstance(doc, dict) else None
    pct = totals.get("percent_covered") if isinstance(totals, dict) else None
    if type(pct) is bool or not isinstance(pct, (int, float)):
        return "MISSING"
    min_pct = payload.get("min_percent", 0.0)
    return "PASS" if pct >= min_pct else "FAIL"
