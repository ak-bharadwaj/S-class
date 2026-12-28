"""Independent pure reference oracle for pytest JUnit XML (A2 differential testing)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Mapping


def reference_verdict(payload: Mapping[str, Any]) -> str:
    raw = payload.get("junit_xml")
    if type(raw) is not str or not raw.strip():
        return "MISSING"
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return "MISSING"
    cases = list(root.iter("testcase"))
    if not cases:
        return "MISSING"
    for tc in cases:
        if tc.find("failure") is not None or tc.find("error") is not None:
            return "FAIL"
    return "PASS"
