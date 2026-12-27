"""F10 Protocol v1 Adapter for coverage.py (parses coverage JSON strictly)."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from sclass.qualification.adapters.b6_common import (
    compute_adapter_digest,
    handle_structured_request,
    parse_strict_json,
)

ADAPTER_ID = "coverage.py"
ADAPTER_VERSION = "7.18.1"
ADAPTER_CATEGORY = "contract testers"


def _parse_coverage(payload: Mapping[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    raw_json = payload.get("coverage_json")
    if type(raw_json) is not str or not raw_json.strip():
        return "MISSING", {}, "empty_coverage_json"
    try:
        doc = parse_strict_json(raw_json)
    except ValueError as exc:
        return "MISSING", {}, f"malformed_coverage_json:{exc}"
    if not isinstance(doc, dict) or not isinstance(doc.get("totals"), dict):
        return "MISSING", {}, "missing_coverage_totals"
    pct = doc["totals"].get("percent_covered")
    if type(pct) not in (int, float):
        return "MISSING", {}, "missing_percent_covered"
    min_pct = payload.get("min_percent_covered", 0.0)
    if type(min_pct) not in (int, float):
        return "MISSING", {}, "invalid_threshold"
    verdict = "PASS" if float(pct) >= float(min_pct) else "FAIL"
    return verdict, {"percent_covered": float(pct), "min_percent_covered": float(min_pct)}, "coverage_evaluated"


def handle_request_text(raw_request: str) -> Dict[str, Any]:
    return handle_structured_request(
        raw_request,
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        adapter_digest=compute_adapter_digest(__file__, ADAPTER_VERSION),
        category=ADAPTER_CATEGORY,
        parse_payload=_parse_coverage,
    )
