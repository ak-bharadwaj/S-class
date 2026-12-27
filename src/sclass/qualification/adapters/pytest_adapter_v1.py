"""F10 Protocol v1 Adapter for pytest (parses structured JUnit XML; exit code never decides)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import compute_adapter_digest, handle_structured_request

ADAPTER_ID = "pytest"
ADAPTER_VERSION = "9.2.0"
ADAPTER_CATEGORY = "contract testers"


def _parse_junit(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw_xml = payload.get("junit_xml")
    if type(raw_xml) is not str or not raw_xml.strip():
        return "MISSING", {}, "missing_junit_xml"
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        return "MISSING", {}, f"malformed_junit_xml:{exc}"
    cases = list(root.iter("testcase"))
    if not cases:
        return "MISSING", {}, "no_testcases_in_junit"
    failures: list[str] = []
    errors: list[str] = []
    skipped = 0
    for tc in cases:
        tid = f"{tc.attrib.get('classname', '')}::{tc.attrib.get('name', '')}".strip(":")
        if tc.find("failure") is not None:
            failures.append(tid)
        if tc.find("error") is not None:
            errors.append(tid)
        if tc.find("skipped") is not None:
            skipped += 1
    # P5-RED-VALID: collection/import errors are NOT valid red.
    has_collection_error = len(errors) > 0
    valid_red = bool(failures) and not has_collection_error
    verdict = "FAIL" if (failures or errors) else "PASS"
    out = {
        "total": len(cases),
        "failed_ids": sorted(failures),
        "error_ids": sorted(errors),
        "skipped": skipped,
        "valid_red": valid_red,
        "exit_code_ignored": True,
    }
    return verdict, out, "junit_errors" if errors else ("junit_failures" if failures else "junit_passed")


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_junit,
    )
