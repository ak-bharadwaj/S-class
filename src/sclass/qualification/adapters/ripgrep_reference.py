"""Independent pure reference oracle for ripgrep --json (A2 differential testing)."""
from __future__ import annotations

import json
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("rg_jsonl")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    saw_summary = False
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            return "MISSING"
        if not isinstance(obj, dict) or type(obj.get("type")) is not str:
            return "MISSING"
        if obj["type"] == "summary":
            saw_summary = True
    return "PASS" if saw_summary else "MISSING"
