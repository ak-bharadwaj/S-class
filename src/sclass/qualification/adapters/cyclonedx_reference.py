"""Independent pure reference oracle for CycloneDX JSON (A2 differential testing)."""
from __future__ import annotations

import json
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("sbom_json")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    try:
        doc = json.loads(raw)
    except ValueError:
        return "MISSING"
    if not isinstance(doc, dict) or doc.get("bomFormat") != "CycloneDX" or not isinstance(doc.get("components"), list):
        return "MISSING"
    return "PASS"
