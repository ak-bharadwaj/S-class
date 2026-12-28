"""Independent pure reference oracle for mypy JSON-lines (A2 differential testing)."""
from __future__ import annotations

import json
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("mypy_jsonl")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            return "MISSING"
        if not isinstance(obj, dict) or type(obj.get("severity")) is not str:
            return "MISSING"
        if obj["severity"] == "error":
            return "FAIL"
    return "PASS"
